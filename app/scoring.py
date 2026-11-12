"""Starter ML scoring model and simple, visible goal adjustments.

The small CSV is teaching/demo data. Replace it with reviewed, labelled food
data before using scores for research or making health claims.
"""

import csv
from pathlib import Path

from sklearn.tree import DecisionTreeRegressor

FEATURES = [
    "calories",
    "protein_g",
    "carbohydrates_g",
    "fat_g",
    "sugar_g",
    "sodium_mg",
]
TRAINING_FILE = Path(__file__).resolve().parent.parent / "data" / "scoring_training_examples.csv"


def train_model():
    rows = list(csv.DictReader(TRAINING_FILE.open(encoding="utf-8", newline="")))
    feature_rows = [[float(row[key]) for key in FEATURES] for row in rows]
    scores = [float(row["score"]) for row in rows]
    model = DecisionTreeRegressor(max_depth=4, random_state=7)
    model.fit(feature_rows, scores)
    return model


MODEL = train_model()


def grade_for(score):
    if score >= 9:
        return "A"
    if score >= 8:
        return "B"
    if score >= 7:
        return "C"
    if score >= 6:
        return "D"
    if score >= 5:
        return "E"
    return "F"


def rate_food(nutrients, goals=None, is_vegetarian=True):
    """Predict a 1-10 score, then apply small documented goal adjustments."""
    goals = goals or []
    values = {name: float(nutrients.get(name, 0) or 0) for name in FEATURES}
    predicted = float(MODEL.predict([[values[name] for name in FEATURES]])[0])
    score = predicted
    factors = []

    # These adjustments keep personal goals explicit and easy to change.
    if "low_sodium" in goals and values["sodium_mg"] > 500:
        score -= min(2.0, (values["sodium_mg"] - 500) / 1000)
        factors.append(f"Sodium is high for your low-sodium goal ({values['sodium_mg']:.0f} mg).")
    if "low_sugar" in goals and values["sugar_g"] > 10:
        score -= min(1.5, (values["sugar_g"] - 10) / 20)
        factors.append(f"Sugar is above your low-sugar goal ({values['sugar_g']:.1f} g).")
    if "low_fat" in goals and values["fat_g"] > 15:
        score -= min(1.5, (values["fat_g"] - 15) / 20)
        factors.append(f"Fat is above your low-fat goal ({values['fat_g']:.1f} g).")
    if "high_protein" in goals and values["protein_g"] < 15:
        score -= min(1.5, (15 - values["protein_g"]) / 10)
        factors.append(f"Protein is below your high-protein goal ({values['protein_g']:.1f} g).")

    warnings = []
    if "vegetarian" in goals and not is_vegetarian:
        warnings.append("This item may not meet your vegetarian restriction.")
    if not factors:
        factors.append("The estimate is based on the recorded nutrition values and the starter decision-tree model.")

    final_score = max(1, min(10, int(round(score))))
    return {
        "score": final_score,
        "grade": grade_for(final_score),
        "model_score": round(predicted, 2),
        "factors": factors[:3],
        "warnings": warnings,
        "model": "Decision tree regressor",
    }
