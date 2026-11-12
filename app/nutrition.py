"""Small, testable functions for meal nutrition calculations."""

NUTRIENT_FIELDS = (
    "calories",
    "protein_g",
    "carbohydrates_g",
    "fat_g",
    "sugar_g",
    "sodium_mg",
)


def calculate_totals(items, servings=1):
    """Return total and per-serving nutrients from ingredient weights in grams."""
    totals = {field: 0.0 for field in NUTRIENT_FIELDS}
    for item in items:
        grams = float(item["grams"])
        if grams <= 0:
            raise ValueError("Ingredient portions must be greater than zero grams.")
        for field in NUTRIENT_FIELDS:
            totals[field] += float(item[field]) * grams / 100.0

    servings = max(1, int(servings or 1))
    per_serving = {key: value / servings for key, value in totals.items()}
    return {
        "total": {key: round(value, 2) for key, value in totals.items()},
        "per_serving": {key: round(value, 2) for key, value in per_serving.items()},
        "servings": servings,
    }


def nutrition_from_item(row):
    """Convert a database row with stored per-serving values to a result object."""
    values = {field: float(row[field] or 0) for field in NUTRIENT_FIELDS}
    return {
        "total": values,
        "per_serving": values,
        "servings": 1,
    }
