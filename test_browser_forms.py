import base64
import hashlib
import json
import threading
import unittest
from http.client import HTTPConnection
from io import BytesIO
from unittest.mock import Mock, patch
from uuid import uuid4

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

import browser_forms as forms
import web_chat


def interactive_pdf():
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    widget = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject("testName"),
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
                with patch.object(forms, "draft_research", return_value=(catalog, hashlib.sha256(blank).hexdigest())), \
                     patch.object(forms, "download_pdf", return_value=blank), \
                     patch.dict(forms.TOOLS, {"wba": Mock(invoke=official)}), \
                     patch.object(web_chat, "completion", return_value={"content": "Öffentliche Hilfe"}) as model:
                    self.assertEqual(post("start", origin=False, kind="wba", trace=False), 403)
                    self.assertEqual(post("start", kind="wba", trace=False)[-1]["type"], "RUN_FINISHED")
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
                    self.assertIn("Offen / zu erledigen", result["summary"])
                    self.assertEqual(post("finish", confirm=True)[-1]["type"], "RUN_ERROR")
            finally:
                client.close()
                server.shutdown()
                thread.join()
