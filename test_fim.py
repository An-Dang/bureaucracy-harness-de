import json
import threading
import unittest
from contextlib import contextmanager
from email.message import Message
from http.client import HTTPConnection
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from pydantic import ValidationError

import fim_client as fim
import fim_research as research
import web_chat


DOC = {"category": "documents", "id": "D00000146", "version": "1.1"}
SCHEMA = {"category": "schemas", "id": "S00000000159", "version": "2.1.0"}
SERVICE = {"category": "services", "id": "99107023017000"}


def document(ref=DOC, **extra):
    return {"fim_id": ref["id"], "fim_version": ref["version"], "name": "Wohngeld",
            "definition": "<p>Öffentlicher Antrag</p>", "freigabe_status": 6,
            "freigabe_status_label": "fachlich freigegeben (gold)", **extra}


def record(ref=DOC, related=None):
    return {"record_ref": ref, "title": "Wohngeld", "source_url": fim.BASE + fim.record_path(ref),
            "related": related or [], "warnings": [], "details": {"definition": "Öffentliche Information"},
            "coverage_note": "Auszug", "retrieved_at": "2026-12-04T12:00:00Z"}


def response(data, mime="application/json"):
    res = MagicMock()
    res.status = 200
    res.headers = Message()
    res.headers["Content-Type"] = mime
    res.read.return_value = json.dumps(data).encode()
    res.__enter__.return_value = res
    return res


class FimClientTests(unittest.TestCase):
    def test_search_encodes_keywords_and_paginates_latest(self):
        payload = {"items": [document()], "total_count": 11}
        with patch.object(fim, "build_opener") as opener:
            opener.return_value.open.return_value = response(payload)
            result = fim.fim_search.invoke({"query": "Wohngeld & Miete", "category": "documents", "offset": 5})
            request = opener.return_value.open.call_args.args[0]
        query = parse_qs(urlsplit(request.full_url).query)
        self.assertEqual(query, {"fts_query": ["Wohngeld & Miete"], "limit": ["5"], "offset": ["5"], "is_latest": ["true"]})
        page = result["pages"]["documents"]
        self.assertTrue(page["has_more"])
        self.assertEqual(page["items"][0]["description"], "Öffentlicher Antrag")
        self.assertEqual(page["items"][0]["record_ref"], DOC)
        self.assertIsNone(page["items"][0]["valid_until"])

    def test_empty_and_partial_search_results(self):
        with patch.object(fim, "get_json", side_effect=[fim.FimError("Ausfall"), {"items": [], "total_count": 0},
                                                       {"items": [document(SCHEMA)], "total_count": 1}]):
            result = fim.fim_search.invoke({"query": "Wohngeld"})
        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(result["pages"]["documents"]["items"], [])
        self.assertFalse(result["pages"]["schemas"]["has_more"])
        with patch.object(fim, "get_json", return_value={"items": [{}], "total_count": 1}):
            with self.assertRaises(fim.FimError):
                fim.fim_search.invoke({"query": "x", "category": "documents"})

    def test_retry_once_and_bounded_retry_after(self):
        for code in (429, 503):
            error = HTTPError("https://fimportal.de", code, "upstream", {"Retry-After": "0"}, None)
            with patch.object(fim, "build_opener") as opener, patch.object(fim.time, "sleep"):
                opener.return_value.open.side_effect = [error, response({"items": []})]
                self.assertEqual(fim.get_json("/schemas"), {"items": []})
                self.assertEqual(opener.return_value.open.call_count, 2)
        with patch.object(fim, "build_opener") as opener, patch.object(fim.time, "sleep") as sleep:
            opener.return_value.open.side_effect = HTTPError("url", 429, "private upstream text", {"Retry-After": "120"}, None)
            with self.assertRaisesRegex(fim.FimError, "ausgelastet"):
                fim.get_json("/schemas")
            sleep.assert_not_called()
            self.assertEqual(opener.return_value.open.call_count, 1)

    def test_network_and_http_failures(self):
        for error in (TimeoutError(), URLError("private text")):
            with patch.object(fim, "build_opener") as opener, patch.object(fim.time, "sleep"):
                opener.return_value.open.side_effect = error
                with self.assertRaisesRegex(fim.FimError, "nicht erreichbar"):
                    fim.get_json("/schemas")
                self.assertEqual(opener.return_value.open.call_count, 2)
        for code in (302, 404, 422):
            with patch.object(fim, "build_opener") as opener:
                opener.return_value.open.side_effect = HTTPError("url", code, "private text", {}, None)
                with self.assertRaises(fim.FimError) as caught:
                    fim.get_json("/schemas")
                self.assertNotIn("private text", str(caught.exception))
                self.assertEqual(opener.return_value.open.call_count, 1)

    def test_bad_json_mime_size_and_shape(self):
        responses = [response({}, "text/html"), response([]), response({}), response({})]
        responses[2].read.return_value = b"not json"
        responses[3].read.return_value = b"x" * (fim.MAX_BYTES + 1)
        for res in responses:
            with patch.object(fim, "build_opener") as opener:
                opener.return_value.open.return_value = res
                with self.assertRaises(fim.FimError):
                    fim.get_json("/schemas")

    def test_strict_inputs_and_no_arbitrary_url(self):
        for value in ({"query": " "}, {"query": "x", "offset": True}, {"query": "x", "offset": -1},
                      {"query": "x", "category": "unknown"}, {"query": "x", "name": "private"}):
            with self.assertRaises(ValidationError):
                fim.SearchInput.model_validate(value)
        for value in ({**DOC, "url": "http://localhost"}, {**DOC, "id": "../../foo"},
                      {**DOC, "version": "latest"}, {"category": "services", "id": "https://example.com"}):
            with self.assertRaises(ValidationError):
                fim.REF.validate_python(value)

    def test_record_version_and_explicit_links(self):
        data = document(datenschemata=[{"fim_id": SCHEMA["id"], "fim_version": SCHEMA["version"]}],
                        dokument_steckbriefe=[{"fim_id": "D123", "fim_version": None}])
        with patch.object(fim, "get_json", return_value=data) as get:
            result = fim.fim_get_record.invoke({"record_ref": DOC})
        get.assert_called_once_with("/document-profiles/D00000146/1.1")
        self.assertEqual(result["related"], [SCHEMA])
        self.assertTrue(result["warnings"])
        self.assertEqual(result["source_url"], fim.BASE + "/document-profiles/D00000146/1.1")
        with patch.object(fim, "get_json", return_value=document(fim_version="9.9")):
            with self.assertRaisesRegex(fim.FimError, "passt nicht"):
                fim.fim_get_record.invoke({"record_ref": DOC})

    def test_hierarchy_cardinality_rules_and_truncation(self):
        group = {"namespace": "baukasten", "fim_id": "G123", "fim_version": "1.0"}
        field = {"namespace": "baukasten", "fim_id": "F123", "fim_version": "1.0"}
        rule = {"namespace": "baukasten", "fim_id": "R123", "fim_version": "1.0"}
        data = document(SCHEMA, children=[{**group, "type": "Gruppe", "anzahl": "0:1"}],
                        datenfeldgruppen=[{**group, "name": "Optionale Gruppe", "regeln": [rule],
                                           "children": [{**field, "type": "Feld", "anzahl": "1:1"}]}],
                        datenfelder=[{**field, "name": "Name", "datentyp": "text"}])
        with patch.object(fim, "get_json", return_value=data):
            result = fim.fim_get_record.invoke({"record_ref": SCHEMA})
        tree = result["details"]["field_structure"][0]
        self.assertEqual(tree["occurrence"]["anzahl"], "0:1")
        self.assertEqual(tree["children"][0]["occurrence"]["anzahl"], "1:1")
        self.assertEqual(tree["definition"]["regeln"], [rule])
        self.assertNotIn("required", json.dumps(tree))
        data["datenfeldgruppen"][0]["children"] = [{**group, "anzahl": "0:1"}]
        self.assertIn("zyklischer", json.dumps(fim.field_structure(data)))
        self.assertIn("gekürzt", json.dumps(fim.compact(["x" * 4000] * 100, [200]), ensure_ascii=False))
        with self.assertRaises(fim.FimError):
            fim.field_structure({"children": [None]})


class FimGraphTests(unittest.TestCase):
    def test_selected_identity_bounded_related_records_and_citations(self):
        refs = [{"category": "documents", "id": f"D{i}", "version": "1.0"} for i in range(10)]
        root = record(SERVICE, refs)
        def lookup(args):
            return root if args["record_ref"] == SERVICE else record(args["record_ref"], [SERVICE])
        with patch.object(type(research.fim_get_record), "invoke", side_effect=lookup) as tool, \
             patch.object(research, "public_answer", return_value='{"paragraphs":[{"text":"Hinweis","source_ids":[1,2]}]}') as model:
            result = research.explain(SERVICE)
        self.assertEqual(tool.call_count, 4)
        self.assertEqual(tool.call_args_list[0].args[0]["record_ref"], SERVICE)
        self.assertEqual(result["answer"], "Hinweis [1] [2]")
        self.assertEqual(len(result["sources"]), 4)
        self.assertTrue(result["warnings"])
        self.assertIsNone(result["trace_id"])
        self.assertEqual(len(json.loads(model.call_args.args[0][1]["content"])["records"]), 4)

    def test_invalid_citations_or_model_failure_preserve_sources(self):
        replies = ['{"paragraphs":[{"text":"Unsupported","source_ids":[99]}]}',
                   '{"paragraphs":[{"text":"https://invented.example","source_ids":[1]}]}',
                   '{"paragraphs":[{"text":"Text [77]","source_ids":[1]}]}',
                   '{"paragraphs":[{"text":"Text","source_ids":[true]}]}', 'not json', ValueError("No key")]
        for reply in replies:
            with patch.object(type(research.fim_get_record), "invoke", return_value=record()), \
                 patch.object(research, "public_answer", side_effect=[reply]):
                result = research.explain(DOC)
            self.assertTrue(result["error"])
            self.assertEqual(result["answer"], "")
            self.assertEqual(result["sources"][0]["url"], record()["source_url"])

    def test_partial_enrichment_still_explains_selected_record(self):
        with patch.object(type(research.fim_get_record), "invoke", side_effect=[record(related=[SCHEMA]), fim.FimError("gone")]), \
             patch.object(research, "public_answer", return_value='{"paragraphs":[{"text":"Auszug","source_ids":[1]}]}'):
            result = research.explain(DOC)
        self.assertTrue(result["warnings"])
        self.assertEqual(len(result["sources"]), 1)
        self.assertIsNone(result["error"])

    def test_tracing_only_receives_technical_names(self):
        events = []
        @contextmanager
        def span(name):
            events.append(name)
            yield
        @contextmanager
        def session(*args):
            events.append(args)
            yield span, "trace-id"
        with patch.object(research, "trace_session", session), \
             patch.object(type(research.fim_get_record), "invoke", return_value=record()), \
             patch.object(research, "public_answer", return_value='{"paragraphs":[{"text":"Auszug","source_ids":[1]}]}'):
            result = research.explain(DOC, True)
        self.assertEqual(events, [(True, "fim-research", "fim-research"), "fim_datensatz", "fim_verknuepfungen", "fim_erklaerung"])
        self.assertEqual(result["trace_id"], "trace-id")


class FimHttpTests(unittest.TestCase):
    def test_endpoints_validation_origin_static_asset_and_model_failure(self):
        with web_chat.LocalServer(("127.0.0.1", 0), web_chat.ChatHandler) as server:
            server.csrf = "token"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                port = server.server_port
                client = HTTPConnection("127.0.0.1", port, timeout=5)
                headers = {"Origin": f"http://127.0.0.1:{port}", "X-Chat-Token": "token", "Content-Type": "application/json"}
                def post(path, body, request_headers=None):
                    client.request("POST", path, json.dumps(body), headers if request_headers is None else request_headers)
                    res = client.getresponse()
                    return res.status, json.loads(res.read())
                with patch.object(web_chat, "fim_search_records", return_value={"pages": {}, "warnings": []}) as search, \
                     patch.object(web_chat, "fim_explain", return_value={"error": "No key", "sources": []}) as explain:
                    self.assertEqual(post("/fim/search", {"query": "Wohngeld"}, {})[0], 403)
                    self.assertEqual(post("/fim/search", {"query": "Wohngeld"}, {**headers, "Origin": "https://foreign.example"})[0], 403)
                    for body in ({"query": "x", "name": "private"}, {"query": "x", "offset": True}, {"query": " "}):
                        self.assertEqual(post("/fim/search", body)[0], 400)
                    self.assertEqual(post("/fim/explain", {"record_ref": {**DOC, "url": "http://localhost"}})[0], 400)
                    self.assertEqual(post("/fim/explain", {"record_ref": DOC, "trace": "true"})[0], 400)
                    search.assert_not_called()
                    explain.assert_not_called()
                    self.assertEqual(post("/fim/search", {"query": "Wohngeld"})[0], 200)
                    search.assert_called_once_with(query="Wohngeld", category="all", offset=0)
                    self.assertEqual(post("/fim/explain", {"record_ref": DOC})[1]["error"], "No key")
                    explain.assert_called_once_with(DOC, False)
                    search.side_effect = fim.FimError("upstream failure")
                    self.assertEqual(post("/fim/search", {"query": "Wohngeld"})[0], 502)
                client.request("GET", "/fim.js")
                res = client.getresponse()
                self.assertEqual(res.status, 200)
                self.assertIn(b"/fim/explain", res.read())
                client.close()
            finally:
                server.shutdown()
                thread.join()
