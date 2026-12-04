import json
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

import web_chat


class BrowserChat(unittest.TestCase):
    def test_graph_requires_sources_and_caps_research(self):
        source = {"titel": "BA-Formular", "url": web_chat.INDEX, "hinweis": "öffentlich"}
        tool_call = {"tool_calls": [{"id": "public", "function": {
            "name": "amtliche_quellen", "arguments": "{}",
        }}]}
        with patch.object(web_chat, "completion", side_effect=[tool_call] * 3 + [{"content": "Antwort"}]) as llm, \
             patch.object(type(web_chat.amtliche_quellen), "invoke", return_value=[source]) as lookup:
            result = web_chat.research("wba", "forms")
            self.assertEqual(result["answer"], "Antwort")
            self.assertEqual(lookup.call_count, 3)
            self.assertEqual(lookup.call_args.args[0], {"verfahren": "wba"})
            self.assertEqual(llm.call_args.args[1:], (False, False))
        with patch.object(web_chat, "completion", return_value={"content": "Ungeprüft"}):
            with self.assertRaisesRegex(ValueError, "amtlicher Quellen"):
                web_chat.research("ha", "services")

    def test_local_ui_rejects_private_payload_and_foreign_origin(self):
        with web_chat.LocalServer(("127.0.0.1", 0), web_chat.ChatHandler) as server:
            server.csrf = "probe"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with patch.object(web_chat, "research", return_value={"answer": "Amtliche Antwort", "sources": []}) as lookup:
                    port = server.server_port
                    client = HTTPConnection("127.0.0.1", port, timeout=5)

                    def request(method, path, body=None, headers=None):
                        client.request(method, path, body, headers or {})
                        response = client.getresponse()
                        return response.status, response.read()

                    self.assertIn(b'content="probe"', request("GET", "/")[1])
                    self.assertEqual(request("POST", "/research", "{}")[0], 403)
                    headers = {"Origin": f"http://127.0.0.1:{port}", "X-Chat-Token": "probe",
                               "Content-Type": "application/json"}
                    user_data = json.dumps({"kind": "ha", "topic": "forms", "name": "Privater Testname"})
                    self.assertEqual(request("POST", "/research", user_data, headers)[0], 400)
                    lookup.assert_not_called()
                    result = request("POST", "/research", '{"kind":"ha","topic":"forms"}', headers)
                    self.assertEqual(result[0], 200)
                    self.assertEqual(json.loads(result[1])["answer"], "Amtliche Antwort")
                    lookup.assert_called_once_with("ha", "forms", False)
                    client.close()
            finally:
                server.shutdown()
                thread.join()
