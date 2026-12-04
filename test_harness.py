import tempfile
import unittest
import json
from datetime import date
from io import BytesIO
from pathlib import Path
from subprocess import CompletedProcess, run
from unittest.mock import Mock, patch

from pypdf import PdfWriter

import harness
import openrouter_client
from pdf_tools import pdf_ausfuellen, pdf_lesen


def sample_pdf(name, width=200):
    writer = PdfWriter()
    writer.add_blank_page(width, 200)
    if name:
        writer.add_metadata({"/Title": name})
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


class LocalFlow(unittest.TestCase):
    def test_openrouter_cli_uses_configured_model_only_after_consent(self):
        forms = {"WBA": ("url", "Weiterbewilligungsantrag", "öffentlicher Hinweis")}
        with patch.dict(harness.os.environ, {"OPENROUTER_MODEL": "provider/configured",
                                             "OPENROUTER_API_KEY": "test-key",
                                             "LANGSMITH_API_KEY": "test-trace"}), \
             patch.object(harness, "yes", side_effect=[False, True]), \
             patch.object(openrouter_client, "build_opener") as opener:
            harness.openrouter_help(forms, "Hamburg nur für Hauptantrag", "wba")
            opener.assert_not_called()
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b'{"choices":[{"message":{"content":"Oeffentlicher Hinweis"}}]}'
            harness.openrouter_help(forms, "Hamburg nur für Hauptantrag", "wba")
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, openrouter_client.ENDPOINT)
            self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], "provider/configured")
            self.assertEqual(payload["provider"]["data_collection"], "deny")
            content = json.loads(payload["messages"][-1]["content"])
            self.assertEqual(content["hamburg_hinweise_nur_hauptantrag"], "")
            self.assertNotIn(b"test-trace", request.data)

    @unittest.skipUnless(Path("/usr/bin/osascript").exists(), "macOS Terminal-Starter")
    def test_claude_starter_rejects_non_options(self):
        project = Path(__file__).resolve().parent
        result = run(["/usr/bin/osascript", project / ".claude/skills/antrag/start.applescript",
                      project, "wba", "--testlauf", "--unbekannt"], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unbekannte Antragsoption", result.stderr)

    def test_trace_smoke_in_project_folder(self):
        forms = {"WBA": ("url", "Weiterbewilligungsantrag", "")}
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(harness, "__file__", str(Path(tmp) / "harness.py")), \
             patch.object(Path, "home", side_effect=AssertionError("Produktivordner verwendet")), \
             patch.dict(harness.os.environ, {"LANGSMITH_API_KEY": "test-key",
                                             "LANGSMITH_ENDPOINT": "https://eu.api.smith.langchain.com",
                                             "LANGSMITH_AGENT_ID": "probe-assistant",
                                             "LANGSMITH_AGENT_ENVIRONMENT": "production"}), \
             patch.dict(harness.TOOLS, {"wba": Mock(invoke=Mock(return_value=forms))}), \
             patch.object(harness, "hamburg", return_value="öffentlich"), \
             patch.object(harness, "fetch", return_value=sample_pdf("")), \
             patch("builtins.input", side_effect=lambda p: "PrivaterTestname" if p.startswith("Optionaler") else ""), \
             patch.object(harness, "yes", side_effect=[True, True, False]), \
             patch.object(harness, "build_opener") as opener:
            (Path(tmp) / "testlauf").mkdir()
            self.assertFalse(harness.run("wba", trace=True, testlauf=True))
            self.assertTrue(list((Path(tmp) / "testlauf/Anträge").rglob("*-Arbeitskopie.pdf")))
            requests = [call.args[0] for call in opener.return_value.open.call_args_list]
            entries = [json.loads(r.data) for r in requests if r.method == "POST"]
            root = entries[0]
            sources = next(e for e in entries if e["name"] == "draft_recherche_agent")
            lookups = [e for e in entries if e["name"] == "ba_formular_tool"]
            event = next(e for e in entries if e["name"] == "human_pdf_bearbeitung")
            request = requests[0]
            self.assertEqual(request.full_url, "https://eu.api.smith.langchain.com/runs")
            self.assertEqual(root["id"], root["trace_id"])
            self.assertEqual(sources["parent_run_id"], root["id"])
            self.assertEqual(event["parent_run_id"], root["id"])
            self.assertTrue(event["dotted_order"].startswith(root["dotted_order"] + "."))
            self.assertEqual(len(lookups), 2)
            self.assertTrue(all(entry["parent_run_id"] == sources["id"] for entry in lookups))
            self.assertEqual(lookups[0]["run_type"], "tool")
            self.assertEqual(lookups[0]["inputs"], {"verfahren": "wba", "versuch": 1})
            updates = {r.full_url.rsplit("/", 1)[-1]: json.loads(r.data)
                       for r in requests if r.method == "PATCH"}
            self.assertEqual(set(updates), {e["id"] for e in entries})
            self.assertEqual(updates[lookups[-1]["id"]]["outputs"]["formulare"]["WBA"], list(forms["WBA"]))
            for entry in entries:
                self.assertEqual(updates[entry["id"]].get("parent_run_id"), entry.get("parent_run_id"))
            self.assertEqual(requests[-1].full_url, request.full_url + "/" + root["id"])
            self.assertNotIn("session_name", event)
            for entry in (root, sources, event):
                self.assertEqual(entry["address"], "lrn:agents/probe-assistant/environments/production")
            self.assertIn("testlauf", event["tags"])
            self.assertEqual(event["inputs"], {})
            self.assertFalse(any(b"PrivaterTestname" in r.data for r in requests))

    def test_claude_consent_and_separate_billing(self):
        forms = {"HA": ("url", "Hauptantrag", "öffentlicher Hinweis")}
        with patch.dict(harness.os.environ, {"ANTHROPIC_API_KEY": "test-key",
                                             "LANGSMITH_API_KEY": "test-trace"}), \
             patch.object(harness, "yes") as consent, patch("subprocess.run") as cli:
            consent.return_value = False
            harness.claude_help("api", forms, "Info")
            cli.assert_not_called()
            consent.return_value = True
            cli.return_value = CompletedProcess([], 0, '{"loggedIn":true,"authMethod":"console"}')
            with self.assertRaisesRegex(ValueError, "Abo-Login"):
                harness.claude_help("abo", forms, "Info")
            self.assertEqual(cli.call_count, 1)
            reply = CompletedProcess([], 0, "Ausfüllhilfe")
            cli.side_effect = [CompletedProcess([], 0, '{"loggedIn":true,"authMethod":"claude.ai"}'),
                               reply, reply]
            harness.claude_help("abo", forms, "Info")
            abo = cli.call_args
            self.assertNotIn("ANTHROPIC_API_KEY", abo.kwargs["env"])
            self.assertNotIn("--bare", abo.args[0])
            harness.claude_help("api", forms, "Info")
            api = cli.call_args
            self.assertIn("--bare", api.args[0])
            self.assertEqual(api.kwargs["env"]["ANTHROPIC_API_KEY"], "test-key")
            self.assertNotIn("LANGSMITH_API_KEY", api.kwargs["env"])
            self.assertIn("öffentlicher Hinweis", api.kwargs["input"])

    def test_review_gates(self):
        blank, filled = sample_pdf(""), sample_pdf("local-only")
        for scenario in ("decline", "unchanged", "wrong-format", "unsigned",
                         "new-main", "new-version", "new-annex", "approved"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as home:
                turns = []

                def answer(prompt):
                    turns.append(prompt)
                    if "Persönliche" in prompt:
                        return scenario != "decline"
                    if scenario == "unsigned" and "Unterschriften" in prompt:
                        return False
                    if "ausfüllen" in prompt and scenario != "unchanged":
                        for path in Path(home).rglob("*-Arbeitskopie.pdf"):
                            path.write_bytes(sample_pdf("wrong format", 250) if scenario == "wrong-format" else filled)
                    return True

                reads = 0

                def fetch(url, mime):
                    nonlocal reads
                    if url == harness.INDEX:
                        reads += 1
                        annex = ('<a href="/datei/ki.pdf"><strong>Anlage Kind (KI)</strong></a>'
                                 if scenario == "new-annex" and reads > 2 else "")
                        return (f'<a href="/datei/ha.pdf"><strong>Hauptantrag Bürgergeld</strong></a>'
                                f'<a href="/datei/wba.pdf"><strong>Weiterbewilligungsantrag</strong></a>'
                                f'<h2 id="grundsicherungsgeld-weitere-anlagen">Anlagen</h2>'
                                f'<a href="/datei/vm.pdf"><strong>Anlage Vermögen (VM)</strong></a>'
                                f'{annex}').encode()
                    if url.endswith("/vm.pdf") and reads > 2 and scenario == "new-version":
                        return filled
                    if url.endswith("/ha.pdf") and reads > 2 and scenario == "new-main":
                        return filled
                    return blank

                with patch.object(Path, "home", return_value=Path(home)), \
                     patch("builtins.input", side_effect=lambda p: (
                         "Muster" if p.startswith("Optionaler") else
                         "Mietvertrag.pdf; Gehaltsnachweis.pdf" if p.startswith("Fehlt") else
                         "Bescheid.pdf" if p.startswith("Bereits") else
                         "Kontoauszug.pdf" if p.startswith("Für die nächste") else "")), \
                     patch.object(harness, "yes", side_effect=answer), \
                     patch.object(harness, "hamburg", return_value="Unterlagen"), \
                     patch.object(harness, "fetch", side_effect=fetch):
                    if scenario in ("new-main", "new-version", "new-annex"):
                        with self.assertRaisesRegex(ValueError, "Formularstand"):
                            harness.run("ha" if scenario == "new-main" else "wba")
                    elif scenario == "approved":
                        for _ in range(2):
                            self.assertTrue(harness.run("wba"))
                        root = Path(home) / "Anträge"
                        cases = list((root / "Weiterbewilligungsanträge").glob(f"{date.today()}-*"))
                        self.assertEqual(len(cases), 2)
                        for case in cases:
                            todo = (case / "Unterlagen-Checkliste.txt").read_text(encoding="utf-8")
                            self.assertIn("Fehlt / nachzureichen:\n- Mietvertrag.pdf\n- Gehaltsnachweis.pdf", todo)
                            self.assertIn("Einreichung vorgesehen:\n- Kontoauszug.pdf", todo)
                            self.assertIn("Bereits eingereicht (eigene Angabe):\n- Bescheid.pdf", todo)
                            drafts = list(case.glob(f"{date.today()}-*-Muster-geprüfter-Entwurf.pdf"))
                            self.assertEqual(len(drafts), 2)
                            self.assertTrue(all(p.read_bytes() == filled for p in drafts))
                            self.assertIn("Keine bestätigte Einreichfrist", (case / "Fristerinnerung.txt").read_text())
                        archived = list((root / "Originalformulare").glob("*.pdf"))
                        self.assertEqual(len(archived), 2)
                        self.assertTrue(all(p.read_bytes() == blank for p in archived))
                    else:
                        self.assertFalse(harness.run("ha"))
                self.assertEqual(bool(list(Path(home).rglob("*.eml"))), scenario == "approved")
                self.assertEqual(bool(list(Path(home).rglob("*geprüfter*"))), scenario == "approved")
                if scenario in ("unchanged", "wrong-format", "unsigned"):
                    self.assertEqual(sum("Arbeitskopie korrigieren" in x for x in turns), 3)
                if scenario == "decline":
                    self.assertFalse(list(Path(home).iterdir()))

    def test_draft_stops_after_three_unstable_reads(self):
        forms = {"WBA": ("url", "Weiterbewilligungsantrag", "")}
        with patch.object(type(harness.TOOLS["wba"]), "invoke", return_value=forms), \
             patch.object(harness, "download_pdf", side_effect=[b"one", b"two", b"three"]) as download:
            with self.assertRaisesRegex(ValueError, "Nach drei Suchrunden"):
                harness.draft_research("wba", harness.no_span)
            self.assertEqual(download.call_count, 3)

    def test_wba_can_be_filled_without_signing_or_overwriting_the_original(self):
        fixture = Path(__file__).parent / "testlauf" / "WBA-BA-Original.pdf"
        if not fixture.exists():
            self.skipTest("Lokaler amtlicher WBA-Testdownload fehlt")
        blank = fixture.read_bytes()
        info = pdf_lesen.invoke({"data": blank})
        filled = pdf_ausfuellen.invoke({"data": blank, "werte": {"txtfPersonVorname": "Muster"}})
        self.assertNotEqual(blank, filled)
        self.assertEqual(pdf_lesen.invoke({"data": filled})["pages"], info["pages"])
        self.assertFalse(info["has_signature"])
        self.assertEqual(fixture.read_bytes(), blank)
