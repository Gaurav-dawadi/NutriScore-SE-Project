"""NutriScore API and static web application."""

import csv
import base64
import binascii
import io
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.db import audit, database, init_db, now_text, public_user, row_dict
from app.coach_filter import shortlist
from app.meal_coach import MealCoachError, ask_meal_coach
from app.meal_vision import MealVisionError, identify_meal
from app.nutrition import NUTRIENT_FIELDS, calculate_totals, nutrition_from_item
from app.scoring import rate_food
from app.security import hash_password, new_session_token, token_hash, verify_password

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
app = FastAPI(title="NutriScore", description="Meal nutrition estimates and quality scores")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def revalidate_static_files(request, call_next):
    """Make browsers check for newer scripts and components before reusing them."""
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response

GOAL_NAMES = {"low_sodium", "high_protein", "vegetarian", "low_sugar", "low_fat"}
MEAL_TYPES = {"breakfast", "lunch", "dinner", "snack"}


@app.on_event("startup")
def start_app():
    init_db()


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/browse/restaurants", include_in_schema=False)
@app.get("/browse/homemade", include_in_schema=False)
def browse_page():
    return FileResponse(STATIC / "browse.html", headers={"Cache-Control": "no-store"})


@app.get("/meals/{menu_item_id}", include_in_schema=False)
def meal_detail_page(menu_item_id: int):
    return FileResponse(STATIC / "meal.html")


@app.get("/homemade/{recipe_id}", include_in_schema=False)
def homemade_detail_page(recipe_id: int):
    return FileResponse(STATIC / "home-meal.html")


@app.get("/api/health")
def health():
    return {"status": "ok", "application": "NutriScore"}


def current_user(request: Request, optional: bool = False):
    token = request.cookies.get("nutriscore_session")
    if not token:
        if optional:
            return None
        raise HTTPException(status_code=401, detail="Please sign in first.")
    with database() as db:
        row = db.execute(
            """SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id
               WHERE sessions.token_hash=? AND sessions.expires_at>?""",
            (token_hash(token), now_text()),
        ).fetchone()
    user = public_user(row)
    if not user or user["status"] != "active":
        if optional:
            return None
        raise HTTPException(status_code=401, detail="Your session is not active. Please sign in again.")
    return user


def role_user(request: Request, *roles):
    user = current_user(request)
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="This action is not available for your account role.")
    return user


def read_user(request: Request):
    return current_user(request)


def require_admin(request: Request):
    return role_user(request, "admin")


def require_partner(request: Request):
    return role_user(request, "partner")


def require_diner(request: Request):
    return role_user(request, "diner")


def goals_for(user):
    return user.get("goals", []) if user and user.get("role") == "diner" else []


def normalized_score(nutrients, goals=None, vegetarian=True):
    result = rate_food(nutrients, goals, vegetarian)
    return result


def estimate_menu_item(row, goals=None):
    nutrients = nutrition_from_item(row)
    score = normalized_score(nutrients["per_serving"], goals, bool(row["vegetarian"]))
    return {
        "id": row["id"],
        "restaurant_name": row["restaurant_name"],
        "name": row["name"],
        "category": row["category"],
        "portion_grams": row["portion_grams"],
        "nutrition": nutrients,
        "rating": score,
        "data_source": row["data_source"],
        "estimate_label": "Estimate",
        "vegetarian": bool(row["vegetarian"]),
        "status": row["status"],
        "ingredients": row["ingredients_text"],
        "description": row["description"] if "description" in row.keys() else "",
        "image_url": (row["image_url"] if "image_url" in row.keys() and row["image_url"] else
                      f"/api/menu-items/{row['id']}/image" if row["image_data"] else None),
        "image_illustrative": bool(row["image_url"]) if "image_url" in row.keys() else False,
    }


def ingredient_rows(db, entries):
    if not isinstance(entries, list) or not entries:
        raise HTTPException(status_code=400, detail="Add at least one ingredient.")
    if len(entries) > 50:
        raise HTTPException(status_code=400, detail="A meal can include up to 50 ingredients.")
    rows = []
    seen_ids = set()
    for entry in entries:
        try:
            ingredient_id = int(entry["ingredient_id"])
            grams = float(entry["grams"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Each ingredient needs an ingredient_id and grams.")
        if grams <= 0 or grams > 10000:
            raise HTTPException(status_code=400, detail="Ingredient grams must be between 0 and 10,000.")
        if ingredient_id in seen_ids:
            raise HTTPException(status_code=400, detail="Add each ingredient once and combine its total grams.")
        seen_ids.add(ingredient_id)
        row = db.execute("SELECT * FROM ingredients WHERE id=?", (ingredient_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Ingredient {ingredient_id} was not found.")
        record = dict(row)
        record["grams"] = grams
        rows.append(record)
    return rows


def meal_ingredient_rows(db, entries):
    """Resolve catalog ingredients and validate one-off ingredients entered by a diner."""
    if not isinstance(entries, list) or not entries:
        raise HTTPException(status_code=400, detail="Add at least one ingredient.")
    if len(entries) > 50:
        raise HTTPException(status_code=400, detail="A meal can include up to 50 ingredients.")
    rows = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise HTTPException(status_code=400, detail="Each ingredient must be an object.")
        try:
            grams = float(entry["grams"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Each ingredient needs a valid amount in grams.")
        if not 0 < grams <= 10000:
            raise HTTPException(status_code=400, detail="Ingredient grams must be between 0 and 10,000.")

        ingredient_id = entry.get("ingredient_id")
        if ingredient_id not in (None, "", 0, "0"):
            try:
                ingredient_id = int(ingredient_id)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="ingredient_id must be a whole number.")
            key = ("catalog", ingredient_id)
            if key in seen:
                raise HTTPException(status_code=400, detail="Add each ingredient once and combine its total grams.")
            seen.add(key)
            row = db.execute("SELECT * FROM ingredients WHERE id=?", (ingredient_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail=f"Ingredient {ingredient_id} was not found.")
            record = dict(row)
            record["grams"] = grams
            rows.append(record)
            continue

        name = str(entry.get("name", "")).strip()
        if not name or len(name) > 100:
            raise HTTPException(status_code=400, detail="Type an ingredient name (up to 100 characters).")
        key = ("custom", normalize_ingredient_label(name))
        if key in seen:
            raise HTTPException(status_code=400, detail="Add each ingredient once and combine its total grams.")
        seen.add(key)
        custom_nutrition = entry.get("nutrition_per_100g")
        if custom_nutrition is None:
            # Typed by the diner with no catalog record: list it, but never guess its nutrition.
            rows.append({"id": None, "name": name, "grams": grams, "vegetarian": False, "uncounted": True})
            continue
        if not isinstance(custom_nutrition, dict):
            raise HTTPException(status_code=400, detail=f"Enter nutrition values per 100 g for {name}.")
        record = {"id": None, "name": name, "grams": grams, "vegetarian": bool(entry.get("vegetarian", False)),
                  "source": "Diner-entered nutrition values (unverified)"}
        for field in NUTRIENT_FIELDS:
            if field not in custom_nutrition or custom_nutrition[field] in (None, ""):
                raise HTTPException(status_code=400, detail=f"Enter {field.replace('_', ' ')} per 100 g for {name}.")
            record[field] = safe_float(custom_nutrition[field], f"{name}: {field}")
        record["grams"] = grams
        rows.append(record)
    return rows


def compute_meal(db, entries, servings, goals=None):
    rows = meal_ingredient_rows(db, entries)
    counted = [row for row in rows if not row.get("uncounted")]
    if not counted:
        raise HTTPException(status_code=400, detail="Select at least one catalog ingredient to calculate nutrition.")
    uncounted = [row["name"] for row in rows if row.get("uncounted")]
    nutrients = calculate_totals(counted, servings)
    vegetarian = all(bool(row["vegetarian"]) for row in rows)
    rating = normalized_score(nutrients["per_serving"], goals, vegetarian)
    sources = sorted({row["source"] for row in counted})
    if uncounted:
        sources.append("Partial estimate, not counted: " + ", ".join(uncounted))
    return {
        "uncounted": uncounted,
        "nutrition": nutrients,
        "rating": rating,
        "data_source": "; ".join(sources),
        "estimate_label": "Estimate",
        "vegetarian": vegetarian,
        "ingredients": [{"ingredient_id": row["id"], "name": row["name"], "grams": row["grams"]}
                        if row["id"] is not None else {"name": row["name"], "grams": row["grams"], "custom": True}
                        for row in rows],
        "ingredients_text": ", ".join(row["name"] for row in rows),
    }


def safe_float(value, field):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{field} must be a number.")
    if number < 0:
        raise HTTPException(status_code=400, detail=f"{field} cannot be negative.")
    return number


def ensure_recurring_meals(db, user_id, start_date, end_date, include_inactive=False):
    """Create a separate planned meal row for each recurring meal and day."""
    if include_inactive:
        templates = db.execute(
            "SELECT * FROM recurring_meals WHERE user_id=? AND starts_on<=?",
            (user_id, end_date),
        ).fetchall()
    else:
        templates = db.execute(
            "SELECT * FROM recurring_meals WHERE user_id=? AND active=1 AND starts_on<=?",
            (user_id, end_date),
        ).fetchall()

    for template in templates:
        first_day = max(start_date, template["starts_on"])
        last_day = end_date
        if template["ends_on"]:
            last_day = min(last_day, template["ends_on"])
        if first_day > last_day:
            continue

        day = datetime.strptime(first_day, "%Y-%m-%d").date()
        final_day = datetime.strptime(last_day, "%Y-%m-%d").date()
        while day <= final_day:
            planned_date = day.isoformat()
            db.execute(
                """INSERT OR IGNORE INTO logged_meals
                (user_id,title,source_type,meal_type,eaten_at,servings,nutrients_json,score,grade,
                 data_source,created_at,planned_for,status,consumed_servings,recurring_meal_id)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    user_id, template["title"], template["source_type"], template["meal_type"],
                    planned_date + "T00:00:00+00:00", template["servings"],
                    template["nutrients_json"], template["score"], template["grade"],
                    template["data_source"], now_text(), planned_date, "planned",
                    template["consumed_servings"], template["id"],
                ),
            )
            day += timedelta(days=1)


@app.post("/api/auth/register")
def register(body: dict, response: Response):
    email = str(body.get("email", "")).strip().lower()
    name = str(body.get("display_name", "")).strip()
    password = str(body.get("password", ""))
    if not email or "@" not in email or not name or len(password) < 8:
        raise HTTPException(status_code=400, detail="Enter a valid email, display name, and password with at least 8 characters.")
    with database() as db:
        if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            raise HTTPException(status_code=409, detail="That email is already registered.")
        cursor = db.execute(
            "INSERT INTO users(email,display_name,password_hash,role,status,created_at) VALUES(?,?,?,?,?,?)",
            (email, name, hash_password(password), "diner", "active", now_text()),
        )
        user_id = cursor.lastrowid
        audit(db, user_id, "register", "user", user_id, "Diner account created")
    set_session(response, user_id)
    return {"user": {"id": user_id, "email": email, "display_name": name, "role": "diner", "goals": []}}


@app.post("/api/auth/register-partner")
def register_partner(body: dict, response: Response):
    email = str(body.get("email", "")).strip().lower()
    name = str(body.get("display_name", "")).strip()
    password = str(body.get("password", ""))
    if not email or "@" not in email or not name or len(password) < 8:
        raise HTTPException(status_code=400, detail="Enter a valid email, restaurant name, and password with at least 8 characters.")
    with database() as db:
        if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            raise HTTPException(status_code=409, detail="That email is already registered.")
        cursor = db.execute(
            "INSERT INTO users(email,display_name,password_hash,role,status,created_at) VALUES(?,?,?,?,?,?)",
            (email, name, hash_password(password), "partner", "active", now_text()),
        )
        user_id = cursor.lastrowid
        audit(db, user_id, "register", "user", user_id, "Partner account created")
    set_session(response, user_id)
    return {"user": {"id": user_id, "email": email, "display_name": name, "role": "partner", "goals": []}}


def set_session(response, user_id):
    token = new_session_token()
    expiry = datetime.now(timezone.utc) + timedelta(days=7)
    with database() as db:
        db.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)", (token_hash(token), user_id, expiry.isoformat()))
    response.set_cookie("nutriscore_session", token, httponly=True, samesite="lax", secure=False, max_age=7 * 24 * 60 * 60)


@app.post("/api/auth/login")
def login(body: dict, response: Response):
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    with database() as db:
        row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if row is None or not verify_password(password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    if row["status"] != "active":
        raise HTTPException(status_code=403, detail="This account is inactive. Contact an administrator.")
    set_session(response, row["id"])
    return {"user": public_user(row)}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get("nutriscore_session")
    if token:
        with database() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(token),))
    response.delete_cookie("nutriscore_session")
    return {"message": "You are signed out."}


@app.get("/api/me")
def me(request: Request):
    return {"user": current_user(request, optional=True)}


@app.get("/api/partner/profile")
def get_partner_profile(user=Depends(require_partner)):
    with database() as db:
        row = db.execute(
            "SELECT about,location,updated_at FROM partner_profiles WHERE user_id=?",
            (user["id"],),
        ).fetchone()
    return {"profile": row_dict(row), "display_name": user["display_name"]}


@app.put("/api/partner/profile")
def update_partner_profile(body: dict, user=Depends(require_partner)):
    about = str(body.get("about", "")).strip()
    location = str(body.get("location", "")).strip()
    if not about or len(about) > 1200 or not location or len(location) > 300:
        raise HTTPException(status_code=400, detail="Enter a restaurant description and location (up to 1,200 and 300 characters).")
    with database() as db:
        db.execute(
            """INSERT INTO partner_profiles(user_id,about,location,updated_at) VALUES(?,?,?,?)
               ON CONFLICT(user_id) DO UPDATE SET about=excluded.about,location=excluded.location,updated_at=excluded.updated_at""",
            (user["id"], about, location, now_text()),
        )
        audit(db, user["id"], "update partner profile", "partner_profile", user["id"])
    return {"profile": {"about": about, "location": location}, "display_name": user["display_name"]}


@app.get("/api/profile")
def get_profile(user=Depends(read_user)):
    return {"user": user, "available_goals": sorted(GOAL_NAMES)}


@app.put("/api/profile")
def update_profile(body: dict, user=Depends(read_user)):
    name = str(body.get("display_name", user["display_name"])).strip()
    about_me = str(body.get("about_me", user.get("about_me", ""))).strip()
    goals = body.get("goals", [])
    if not name or len(about_me) > 1200 or not isinstance(goals, list) or any(goal not in GOAL_NAMES for goal in goals):
        raise HTTPException(status_code=400, detail="Choose a display name and valid dietary goals.")
    with database() as db:
        db.execute("UPDATE users SET display_name=?,about_me=?,goals_json=? WHERE id=?", (name, about_me, json.dumps(sorted(set(goals))), user["id"]))
        audit(db, user["id"], "update profile", "user", user["id"], "Updated display name or dietary goals")
        saved = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
    return {"user": public_user(saved)}


@app.get("/api/ingredients")
def list_ingredients(request: Request, search: str = ""):
    user = current_user(request, optional=True)
    query = f"%{search.strip()}%"
    with database() as db:
        rows = db.execute("SELECT * FROM ingredients WHERE name LIKE ? OR category LIKE ? ORDER BY name", (query, query)).fetchall()
    output = []
    for row in rows:
        item = row_dict(row)
        values = {field: item[field] for field in NUTRIENT_FIELDS}
        item["rating"] = normalized_score(values, goals_for(user), bool(item["vegetarian"]))
        item["vegetarian"] = bool(item["vegetarian"])
        output.append(item)
    return {"ingredients": output}


@app.post("/api/calculate")
def calculate(body: dict, request: Request):
    user = current_user(request, optional=True)
    servings = body.get("servings", 1)
    try:
        servings = int(servings)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Servings must be a whole number.")
    if servings < 1 or servings > 50:
        raise HTTPException(status_code=400, detail="Servings must be between 1 and 50.")
    with database() as db:
        return compute_meal(db, body.get("ingredients", []), servings, goals_for(user))


def normalize_ingredient_label(value):
    """Normalize common food phrase variants for catalog matching."""
    words = re.findall(r"[a-z0-9]+", str(value or "").casefold())
    replacements = {"mashed": "mash", "mashes": "mash", "potatoes": "potato", "tomatoes": "tomato", "breasts": "breast"}
    ignored = {"a", "an", "the", "of", "with", "and", "cooked", "steamed", "grilled", "boiled", "roasted"}
    return " ".join(replacements.get(word, word) for word in words if word not in ignored)


def match_ingredient_id(label, rows):
    """Return the best reasonable ingredient match without silently guessing unrelated foods."""
    query = normalize_ingredient_label(label)
    if not query:
        return None
    by_normalized_name = {normalize_ingredient_label(row["name"]): row for row in rows}
    if query in by_normalized_name:
        return by_normalized_name[query]["id"]

    query_words = set(query.split())
    best_row, best_score = None, 0.0
    for row in rows:
        candidate = set(normalize_ingredient_label(row["name"]).split())
        if not candidate:
            continue
        score = len(query_words & candidate) / max(len(query_words), len(candidate))
        if score > best_score:
            best_row, best_score = row, score
    return best_row["id"] if best_row and best_score >= 0.67 else None


@app.post("/api/scan-meal")
async def scan_meal_photo(file: UploadFile = File(...), user=Depends(require_diner)):
    """Identify visible food components; diner confirms ingredients and amounts."""
    mime_type = file.content_type or ""
    if mime_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=400, detail="Upload a JPG, PNG, or WebP meal photo.")
    image_bytes = await file.read(2 * 1024 * 1024 + 1)
    if len(image_bytes) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Meal photos must be 2 MB or smaller.")
    signature_is_valid = (
        image_bytes.startswith(b"\xff\xd8\xff") if mime_type == "image/jpeg" else
        image_bytes.startswith(b"\x89PNG\r\n\x1a\n") if mime_type == "image/png" else
        image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP"
    )
    if not signature_is_valid:
        raise HTTPException(status_code=400, detail="The selected file does not match its image type.")
    with database() as db:
        rows = db.execute("SELECT id,name FROM ingredients ORDER BY name").fetchall()
    try:
        analysis = identify_meal(image_bytes, mime_type, [row["name"] for row in rows])
    except MealVisionError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    matched_items = []
    for item in analysis["items"]:
        ingredient_id = match_ingredient_id(item.get("catalog_ingredient"), rows)
        if ingredient_id is None:
            ingredient_id = match_ingredient_id(item.get("name"), rows)
        matched_name = next((row["name"] for row in rows if row["id"] == ingredient_id), "")
        matched_items.append({
            **item,
            "ingredient_id": ingredient_id,
            "catalog_ingredient": matched_name or item.get("catalog_ingredient", ""),
        })
    analysis["items"] = matched_items
    return analysis


@app.get("/api/menu-items")
def search_menu_items(request: Request, search: str = "", limit: int = 100, offset: int = 0):
    limit, offset = max(1, min(limit, 100)), max(0, offset)
    user = current_user(request, optional=True)
    query = f"%{search.strip()}%"
    with database() as db:
        if user and user["role"] == "partner":
            rows = db.execute(
                """SELECT * FROM menu_items
                   WHERE partner_id=? AND (name LIKE ? OR restaurant_name LIKE ?)
                   ORDER BY updated_at DESC,id DESC LIMIT ? OFFSET ?""",
                (user["id"], query, query, limit, offset),
            ).fetchall()
        else:
            rows = db.execute(
                """SELECT * FROM menu_items
                   WHERE status='approved' AND (name LIKE ? OR restaurant_name LIKE ?)
                   ORDER BY restaurant_name,name,id LIMIT ? OFFSET ?""",
                (query, query, limit, offset),
            ).fetchall()
    return {"menu_items": [estimate_menu_item(row, goals_for(user)) for row in rows]}


@app.get("/api/menu-items/{menu_item_id}")
def get_menu_item(menu_item_id: int, request: Request):
    user = current_user(request, optional=True)
    with database() as db:
        if user and user["role"] == "partner":
            row = db.execute(
                "SELECT * FROM menu_items WHERE id=? AND partner_id=?",
                (menu_item_id, user["id"]),
            ).fetchone()
        else:
            row = db.execute("SELECT * FROM menu_items WHERE id=? AND status='approved'", (menu_item_id,)).fetchone()
        partner = None
        if row is not None and row["partner_id"] is not None:
            partner = db.execute(
                """SELECT users.display_name,partner_profiles.about,partner_profiles.location
                   FROM users LEFT JOIN partner_profiles ON partner_profiles.user_id=users.id
                   WHERE users.id=?""",
                (row["partner_id"],),
            ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Menu item was not found.")
    result = estimate_menu_item(row, goals_for(user))
    result["partner"] = ({
        "name": partner["display_name"],
        "about": partner["about"] or "",
        "location": partner["location"] or "",
    } if partner else None)
    return result


@app.get("/api/menu-items/{menu_item_id}/image", include_in_schema=False)
def get_menu_item_image(menu_item_id: int, request: Request):
    user = current_user(request, optional=True)
    with database() as db:
        if user and user["role"] == "partner":
            row = db.execute(
                "SELECT status,image_data FROM menu_items WHERE id=? AND partner_id=?",
                (menu_item_id, user["id"]),
            ).fetchone()
        elif user and user["role"] == "admin":
            row = db.execute(
                "SELECT status,image_data FROM menu_items WHERE id=?",
                (menu_item_id,),
            ).fetchone()
        else:
            row = db.execute(
                "SELECT status,image_data FROM menu_items WHERE id=? AND status='approved'",
                (menu_item_id,),
            ).fetchone()
    if row is None or not row["image_data"]:
        raise HTTPException(status_code=404, detail="Food image was not found.")
    match = re.fullmatch(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/]*={0,2})", row["image_data"])
    if not match:
        raise HTTPException(status_code=404, detail="Food image was not found.")
    image_bytes = base64.b64decode(match.group(2))
    return Response(content=image_bytes, media_type=f"image/{match.group(1)}", headers={"Cache-Control": "private, no-store"})


@app.get("/api/recipes")
def list_recipes(user=Depends(require_diner)):
    with database() as db:
        rows = db.execute("SELECT * FROM recipes WHERE user_id=? ORDER BY name", (user["id"],)).fetchall()
        output = []
        for recipe in rows:
            ingredients = db.execute(
                "SELECT ingredient_id,grams FROM recipe_ingredients WHERE recipe_id=?", (recipe["id"],)
            ).fetchall()
            item = row_dict(recipe)
            item.pop("image_data", None)
            output.append({**item, "ingredients": [row_dict(entry) for entry in ingredients]})
    return {"recipes": output}


def recipe_detail(db, recipe, goals=None):
    entries = db.execute(
        "SELECT ingredient_id,grams FROM recipe_ingredients WHERE recipe_id=?", (recipe["id"],)
    ).fetchall()
    estimate = compute_meal(db, [row_dict(entry) for entry in entries], recipe["servings"], goals)
    owner = db.execute("SELECT display_name,about_me FROM users WHERE id=?", (recipe["user_id"],)).fetchone()
    return {
        "id": recipe["id"], "name": recipe["name"], "description": recipe["description"],
        "servings": recipe["servings"], "is_public": bool(recipe["is_public"]),
        "nutrition": estimate["nutrition"], "rating": estimate["rating"],
        "vegetarian": estimate["vegetarian"], "data_source": estimate["data_source"],
        "ingredients": estimate["ingredients"],
        "ingredients_text": ", ".join(entry["name"] for entry in estimate["ingredients"]),
        "author": {"name": owner["display_name"], "about": owner["about_me"] or ""},
        "image_url": f"/api/recipes/{recipe['id']}/image" if recipe["image_data"] else recipe["image_url"],
    }


@app.get("/api/recipes/public")
def list_public_recipes(request: Request, limit: int = 100, offset: int = 0):
    limit, offset = max(1, min(limit, 100)), max(0, offset)
    user = current_user(request, optional=True)
    with database() as db:
        rows = db.execute("SELECT * FROM recipes WHERE is_public=1 ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        return {"recipes": [recipe_detail(db, row, goals_for(user)) for row in rows]}


@app.post("/api/meal-coach")
def meal_coach(body: dict, user=Depends(require_diner)):
    """Give a diner grounded suggestions from their goals, meals, and food catalog."""
    question = body.get("question", "")
    if not isinstance(question, str):
        raise HTTPException(status_code=400, detail="Enter a question for the meal coach.")
    question = question.strip()
    if len(question) < 2 or len(question) > 600:
        raise HTTPException(status_code=400, detail="Your question must be between 2 and 600 characters.")

    goals = goals_for(user)
    candidate_context = []
    candidate_records = {}
    recent_meals = []
    with database() as db:
        menu_rows = db.execute(
            "SELECT * FROM menu_items WHERE status='approved' ORDER BY restaurant_name,name LIMIT 250"
        ).fetchall()
        menu_candidates = []
        for row in menu_rows:
            item = estimate_menu_item(row, goals)
            candidate_id = f"restaurant:{item['id']}"
            nutrients = item["nutrition"]["per_serving"]
            summary = {
                "id": candidate_id,
                "type": "restaurant",
                "name": item["name"],
                "source": item["restaurant_name"],
                "category": item["category"],
                "nutrition_per_serving": nutrients,
                "score": item["rating"]["score"],
                "grade": item["rating"]["grade"],
                "vegetarian": item["vegetarian"],
                "ingredients": item["ingredients"][:240],
            }
            record = {
                "id": item["id"], "type": "restaurant", "name": item["name"],
                "restaurant_name": item["restaurant_name"], "category": item["category"],
                "nutrition": item["nutrition"], "rating": item["rating"],
                "vegetarian": item["vegetarian"], "image_url": item["image_url"],
                "href": f"/meals/{item['id']}",
            }
            menu_candidates.append((summary, record, item["rating"]["score"]))

        recipe_rows = db.execute(
            """SELECT recipes.* FROM recipes
               WHERE recipes.is_public=1
                 AND EXISTS (SELECT 1 FROM recipe_ingredients WHERE recipe_ingredients.recipe_id=recipes.id)
               ORDER BY recipes.created_at DESC,recipes.id DESC LIMIT 200"""
        ).fetchall()
        recipe_candidates = []
        for row in recipe_rows:
            detail = recipe_detail(db, row, goals)
            candidate_id = f"recipe:{detail['id']}"
            nutrition = detail["nutrition"]["per_serving"]
            summary = {
                "id": candidate_id,
                "type": "homemade",
                "name": detail["name"],
                "category": "Homemade recipe",
                "nutrition_per_serving": nutrition,
                "score": detail["rating"]["score"],
                "grade": detail["rating"]["grade"],
                "vegetarian": detail["vegetarian"],
                "ingredients": detail["ingredients_text"][:240],
            }
            record = {
                "id": detail["id"], "type": "homemade", "name": detail["name"],
                "restaurant_name": "Homemade meal", "category": "Homemade recipe",
                "nutrition": detail["nutrition"], "rating": detail["rating"],
                "vegetarian": detail["vegetarian"], "image_url": detail["image_url"],
                "href": f"/homemade/{detail['id']}",
            }
            recipe_candidates.append((summary, record, detail["rating"]["score"]))

        # Apply the diner's request and goals in code, then give the model a short list.
        for summary, record, _score in shortlist(question, goals, menu_candidates + recipe_candidates):
            candidate_context.append(summary)
            candidate_records[summary["id"]] = record

        history_rows = db.execute(
            """SELECT title,source_type,meal_type,status,planned_for,nutrients_json
               FROM logged_meals WHERE user_id=? ORDER BY planned_for DESC,id DESC LIMIT 12""",
            (user["id"],),
        ).fetchall()
        for row in history_rows:
            try:
                saved_nutrition = json.loads(row["nutrients_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                saved_nutrition = {}
            recent_meals.append({
                "title": row["title"], "source": row["source_type"],
                "meal_type": row["meal_type"], "status": row["status"],
                "date": row["planned_for"],
                "nutrition_per_serving": saved_nutrition.get("per_serving", {}),
            })

    context = {
        "goals": goals,
        "recent_meals": recent_meals,
        "meal_candidates": candidate_context,
    }
    disclaimer = "Suggestions use recorded meal data and nutrition estimates; they are not medical advice."
    if not candidate_records:
        return {"answer": "No meal in the current data matches that request and your goals. Try changing the request.",
                "recommendations": [], "disclaimer": disclaimer}
    try:
        coach_result = ask_meal_coach(question, context)
    except MealCoachError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error

    selected_ids = [i for i in dict.fromkeys(coach_result["recommendation_ids"]) if i in candidate_records][:3]
    answer = coach_result["answer"]
    # Top up from the ranked shortlist so the diner gets a few choices.
    model_count = len(selected_ids)
    selected_ids += [i for i in candidate_records if i not in selected_ids][:3 - model_count]
    if model_count < 2 or answer.startswith("These meal options may fit"):
        names = ", ".join(candidate_records[i]["name"] for i in selected_ids)
        answer = f"These meal options may fit your request: {names}. Review their recorded nutrition details below."
    return {
        "answer": answer,
        "recommendations": [candidate_records[i] for i in selected_ids],
        "disclaimer": disclaimer,
    }


@app.get("/api/recipes/{recipe_id}")
def get_recipe(recipe_id: int, request: Request):
    user = current_user(request, optional=True)
    with database() as db:
        if user and user["role"] == "diner":
            recipe = db.execute("SELECT * FROM recipes WHERE id=? AND (is_public=1 OR user_id=?)", (recipe_id, user["id"])).fetchone()
        else:
            recipe = db.execute("SELECT * FROM recipes WHERE id=? AND is_public=1", (recipe_id,)).fetchone()
        if recipe is None:
            raise HTTPException(status_code=404, detail="Homemade meal was not found.")
        return recipe_detail(db, recipe, goals_for(user))


@app.get("/api/recipes/{recipe_id}/image", include_in_schema=False)
def get_recipe_image(recipe_id: int, request: Request):
    user = current_user(request, optional=True)
    with database() as db:
        if user and user["role"] == "diner":
            recipe = db.execute("SELECT image_data,is_public FROM recipes WHERE id=? AND (is_public=1 OR user_id=?)", (recipe_id, user["id"])).fetchone()
        else:
            recipe = db.execute("SELECT image_data,is_public FROM recipes WHERE id=? AND is_public=1", (recipe_id,)).fetchone()
    if recipe is None or not recipe["image_data"]:
        raise HTTPException(status_code=404, detail="Food image was not found.")
    match = re.fullmatch(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/]*={0,2})", recipe["image_data"])
    if not match:
        raise HTTPException(status_code=404, detail="Food image was not found.")
    return Response(content=base64.b64decode(match.group(2)), media_type=f"image/{match.group(1)}", headers={"Cache-Control": "private, no-store"})


@app.post("/api/recipes")
def save_recipe(body: dict, user=Depends(require_diner)):
    name = str(body.get("name", "")).strip()
    description = str(body.get("description", "")).strip()
    is_public = bool(body.get("is_public", False))
    try:
        servings = int(body.get("servings", 1) or 1)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Servings must be a whole number.")
    entries = body.get("ingredients", [])
    if not name or len(description) > 2000 or servings < 1 or servings > 50:
        raise HTTPException(status_code=400, detail="Enter a recipe name and 1–50 servings.")
    image_data = validate_menu_image(body.get("image_data"))
    with database() as db:
        rows = ingredient_rows(db, entries)
        cursor = db.execute("INSERT INTO recipes(user_id,name,servings,description,is_public,image_data,created_at) VALUES(?,?,?,?,?,?,?)", (user["id"], name, servings, description, int(is_public), image_data, now_text()))
        recipe_id = cursor.lastrowid
        for row in rows:
            db.execute("INSERT INTO recipe_ingredients(recipe_id,ingredient_id,grams) VALUES(?,?,?)", (recipe_id, row["id"], row["grams"]))
        audit(db, user["id"], "create recipe", "recipe", recipe_id, name)
    return {"id": recipe_id, "name": name, "is_public": is_public, "message": "Recipe saved."}


@app.post("/api/logged-meals")
def log_meal(body: dict, request: Request, user=Depends(require_diner)):
    source_type = body.get("source_type", "home-cooked")
    meal_type = body.get("meal_type", "snack")
    title = str(body.get("title", "")).strip()
    if source_type not in {"restaurant", "home-cooked"} or meal_type not in MEAL_TYPES or not title:
        raise HTTPException(status_code=400, detail="Provide a meal name, source type, and valid meal type.")
    planned_for = str(body.get("planned_for", datetime.now().date().isoformat()))
    try:
        datetime.strptime(planned_for, "%Y-%m-%d")
        consumed_servings = safe_float(body.get("consumed_servings", 1), "consumed_servings")
    except ValueError as error:
        raise HTTPException(status_code=400, detail="Use a valid date and serving amount.") from error
    if consumed_servings <= 0 or consumed_servings > 20:
        raise HTTPException(status_code=400, detail="Servings planned must be greater than 0 and no more than 20.")
    repeat_daily = body.get("repeat_daily", True)
    if not isinstance(repeat_daily, bool):
        raise HTTPException(status_code=400, detail="repeat_daily must be true or false.")

    if source_type == "restaurant":
        menu_item_id = body.get("menu_item_id")
        if not menu_item_id:
            raise HTTPException(status_code=400, detail="A restaurant meal needs a menu_item_id.")
        try:
            menu_item_id = int(menu_item_id)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="menu_item_id must be a whole number.")
        with database() as db:
            row = db.execute("SELECT * FROM menu_items WHERE id=? AND status='approved'", (menu_item_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Approved menu item was not found.")
            estimate = estimate_menu_item(row, goals_for(user))
            nutrients = estimate["nutrition"]
            rating = estimate["rating"]
            data_source = row["data_source"]
            servings = 1
            # A diner may enter adjusted values when a prepared item differs
            # from the published menu portion.
            if isinstance(body.get("nutrition"), dict):
                adjusted = {field: safe_float(body["nutrition"].get(field, nutrients["per_serving"][field]), field)
                            for field in NUTRIENT_FIELDS}
                nutrients = {"total": adjusted, "per_serving": adjusted, "servings": 1}
                rating = normalized_score(adjusted, goals_for(user), bool(row["vegetarian"]))
                data_source = row["data_source"] + " (user-adjusted estimate)"
    else:
        try:
            servings = int(body.get("servings", 1) or 1)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Servings must be a whole number.")
        if servings < 1 or servings > 50:
            raise HTTPException(status_code=400, detail="Servings must be between 1 and 50.")
        with database() as db:
            estimate = compute_meal(db, body.get("ingredients", []), servings, goals_for(user))
            nutrients = estimate["nutrition"]
            rating = estimate["rating"]
            data_source = estimate["data_source"]

    with database() as db:
        recurring_meal_id = None
        if repeat_daily:
            recurring = db.execute(
                """INSERT INTO recurring_meals
                (user_id,title,source_type,meal_type,servings,nutrients_json,score,grade,data_source,
                 consumed_servings,starts_on,active,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    user["id"], title, source_type, meal_type, servings, json.dumps(nutrients),
                    rating["score"], rating["grade"], data_source, consumed_servings,
                    planned_for, 1, now_text(),
                ),
            )
            recurring_meal_id = recurring.lastrowid
        cursor = db.execute(
            """INSERT INTO logged_meals
            (user_id,title,source_type,meal_type,eaten_at,servings,nutrients_json,score,grade,data_source,
             created_at,planned_for,status,consumed_servings,recurring_meal_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (user["id"], title, source_type, meal_type, planned_for + "T00:00:00+00:00",
             servings, json.dumps(nutrients), rating["score"], rating["grade"], data_source,
             now_text(), planned_for, "planned", consumed_servings, recurring_meal_id),
        )
        meal_id = cursor.lastrowid
        audit(db, user["id"], "plan meal", "logged_meal", meal_id, planned_for + ": " + title)
    return {
        "id": meal_id,
        "status": "planned",
        "recurring": repeat_daily,
        "message": "Meal added to your daily plan.",
    }


@app.get("/api/logged-meals")
def meal_history(source: str = "", start: str = "", end: str = "", user=Depends(require_diner)):
    clauses = ["user_id=?"]
    args = [user["id"]]
    if source in {"restaurant", "home-cooked"}:
        clauses.append("source_type=?"); args.append(source)
    if start:
        clauses.append("date(planned_for)>=date(?)"); args.append(start)
    if end:
        clauses.append("date(planned_for)<=date(?)"); args.append(end)
    with database() as db:
        if start and end:
            ensure_recurring_meals(db, user["id"], start, end)
        elif end:
            earliest = db.execute(
                "SELECT MIN(starts_on) FROM recurring_meals WHERE user_id=?",
                (user["id"],),
            ).fetchone()[0]
            if earliest and earliest <= end:
                ensure_recurring_meals(db, user["id"], earliest, end, include_inactive=True)
        rows = db.execute(f"SELECT * FROM logged_meals WHERE {' AND '.join(clauses)} ORDER BY planned_for DESC,id DESC", args).fetchall()
    return {"meals": [{**row_dict(row), "nutrition": json.loads(row["nutrients_json"])} for row in rows]}


@app.patch("/api/logged-meals/{meal_id}/status")
def update_meal_status(meal_id: int, body: dict, user=Depends(require_diner)):
    status = body.get("status")
    if status not in {"planned", "eaten", "skipped"}:
        raise HTTPException(status_code=400, detail="Status must be planned, eaten, or skipped.")
    with database() as db:
        row = db.execute(
            "SELECT * FROM logged_meals WHERE id=? AND user_id=?",
            (meal_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Meal was not found.")
        consumed_servings = row["consumed_servings"]
        if "consumed_servings" in body:
            consumed_servings = safe_float(body["consumed_servings"], "consumed_servings")
            if consumed_servings <= 0 or consumed_servings > 20:
                raise HTTPException(status_code=400, detail="Servings eaten must be greater than 0 and no more than 20.")
        eaten_at = now_text() if status == "eaten" else row["eaten_at"]
        db.execute(
            "UPDATE logged_meals SET status=?,consumed_servings=?,eaten_at=? WHERE id=?",
            (status, consumed_servings, eaten_at, meal_id),
        )
        audit(db, user["id"], "update meal status", "logged_meal", meal_id, status)
    return {"id": meal_id, "status": status, "consumed_servings": consumed_servings}


@app.post("/api/recurring-meals/{recurring_meal_id}/stop")
def stop_recurring_meal(recurring_meal_id: int, user=Depends(require_diner)):
    today = datetime.now().date().isoformat()
    with database() as db:
        row = db.execute(
            "SELECT id,title FROM recurring_meals WHERE id=? AND user_id=? AND active=1",
            (recurring_meal_id, user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Active daily meal was not found.")
        db.execute(
            "UPDATE recurring_meals SET active=0,ends_on=? WHERE id=?",
            (today, recurring_meal_id),
        )
        db.execute(
            """DELETE FROM logged_meals
               WHERE recurring_meal_id=? AND planned_for>? AND status='planned'""",
            (recurring_meal_id, today),
        )
        audit(db, user["id"], "stop daily meal", "recurring_meal", recurring_meal_id, row["title"])
    return {"id": recurring_meal_id, "active": False, "message": "This meal will not be added to future daily plans."}


@app.patch("/api/logged-meals/{meal_id}")
def update_meal(meal_id: int, body: dict, user=Depends(require_diner)):
    with database() as db:
        row = db.execute("SELECT * FROM logged_meals WHERE id=? AND user_id=?", (meal_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Meal was not found.")
        meal_type = body.get("meal_type", row["meal_type"])
        planned_for = body.get("planned_for", row["planned_for"])
        title = str(body.get("title", row["title"])).strip()
        if meal_type not in MEAL_TYPES or not title:
            raise HTTPException(status_code=400, detail="Enter a meal name and valid meal type.")
        try:
            datetime.strptime(planned_for, "%Y-%m-%d")
        except (TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail="Use a date in YYYY-MM-DD format.") from error
        db.execute("UPDATE logged_meals SET title=?,meal_type=?,planned_for=? WHERE id=?", (title, meal_type, planned_for, meal_id))
        audit(db, user["id"], "update meal", "logged_meal", meal_id, title)
    return {"message": "Meal updated."}


@app.delete("/api/logged-meals/{meal_id}")
def delete_meal(meal_id: int, user=Depends(require_diner)):
    with database() as db:
        row = db.execute("SELECT title FROM logged_meals WHERE id=? AND user_id=?", (meal_id, user["id"])).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Meal was not found.")
        db.execute("DELETE FROM logged_meals WHERE id=?", (meal_id,))
        audit(db, user["id"], "delete meal", "logged_meal", meal_id, row["title"])
    return {"message": "Meal deleted."}


@app.post("/api/compare")
def compare_meals(body: dict, user=Depends(require_diner)):
    meal_ids = body.get("meal_ids", [])
    if not isinstance(meal_ids, list) or not 2 <= len(meal_ids) <= 3:
        raise HTTPException(status_code=400, detail="Choose 2 or 3 logged meals to compare.")
    try:
        meal_ids = [int(meal_id) for meal_id in meal_ids]
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Meal IDs must be whole numbers.")
    if any(meal_id < 1 for meal_id in meal_ids) or len(set(meal_ids)) != len(meal_ids):
        raise HTTPException(status_code=400, detail="Choose 2 or 3 different logged meals.")
    placeholders = ",".join("?" for _ in meal_ids)
    with database() as db:
        rows = db.execute(f"SELECT * FROM logged_meals WHERE user_id=? AND id IN ({placeholders})", [user["id"], *meal_ids]).fetchall()
    if len(rows) != len(set(meal_ids)):
        raise HTTPException(status_code=404, detail="One or more selected meals were not found.")
    return {"meals": [{**row_dict(row), "nutrition": json.loads(row["nutrients_json"])} for row in rows]}


@app.get("/api/summary")
def meal_summary(user=Depends(require_diner)):
    today = datetime.now().date()
    week_start = today - timedelta(days=today.weekday())
    with database() as db:
        ensure_recurring_meals(
            db, user["id"], today.isoformat(), today.isoformat()
        )
        rows = db.execute(
            "SELECT * FROM logged_meals WHERE user_id=? AND date(planned_for) BETWEEN date(?) AND date(?) ORDER BY planned_for",
            (user["id"], week_start.isoformat(), today.isoformat()),
        ).fetchall()
    daily_plan, eaten_today, eaten_this_week = [], [], []
    weekly_counts = {"planned": 0, "eaten": 0, "skipped": 0}
    for row in rows:
        data = row_dict(row)
        data["nutrition"] = json.loads(row["nutrients_json"])
        data["nutrition"]["consumed"] = {
            key: round(data["nutrition"]["per_serving"].get(key, 0) * row["consumed_servings"], 2)
            for key in NUTRIENT_FIELDS
        }
        weekly_counts[row["status"]] = weekly_counts.get(row["status"], 0) + 1
        if row["status"] == "eaten":
            eaten_this_week.append(data)
        if row["planned_for"] == today.isoformat():
            daily_plan.append(data)
            if row["status"] == "eaten":
                eaten_today.append(data)
    totals = {
        key: round(sum(item["nutrition"]["consumed"][key] for item in eaten_today), 2)
        for key in NUTRIENT_FIELDS
    }
    scores = [item["score"] for item in eaten_this_week]
    average = round(sum(scores) / len(scores), 1) if scores else None
    return {
        "date": today.isoformat(),
        "daily_plan": daily_plan,
        "daily_eaten_meals": eaten_today,
        "daily_nutrients": totals,
        "daily_eaten_count": len(eaten_today),
        "weekly_average_score": average,
        "weekly_eaten_count": len(eaten_this_week),
        "weekly_counts": weekly_counts,
    }


@app.post("/api/reports")
def report_inaccuracy(body: dict, request: Request):
    user = current_user(request, optional=True)
    description = str(body.get("description", "")).strip()
    if len(description) < 5:
        raise HTTPException(status_code=400, detail="Please describe the issue in a few words.")
    menu_item_id = body.get("menu_item_id")
    with database() as db:
        cursor = db.execute(
            "INSERT INTO issue_reports(user_id,menu_item_id,description,created_at) VALUES(?,?,?,?)",
            (user["id"] if user else None, menu_item_id, description, now_text()),
        )
    return {"id": cursor.lastrowid, "message": "Report submitted."}


@app.get("/api/partner/menu-items")
def partner_items(user=Depends(require_partner)):
    with database() as db:
        rows = db.execute("SELECT * FROM menu_items WHERE partner_id=? ORDER BY updated_at DESC", (user["id"],)).fetchall()
    items = []
    for row in rows:
        item = row_dict(row)
        item["image_url"] = row["image_url"] or (f"/api/menu-items/{row['id']}/image" if row["image_data"] else None)
        item["image_illustrative"] = bool(row["image_url"])
        item.pop("image_data", None)
        items.append(item)
    return {"menu_items": items}


def validate_menu_image(image_data):
    if not image_data:
        return None
    if not isinstance(image_data, str) or len(image_data) > 3_000_000:
        raise HTTPException(status_code=400, detail="Food images must be 2 MB or smaller.")
    match = re.fullmatch(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/]*={0,2})", image_data)
    if not match:
        raise HTTPException(status_code=400, detail="Upload a JPG, PNG, or WebP food image.")
    try:
        image_bytes = base64.b64decode(match.group(2), validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(status_code=400, detail="The selected food image is invalid.")
    if len(image_bytes) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Food images must be 2 MB or smaller.")
    image_type = match.group(1)
    valid_signature = (
        image_bytes.startswith(b"\xff\xd8\xff") if image_type == "jpeg" else
        image_bytes.startswith(b"\x89PNG\r\n\x1a\n") if image_type == "png" else
        image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP"
    )
    if not valid_signature:
        raise HTTPException(status_code=400, detail="The selected file does not match its image type.")
    return image_data


@app.post("/api/partner/menu-items")
def create_partner_item(body: dict, user=Depends(require_partner)):
    name = str(body.get("name", "")).strip()
    restaurant_name = user["display_name"]
    ingredients = str(body.get("ingredients", "")).strip()
    description = str(body.get("description", "")).strip()
    if not name or not ingredients:
        raise HTTPException(status_code=400, detail="Enter the menu item name and food ingredients.")
    if len(ingredients) > 2000:
        raise HTTPException(status_code=400, detail="Keep the ingredient list under 2,000 characters.")
    if len(description) > 2000:
        raise HTTPException(status_code=400, detail="Keep meal information under 2,000 characters.")
    nutrition = body.get("nutrition", {})
    image_data = validate_menu_image(body.get("image_data"))
    values = [safe_float(nutrition.get(field, 0), field) for field in NUTRIENT_FIELDS]
    with database() as db:
        profile = db.execute(
            "SELECT 1 FROM partner_profiles WHERE user_id=? AND trim(about)<>'' AND trim(location)<>''",
            (user["id"],),
        ).fetchone()
        if not profile:
            raise HTTPException(status_code=400, detail="Complete your restaurant description and location before submitting meals.")
        cursor = db.execute(
            """INSERT INTO menu_items
            (restaurant_name,name,category,portion_grams,calories,protein_g,carbohydrates_g,fat_g,sugar_g,sodium_mg,vegetarian,data_source,status,partner_id,image_data,ingredients_text,description,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (restaurant_name, name, body.get("category", "Meal"), safe_float(body.get("portion_grams", 100), "portion_grams"),
             *values, int(bool(body.get("vegetarian", True))),
             "Partner submission: " + str(body.get("data_source", "not provided")).strip(),
             "pending", user["id"], image_data, ingredients, description, now_text()),
        )
        audit(db, user["id"], "submit menu item", "menu_item", cursor.lastrowid, name)
    return {"id": cursor.lastrowid, "status": "pending", "message": "Item sent for administrator review."}


@app.get("/api/admin/menu-items/pending")
def pending_items(user=Depends(require_admin)):
    with database() as db:
        rows = db.execute("SELECT * FROM menu_items WHERE status='pending' ORDER BY updated_at").fetchall()
    items = []
    for row in rows:
        item = row_dict(row)
        item["image_url"] = row["image_url"] or (f"/api/menu-items/{row['id']}/image" if row["image_data"] else None)
        item["image_illustrative"] = bool(row["image_url"])
        item.pop("image_data", None)
        items.append(item)
    return {"menu_items": items}


@app.post("/api/admin/menu-items/{item_id}/review")
def review_item(item_id: int, body: dict, user=Depends(require_admin)):
    decision = body.get("decision")
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=400, detail="Decision must be approved or rejected.")
    comment = str(body.get("comment", ""))
    with database() as db:
        row = db.execute("SELECT id FROM menu_items WHERE id=? AND status='pending'", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Pending item was not found.")
        db.execute("UPDATE menu_items SET status=?,data_source=?,updated_at=? WHERE id=?", (decision, "Partner submission - " + decision, now_text(), item_id))
        audit(db, user["id"], f"{decision} menu item", "menu_item", item_id, comment)
    return {"id": item_id, "status": decision, "comment": comment}


def save_ingredient(db, values):
    name = str(values.get("name", "")).strip()
    if not name:
        raise HTTPException(status_code=400, detail="Ingredient name is required.")
    numeric = {field: safe_float(values.get(field, 0), field) for field in NUTRIENT_FIELDS}
    try:
        db.execute(
            """INSERT INTO ingredients
            (name,category,calories,protein_g,carbohydrates_g,fat_g,sugar_g,sodium_mg,vegetarian,source,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(name) DO UPDATE SET category=excluded.category,calories=excluded.calories,
            protein_g=excluded.protein_g,carbohydrates_g=excluded.carbohydrates_g,fat_g=excluded.fat_g,
            sugar_g=excluded.sugar_g,sodium_mg=excluded.sodium_mg,vegetarian=excluded.vegetarian,
            source=excluded.source,updated_at=excluded.updated_at""",
            (name, values.get("category", "Other"), *(numeric[field] for field in NUTRIENT_FIELDS),
             int(bool(values.get("vegetarian", True))), values.get("source") or "Administrator entry", now_text()),
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not save ingredient: {exc}")
    return db.execute("SELECT * FROM ingredients WHERE name=?", (name,)).fetchone()


@app.post("/api/admin/ingredients")
def create_ingredient(body: dict, user=Depends(require_admin)):
    with database() as db:
        row = save_ingredient(db, body)
        audit(db, user["id"], "save ingredient", "ingredient", row["id"], row["name"])
    return {"ingredient": row_dict(row)}


@app.post("/api/admin/ingredients/import")
async def import_ingredients(file: UploadFile = File(...), user=Depends(require_admin)):
    raw = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    required = {"name", "calories", "protein_g", "carbohydrates_g", "fat_g", "sugar_g", "sodium_mg"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise HTTPException(status_code=400, detail="CSV needs name, calories, protein_g, carbohydrates_g, fat_g, sugar_g, and sodium_mg columns.")
    saved = 0
    with database() as db:
        for row in reader:
            row.setdefault("category", "Other")
            row.setdefault("vegetarian", "true")
            row.setdefault("source", file.filename or "CSV import")
            save_ingredient(db, row)
            saved += 1
        audit(db, user["id"], "import ingredients", "ingredient", None, f"Imported {saved} rows from {file.filename}")
    return {"imported": saved, "message": f"Imported {saved} ingredient rows."}


@app.get("/api/admin/users")
def admin_users(user=Depends(require_admin)):
    with database() as db:
        rows = db.execute("SELECT id,email,display_name,role,status,created_at FROM users ORDER BY id").fetchall()
    return {"users": [row_dict(row) for row in rows]}


@app.post("/api/admin/users/{user_id}/status")
def set_user_status(user_id: int, body: dict, user=Depends(require_admin)):
    status = body.get("status")
    if status not in {"active", "suspended"} or user_id == user["id"]:
        raise HTTPException(status_code=400, detail="Choose active or suspended for another user.")
    with database() as db:
        row = db.execute("SELECT id FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="User was not found.")
        db.execute("UPDATE users SET status=? WHERE id=?", (status, user_id))
        if status == "suspended":
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        audit(db, user["id"], "change user status", "user", user_id, status)
    return {"id": user_id, "status": status}


@app.get("/api/admin/audit-log")
def admin_audit_log(user=Depends(require_admin)):
    with database() as db:
        rows = db.execute(
            """SELECT audit_log.*,users.email FROM audit_log LEFT JOIN users ON users.id=audit_log.user_id
               ORDER BY audit_log.created_at DESC LIMIT 500"""
        ).fetchall()
    return {"entries": [row_dict(row) for row in rows]}


@app.get("/api/admin/reports")
def admin_reports(user=Depends(require_admin)):
    with database() as db:
        rows = db.execute("SELECT * FROM issue_reports ORDER BY created_at DESC LIMIT 200").fetchall()
    return {"reports": [row_dict(row) for row in rows]}


@app.get("/api/model-info")
def model_info():
    return {
        "algorithm": "DecisionTreeRegressor",
        "features": NUTRIENT_FIELDS,
        "score_range": [1, 10],
        "grade_mapping": "9-10 A, 8 B, 7 C, 6 D, 5 E, 1-4 F",
        "training_data": "Starter examples in data/scoring_training_examples.csv",
        "notice": "Starter scores are for demonstrating the workflow. Replace the example labels with reviewed data before relying on the model.",
    }
