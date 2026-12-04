"""Read-only FIM API adapter. No model, credentials, or applicant data required."""

import json
import time
from datetime import datetime, timezone
from html import unescape
from typing import Annotated, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, build_opener

from bs4 import BeautifulSoup
from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator

from openrouter_client import NoRedirect

BASE = "https://fimportal.de/api/v1"
RESOURCES = {"services": "leistung-steckbriefe", "documents": "document-profiles", "schemas": "schemas"}
PAGE_SIZE = 5
MAX_BYTES = 8 * 1024 * 1024
Category = Literal["all", "services", "documents", "schemas"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SearchInput(Input):
    query: str = Field(min_length=1, max_length=200)
    category: Category = "all"
    offset: int = Field(default=0, ge=0, le=10000)

    @field_validator("query")
    @classmethod
    def public_topic(cls, value):
        value = value.strip()
        if not value or any(ord(char) < 32 for char in value):
            raise ValueError("Bitte einen öffentlichen Suchbegriff eingeben.")
        return value


class ServiceRef(Input):
    category: Literal["services"]
    id: str = Field(pattern=r"^[0-9]{14}$")


class DocumentRef(Input):
    category: Literal["documents"]
    id: str = Field(pattern=r"^D[0-9]{1,20}$")
    version: str = Field(pattern=r"^[0-9]{1,5}(\.[0-9]{1,5}){0,3}$")


class SchemaRef(Input):
    category: Literal["schemas"]
    id: str = Field(pattern=r"^S[0-9]{1,20}$")
    version: str = Field(pattern=r"^[0-9]{1,5}(\.[0-9]{1,5}){0,3}$")


class ServiceTextRef(Input):
    category: Literal["service_texts"]
    redaktion_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")


RecordRef = Annotated[ServiceRef | DocumentRef | SchemaRef | ServiceTextRef, Field(discriminator="category")]
REF = TypeAdapter(RecordRef)


class RecordInput(Input):
    record_ref: RecordRef


class ExplainInput(RecordInput):
    trace: bool = False


class FimError(ValueError):
    """Public, authored error; never contains server responses or query values."""


def get_json(path, params=None):
    url = BASE + path + ("?" + urlencode(params) if params else "")
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "buero-harness/0.1"})
    for attempt in range(2):
        try:
            with build_opener(NoRedirect()).open(request, timeout=15) as response:
                if response.status != 200 or response.headers.get_content_type() != "application/json":
                    raise FimError("FIM lieferte keine JSON-Antwort.")
                raw = response.read(MAX_BYTES + 1)
            if not raw or len(raw) > MAX_BYTES:
                raise FimError("FIM-Antwort leer oder zu groß.")
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeError) as exc:
                raise FimError("FIM lieferte ungültiges JSON.") from exc
            if not isinstance(data, dict):
                raise FimError("Unerwartetes FIM-Antwortformat.")
            return data
        except HTTPError as exc:
            retry_after = exc.headers.get("Retry-After", "1") if exc.headers else "1"
            exc.close()
            if attempt == 0 and exc.code in (429, 502, 503, 504):
                # Do not retry early when the server asks for a longer wait.
                try:
                    delay = float(retry_after)
                except ValueError:
                    delay = 3
                if 0 <= delay <= 2:
                    time.sleep(delay)
                    continue
            message = {404: "FIM-Eintrag nicht mehr verfügbar.",
                       429: "FIM ist ausgelastet. Bitte später erneut versuchen."}.get(
                           exc.code, "FIM-Anfrage fehlgeschlagen. Bitte später erneut versuchen.")
            raise FimError(message) from exc
        except (URLError, TimeoutError, OSError) as exc:
            if attempt == 0:
                time.sleep(0.5)
                continue
            raise FimError("FIM ist derzeit nicht erreichbar.") from exc


def plain(value, limit=1200):
    if not isinstance(value, str):
        return None
    if "<" in value:
        soup = BeautifulSoup(value, "html.parser")
        for element in soup(["script", "style"]):
            element.decompose()
        text = soup.get_text(" ", strip=True)
    else:
        text = unescape(value).strip()
    return text if len(text) <= limit else text[:limit] + " … [gekürzt]"


def record_path(ref):
    ref = REF.validate_python(ref)
    if isinstance(ref, ServiceTextRef):
        return f"/leistung-stammtexte/{quote(ref.redaktion_id, safe='')}/{quote(ref.id, safe='')}/primary"
    path = f"/{RESOURCES[ref.category]}/{ref.id}"
    return path + (f"/{ref.version}" if isinstance(ref, (DocumentRef, SchemaRef)) else "")


def identity(item, category):
    if category == "services":
        value = {"category": category, "id": item.get("leistungsschluessel")}
    elif category == "service_texts":
        value = {"category": category, "id": item.get("leistung_id"), "redaktion_id": item.get("redaktion_id")}
    else:
        value = {"category": category, "id": item.get("fim_id"), "version": item.get("fim_version")}
    try:
        return REF.validate_python(value).model_dump()
    except ValidationError as exc:
        raise FimError("FIM lieferte eine ungültige Datensatzkennung.") from exc


def summary(item, category):
    if not isinstance(item, dict):
        raise FimError("Unerwartetes FIM-Datensatzformat.")
    ref = identity(item, category)
    return {"record_ref": ref, "title": plain(item.get("bezeichnung") or item.get("title") or item.get("name")) or ref["id"],
            "description": plain(item.get("beschreibung") or item.get("definition") or item.get("kurztext")),
            "status": plain(item.get("freigabe_status_label")) or str(item.get("freigabe_status") or "unbekannt"),
            "version": ref.get("version"), "valid_from": plain(item.get("gueltig_ab")),
            "valid_until": plain(item.get("gueltig_bis")),
            "updated_at": plain(item.get("letzte_aenderung") or item.get("geaendert_datum_zeit")),
            "source_url": BASE + record_path(ref)}


@tool(args_schema=SearchInput)
def fim_search(query: str, category: Category = "all", offset: int = 0) -> dict:
    """Search public FIM services, document profiles and schemas. Use public topic keywords, never applicant data."""
    args = SearchInput(query=query, category=category, offset=offset)
    pages, warnings = {}, []
    for name in RESOURCES if category == "all" else [category]:
        params = {"fts_query": args.query, "limit": PAGE_SIZE, "offset": offset}
        if name != "services":
            params["is_latest"] = "true"
        try:
            data = get_json("/" + RESOURCES[name], params)
            if (not isinstance(data.get("items"), list) or len(data["items"]) > PAGE_SIZE
                    or type(data.get("total_count")) is not int or data["total_count"] < 0):
                raise FimError("Unerwartetes FIM-Suchergebnis.")
            items = [summary(item, name) for item in data["items"]]
            pages[name] = {"items": items, "offset": offset, "limit": PAGE_SIZE,
                           "total_count": data["total_count"],
                           "has_more": bool(items) and offset + len(items) < data["total_count"]}
        except FimError as exc:
            if category != "all":
                raise
            warnings.append(f"{name}: {exc}")
    if not pages:
        raise FimError("FIM-Suche derzeit nicht verfügbar. Bitte später erneut versuchen.")
    return {"pages": pages, "warnings": warnings}


def related_records(data):
    refs, missing = [], False
    for key, category in (("dokument_steckbriefe", "documents"), ("prozess_dokument_steckbriefe", "documents"),
                          ("datenschemata", "schemas"), ("leistung_stammtexte", "service_texts")):
        entries = data.get(key) or []
        if not isinstance(entries, list):
            raise FimError("Unerwartete FIM-Verknüpfungen.")
        for item in entries:
            try:
                if category == "service_texts":
                    ref = {"category": category, "redaktion_id": item["redaktion_id"], "id": item["id"]}
                else:
                    ref = {"category": category, "id": item["fim_id"], "version": item["fim_version"]}
                ref = REF.validate_python(ref).model_dump()
                if ref not in refs:
                    refs.append(ref)
            except (KeyError, TypeError, ValidationError):
                missing = True
    return refs[:30], missing or len(refs) > 30


def compact(value, budget, depth=0):
    """Bound model context without cutting JSON or silently claiming completeness."""
    if budget[0] <= 0 or depth > 16:
        return "[gekürzt]"
    if isinstance(value, str):
        result = plain(value, min(1600, budget[0]))
        budget[0] -= len(result)
        return result
    if isinstance(value, list):
        result = []
        for item in value:
            if budget[0] <= 0:
                result.append("[gekürzt]")
                break
            budget[0] -= 20
            result.append(compact(item, budget, depth + 1))
        return result
    if isinstance(value, dict):
        return {key: compact(item, budget, depth + 1) for key, item in value.items()}
    return value


def field_structure(data):
    """Retain parent occurrences and rule references; never invent requiredness."""
    for key in ("datenfelder", "datenfeldgruppen", "children"):
        if not isinstance(data.get(key, []), list):
            raise FimError("Unerwartete FIM-Feldstruktur.")
    elements = {(e.get("namespace"), e.get("fim_id"), e.get("fim_version")): e
                for e in [*(data.get("datenfelder") or []), *(data.get("datenfeldgruppen") or [])]
                if isinstance(e, dict)}
    remaining = [60]

    def walk(children, ancestors=()):
        if not isinstance(children, list) or any(not isinstance(child, dict) for child in children):
            raise FimError("Unerwartete FIM-Feldstruktur.")
        result = []
        for child in children:
            if remaining[0] <= 0 or len(ancestors) >= 12:
                result.append({"note": "Weitere Felder/Gruppen gekürzt."})
                break
            remaining[0] -= 1
            key = (child.get("namespace"), child.get("fim_id"), child.get("fim_version"))
            element = elements.get(key, {})
            node = {"occurrence": child, "definition": {k: element[k] for k in (
                "name", "bezeichnung", "beschreibung", "definition", "datentyp", "feldart", "regeln") if k in element}}
            if key in ancestors or not element:
                node["note"] = "Element nicht aufgelöst oder zyklischer Verweis."
            elif element.get("children"):
                node["children"] = walk(element["children"], (*ancestors, key))
            result.append(node)
        return result

    return walk(data.get("children") or [])


@tool(args_schema=RecordInput)
def fim_get_record(record_ref: RecordRef) -> dict:
    """Read one public FIM record by a typed reference from search or explicit relationships, never by URL."""
    ref = REF.validate_python(record_ref).model_dump()
    data = get_json(record_path(ref))
    result = summary(data, ref["category"])
    if result["record_ref"] != ref:
        raise FimError("FIM-Antwort passt nicht zum angefragten Datensatz.")
    related, missing = related_records(data)
    details = {key: data[key] for key in ("definition", "beschreibung", "hilfetext", "kurztext", "volltext",
               "rechtsgrundlagen", "bezug", "versionshinweis", "status_gesetzt_durch", "ist_abstrakt", "regeln") if key in data}
    if ref["category"] == "schemas":
        details["field_structure"] = field_structure(data)
    result.update(details=compact(details, [18000]), related=related,
                  retrieved_at=datetime.now(timezone.utc).isoformat(),
                  coverage_note="Auszug aus FIM; keine vollständige Nachweisliste oder lokale Einreichungsanleitung. "
                                "Regelverweise sind keine ausgewerteten Bedingungen. Gekürzte Inhalte sind markiert.",
                  warnings=["Einige Beziehungen fehlen oder sind nicht versioniert."] if missing else [])
    return result
