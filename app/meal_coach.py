"""Grounded, local Ollama responses for the diner meal coach."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class MealCoachError(Exception):
    """Raised when the configured Ollama service cannot answer the coach."""

    def __init__(self, message, status_code=503):
        super().__init__(message)
        self.status_code = status_code


RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "recommendation_ids": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["answer", "recommendation_ids"],
    "additionalProperties": False,
}


def ask_meal_coach(question, context):
    """Ask Ollama using only app-provided data and return structured choices."""
    model = os.getenv("NUTRISCORE_COACH_MODEL") or os.getenv("NUTRISCORE_VISION_MODEL", "qwen2.5vl:3b")
    model = model.strip()
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    system_message = (
        "You are NutriScore's meal coach. Give practical, supportive food suggestions, not medical advice. "
        "Use only the diner goals, recent meal summary, and meal candidates supplied in the user message. "
        "Never invent foods, ingredients, nutrition values, restaurant availability, or a candidate ID. "
        "You may recommend only candidate IDs included in the context. Recommend at most three. "
        "Do not state exact nutrient numbers; the application will display recorded values from its database. "
        "If no candidate fits the request, say so and suggest a useful adjustment or ask one short follow-up. "
        "Keep the answer concise and clearly mention that nutrition records are estimates where relevant."
    )
    request_body = {
        "model": model,
        "stream": False,
        "format": RESPONSE_SCHEMA,
        "messages": [
            {"role": "system", "content": system_message},
            {
                "role": "user",
                "content": json.dumps({"question": question, "diner_context": context}, ensure_ascii=False),
            },
        ],
        "options": {"temperature": 0.2},
    }
    request = Request(
        base_url + "/api/chat",
        data=json.dumps(request_body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=90) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        if error.code == 404:
            raise MealCoachError(f"Ollama could not find model '{model}'. Run: ollama pull {model}.") from error
        raise MealCoachError(f"Ollama returned HTTP {error.code} while generating meal suggestions.") from error
    except URLError as error:
        reason = str(getattr(error, "reason", "")).strip()
        message = "Could not reach Ollama. Start Ollama and confirm OLLAMA_BASE_URL points to it."
        if reason:
            message += " " + reason[:160]
        raise MealCoachError(message) from error
    except (TimeoutError, OSError, json.JSONDecodeError) as error:
        raise MealCoachError("Ollama could not complete the meal-coach request. Check that it is running and retry.") from error

    content = payload.get("message", {}).get("content", "")
    try:
        result = json.loads(content)
    except (TypeError, json.JSONDecodeError) as error:
        raise MealCoachError("Ollama returned an unreadable meal-coach response.") from error
    answer = result.get("answer", "")
    recommendation_ids = result.get("recommendation_ids", [])
    if not isinstance(answer, str) or not isinstance(recommendation_ids, list):
        raise MealCoachError("Ollama returned an invalid meal-coach response.")
    return {
        "answer": "".join(character for character in answer if character.isprintable())[:1800].strip(),
        "recommendation_ids": [str(item)[:40] for item in recommendation_ids[:3] if isinstance(item, (str, int))],
    }
