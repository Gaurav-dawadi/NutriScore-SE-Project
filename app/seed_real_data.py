"""Seed NutriScore with real U.S. chain menu items and sample diner recipes.

Run from the project root:
    python -m app.seed_real_data

Menu names and nutrition values are copied from ChainMenus tables that cite each
chain's official U.S. nutrition publications. Nutrition is per the chain's
published serving. When a source does not give serving mass, portion_grams uses
the schema's 100 g placeholder; data_source records that limitation.

Diner accounts and profile details are synthetic demo accounts. Recipe names
and compositions are familiar home-cooked examples; their nutrition is
calculated from the project's illustrative demo ingredient database and is not
verified nutrition guidance.

Images: real photos are used when available, stored as JPEG data URIs (the app's
image routes accept jpeg/png/webp only). Lookup order per item:
  1. your own file in seed_images/<slug>.jpg|png|webp
  2. a previously downloaded photo cached in seed_images/cache/
  3. Pexels search (only if the PEXELS_API_KEY environment variable is set)
  4. Wikimedia Commons search (no key needed)
  5. a generated placeholder PNG
Photo sources are logged in seed_images/credits.txt.
Restaurant addresses are corporate headquarters addresses. Re-running the seed
backfills addresses and missing images on rows created by earlier runs.
"""

import base64
import io
import json
import os
import re
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app import db
from app.security import hash_password


MENU_SOURCES = {
    "McDonald's": "https://chainmenus.com/chains/mcdonalds/",
    "Starbucks": "https://chainmenus.com/chains/starbucks/",
    "Chick-fil-A": "https://chainmenus.com/chains/chick-fil-a/",
    "Taco Bell": "https://chainmenus.com/chains/taco-bell/",
    "Wendy's": "https://chainmenus.com/chains/wendys/",
    "Chipotle": "https://chainmenus.com/chains/chipotle/",
    "Burger King": "https://chainmenus.com/chains/burger-king/",
    "Subway": "https://chainmenus.com/chains/subway/",
    "Sonic": "https://chainmenus.com/chains/sonic/",
    "Dairy Queen": "https://chainmenus.com/chains/dairy-queen/",
    "Whataburger": "https://chainmenus.com/chains/whataburger/",
    "Jack in the Box": "https://chainmenus.com/chains/jack-in-the-box/",
    "Culver's": "https://chainmenus.com/chains/culvers/",
    "Popeyes": "https://chainmenus.com/chains/popeyes/",
    "KFC": "https://chainmenus.com/chains/kfc/",
}

SOURCE_CHECKED = {
    "McDonald's": "2026-11-14",
    "Starbucks": "2026-11-14",
    "Chick-fil-A": "2026-11-14",
    "Taco Bell": "2026-11-14",
    "Wendy's": "2026-10-08",
    "Chipotle": "2026-10-08",
    "Burger King": "2026-11-14",
    "Subway": "2026-10-08",
    "Sonic": "2026-10-08",
    "Dairy Queen": "2026-11-14",
    "Whataburger": "2026-10-08",
    "Jack in the Box": "2026-10-08",
    "Culver's": "2026-10-08",
    "Popeyes": "2026-10-08",
    "KFC": "2026-10-08",
}

# Corporate headquarters addresses (one stable address per chain).
# Verify before presenting these as official; swap in branch addresses if available.
RESTAURANT_ADDRESSES = {
    "McDonald's": "110 N Carpenter St, Chicago, IL 60607",
    "Starbucks": "2401 Utah Ave S, Seattle, WA 98134",
    "Chick-fil-A": "5200 Buffington Rd, Atlanta, GA 30349",
    "Taco Bell": "1 Glen Bell Way, Irvine, CA 92618",
    "Wendy's": "1 Dave Thomas Blvd, Dublin, OH 43017",
    "Chipotle": "610 Newport Center Dr, Newport Beach, CA 92660",
    "Burger King": "5707 Blue Lagoon Dr, Miami, FL 33126",
    "Subway": "325 Sub Way, Milford, CT 06461",
    "Sonic": "300 Johnny Bench Dr, Oklahoma City, OK 73104",
    "Dairy Queen": "7505 Metro Blvd, Minneapolis, MN 55439",
    "Whataburger": "300 Concord Plaza Dr, San Antonio, TX 78216",
    "Jack in the Box": "9357 Spectrum Center Blvd, San Diego, CA 92123",
    "Culver's": "1240 Water St, Prairie du Sac, WI 53578",
    "Popeyes": "5707 Blue Lagoon Dr, Miami, FL 33126",
    "KFC": "1900 Colonel Sanders Ln, Louisville, KY 40213",
}

CATEGORY_LOOK = {  # category: (badge label, gradient start, gradient end)
    "Breakfast": ("BREAKFAST", "#FFE9B8", "#F6B656"),
    "Chicken": ("CHICKEN", "#FFD9B0", "#E8893C"),
    "Sandwich": ("SANDWICH", "#FFF0C2", "#E3B04B"),
    "Taco": ("TACO", "#FFE3A0", "#E2A43B"),
    "Burger": ("BURGER", "#FFD7B5", "#D9803A"),
    "Protein": ("PROTEIN", "#FFD0C4", "#D2694F"),
    "Wrap": ("WRAP", "#F3E6C4", "#C9A15A"),
}

RECIPE_LABELS = [
    ("soup", "SOUP"), ("stew", "STEW"), ("curry", "CURRY"), ("salad", "SALAD"),
    ("omelet", "EGGS"), ("scramble", "EGGS"), ("egg", "EGGS"),
    ("parfait", "PARFAIT"), ("oat", "OATS"), ("yogurt", "YOGURT"),
    ("rice", "RICE"), ("lentil", "LENTILS"), ("chicken", "CHICKEN"),
    ("tofu", "TOFU"), ("apple", "APPLE"), ("broccoli", "VEGGIES"),
]

FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def _font(size):
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _rgb(hex_color):
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))


def _center_text(draw, y, text, font, fill, width=640):
    box = draw.textbbox((0, 0), text, font=font)
    draw.text(((width - (box[2] - box[0])) / 2 - box[0], y), text, font=font, fill=fill)


def make_image(title, subtitle, badge, start="#E8F5E9", end="#81C784"):
    """Return a PNG data URI (the format the app's image routes accept)."""
    width, height = 640, 480
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    c1, c2 = _rgb(start), _rgb(end)
    for y in range(height):  # vertical gradient
        t = y / (height - 1)
        draw.line([(0, y), (width, y)],
                  fill=tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)))

    # Badge circle with the category label.
    draw.ellipse((220, 40, 420, 240), fill=(255, 255, 255), outline=(255, 255, 255))
    badge_font = _font(26 if len(badge) > 7 else 32)
    box = draw.textbbox((0, 0), badge, font=badge_font)
    draw.text((320 - (box[2] - box[0]) / 2 - box[0], 140 - (box[3] - box[1]) / 2 - box[1]),
              badge, font=badge_font, fill=(60, 60, 60))

    title_font = _font(34)
    y = 270
    for line in textwrap.wrap(title, 24)[:3]:
        _center_text(draw, y, line, title_font, (34, 34, 34))
        y += 44
    _center_text(draw, 430, subtitle, _font(22), (68, 68, 68))

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


IMAGE_DIR = Path("seed_images")  # relative to where you run the command (project root)
CACHE_DIR = IMAGE_DIR / "cache"
CREDITS_FILE = IMAGE_DIR / "credits.txt"
# Wikimedia throttles anonymous/generic clients. Set SEED_CONTACT_EMAIL to your email
# so the user agent identifies you, as their API policy asks.
USER_AGENT = f"NutriScoreSeed/1.0 (student course project; {os.environ.get('SEED_CONTACT_EMAIL', 'no-contact-provided')}) python-urllib"
MIN_INTERVAL = 2.0  # seconds between any two network requests
_last_request = {"t": 0.0}
_rate_limit_hits = {}  # source name -> consecutive 429 failures
_blocked_sources = set()  # sources we stop calling for the rest of this run
PEXELS_KEY = os.environ.get("PEXELS_API_KEY")
SKIP_TITLE_WORDS = ("logo", "icon", "sign", "map", "flag", "menu", "poster", "advert", "building", "storefront")


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def overwrite_clause(real_photo):
    """A real photo always replaces what is stored; a placeholder only fills gaps."""
    if real_photo:
        return "1=1"
    return "(image_data IS NULL OR image_data='' OR image_data LIKE 'data:image/svg%')"


def _http_get(url, headers=None, timeout=25, retries=3):
    for attempt in range(retries):
        wait = MIN_INTERVAL - (time.time() - _last_request["t"])
        if wait > 0:
            time.sleep(wait)
        _last_request["t"] = time.time()
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt < retries - 1:
                retry_after = error.headers.get("Retry-After", "")
                delay = int(retry_after) if retry_after.isdigit() else 15 * (attempt + 1)
                delay = min(delay, 90)
                print(f"  rate limited (429); waiting {delay}s before retrying...")
                time.sleep(delay)
                continue
            raise


def _jpeg_data_uri(raw):
    photo = ImageOps.fit(Image.open(io.BytesIO(raw)).convert("RGB"), (640, 480))
    buffer = io.BytesIO()
    photo.save(buffer, format="JPEG", quality=82, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _commons_photo(query):
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": 8,
        "prop": "imageinfo", "iiprop": "url|mime|size", "iiurlwidth": 800,
    }
    data = json.loads(_http_get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)))
    pages = sorted(data.get("query", {}).get("pages", {}).values(), key=lambda page: page.get("index", 99))
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        title = page.get("title", "").lower()
        if info.get("mime") not in ("image/jpeg", "image/png"):
            continue
        if info.get("width", 0) < 400 or any(word in title for word in SKIP_TITLE_WORDS):
            continue
        if info.get("thumburl"):
            return info["thumburl"], info.get("descriptionurl", ""), None
    return None


def _pexels_photo(query):
    url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
        {"query": query, "per_page": 1, "orientation": "landscape"})
    data = json.loads(_http_get(url, {"Authorization": PEXELS_KEY}))
    photos = data.get("photos") or []
    if photos:
        return photos[0]["src"]["large"], photos[0]["url"], None
    return None


def fetch_photo(slug, queries):
    """Return a JPEG/PNG/WebP data URI of a real photo, or None."""
    IMAGE_DIR.mkdir(exist_ok=True)
    CACHE_DIR.mkdir(exist_ok=True)

    for extension in ("jpg", "jpeg", "png", "webp"):  # 1. your own file
        path = IMAGE_DIR / f"{slug}.{extension}"
        if path.exists():
            return _jpeg_data_uri(path.read_bytes())

    cached = CACHE_DIR / f"{slug}.jpg"  # 2. earlier download
    if cached.exists():
        return _jpeg_data_uri(cached.read_bytes())

    sources = ([("pexels", _pexels_photo)] if PEXELS_KEY else []) + [("commons", _commons_photo)]
    for query in queries:  # 3 and 4. network search
        for source_name, search in sources:
            if source_name in _blocked_sources:
                continue
            try:
                found = search(query)
                if not found:
                    continue
                image_url, page_url, _ = found
                raw = _http_get(image_url)
                data_uri = _jpeg_data_uri(raw)
                cached.write_bytes(base64.b64decode(data_uri.split(",", 1)[1]))
                with open(CREDITS_FILE, "a", encoding="utf-8") as credits:
                    credits.write(f"{slug}\t{source_name}\tquery={query!r}\t{page_url}\n")
                print(f"  photo for {slug}: {source_name} ({query})")
                time.sleep(0.4)
                return data_uri
            except Exception as error:  # network/HTTP/image errors: try the next option
                print(f"  photo lookup failed for {slug} via {source_name}: {error}")
                if isinstance(error, urllib.error.HTTPError) and error.code == 429:
                    _rate_limit_hits[source_name] = _rate_limit_hits.get(source_name, 0) + 1
                    if _rate_limit_hits[source_name] >= 3:
                        _blocked_sources.add(source_name)
                        print(f"  *** {source_name} keeps rate-limiting; skipping it for the rest of this run. "
                              "Wait 10-15 minutes and run the seed again: cached photos are kept "
                              "and only the missing ones are fetched. ***")
                else:
                    _rate_limit_hits[source_name] = 0
    return None


def menu_image(restaurant, name, category):
    """Return (data_uri, is_real_photo)."""
    slug = slugify(f"{restaurant}-{name}")
    photo = fetch_photo(slug, [f"{name} {restaurant}", name, f"{category} food"])
    if photo:
        return photo, True
    badge, start, end = CATEGORY_LOOK.get(category, (category.upper(), "#EEEEEE", "#BDBDBD"))
    return make_image(name, restaurant, badge, start, end), False


def recipe_image(name):
    """Return (data_uri, is_real_photo)."""
    photo = fetch_photo(slugify(name), [name, f"{name} dish"])
    if photo:
        return photo, True
    lowered = name.lower()
    badge = next((label for key, label in RECIPE_LABELS if key in lowered), "MEAL")
    return make_image(name, "Sample home recipe", badge), False


# name, category, portion grams, calories, protein, carbs, fat, sugar, sodium,
# vegetarian flag, ingredients text, item page URL (when specifically checked).
# Unless noted, portion_grams=100 is a schema placeholder because the nutrition
# source publishes per-serving values without a gram weight.
MENUS = {
    "McDonald's": [
        ("Bacon, Egg & Cheese Biscuit", "Breakfast", 100, 460, 17, 39, 26, 3, 1330, 0, "Biscuit, bacon, egg, cheese", ""),
        ("Egg McMuffin", "Breakfast", 100, 310, 17, 30, 13, 3, 770, 0, "English muffin, egg, Canadian bacon, cheese", ""),
        ("Sausage McMuffin", "Breakfast", 100, 400, 14, 29, 26, 2, 760, 0, "English muffin, sausage, cheese", ""),
        ("Sausage McGriddles", "Breakfast", 100, 430, 11, 41, 24, 14, 990, 0, "Sausage, griddle cakes", ""),
    ],
    "Starbucks": [
        ("Bacon, Gouda & Egg Sandwich", "Breakfast", 100, 360, 18, 35, 18, 2, 710, 0, "Bacon, Gouda, egg, roll", ""),
        ("Turkey Bacon, Cheddar & Egg White Sandwich", "Breakfast", 100, 260, 17, 30, 9, 2, 600, 0, "Turkey bacon, cheddar, egg whites, English muffin", ""),
        ("Impossible Breakfast Sandwich", "Breakfast", 100, 420, 21, 36, 22, 4, 800, 0, "Plant-based sausage, egg, cheddar, ciabatta", ""),
        ("Rolled & Steel-Cut Oatmeal", "Breakfast", 100, 160, 5, 28, 2.5, 0, 125, 1, "Rolled oats, steel-cut oats", ""),
    ],
    "Chick-fil-A": [
        ("Grilled Nuggets (8 ct)", "Chicken", 95, 130, 25, 1, 3, 1, 440, 0, "Grilled chicken", "https://chainmenus.com/chains/chick-fil-a/grilled-nuggets/"),
        ("Chick-fil-A Nuggets (8 ct)", "Chicken", 113, 250, 27, 11, 11, 1, 1210, 0, "Chicken nuggets", "https://chainmenus.com/chains/chick-fil-a/nuggets/"),
        ("Grilled Chicken Sandwich", "Sandwich", 206, 390, 28, 45, 11, 11, 765, 0, "Grilled chicken, multigrain bun, lettuce, tomato", "https://chainmenus.com/chains/chick-fil-a/grilled-chicken-sandwich/"),
        ("Chick-fil-A Chicken Sandwich", "Sandwich", 183, 420, 29, 41, 16, 6, 1470, 0, "Breaded chicken, bun, pickles", "https://chainmenus.com/chains/chick-fil-a/chicken-sandwich/"),
    ],
    "Taco Bell": [
        ("Crunchy Taco", "Taco", 100, 170, 7, 13, 9, 0, 310, 0, "Crunchy taco shell, seasoned beef, lettuce, cheddar", "https://chainmenus.com/chains/taco-bell/menu/tacos/"),
        ("Soft Taco - Beef", "Taco", 100, 180, 9, 18, 8, 1, 500, 0, "Flour tortilla, seasoned beef, lettuce, cheddar", "https://chainmenus.com/chains/taco-bell/menu/tacos/"),
        ("Soft Taco - Chicken", "Taco", 100, 160, 12, 16, 5, 1, 510, 0, "Flour tortilla, chicken, lettuce, cheddar", "https://chainmenus.com/chains/taco-bell/menu/tacos/"),
        ("Black Bean Chalupa Supreme", "Taco", 100, 340, 10, 36, 17, 4, 450, 1, "Black beans, chalupa shell, lettuce, tomato, cheese, sour cream", "https://chainmenus.com/chains/taco-bell/menu/tacos/"),
    ],
    "Wendy's": [
        ("Dave's Single", "Burger", 100, 560, 31, 37, 34, 9, 1170, 0, "Beef patty, cheese, lettuce, tomato, onion, pickles, bun", "https://chainmenus.com/chains/wendys/menu/hamburgers/"),
        ("Dave's Double", "Burger", 100, 810, 50, 37, 52, 9, 1410, 0, "Two beef patties, cheese, lettuce, tomato, onion, pickles, bun", "https://chainmenus.com/chains/wendys/menu/hamburgers/"),
        ("Baconator", "Burger", 100, 890, 59, 36, 58, 8, 1580, 0, "Beef, bacon, cheese, bun", "https://chainmenus.com/chains/wendys/menu/hamburgers/"),
        ("Jr. Hamburger", "Burger", 100, 230, 12, 24, 10, 5, 470, 0, "Beef patty, bun, pickles, onion, ketchup, mustard", "https://chainmenus.com/chains/wendys/menu/hamburgers/"),
    ],
    "Chipotle": [
        ("Chicken (Entrée serving)", "Protein", 113, 180, 32, 0, 7, 0, 310, 0, "Chicken", "https://chainmenus.com/chains/chipotle/menu/proteins/"),
        ("Steak (Entrée serving)", "Protein", 113, 150, 21, 1, 6, 0, 330, 0, "Steak", "https://chainmenus.com/chains/chipotle/menu/proteins/"),
        ("Barbacoa (Entrée serving)", "Protein", 113, 170, 24, 2, 7, 0, 530, 0, "Barbacoa beef", "https://chainmenus.com/chains/chipotle/menu/proteins/"),
        ("Sofritas (Entrée serving)", "Protein", 113, 150, 8, 9, 10, 5, 560, 1, "Seasoned tofu", "https://chainmenus.com/chains/chipotle/menu/proteins/"),
    ],
    "Burger King": [
        ("Whopper", "Burger", 100, 710, 34, 57, 42, 14, 1250, 0, "Beef patty, bun, lettuce, tomato, onion, pickles, ketchup, mayonnaise", "https://chainmenus.com/chains/burger-king/menu/flame-grilled-burgers/"),
        ("Whopper with Cheese", "Burger", 100, 790, 37, 58, 49, 15, 1660, 0, "Beef patty, cheese, bun, vegetables, condiments", "https://chainmenus.com/chains/burger-king/menu/flame-grilled-burgers/"),
        ("Impossible Whopper", "Burger", 100, 670, 32, 64, 35, 14, 1490, 0, "Plant-based patty, bun, vegetables, condiments", "https://chainmenus.com/chains/burger-king/menu/flame-grilled-burgers/"),
        ("Texas Whopper", "Burger", 100, 850, 42, 56, 54, 12, 2130, 0, "Beef patties, bacon, cheese, bun, vegetables, sauce", "https://chainmenus.com/chains/burger-king/menu/flame-grilled-burgers/"),
    ],
    "Subway": [
        ("Steak Philly (6-inch)", "Sandwich", 100, 510, 28, 43, 25, 5, 1320, 0, "Steak, cheese, bread, vegetables", "https://chainmenus.com/chains/subway/menu/subs/"),
        ("Grilled Chicken (6-inch)", "Sandwich", 100, 510, 31, 43, 24, 5, 830, 0, "Grilled chicken, bread, vegetables", "https://chainmenus.com/chains/subway/menu/subs/"),
        ("Honey Mustard Chicken (6-inch)", "Sandwich", 100, 480, 30, 47, 20, 8, 1240, 0, "Chicken, honey mustard, bread, vegetables", "https://chainmenus.com/chains/subway/menu/subs/"),
        ("Veggie Delite (6-inch)", "Sandwich", 100, 310, 16, 40, 10, 6, 580, 1, "Bread, lettuce, tomatoes, cucumbers, green peppers, onions", "https://chainmenus.com/chains/subway/menu/subs/"),
    ],
    "Sonic": [
        ("Hatch Green Chile Cheeseburger with Mustard", "Burger", 100, 650, 30, 50, 35, 9, 1110, 0, "Beef, cheese, hatch green chiles, bun, mustard", "https://chainmenus.com/chains/sonic/menu/burgers/"),
        ("Jr Bacon Cheeseburger", "Burger", 100, 400, 17, 27, 26, 7, 1440, 0, "Beef, bacon, cheese, bun", "https://chainmenus.com/chains/sonic/menu/burgers/"),
        ("Jr Double Cheeseburger", "Burger", 100, 390, 21, 25, 23, 6, 870, 0, "Two beef patties, cheese, bun", "https://chainmenus.com/chains/sonic/menu/burgers/"),
    ],
    "Dairy Queen": [
        ("Hamburger (Single)", "Burger", 100, 320, 15, 36, 13, 7, 870, 0, "Beef patty, bun, condiments", "https://chainmenus.com/chains/dairy-queen/menu/signature-stackburgers/"),
        ("Original Cheeseburger (Single)", "Burger", 100, 370, 17, 37, 18, 8, 1120, 0, "Beef patty, cheese, bun, condiments", "https://chainmenus.com/chains/dairy-queen/menu/signature-stackburgers/"),
        ("FlameThrower Burger (Double)", "Burger", 100, 720, 34, 37, 49, 7, 1430, 0, "Beef patties, cheese, bacon, spicy sauce, bun", "https://chainmenus.com/chains/dairy-queen/menu/signature-stackburgers/"),
    ],
    "Whataburger": [
        ("Whataburger", "Burger", 100, 590, 29, 62, 25, 12, 1220, 0, "Beef patty, bun, vegetables, condiments", "https://chainmenus.com/chains/whataburger/menu/burgers/"),
        ("Double Meat Whataburger", "Burger", 100, 830, 47, 62, 44, 12, 1470, 0, "Two beef patties, bun, vegetables, condiments", "https://chainmenus.com/chains/whataburger/menu/burgers/"),
        ("Whataburger Jr.", "Burger", 100, 310, 14, 37, 11, 6, 750, 0, "Beef patty, bun, vegetables, condiments", "https://chainmenus.com/chains/whataburger/menu/burgers/"),
    ],
    "Jack in the Box": [
        ("Bacon & Swiss Buttery Jack", "Burger", 100, 800, 34, 48, 53, 11, 1210, 0, "Beef patty, bacon, Swiss cheese, bun, sauce", "https://chainmenus.com/chains/jack-in-the-box/menu/burgers/"),
        ("Cheeseburger", "Burger", 100, 370, 16, 30, 21, 4, 880, 0, "Beef patty, cheese, bun, condiments", "https://chainmenus.com/chains/jack-in-the-box/menu/burgers/"),
        ("Hamburger", "Burger", 100, 330, 13, 30, 18, 4, 680, 0, "Beef patty, bun, condiments", "https://chainmenus.com/chains/jack-in-the-box/menu/burgers/"),
    ],
    "Culver's": [
        ("The Culver's Deluxe (Single)", "Burger", 100, 580, 24, 41, 34, 7, 920, 0, "Beef patty, cheese, lettuce, tomato, pickles, bun, sauce", "https://chainmenus.com/chains/culvers/menu/butterburgers/"),
        ("ButterBurger Cheese (Single)", "Burger", 100, 460, 24, 39, 23, 7, 700, 0, "Beef patty, cheese, bun", "https://chainmenus.com/chains/culvers/menu/butterburgers/"),
        ("ButterBurger (Single)", "Burger", 100, 390, 20, 38, 17, 6, 480, 0, "Beef patty, bun", "https://chainmenus.com/chains/culvers/menu/butterburgers/"),
    ],
    "Popeyes": [
        ("Chicken Sandwich - Classic", "Sandwich", 100, 700, 28, 50, 42, 8, 1440, 0, "Crispy chicken, brioche bun, pickles, mayonnaise", "https://chainmenus.com/chains/popeyes/menu/sandwiches/"),
        ("Classic Tender Wrap", "Wrap", 100, 480, 19, 31, 32, 2, 1260, 0, "Chicken tenders, tortilla, lettuce, sauce", "https://chainmenus.com/chains/popeyes/menu/sandwiches/"),
        ("Classic Tender Blackened Ranch Wrap", "Wrap", 100, 430, 19, 32, 25, 3, 1340, 0, "Blackened chicken tenders, tortilla, lettuce, ranch", "https://chainmenus.com/chains/popeyes/menu/sandwiches/"),
    ],
    "KFC": [
        ("Original Recipe Chicken Breast", "Chicken", 100, 390, 39, 11, 21, 0, 1190, 0, "Original Recipe fried chicken breast", "https://chainmenus.com/chains/kfc/menu/chicken/"),
        ("Extra Crispy Chicken Breast", "Chicken", 100, 530, 35, 18, 35, 0, 1150, 0, "Extra Crispy fried chicken breast", "https://chainmenus.com/chains/kfc/menu/chicken/"),
        ("Kentucky Grilled Chicken Breast", "Chicken", 100, 210, 38, 0, 7, 0, 710, 0, "Grilled chicken breast", "https://chainmenus.com/chains/kfc/menu/chicken/"),
    ],
}

DINER_PROFILES = [
    ("Avery Sample", "Avery", "I enjoy sharing simple homemade meals with everyday ingredients."),
    ("Jordan Sample", "Jordan", "I like quick breakfasts and balanced lunches."),
    ("Taylor Sample", "Taylor", "I share family-style recipes and weeknight dinners."),
    ("Morgan Sample", "Morgan", "I enjoy vegetarian meals and seasonal vegetables."),
    ("Casey Sample", "Casey", "I like preparing simple meals at home."),
    ("Riley Sample", "Riley", "I share recipes for breakfast, lunch, and dinner."),
    ("Quinn Sample", "Quinn", "I enjoy home-cooked meals with grains and vegetables."),
    ("Cameron Sample", "Cameron", "I like easy recipes made from common ingredients."),
    ("Drew Sample", "Drew", "I share everyday meals and snacks from my kitchen."),
    ("Parker Sample", "Parker", "I enjoy trying simple recipes with fruit and vegetables."),
    ("Reese Sample", "Reese", "I like practical home-cooked meals for busy days."),
    ("Rowan Sample", "Rowan", "I share recipes inspired by familiar comfort foods."),
    ("Skyler Sample", "Skyler", "I enjoy preparing nourishing meals at home."),
    ("Emerson Sample", "Emerson", "I like sharing recipes that are easy to make again."),
    ("Finley Sample", "Finley", "I share a mix of simple breakfasts and homemade dinners."),
]

# name, description, ingredient grams by recipe. Images are generated per recipe name.
RECIPES = [
    ("Apple Cinnamon Overnight Oats", "Rolled oats and yogurt prepared ahead with apple.", [("Rolled oats", 60), ("Plain yogurt", 150), ("Apple", 80)]),
    ("Garden Lentil Bowl", "Lentils served with spinach, broccoli, and brown rice.", [("Lentils", 180), ("Spinach", 50), ("Broccoli", 80), ("Brown rice", 120)]),
    ("Herb Chicken and Brown Rice", "Chicken breast with brown rice, broccoli, and spinach.", [("Chicken breast", 140), ("Brown rice", 180), ("Broccoli", 80), ("Spinach", 25)]),
    ("Tofu and Broccoli Rice Bowl", "Tofu and broccoli served over brown rice.", [("Tofu", 150), ("Broccoli", 120), ("Brown rice", 150), ("Spinach", 20)]),
    ("Spinach and Egg Breakfast Bowl", "Egg and spinach with brown rice.", [("Egg", 100), ("Spinach", 60), ("Brown rice", 120)]),
    ("Lentil Spinach Soup", "Lentils simmered with spinach and broccoli.", [("Lentils", 180), ("Spinach", 60), ("Broccoli", 80)]),
    ("Chicken and Broccoli Plate", "Chicken breast served with broccoli and brown rice.", [("Chicken breast", 150), ("Broccoli", 150), ("Brown rice", 100)]),
    ("Yogurt Apple Oat Bowl", "Plain yogurt topped with oats and fresh apple.", [("Plain yogurt", 180), ("Rolled oats", 40), ("Apple", 100)]),
    ("Tofu Spinach Stir-Fry Bowl", "Tofu and spinach with brown rice.", [("Tofu", 150), ("Spinach", 80), ("Brown rice", 150), ("Broccoli", 60)]),
    ("Broccoli Cheddar-Style Egg Bake", "Eggs baked with broccoli and spinach.", [("Egg", 120), ("Broccoli", 100), ("Spinach", 40), ("Plain yogurt", 30)]),
    ("Brown Rice and Lentil Pilaf", "Brown rice and lentils with spinach.", [("Brown rice", 160), ("Lentils", 120), ("Spinach", 40)]),
    ("Chicken Spinach Lunch Bowl", "Chicken breast with spinach, rice, and broccoli.", [("Chicken breast", 130), ("Spinach", 60), ("Brown rice", 140), ("Broccoli", 70)]),
    ("Apple Yogurt Snack Cup", "Apple pieces served with plain yogurt.", [("Apple", 140), ("Plain yogurt", 120)]),
    ("Chocolate Oat Breakfast Cookie", "Oats and chocolate cookie pieces served with yogurt.", [("Rolled oats", 50), ("Chocolate cookie", 20), ("Plain yogurt", 80)]),
    ("Savory Tofu and Lentils", "Tofu and lentils served with spinach.", [("Tofu", 100), ("Lentils", 140), ("Spinach", 50)]),
    ("Broccoli Chicken Rice Soup", "Chicken, rice, broccoli, and spinach in a simple soup.", [("Chicken breast", 100), ("Brown rice", 100), ("Broccoli", 100), ("Spinach", 30)]),
    ("Warm Apple Oatmeal", "Rolled oats topped with warm apple.", [("Rolled oats", 60), ("Apple", 100), ("Plain yogurt", 50)]),
    ("Lentil and Broccoli Salad Bowl", "Lentils and broccoli with spinach.", [("Lentils", 150), ("Broccoli", 100), ("Spinach", 50)]),
    ("Chicken and Spinach Omelet", "Eggs folded with chicken breast and spinach.", [("Egg", 100), ("Chicken breast", 60), ("Spinach", 50)]),
    ("Tofu Brown Rice Lunch Box", "Tofu with brown rice and broccoli.", [("Tofu", 130), ("Brown rice", 160), ("Broccoli", 90)]),
    ("Yogurt Oats and Apple Parfait", "Layers of oats, yogurt, and apple.", [("Plain yogurt", 150), ("Rolled oats", 45), ("Apple", 90)]),
    ("Lentil and Egg Power Bowl", "Lentils with egg, spinach, and brown rice.", [("Lentils", 120), ("Egg", 60), ("Spinach", 40), ("Brown rice", 100)]),
    ("Chicken Broccoli Meal Prep", "Chicken breast with broccoli and brown rice.", [("Chicken breast", 150), ("Broccoli", 100), ("Brown rice", 120)]),
    ("Spinach Tofu Breakfast Scramble", "Tofu and spinach served with egg.", [("Tofu", 100), ("Spinach", 60), ("Egg", 60)]),
    ("Apple Yogurt Oat Smoothie Bowl", "Yogurt, apple, and oats in a thick bowl.", [("Plain yogurt", 150), ("Apple", 100), ("Rolled oats", 30)]),
    ("Brown Rice Garden Bowl", "Brown rice topped with broccoli and spinach.", [("Brown rice", 180), ("Broccoli", 100), ("Spinach", 60), ("Tofu", 50)]),
    ("Lentil and Chicken Stew", "Chicken breast and lentils with broccoli.", [("Chicken breast", 90), ("Lentils", 130), ("Broccoli", 80)]),
    ("Egg and Brown Rice Breakfast", "Egg served with brown rice and spinach.", [("Egg", 100), ("Brown rice", 120), ("Spinach", 30)]),
    ("Tofu Apple Oat Bowl", "A savory-sweet bowl with tofu, apple, and oats.", [("Tofu", 100), ("Apple", 80), ("Rolled oats", 35)]),
    ("Chicken Yogurt Salad Bowl", "Chicken breast and spinach with yogurt dressing.", [("Chicken breast", 130), ("Spinach", 80), ("Plain yogurt", 40), ("Broccoli", 60)]),
    ("Broccoli Lentil Rice Meal", "Lentils, brown rice, and broccoli.", [("Lentils", 120), ("Brown rice", 130), ("Broccoli", 100)]),
    ("Apple Cinnamon Yogurt Bowl", "Plain yogurt with apple and oats.", [("Plain yogurt", 160), ("Apple", 100), ("Rolled oats", 25)]),
    ("Chicken and Tofu Protein Bowl", "Chicken and tofu served with brown rice and spinach.", [("Chicken breast", 80), ("Tofu", 80), ("Brown rice", 120), ("Spinach", 40)]),
    ("Spinach Lentil Breakfast Hash", "Warm lentils with spinach and egg.", [("Lentils", 100), ("Spinach", 50), ("Egg", 60)]),
    ("Oatmeal with Apple and Yogurt", "Oats cooked and topped with apple and yogurt.", [("Rolled oats", 55), ("Apple", 90), ("Plain yogurt", 80)]),
    ("Chicken Broccoli Protein Bowl", "Chicken breast with broccoli and spinach.", [("Chicken breast", 140), ("Broccoli", 120), ("Spinach", 50)]),
    ("Tofu Lentil Curry Bowl", "Tofu and lentils served with brown rice.", [("Tofu", 100), ("Lentils", 120), ("Brown rice", 100)]),
    ("Egg and Spinach Rice Bowl", "Egg and spinach over brown rice.", [("Egg", 100), ("Spinach", 60), ("Brown rice", 130)]),
    ("Apple Oat Yogurt Cup", "Apple and oats with plain yogurt.", [("Apple", 100), ("Rolled oats", 45), ("Plain yogurt", 130)]),
    ("Chicken Lentil Lunch Bowl", "Chicken breast and lentils with spinach.", [("Chicken breast", 100), ("Lentils", 120), ("Spinach", 50), ("Brown rice", 80)]),
    ("Broccoli Tofu Rice Skillet", "Tofu and broccoli tossed with brown rice.", [("Tofu", 120), ("Broccoli", 120), ("Brown rice", 130)]),
    ("Warm Lentil Spinach Bowl", "Lentils and spinach served with a little brown rice.", [("Lentils", 160), ("Spinach", 70), ("Brown rice", 80)]),
    ("Chicken Egg Breakfast Plate", "Chicken breast and egg with spinach.", [("Chicken breast", 80), ("Egg", 80), ("Spinach", 40)]),
    ("Oat and Apple Breakfast Bowl", "Rolled oats, apple, and plain yogurt.", [("Rolled oats", 50), ("Apple", 100), ("Plain yogurt", 100)]),
    ("Tofu Broccoli Lunch Plate", "Tofu and broccoli served with brown rice.", [("Tofu", 140), ("Broccoli", 120), ("Brown rice", 100)]),
    ("Lentil and Egg Salad Bowl", "Lentils, egg, spinach, and broccoli.", [("Lentils", 120), ("Egg", 60), ("Spinach", 40), ("Broccoli", 60)]),
    ("Chicken Brown Rice Dinner Bowl", "Chicken breast and brown rice with broccoli.", [("Chicken breast", 150), ("Brown rice", 150), ("Broccoli", 100)]),
    ("Yogurt and Apple Oat Snack", "A simple snack of yogurt, apple, and oats.", [("Plain yogurt", 120), ("Apple", 80), ("Rolled oats", 20)]),
    ("Spinach Tofu Rice Bowl", "Spinach and tofu served with brown rice.", [("Spinach", 70), ("Tofu", 130), ("Brown rice", 130)]),
    ("Lentil Broccoli Soup Bowl", "Lentils and broccoli with spinach.", [("Lentils", 140), ("Broccoli", 100), ("Spinach", 50)]),
    ("Egg Oat Savory Bowl", "Egg and oats with spinach.", [("Egg", 80), ("Rolled oats", 40), ("Spinach", 50)]),
    ("Chicken Apple Lunch Salad", "Chicken breast with apple and spinach.", [("Chicken breast", 120), ("Apple", 60), ("Spinach", 70)]),
    ("Tofu and Lentil Rice Bowl", "Tofu, lentils, and brown rice.", [("Tofu", 90), ("Lentils", 100), ("Brown rice", 100)]),
    ("Broccoli Spinach Egg Bowl", "Egg with broccoli and spinach.", [("Egg", 100), ("Broccoli", 90), ("Spinach", 50)]),
    ("Apple Oat Breakfast Jar", "Overnight oats with apple and yogurt.", [("Rolled oats", 55), ("Apple", 80), ("Plain yogurt", 100)]),
    ("Chicken Lentil Dinner Plate", "Chicken breast and lentils with broccoli.", [("Chicken breast", 120), ("Lentils", 100), ("Broccoli", 80)]),
    ("Tofu Spinach Snack Bowl", "Tofu with spinach and plain yogurt sauce.", [("Tofu", 100), ("Spinach", 60), ("Plain yogurt", 40)]),
    ("Brown Rice Egg and Broccoli Bowl", "Brown rice with egg and broccoli.", [("Brown rice", 120), ("Egg", 80), ("Broccoli", 80)]),
    ("Lentil Apple Savory Bowl", "Lentils with apple and spinach.", [("Lentils", 120), ("Apple", 50), ("Spinach", 50)]),
    ("Chicken Spinach Brown Rice Plate", "Chicken breast served with spinach and brown rice.", [("Chicken breast", 130), ("Spinach", 60), ("Brown rice", 130)]),
]


def seed():
    db.init_db()
    now = db.now_text()

    with db.database() as connection:
        # All accounts are development-only. Passwords: partner123 and diner123.
        for restaurant in MENU_SOURCES:
            email = f"seed.{restaurant.lower().replace(' ', '').replace(chr(39), '').replace('-', '')}@nutriscore.local"
            connection.execute(
                """INSERT OR IGNORE INTO users
                   (email,display_name,password_hash,role,status,goals_json,about_me,created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (email, restaurant, hash_password("partner123"), "partner", "active", "[]", "", now),
            )
            user = connection.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()

            address = RESTAURANT_ADDRESSES[restaurant]
            about_text = (
                f"Public menu and nutrition sample for {restaurant}. "
                "This is a development seed profile, not an official account."
            )
            connection.execute(
                """INSERT OR IGNORE INTO partner_profiles(user_id,about,location,updated_at)
                   VALUES(?,?,?,?)""",
                (user["id"], about_text, address, now),
            )
            # Backfill rows created by earlier runs (they had a placeholder location).
            connection.execute(
                "UPDATE partner_profiles SET location=?, updated_at=? WHERE user_id=?",
                (address, now, user["id"]),
            )

            source_base = MENU_SOURCES[restaurant]
            for item in MENUS[restaurant]:
                (name, category, portion, calories, protein, carbs, fat, sugar, sodium,
                 vegetarian, ingredients_text, item_url) = item
                source = f"Published standard-serving nutrition; source: {item_url or source_base}; checked {SOURCE_CHECKED[restaurant]}. Serving mass unavailable; 100 g schema placeholder." if portion == 100 else f"Published standard-serving nutrition; source: {item_url or source_base}; checked {SOURCE_CHECKED[restaurant]}; serving mass recorded from source."
                image, real_photo = menu_image(restaurant, name, category)
                exists = connection.execute(
                    "SELECT 1 FROM menu_items WHERE partner_id=? AND name=? LIMIT 1",
                    (user["id"], name),
                ).fetchone()
                if exists:
                    # Backfill images on rows created by earlier runs.
                    connection.execute(
                        f"""UPDATE menu_items SET image_data=?
                           WHERE partner_id=? AND name=?
                             AND {overwrite_clause(real_photo)}""",
                        (image, user["id"], name),
                    )
                    continue
                description = (
                    "Real U.S. chain menu item. Nutrient values are per the chain's published standard serving. "
                    "This seed entry is a menu-data sample and is not submitted by or affiliated with the restaurant."
                )
                connection.execute(
                    """INSERT INTO menu_items
                    (restaurant_name,name,category,portion_grams,calories,protein_g,
                     carbohydrates_g,fat_g,sugar_g,sodium_mg,vegetarian,data_source,
                     status,partner_id,image_data,ingredients_text,description,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (restaurant, name, category, portion, calories, protein, carbs, fat,
                     sugar, sodium, vegetarian, source, "approved", user["id"], image,
                     ingredients_text, description, now),
                )

        for index, (display_name, first_name, about) in enumerate(DINER_PROFILES, start=1):
            email = f"sample.diner{index:02d}@nutriscore.local"
            connection.execute(
                """INSERT OR IGNORE INTO users
                   (email,display_name,password_hash,role,status,goals_json,about_me,created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (email, display_name, hash_password("diner123"), "diner", "active", "[]",
                 f"{about} This is a fictional sample diner profile.", now),
            )
            diner = connection.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
            for recipe_index in range(4):
                recipe_pos = (index - 1) * 4 + recipe_index
                name, description, ingredients = RECIPES[recipe_pos]
                image, real_photo = recipe_image(name)
                existing = connection.execute(
                    "SELECT id FROM recipes WHERE user_id=? AND name=? LIMIT 1",
                    (diner["id"], name),
                ).fetchone()
                if existing:
                    # Backfill images on rows created by earlier runs.
                    connection.execute(
                        f"""UPDATE recipes SET image_data=?
                           WHERE id=? AND {overwrite_clause(real_photo)}""",
                        (image, existing["id"]),
                    )
                    continue
                cursor = connection.execute(
                    """INSERT INTO recipes
                    (user_id,name,servings,description,is_public,image_data,image_url,created_at)
                    VALUES(?,?,1,?,1,?,NULL,?)""",
                    (diner["id"], name, description, image, now),
                )
                recipe_id = cursor.lastrowid
                for ingredient_name, grams in ingredients:
                    ingredient = connection.execute(
                        "SELECT id FROM ingredients WHERE name=?", (ingredient_name,)
                    ).fetchone()
                    if ingredient is None:
                        # Skip recipe joins when the current ingredient catalog
                        # does not contain this example ingredient.
                        continue
                    connection.execute(
                        """INSERT OR IGNORE INTO recipe_ingredients(recipe_id,ingredient_id,grams)
                           VALUES(?,?,?)""",
                        (recipe_id, ingredient["id"], grams),
                    )

    print("Seed complete: 15 chain partner profiles, 53 menu items, 15 sample diner profiles, and 60 public recipes.")


if __name__ == "__main__":
    seed()