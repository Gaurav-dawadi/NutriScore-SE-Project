"""Optional vision-assisted meal identification for the diner scanner."""

import base64
import io
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PIL import Image, ImageOps


class MealVisionError(Exception):
    """Raised when image analysis is unavailable or returns unusable data."""

    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


def _provider_details(error):
    """Extract a short local-provider error without exposing request data."""
    try:
        payload = json.loads(error.read().decode("utf-8"))
        provider_error = payload.get("error", "")
        if isinstance(provider_error, dict):
            detail = provider_error.get("message", "")
            code = provider_error.get("code") or provider_error.get("type") or ""
        else:
            detail, code = str(provider_error), ""
    except (AttributeError, UnicodeDecodeError, json.JSONDecodeError):
        detail = ""
        code = ""
    if not isinstance(detail, str):
        detail = ""
    if not isinstance(code, str):
        code = ""
    clean_detail = "".join(character for character in detail if character.isprintable())[:350]
    clean_code = "".join(character for character in code if character.isprintable())[:80]
    return clean_code, clean_detail


def load_project_env():
    """Read Ollama settings from the project-root .env without overriding shell env."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        name, separator, value = line.partition("=")
        name = name.strip()
        if not separator or name not in {"NUTRISCORE_VISION_MODEL", "NUTRISCORE_COACH_MODEL", "OLLAMA_BASE_URL"}:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        else:
            value = value.split("#", 1)[0].strip()
        if value:
            os.environ.setdefault(name, value)


load_project_env()


def shrink_image(image_bytes, max_side=1024):
    """Return an upright JPEG no larger than max_side, so the local model works faster."""
    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
        image.thumbnail((max_side, max_side))
        flat = Image.new("RGB", image.size, "white")
        flat.paste(image, mask=image.getchannel("A"))
        output = io.BytesIO()
        flat.save(output, "JPEG", quality=85)
        return output.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return image_bytes


def identify_meal(image_bytes, mime_type, catalog_names):
    """Use a local Ollama vision model for editable food and portion guesses."""
    catalog = ", ".join(catalog_names)
    schema = {
        "type": "object",
        "properties": {
            "meal_detected": {"type": "boolean"},
            "meal_name": {"type": "string"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "estimated_grams": {"type": "number"},
                        "catalog_ingredient": {"type": "string"},
                        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    },
                    "required": ["name", "estimated_grams", "catalog_ingredient", "confidence"],
                    "additionalProperties": False,
                },
            },
            "note": {"type": "string"},
        },
        "required": ["meal_detected", "meal_name", "items", "note"],
        "additionalProperties": False,
    }
    prompt = (
        "Inspect this photo of a meal. Identify visible food components and estimate each item's "
        "edible portion in grams. These are rough visual guesses, not measured quantities. Do not "
        "invent hidden ingredients or nutrition facts. For catalog_ingredient, use an exact name "
        "from this ingredient catalog only when it is a reasonable match. Normalize common wording "
        "differences to the closest catalog item (for example, sweet potato mash can match Mashed sweet potato); "
        "otherwise return an empty string. Catalog: " + catalog + ". If no meal is visible, set meal_detected false "
        "and return an empty items list. Keep the meal name short and the note brief."
    )
    model = os.getenv("NUTRISCORE_VISION_MODEL", "qwen2.5vl:3b").strip()
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    payload = {
        "model": model,
        "stream": False,
        "format": schema,
        "messages": [{
            "role": "user",
            "content": prompt,
            "images": [base64.b64encode(shrink_image(image_bytes)).decode("ascii")],
        }],
        "options": {"temperature": 0},
    }
    request = Request(
        base_url + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        _, provider_detail = _provider_details(error)
        if error.code == 404:
            detail = f"Ollama could not find model '{model}'. Run: ollama pull {model}."
        else:
            detail = f"Ollama returned HTTP {error.code}."
        if provider_detail:
            detail += " " + provider_detail
        raise MealVisionError(detail, status_code=503 if error.code == 404 else 502) from error
    except URLError as error:
        reason = str(getattr(error, "reason", "")).strip()
        detail = "Could not reach Ollama. Start Ollama and confirm OLLAMA_BASE_URL points to it."
        if reason:
            detail += " " + reason[:200]
        raise MealVisionError(detail, status_code=503) from error
    except (TimeoutError, OSError, json.JSONDecodeError) as error:
        raise MealVisionError("Ollama could not complete this scan. Check that it is running and retry.", status_code=503) from error

    output_text = result.get("message", {}).get("content", "")
    try:
        analysis = json.loads(output_text or "")
    except (TypeError, json.JSONDecodeError) as error:
        raise MealVisionError("The vision service returned an unreadable meal analysis.") from error

    items = analysis.get("items", [])
    if not isinstance(items, list) or len(items) > 20:
        raise MealVisionError("The vision service returned too many food suggestions.")
    cleaned = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()[:100]
        if not name:
            continue
        try:
            grams = float(item.get("estimated_grams", 0))
        except (TypeError, ValueError):
            grams = 100
        grams = max(1, min(2000, grams))
        confidence = item.get("confidence")
        if confidence not in {"high", "medium", "low"}:
            confidence = "low"
        cleaned.append({
            "name": name,
            "estimated_grams": round(grams),
            "catalog_ingredient": str(item.get("catalog_ingredient", "")).strip()[:100],
            "confidence": confidence,
        })
    return {
        "meal_detected": bool(analysis.get("meal_detected")),
        "meal_name": str(analysis.get("meal_name", "")).strip()[:100],
        "items": cleaned,
        "note": str(analysis.get("note", "")).strip()[:300],
    }
