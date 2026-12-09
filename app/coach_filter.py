"""Rule-based shortlist for the meal coach, applied before the model sees any meal."""
import re

SHORTLIST_SIZE = 8


def shortlist(question, goals, candidates):
    """candidates: (summary, record, score) tuples. Returns the best matches in order."""
    text = question.casefold().replace("-", " ")
    goals = set(goals or [])

    def asked(pattern, goal=None):
        return bool(re.search(pattern, text)) or goal in goals

    non_veg = bool(re.search(r"\bnon ?veg", text))
    vegetarian = not non_veg and asked(r"\b(vegetarian|veggie|veg|meatless|meat free|no meat|without meat)\b", "vegetarian")
    excluded = [word.rstrip("s") for word in re.findall(r"\b(?:no|without)\s+([a-z]+)", text)
                if word not in {"meat", "added", "more", "a", "the"}]

    pool = []
    for item in candidates:
        summary = item[0]
        words = (summary["name"] + " " + str(summary.get("ingredients", ""))).casefold()
        if vegetarian and not summary["vegetarian"]:
            continue
        if any(word in words for word in excluded):
            continue
        pool.append(item)

    # For a main meal, drop very small snack-sized items when enough others remain.
    main_meal = bool(re.search(r"\b(lunch|dinner|filling|filing)\b", text))
    if main_meal:
        larger = [item for item in pool if item[0]["nutrition_per_serving"]["calories"] >= 250]
        if len(larger) >= 3:
            pool = larger

    protein = asked(r"\b(high|more) protein\b|\bprotein\b|\bfill?ing\b", "high_protein")
    lower = [field for field, name in (("sodium_mg", "sodium|salt"), ("sugar_g", "sugar"), ("fat_g", "fat"))
             if asked(rf"\b(low|lower|less|reduced)\s+(in\s+)?({name})\b", "low_" + name.split("|")[0])]
    if asked(r"\b(low|lower|fewer) calorie|\blight\b"):
        lower.append("calories")

    def rank(item):
        values = item[0]["nutrition_per_serving"]
        points = float(item[2])
        highest = lambda field: max((row[0]["nutrition_per_serving"][field] for row in pool), default=0) or 1
        if protein:
            points += 5 * values["protein_g"] / highest("protein_g")
        for field in lower:
            points += 5 * (1 - values[field] / highest(field))
        return points

    return sorted(pool, key=rank, reverse=True)[:SHORTLIST_SIZE]
