import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

MODEL = "openai/gpt-5.4-mini"
ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def public_completion(messages, *, tools=None, tool_choice=None, max_tokens=1200):
    key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise ValueError("OPENROUTER_API_KEY fehlt in .env.")
    payload = {
        "model": os.getenv("OPENROUTER_MODEL", "").strip() or MODEL,
        "messages": messages, "max_tokens": max_tokens,
        "provider": {"data_collection": "deny", "require_parameters": True},
    }
    if tools is not None:
        payload.update(tools=tools, tool_choice=tool_choice)
    request = Request(ENDPOINT, data=json.dumps(payload).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=60) as response:
            body = json.loads(response.read(2_000_000))
        message = body["choices"][0]["message"]
        if not isinstance(message, dict):
            raise TypeError
        return message
    except HTTPError as exc:
        detail = {
            401: "API-Key prüfen.", 402: "Guthaben oder Key-Ausgabenlimit prüfen.",
            403: "Key-Berechtigung oder Anbieterregeln prüfen.", 429: "Kontingent erreicht; später erneut versuchen.",
            404: "Modell-ID sowie verfügbare Anbieter ohne Datensammlung und mit Tool-Unterstützung prüfen.",
        }.get(exc.code, "Modell und OpenRouter-Anbietereinstellungen prüfen.")
        raise ValueError(f"OpenRouter hat die Anfrage abgelehnt (HTTP {exc.code}). {detail}") from exc
    except (TimeoutError, URLError) as exc:
        raise ValueError("Keine Verbindung zu OpenRouter. Bitte später erneut versuchen.") from exc
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("OpenRouter lieferte keine verwendbare Antwort.") from exc


def public_answer(messages):
    content = public_completion(messages).get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("OpenRouter lieferte keine öffentliche Ausfüllhilfe.")
    return content
