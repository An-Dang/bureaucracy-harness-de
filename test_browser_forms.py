import base64
import hashlib
import json
import threading
import unittest
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

import browser_forms as forms
import harness
import web_chat


def interactive_pdf(field="testName"):
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    widget = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject(field),
        NameObject("/TU"): TextStringObject("Öffentliche Feldbeschreibung"),
        NameObject("/Rect"): ArrayObject([NumberObject(x) for x in (10, 10, 100, 30)]),
        NameObject("/DA"): TextStringObject("/Helv 12 Tf 0 g"),
    })
    ref = writer.add_annotation(0, widget).indirect_reference
    writer.root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([ref])})
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


class AGUIForms(unittest.TestCase):
    def test_demo_prefills_only_known_fields_and_labels_the_report(self):
        blank = interactive_pdf("txtfPersonVorname")
        catalog = {"WBA": ("https://www.arbeitsagentur.de/datei/wba.pdf", "WBA", "")}
        with patch.object(forms, "draft_research", return_value=(catalog, hashlib.sha256(blank).hexdigest())), \
             patch.object(forms, "download_pdf", return_value=blank):
            for demo in (False, True):
                cases = {}
                def turn(action, **props):
                    return forms.form_turn(cases, "test-thread", {"action": action, **props}, Mock(), Mock(),
                                           research=Mock())

                turn("start", kind="wba", trace=False, demo=demo)
                result = turn("select", forms=[], confirm=True)
                self.assertEqual(result["prefilled"], {"WBA": {"txtfPersonVorname": "Alex"}} if demo else {})
                if demo:
                    result = turn("preview", values=result["prefilled"],
                                  documents=dict.fromkeys(forms.DOCUMENTS, forms.STATUSES[0]))
                    self.assertTrue(result["report"]["demo"])
                    self.assertEqual(result["report"]["field_count"], 1)
                    self.assertIn("NICHT EINREICHEN", result["summary"])

    def test_preview_private_fields_and_fail_closed_when_catalog_changes(self):
        blank = interactive_pdf()
        catalog = {"WBA": ("https://www.arbeitsagentur.de/datei/wba.pdf", "WBA", "")}
        with web_chat.LocalServer(("127.0.0.1", 0), web_chat.ChatHandler) as server:
            server.csrf = "probe"
            port = server.server_port
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            client = HTTPConnection("127.0.0.1", port, timeout=5)
            case_id = str(uuid4())

            def post(action, *, origin=True, **props):
                body = {"threadId": case_id, "runId": str(uuid4()), "state": {}, "messages": [],
                        "tools": [], "context": [], "forwardedProps": {"action": action, **props}}
                client.request("POST", "/agent", json.dumps(body), {
                    "Origin": f"http://127.0.0.1:{port}" if origin else "https://example.com",
                    "Content-Type": "application/json", "X-Chat-Token": "probe",
                })
                response = client.getresponse()
                data = response.read().decode()
                if response.status != 200:
                    return response.status
                self.assertIn("text/event-stream", response.getheader("Content-Type"))
                events = [json.loads(line[6:]) for line in data.splitlines() if line.startswith("data: ")]
                self.assertEqual(events[0]["type"], "RUN_STARTED")
                return events

            try:
                official = Mock(return_value={})
                tool_call = {"tool_calls": [{"id": "public", "function": {
                    "name": "amtliche_quellen", "arguments": "{}",
                }}]}
                public_source = {"titel": "WBA", "url": catalog["WBA"][0], "hinweis": "öffentlich"}
                research_tool = Mock(description=web_chat.amtliche_quellen.description)
                research_tool.name = web_chat.amtliche_quellen.name
                research_tool.invoke.return_value = [public_source]
                copy = json.loads((Path(__file__).parent / "web/copy.json").read_text())["en"]
                with patch.object(forms, "draft_research", return_value=(catalog, hashlib.sha256(blank).hexdigest())), \
                     patch.object(forms, "download_pdf", return_value=blank), \
                     patch.dict(forms.TOOLS, {"wba": Mock(invoke=official)}), \
                     patch.dict(harness.os.environ, {"LANGSMITH_API_KEY": "test-key",
                                                     "LANGSMITH_AGENT_ID": "probe-assistant",
                                                     "LANGSMITH_AGENT_ENVIRONMENT": "production"}), \
                     patch.object(harness, "build_opener") as trace, \
                     patch.object(web_chat, "amtliche_quellen", research_tool), \
                     patch.object(web_chat, "public_completion", return_value={"content": json.dumps(copy)}), \
                     patch.object(web_chat, "completion", side_effect=[
                         tool_call, {"content": "Amtliche Antwort"}, {"content": "Öffentliche Hilfe"},
                     ]) as model:
                    self.assertEqual(post("start", origin=False, kind="wba", trace=False), 403)
                    start = post("start", kind="wba", trace=True)
                    self.assertEqual(start[-1]["result"]["session_id"], case_id)
                    self.assertEqual([event["stepName"] for event in start if event["type"] == "STEP_STARTED"][:3],
                                     ["main_bot", "entscheider", "formularstart"])
                    self.assertEqual(post("research", topic="forms", language="de", value="geheim")[-1]["type"], "RUN_ERROR")
                    model.assert_not_called()
                    result = post("research", topic="forms", language="de")[-1]["result"]
                    self.assertEqual(result["session_id"], case_id)
                    self.assertEqual(result["sources"][-1]["url"], public_source["url"])
                    model.reset_mock()
                    client.request("POST", "/language", json.dumps({"language": "fr", "thread_id": case_id}), {
                        "Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json",
                        "X-Chat-Token": "probe",
                    })
                    translated = client.getresponse()
                    self.assertEqual(translated.status, 200)
                    translated.read()
                    self.assertEqual(post("select", forms=[], confirm=False)[-1]["type"], "RUN_ERROR")
                    self.assertEqual(post("select", forms=[], confirm=True)[-1]["type"], "RUN_FINISHED")
                    self.assertEqual(post("help", form="WBA", field="testName", value="geheim")[-1]["type"], "RUN_ERROR")
                    model.assert_not_called()
                    self.assertEqual(post("help", form="WBA", field="testName")[-1]["type"], "RUN_FINISHED")
                    self.assertIn("Öffentliche Feldbeschreibung", str(model.call_args))
                    self.assertNotIn("geheim", str(model.call_args))
                    documents = dict.fromkeys(forms.DOCUMENTS, "Prüfen")
                    documents["Kontoauszüge"] = "Fehlt / nachreichen"
                    preview = post("preview", values={"WBA": {"testName": "Privater Testwert"}}, documents=documents)
                    self.assertIn("pdf_ausfuellen_tool", [event.get("stepName") for event in preview])
                    result = preview[-1]["result"]
                    pdf = PdfReader(BytesIO(base64.b64decode(result["pdfs"]["WBA"])))
                    self.assertEqual(pdf.get_fields()["testName"]["/V"], "Privater Testwert")
                    self.assertIn("Kontoauszüge: Fehlt / nachreichen", result["summary"])
                    self.assertNotIn("Privater Testwert", result["summary"])
                    self.assertEqual(post("finish", confirm=False)[-1]["type"], "RUN_ERROR")
                    official.assert_not_called()
                    self.assertEqual(post("finish", confirm=True)[-1]["type"], "RUN_ERROR")
                    official.return_value = catalog
                    result = post("finish", confirm=True)[-1]["result"]
                    self.assertTrue(result["export"])
                    self.assertEqual(result["session_id"], case_id)
                    self.assertIn("Offen / zu erledigen", result["summary"])
                    self.assertEqual(post("finish", confirm=True)[-1]["type"], "RUN_ERROR")
                    entries = [json.loads(call.args[0].data) for call in trace.return_value.open.call_args_list]
                    self.assertTrue(any(entry.get("outputs") == {"answer": "Öffentliche Hilfe"} for entry in entries))
                    fill = next(entry for entry in entries if entry.get("name") == "pdf_ausfuellen_tool")
                    self.assertEqual((fill["run_type"], fill["inputs"]), ("tool", {}))
                    self.assertEqual(next(entry["outputs"] for entry in entries
                                          if entry.get("dotted_order") == fill["dotted_order"] and "outputs" in entry), {})
                    starts = [entry for entry in entries if "name" in entry]
                    roots = [entry for entry in starts if "parent_run_id" not in entry]
                    self.assertGreater(len(roots), 3)
                    self.assertIn("ui-uebersetzung", {entry["name"] for entry in roots})
                    self.assertTrue(all(entry["extra"]["metadata"]["session_id"] == case_id for entry in starts))
                    self.assertTrue(all(case_id not in str(entry.get("inputs")) for entry in starts))
                    research = next(entry for entry in starts if entry["name"] == "recherche_agent"
                                    and any(child.get("parent_run_id") == entry["id"] and child["run_type"] == "llm"
                                            for child in starts))
                    self.assertTrue(any(entry["name"] == "amtliche_quellen_tool"
                                        and entry["parent_run_id"] == research["id"] for entry in starts))
                    for private in ("Privater Testwert", "Kontoauszüge", "geheim", result["summary"]):
                        self.assertNotIn(private, str(entries))
                    first_chat = case_id
                    case_id = str(uuid4())
                    self.assertEqual(post("start", kind="wba", trace=True)[-1]["result"]["session_id"], case_id)
                    second_root = json.loads(trace.return_value.open.call_args_list[len(entries)].args[0].data)
                    self.assertEqual(second_root["extra"]["metadata"]["session_id"], case_id)
                    self.assertNotEqual(case_id, first_chat)
            finally:
                client.close()
                server.shutdown()
                thread.join()
