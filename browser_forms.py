import base64
import hashlib
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from harness import TOOLS, download_pdf, draft_research, trace_session
from pdf_tools import pdf_ausfuellen, pdf_lesen

DOCUMENTS = ("Kontoauszüge", "Gehaltsnachweise", "Miet- oder Heizkostennachweis",
             "Vermögensnachweis", "Weitere Unterlagen laut Jobcenter")
STATUSES = ("Prüfen", "Fehlt / nachreichen", "Für Einreichung vorgesehen", "Bereits eingereicht",
            "Nicht zutreffend")
MAX_PDFS = 24 * 1024 * 1024
SESSION_SECONDS = 30 * 60
DEMO_FIELDS = {"txtfPersonVorname": "Alex", "txtfPersonNachname": "Testperson",
               "txtfPersonStr": "Musterweg", "txtfPersonHausNr": "1",
               "txtfPersonPlz": "20095", "txtfPersonOrt": "Hamburg"}
LANGUAGES = {"de": "Deutsch", "en": "English", "fr": "français", "es": "español",
             "tr": "Türkçe", "ar": "العربية", "uk": "українська"}


@dataclass(frozen=True)
class Case:
    kind: str
    tracing: bool
    expires: float
    forms: dict
    originals: dict
    demo: bool = False
    selected: tuple = ()
    fields: dict = field(default_factory=dict)
    draft: dict = field(default_factory=dict)
    summary: str = ""
    report: dict = field(default_factory=dict)
    phase: str = "select"


class Turn(TypedDict, total=False):
    action: str
    route: str
    result: dict
    case: Case | None


def links(case):
    return [{"id": key, "title": title, "url": url} for key, (url, title, _) in case.forms.items()]


def payload_pdfs(documents):
    return {key: base64.b64encode(pdf).decode("ascii") for key, pdf in documents.items()}


def expect(props, keys):
    if set(props) != set(keys):
        raise ValueError("Unzulässige Eingaben für diesen Schritt.")


def current_originals(forms):
    originals = {}
    size = 0
    for key, (url, _, _) in forms.items():
        pdf = download_pdf(url)
        size += len(pdf)
        if size > MAX_PDFS:
            raise ValueError("Amtliche PDFs überschreiten das lokale Größenlimit.")
        originals[key] = pdf
    return originals


def start(case, props, step):
    if "demo" in props:
        expect(props, ("action", "kind", "trace", "demo"))
    else:
        expect(props, ("action", "kind", "trace"))
    kind = props["kind"]
    if (case is not None or not isinstance(kind, str) or kind not in TOOLS
            or type(props["trace"]) is not bool or type(props.get("demo", False)) is not bool):
        raise ValueError("Bitte einen neuen Dialog mit gültigem Verfahren starten.")
    with step("draft_recherche_agent"):
        forms, digest = draft_research(kind, step)
        with step("amtliche_pdf_downloads", run_type="tool"):
            originals = current_originals(forms)
    if hashlib.sha256(originals[kind.upper()]).hexdigest() != digest:
        raise ValueError("Formularstand änderte sich. Dialog neu starten.")
    case = Case(kind, props["trace"], time.monotonic() + SESSION_SECONDS, forms, originals, props.get("demo", False))
    return case, {"phase": case.phase, "forms": links(case), "main": kind.upper(), "demo": case.demo,
                  "answer": "Die amtlichen Formulare sind geladen. Wähle die nötigen Anlagen. "
                            "Wenn du fortfährst, bleiben alle Formularwerte nur auf diesem Rechner."}


def select(case, props, step):
    expect(props, ("action", "forms", "confirm"))
    if case.phase != "select" or props["confirm"] is not True:
        raise ValueError("Lokale Dateneingabe wurde nicht bestätigt.")
    choice = props["forms"]
    if (not isinstance(choice, list) or not all(isinstance(key, str) and key in case.forms for key in choice)
            or len(set(choice)) != len(choice)):
        raise ValueError("Ungültige Formularauswahl.")
    selected = (case.kind.upper(), *[key for key in choice if key != case.kind.upper()])
    fields = {}
    for key in selected:
        with step("pdf_lesen_tool"):
            fields[key] = pdf_lesen.invoke({"data": case.originals[key]})
    case = replace(case, selected=selected, fields=fields, phase="edit")
    main = case.kind.upper()
    prefilled = {key: value for key, value in DEMO_FIELDS.items() if key in fields[main]["fields"]} if case.demo else {}
    return case, {"phase": case.phase, "fields": {key: fields[key]["fields"] for key in selected},
                  "prefilled": {main: prefilled} if prefilled else {},
                  "documents": DOCUMENTS, "statuses": STATUSES,
                  "answer": "Trage bekannte Textwerte ein und markiere den Stand deiner Nachweise. "
                            "Lasse unbekannte Angaben leer. Die Dateien selbst werden nicht hochgeladen."}


def preview(case, props, step):
    expect(props, ("action", "values", "documents"))
    if case.phase != "edit":
        raise ValueError("Die Eingabephase wurde nicht freigegeben.")
    values, docs = props["values"], props["documents"]
    if (not isinstance(values, dict) or set(values) != set(case.selected)
            or not isinstance(docs, dict) or set(docs) != set(DOCUMENTS)
            or any(not isinstance(status, str) or status not in STATUSES for status in docs.values())):
        raise ValueError("Formularwerte oder Nachweisstatus sind ungültig.")
    draft = {}
    filled = 0
    for key in case.selected:
        info, entries = case.fields[key], values[key]
        if (not isinstance(entries, dict) or not entries.keys() <= info["fields"].keys()
                or any(not isinstance(value, str) or not (0 < len(value) <= 160)
                       or not value.isprintable() for value in entries.values())):
            raise ValueError("Nur bekannte Textfelder mit höchstens 160 druckbaren Zeichen sind erlaubt.")
        if entries:
            with step("pdf_ausfuellen_tool"):
                draft[key] = pdf_ausfuellen.invoke({"data": case.originals[key], "werte": entries})
            filled += len(entries)
        else:
            draft[key] = case.originals[key]
        with step("format_agent"):
            with step("pdf_lesen_tool"):
                updated = pdf_lesen.invoke({"data": draft[key]})
            if updated["page_sizes"] != info["page_sizes"]:
                raise ValueError("PDF-Format stimmt nicht mit dem amtlichen Original überein.")
    if not filled:
        raise ValueError("Für einen ausgefüllten Entwurf muss mindestens ein Textfeld eingetragen werden.")
    if sum(map(len, draft.values())) > MAX_PDFS:
        raise ValueError("Entwürfe überschreiten das lokale Größenlimit.")
    with step("unterlagen_todo_agent"):
        todo = ["Ausgelassene und nicht unterstützte Felder (z. B. Auswahlfelder) im PDF prüfen.",
                "Erforderliche Unterschriften außerhalb des Chats leisten und prüfen.",
                "Bescheid, Einreichfrist und offiziellen Einreichungskanal prüfen."]
        open_documents = [name for name, status in docs.items() if status in STATUSES[:3]]
        todo.extend(f"{name}: {docs[name]}" for name in open_documents)
        summary = "\n".join([
            ("TEST / NICHT EINREICHEN\n" if case.demo else "") +
            f"Antragsentwurf vom {date.today()} – nicht unterschrieben oder eingereicht",
            f"{len(draft)} PDF-Datei(en), {filled} Textfeld(er) eingetragen. Keine Vollständigkeitsprüfung.",
            "", "Nachweisstatus (eigene Angaben):",
            *[f"- {name}: {status}" for name, status in docs.items()],
            "", "Offen / zu erledigen:", *[f"- {item}" for item in todo],
        ])
    report = {"documents": docs, "pdf_count": len(draft), "field_count": filled,
              "date": date.today().isoformat(), "demo": case.demo}
    case = replace(case, draft=draft, summary=summary, report=report, phase="review")
    return case, {"phase": case.phase, "summary": summary, "report": report, "pdfs": payload_pdfs(draft),
                  "answer": "Öffne die PDF-Vorschauen und prüfe sie selbst. Ohne deine Freigabe gibt es kein Abschlusspaket."}


def finish(case, props, step):
    expect(props, ("action", "confirm"))
    if case.phase != "review" or props["confirm"] is not True:
        raise ValueError("PDF-Vorschau und Nachweisstatus müssen bestätigt werden.")
    with step("ba_formularstand_pruefen_tool", inputs={"verfahren": case.kind}) as outputs:
        current = TOOLS[case.kind].invoke({})
        outputs["formulare"] = current
        if current != case.forms:
            raise ValueError("BA-Katalog geändert. Nicht freigegeben; bitte neu starten.")
        originals = current_originals(current)
        if any(originals[key] != case.originals[key] for key in case.selected):
            raise ValueError("Amtliches PDF geändert. Nicht freigegeben; bitte neu starten.")
    return None, {"phase": "done", "summary": case.summary, "report": case.report, "export": True,
                  "answer": "Lokaler Arbeitsentwurf freigegeben. Die Zusammenfassung und To-do-Liste stehen "
                            "zum Download bereit. Es wurde nichts eingereicht."}


def revise(case, props, _step):
    expect(props, ("action",))
    if case.phase != "review":
        raise ValueError("Es gibt keine Vorschau zur Korrektur.")
    return replace(case, draft={}, summary="", report={}, phase="edit"), {
        "phase": "edit", "answer": "Du kannst die Eingaben korrigieren und eine neue Vorschau erstellen.",
    }


def cancel(_case, props, _step):
    expect(props, ("action",))
    return None, {"phase": "done", "answer": "Dialog abgebrochen. Nichts wurde freigegeben oder eingereicht."}


def explain_field(state: Turn, runtime: Runtime[dict]):
    case = state["case"]
    context = runtime.context
    props = context["props"]
    language = props.get("language", "de")
    expect(props, ("action", "form", "field", "language") if "language" in props else ("action", "form", "field"))
    form, key = props["form"], props["field"]
    if (case.phase != "edit" or not isinstance(form, str) or form not in case.selected
            or not isinstance(key, str) or key not in case.fields[form]["fields"]
            or not isinstance(language, str) or language not in LANGUAGES):
        raise ValueError("Für dieses Feld gibt es keine öffentliche Ausfüllhilfe.")
    with context["step"]("openrouter_feldhilfe"):
        answer = context["explain"](case.forms[form][1], case.fields[form]["fields"][key], language,
                                    span=context["span"])
    return {"case": case, "result": {"phase": case.phase, "answer": answer}}


def research_forms(state: Turn, runtime: Runtime[dict]):
    case = state["case"]
    context = runtime.context
    props = context["props"]
    expect(props, ("action", "topic", "language"))
    with context["step"]("recherche_agent"):
        result = context["research"](case.kind, props["topic"], props["language"], context["span"])
    return {"case": case, "result": result}


ACTIONS = {
    "start": ("formularstart", start), "select": ("human_dateneingabe", select),
    "preview": ("ausfuell_agent", preview), "finish": ("human_schlussfreigabe", finish),
    "revise": ("human_korrektur", revise), "cancel": ("human_abbruch", cancel),
}


def turn_node(name, fn):
    def run(state: Turn, runtime: Runtime[dict]):
        context = runtime.context
        with context["step"](name):
            case, result = fn(state["case"], context["props"], context["step"])
        return {"case": case, "result": result}
    return run


builder = StateGraph(Turn, context_schema=dict)
for action, (node, fn) in ACTIONS.items():
    builder.add_node(node, turn_node(node, fn))
    builder.add_edge(node, END)
builder.add_node("feldhilfe", explain_field)
builder.add_edge("feldhilfe", END)
builder.add_node("recherche_agent", research_forms)
builder.add_edge("recherche_agent", END)
ROUTES = {**{action: node for action, (node, _) in ACTIONS.items()},
          "help": "feldhilfe", "research": "recherche_agent"}


def main_bot(_state: Turn, runtime: Runtime[dict]):
    action = runtime.context["props"]["action"]
    with runtime.context["step"]("main_bot"):
        return {"action": action}


def decide(state: Turn, runtime: Runtime[dict]):
    action = state["action"]
    with runtime.context["step"]("entscheider", inputs={"action": action}) as outputs:
        if state["case"] is None and action not in ("start", "cancel"):
            raise ValueError("Dieser Dialog ist abgelaufen. Einen neuen Dialog starten.")
        route = ROUTES[action]
        outputs["route"] = route
        return {"route": route}


builder.add_node("main_bot", main_bot)
builder.add_node("entscheider", decide)
builder.add_edge(START, "main_bot")
builder.add_edge("main_bot", "entscheider")
builder.add_conditional_edges("entscheider", lambda state: state["route"], list(ROUTES.values()))
graph = builder.compile()


def expire_cases(cases):
    for key in list(cases):
        if cases[key].expires <= time.monotonic():
            del cases[key]


def form_turn(cases, thread_id, props, notify, explain, *, research):
    if not isinstance(props, dict) or not isinstance(props.get("action"), str) or props["action"] not in ROUTES:
        raise ValueError("Unbekannter Formularschritt.")
    expire_cases(cases)
    action = props["action"]
    case = cases.get(thread_id)
    if action == "start" and case is None and len(cases) >= 4:
        raise ValueError("Zu viele offene Dialoge. Einen Dialog beenden oder nach Ablauf erneut versuchen.")
    tracing = case.tracing if case else action == "start" and props.get("trace") is True
    with tracing_context(enabled=False), trace_session(
            tracing, "ag-ui", "formular-chat", inputs={"action": action}, session_id=thread_id) as (span, _):
        @contextmanager
        def step(name, **kwargs):
            notify(name, True)
            with span(name, **kwargs) as outputs:
                yield outputs
            notify(name, False)

        updated = graph.invoke({"case": case},
                               context={"props": props, "step": step, "span": span, "explain": explain,
                                        "research": research})
    if updated["case"] is None:
        cases.pop(thread_id, None)
    else:
        cases[thread_id] = replace(updated["case"], expires=time.monotonic() + SESSION_SECONDS)
    return {**updated["result"], "session_id": thread_id}
