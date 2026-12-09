"""SQLite setup and small database helpers."""

import csv
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.security import hash_password

ROOT = Path(__file__).resolve().parent.parent
DB_FILE = Path(os.getenv("NUTRISCORE_DB", ROOT / "nutriscore.db"))


def now_text():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_FILE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def database():
    connection = connect()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def row_dict(row):
    return dict(row) if row is not None else None


def init_db():
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('diner','partner','admin')),
                status TEXT NOT NULL DEFAULT 'active',
                goals_json TEXT NOT NULL DEFAULT '[]',
                about_me TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS partner_profiles (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                about TEXT NOT NULL,
                location TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ingredients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL DEFAULT 'Other',
                calories REAL NOT NULL,
                protein_g REAL NOT NULL,
                carbohydrates_g REAL NOT NULL,
                fat_g REAL NOT NULL,
                sugar_g REAL NOT NULL,
                sodium_mg REAL NOT NULL,
                vegetarian INTEGER NOT NULL DEFAULT 1,
                source TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS menu_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                restaurant_name TEXT NOT NULL,
                name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Meal',
                portion_grams REAL NOT NULL DEFAULT 100,
                calories REAL,
                protein_g REAL,
                carbohydrates_g REAL,
                fat_g REAL,
                sugar_g REAL,
                sodium_mg REAL,
                vegetarian INTEGER NOT NULL DEFAULT 1,
                data_source TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'approved',
                partner_id INTEGER REFERENCES users(id),
                image_data TEXT,
                image_url TEXT,
                ingredients_text TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS menu_item_ingredients (
                menu_item_id INTEGER NOT NULL REFERENCES menu_items(id) ON DELETE CASCADE,
                ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
                grams REAL NOT NULL,
                PRIMARY KEY (menu_item_id, ingredient_id)
            );
            CREATE TABLE IF NOT EXISTS recipes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                servings INTEGER NOT NULL DEFAULT 1,
                description TEXT NOT NULL DEFAULT '',
                is_public INTEGER NOT NULL DEFAULT 0,
                image_data TEXT,
                image_url TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS recurring_meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                source_type TEXT NOT NULL,
                meal_type TEXT NOT NULL,
                servings INTEGER NOT NULL DEFAULT 1,
                nutrients_json TEXT NOT NULL,
                score INTEGER NOT NULL,
                grade TEXT NOT NULL,
                data_source TEXT NOT NULL,
                consumed_servings REAL NOT NULL DEFAULT 1,
                starts_on TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                ends_on TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS recipe_ingredients (
                recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
                ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
                grams REAL NOT NULL,
                PRIMARY KEY (recipe_id, ingredient_id)
            );
            CREATE TABLE IF NOT EXISTS logged_meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                source_type TEXT NOT NULL CHECK(source_type IN ('restaurant','home-cooked')),
                meal_type TEXT NOT NULL,
                eaten_at TEXT NOT NULL,
                servings INTEGER NOT NULL DEFAULT 1,
                nutrients_json TEXT NOT NULL,
                score INTEGER NOT NULL,
                grade TEXT NOT NULL,
                data_source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                planned_for TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'planned',
                consumed_servings REAL NOT NULL DEFAULT 1,
                recurring_meal_id INTEGER REFERENCES recurring_meals(id) ON DELETE SET NULL
            );
            CREATE TABLE IF NOT EXISTS issue_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                menu_item_id INTEGER REFERENCES menu_items(id) ON DELETE SET NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id INTEGER,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_menu_items_name ON menu_items(name);
            CREATE INDEX IF NOT EXISTS idx_menu_items_restaurant ON menu_items(restaurant_name);
            CREATE INDEX IF NOT EXISTS idx_logged_meals_user_date ON logged_meals(user_id, eaten_at);
            """
        )
        menu_columns = {row["name"] for row in db.execute("PRAGMA table_info(menu_items)")}
        if "image_data" not in menu_columns:
            db.execute("ALTER TABLE menu_items ADD COLUMN image_data TEXT")
        if "image_url" not in menu_columns:
            db.execute("ALTER TABLE menu_items ADD COLUMN image_url TEXT")
        if "ingredients_text" not in menu_columns:
            db.execute("ALTER TABLE menu_items ADD COLUMN ingredients_text TEXT NOT NULL DEFAULT ''")
        if "description" not in menu_columns:
            db.execute("ALTER TABLE menu_items ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
        if "about_me" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN about_me TEXT NOT NULL DEFAULT ''")
        recipe_columns = {row["name"] for row in db.execute("PRAGMA table_info(recipes)")}
        if "description" not in recipe_columns:
            db.execute("ALTER TABLE recipes ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        if "is_public" not in recipe_columns:
            db.execute("ALTER TABLE recipes ADD COLUMN is_public INTEGER NOT NULL DEFAULT 0")
        if "image_data" not in recipe_columns:
            db.execute("ALTER TABLE recipes ADD COLUMN image_data TEXT")
        if "image_url" not in recipe_columns:
            db.execute("ALTER TABLE recipes ADD COLUMN image_url TEXT")
        # Add the daily-plan fields to databases created by older code versions.
        columns = {row["name"] for row in db.execute("PRAGMA table_info(logged_meals)")}
        if "planned_for" not in columns:
            db.execute("ALTER TABLE logged_meals ADD COLUMN planned_for TEXT")
        if "status" not in columns:
            db.execute("ALTER TABLE logged_meals ADD COLUMN status TEXT NOT NULL DEFAULT 'eaten'")
        if "consumed_servings" not in columns:
            db.execute("ALTER TABLE logged_meals ADD COLUMN consumed_servings REAL NOT NULL DEFAULT 1")
        if "recurring_meal_id" not in columns:
            db.execute("ALTER TABLE logged_meals ADD COLUMN recurring_meal_id INTEGER REFERENCES recurring_meals(id) ON DELETE SET NULL")
        recurring_columns = {row["name"] for row in db.execute("PRAGMA table_info(recurring_meals)")}
        if "ends_on" not in recurring_columns:
            db.execute("ALTER TABLE recurring_meals ADD COLUMN ends_on TEXT")
        db.execute("UPDATE logged_meals SET planned_for=substr(eaten_at,1,10) WHERE planned_for IS NULL OR planned_for=''")
        db.execute("CREATE INDEX IF NOT EXISTS idx_logged_meals_user_plan_date ON logged_meals(user_id,planned_for)")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_logged_meals_recurring_day ON logged_meals(recurring_meal_id,planned_for)")
        add_demo_users(db)
        add_demo_ingredients(db)
        add_demo_menu_items(db)
        add_demo_recipes(db)


def add_demo_users(db):
    accounts = [
        ("admin@nutriscore.local", "Admin User", "admin123", "admin"),
        ("partner@nutriscore.local", "Demo Restaurant", "partner123", "partner"),
        ("diner@nutriscore.local", "Demo Diner", "diner123", "diner"),
    ]
    for email, name, password, role in accounts:
        db.execute(
            "INSERT OR IGNORE INTO users(email,display_name,password_hash,role,status,created_at) VALUES(?,?,?,?,?,?)",
            (email, name, hash_password(password), role, "active", now_text()),
        )
    partner = db.execute("SELECT id FROM users WHERE email=?", ("partner@nutriscore.local",)).fetchone()
    if partner:
        db.execute(
            """INSERT OR IGNORE INTO partner_profiles(user_id,about,location,updated_at)
               VALUES(?,?,?,?)""",
            (partner["id"], "A sample restaurant partner profile. Replace this demo information with verified details.",
             "Beaumont, TX", now_text()),
        )


def add_demo_ingredients(db):
    # Seed missing demo ingredients on both new and existing databases. Existing
    # catalog entries (including administrator edits) are never overwritten.
    seed_file = ROOT / "data" / "demo_ingredients.csv"
    with seed_file.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            db.execute(
                """INSERT OR IGNORE INTO ingredients
                (name,category,calories,protein_g,carbohydrates_g,fat_g,sugar_g,sodium_mg,vegetarian,source,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    row["name"], row["category"], float(row["calories"]), float(row["protein_g"]),
                    float(row["carbohydrates_g"]), float(row["fat_g"]), float(row["sugar_g"]),
                    float(row["sodium_mg"]), int(row["vegetarian"].lower() == "true"),
                    row["source"], now_text(),
                ),
            )


def add_demo_menu_items(db):
    examples = [
        ("Green Garden", "Lentil and spinach bowl", "Bowl", 380, 465, 25, 68, 8, 9, 520, 1,
         "https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=900&q=80"),
        ("Green Garden", "Oat breakfast bowl", "Breakfast", 320, 390, 14, 65, 8, 12, 180, 1,
         "https://images.unsplash.com/photo-1517673132405-a56a62b18caf?auto=format&fit=crop&w=900&q=80"),
        ("Quick Bite", "Crispy chicken sandwich", "Sandwich", 290, 610, 32, 55, 28, 8, 1480, 0,
         "https://images.unsplash.com/photo-1532550907401-a500c9a57435?auto=format&fit=crop&w=900&q=80"),
        ("Quick Bite", "French fries", "Side", 140, 437, 5, 58, 21, 1, 294, 0,
         "https://images.unsplash.com/photo-1504674900247-0877df9cc836?auto=format&fit=crop&w=900&q=80"),
    ]
    if db.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0] > 0:
        for restaurant, name, *_nutrition, image_url in examples:
            db.execute(
                """UPDATE menu_items SET image_url=COALESCE(image_url,?)
                   WHERE partner_id IS NULL AND restaurant_name=? AND name=?""",
                (image_url, restaurant, name),
            )
        return
    for restaurant, name, category, portion, calories, protein, carbs, fat, sugar, sodium, vegetarian, image_url in examples:
        db.execute(
            """INSERT INTO menu_items
            (restaurant_name,name,category,portion_grams,calories,protein_g,carbohydrates_g,fat_g,sugar_g,sodium_mg,vegetarian,data_source,status,image_url,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (restaurant, name, category, portion, calories, protein, carbs, fat, sugar, sodium,
             vegetarian, "Demo menu data - replace with verified partner data", "approved", image_url, now_text()),
        )


def add_demo_recipes(db):
    """Keep the homemade-meal gallery populated with clearly labeled demo recipes."""
    diner = db.execute("SELECT id FROM users WHERE email=?", ("diner@nutriscore.local",)).fetchone()
    if not diner:
        return
    db.execute(
        "UPDATE users SET about_me=? WHERE id=? AND trim(about_me)=''",
        ("I enjoy sharing simple homemade meals made with everyday ingredients. This is sample diner profile information.", diner["id"]),
    )
    examples = [
        (
            "Garden lentil bowl", "A filling bowl with lentils, greens, broccoli, and brown rice.",
            "https://images.unsplash.com/photo-1490645935967-10de6ba17061?auto=format&fit=crop&w=800&q=80",
            [("Lentils", 180), ("Spinach", 50), ("Broccoli", 80), ("Brown rice", 120)],
        ),
        (
            "Herb chicken and rice", "Chicken breast served with brown rice and green vegetables.",
            "https://images.unsplash.com/photo-1532550907401-a500c9a57435?auto=format&fit=crop&w=800&q=80",
            [("Chicken breast", 140), ("Brown rice", 180), ("Broccoli", 80), ("Spinach", 25)],
        ),
        (
            "Creamy apple overnight oats", "Rolled oats and plain yogurt prepared ahead with fresh apple.",
            "https://images.unsplash.com/photo-1517673132405-a56a62b18caf?auto=format&fit=crop&w=800&q=80",
            [("Rolled oats", 60), ("Plain yogurt", 150), ("Apple", 80)],
        ),
    ]
    for name, description, image_url, ingredients in examples:
        existing = db.execute("SELECT id FROM recipes WHERE user_id=? AND name=?", (diner["id"], name)).fetchone()
        if existing:
            continue
        ingredient_rows = [
            (db.execute("SELECT id FROM ingredients WHERE name=?", (ingredient_name,)).fetchone(), grams)
            for ingredient_name, grams in ingredients
        ]
        if any(ingredient is None for ingredient, _ in ingredient_rows):
            continue
        cursor = db.execute(
            "INSERT INTO recipes(user_id,name,servings,description,is_public,image_url,created_at) VALUES(?,?,1,?,1,?,?)",
            (diner["id"], name, description, image_url, now_text()),
        )
        recipe_id = cursor.lastrowid
        for ingredient, grams in ingredient_rows:
            db.execute("INSERT INTO recipe_ingredients(recipe_id,ingredient_id,grams) VALUES(?,?,?)", (recipe_id, ingredient["id"], grams))


def audit(db, user_id, action, entity_type, entity_id=None, details=""):
    db.execute(
        "INSERT INTO audit_log(user_id,action,entity_type,entity_id,details,created_at) VALUES(?,?,?,?,?,?)",
        (user_id, action, entity_type, entity_id, details, now_text()),
    )


def public_user(row):
    if row is None:
        return None
    user = dict(row)
    user.pop("password_hash", None)
    user["goals"] = json.loads(user.pop("goals_json", "[]"))
    return user
