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


def parse_coach_content(content):
    """Read JSON when available, but keep valid plain-text answers usable."""
    if not isinstance(content, str):
        return None
    content = content.strip()
    if not content:
        return None

    # Some local models wrap JSON in Markdown fences or add a short preface.
    candidates = [content]
    if "```" in content:
        unfenced = content.replace("```json", "```").split("```")
        candidates.extend(part.strip() for part in unfenced if part.strip())
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
        start = candidate.find("{")
        if start >= 0:
            try:
                parsed, _end = json.JSONDecoder().raw_decode(candidate[start:])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

    # Older/smaller Ollama models may ignore JSON formatting. Their answer is
    # still useful, but recommendations remain empty and are never guessed.
    return {"answer": content, "recommendation_ids": []}


def _ollama_error_detail(error):
    """Extract a short, useful explanation from Ollama's HTTP error body."""
    try:
        raw = error.read().decode("utf-8", errors="replace").strip()
        if raw:
            try:
                parsed = json.loads(raw)
                raw = parsed.get("error", raw) if isinstance(parsed, dict) else raw
            except json.JSONDecodeError:
                pass
            return " ".join(str(raw).split())[:240]
    except (OSError, AttributeError):
        pass
    return ""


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
        "Do not copy candidate objects or nutrition data into your response. "
        "Do not state exact nutrient numbers; the application will display recorded values from its database. "
        "If no candidate fits the request, say so and suggest a useful adjustment or ask one short follow-up. "
        "Keep the answer concise and clearly mention that nutrition records are estimates where relevant. "
        'Return one JSON object with keys "answer" (string) and "recommendation_ids" (array of candidate ID strings).'
    )
    request_body = {
        "model": model,
        "stream": False,
        # The basic JSON mode is more compatible with older Ollama versions;
        # the app validates IDs itself before showing any meal links.
        "format": "json",
        "messages": [
            {"role": "system", "content": system_message},
            {
                "role": "user",
                "content": json.dumps({"diner_context": context, "question": question}, ensure_ascii=False),
            },
        ],
        "options": {"temperature": 0.2, "num_ctx": 8192},
    }
    def send_chat(body):
        request = Request(
            base_url + "/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=90) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        try:
            payload = send_chat(request_body)
        except HTTPError as error:
            # Some older Ollama releases reject the format option. Retry with
            # the same JSON instructions in the prompt and parse defensively.
            if error.code != 400 or "format" not in request_body:
                raise
            retry_body = {key: value for key, value in request_body.items() if key != "format"}
            payload = send_chat(retry_body)
    except HTTPError as error:
        if error.code == 404:
            raise MealCoachError(f"Ollama could not find model '{model}'. Run: ollama pull {model}.") from error
        detail = _ollama_error_detail(error)
        message = f"Ollama returned HTTP {error.code} while generating meal suggestions."
        if detail:
            message += " " + detail
        raise MealCoachError(message) from error
    except URLError as error:
        reason = str(getattr(error, "reason", "")).strip()
        message = "Could not reach Ollama. Start Ollama and confirm OLLAMA_BASE_URL points to it."
        if reason:
            message += " " + reason[:160]
        raise MealCoachError(message) from error
    except (TimeoutError, OSError, json.JSONDecodeError) as error:
        raise MealCoachError("Ollama could not complete the meal-coach request. Check that it is running and retry.") from error

    content = payload.get("message", {}).get("content", "")
    result = parse_coach_content(content)
    if result is None:
        raise MealCoachError("Ollama returned an empty meal-coach response. Please retry.")

    # Some models return a list of candidate objects under a different key
    # (for example "recipes") instead of the requested ID list. Keep only the
    # IDs; main.py will validate them and fetch the real records from SQLite.
    recommendation_ids = []
    recommended_names = []
    for key in ("recommendation_ids", "recommendations", "recipes", "meals"):
        values = result.get(key, [])
        if not isinstance(values, list):
            continue
        for value in values:
            if isinstance(value, dict):
                candidate_id = value.get("id")
                name = value.get("name")
            else:
                candidate_id = value
                name = None
            if isinstance(candidate_id, (str, int)):
                recommendation_ids.append(str(candidate_id)[:40])
            if isinstance(name, str) and name not in recommended_names:
                recommended_names.append(name[:100])
        if recommendation_ids:
            break

    # The model may return one selected meal directly as a JSON object rather
    # than wrapping it in a list. Accept only its ID and display name; the API
    # still looks up the actual meal data from the database.
    single_candidate = result if result.get("id") else next(
        (result.get(key) for key in ("recommendation", "recipe", "meal")
         if isinstance(result.get(key), dict) and result[key].get("id")),
        None,
    )
    if isinstance(single_candidate, dict):
        candidate_id = single_candidate.get("id")
        if isinstance(candidate_id, (str, int)) and not recommendation_ids:
            recommendation_ids.append(str(candidate_id)[:40])
        name = single_candidate.get("name")
        if isinstance(name, str) and name not in recommended_names:
            recommended_names.append(name[:100])

    answer = result.get("answer", "")
    if not isinstance(answer, str):
        answer = ""
    answer = answer.strip()

    # A few small models place their entire JSON response inside "answer".
    # Parse that too so the UI never renders a wall of raw JSON.
    if answer.startswith(("{", "```")):
        nested = parse_coach_content(answer)
        if nested and nested.get("answer") == answer:
            answer = ""
        elif nested:
            if not recommendation_ids:
                for key in ("recommendation_ids", "recommendations", "recipes", "meals"):
                    values = nested.get(key, [])
                    if isinstance(values, list):
                        for value in values:
                            candidate_id = value.get("id") if isinstance(value, dict) else value
                            name = value.get("name") if isinstance(value, dict) else None
                            if isinstance(candidate_id, (str, int)):
                                recommendation_ids.append(str(candidate_id)[:40])
                            if isinstance(name, str) and name not in recommended_names:
                                recommended_names.append(name[:100])
                        if recommendation_ids:
                            break
            nested_single = nested if nested.get("id") else next(
                (nested.get(key) for key in ("recommendation", "recipe", "meal")
                 if isinstance(nested.get(key), dict) and nested[key].get("id")),
                None,
            )
            if isinstance(nested_single, dict):
                candidate_id = nested_single.get("id")
                if isinstance(candidate_id, (str, int)) and not recommendation_ids:
                    recommendation_ids.append(str(candidate_id)[:40])
                name = nested_single.get("name")
                if isinstance(name, str) and name not in recommended_names:
                    recommended_names.append(name[:100])
            nested_answer = nested.get("answer", "")
            answer = nested_answer if isinstance(nested_answer, str) and nested_answer != answer else ""

    if not answer:
        if recommended_names:
            answer = (
                "These meal options may fit your request: " + ", ".join(recommended_names[:3])
                + ". Review their recorded nutrition details below."
            )
        elif recommendation_ids:
            answer = "Here are meal options from the available food data. Review their nutrition details below."
        else:
            answer = content.strip()
    return {
        "answer": "".join(character for character in answer if character.isprintable())[:1800].strip(),
        "recommendation_ids": list(dict.fromkeys(recommendation_ids))[:3],
    }
