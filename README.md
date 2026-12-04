# Hamburger SGB-II-Antragsassistent

**Browser-Chat mit OpenRouter:** `OPENROUTER_API_KEY=` in der ignorierten
`.env` ausfüllen und im Projektstamm starten:

```bash
uv run --env-file .env web_chat.py
```

Dann [127.0.0.1:8765](http://127.0.0.1:8765) öffnen. Die bisherige BA-/Hamburg-Recherche
akzeptiert nur Fragen zur Auswahl, keinen Freitext oder Dateiupload. Ein
LangGraph-Tool liest live den BA-Formularkatalog und die
amtlichen Angebotsseiten von BA und Hamburg. Pro Frage sind höchstens drei
Toolaufrufe möglich. Optional wählt `OPENROUTER_MODEL` ein anderes
Tool-fähiges Modell; die Standard-ID ist `openai/gpt-5.4-mini`.

**Allgemeine Formularrecherche mit FIM:** Im Abschnitt „Behördenformulare
recherchieren“ einen öffentlichen Suchbegriff wie `Wohngeld` eingeben. Die
[FIM-API](https://fimportal.de/docs) liefert Leistungen, Dokumentsteckbriefe und
Datenschemata auch außerhalb von HA/WBA. Pro Kategorie erscheinen fünf Treffer
mit weiterer Seitennavigation. Einen konkreten Treffer über „Mit OpenRouter
erklären“ auswählen: Ein eigener LangGraph lädt den Datensatz und höchstens drei
explizit verknüpfte Einträge und erstellt eine Erklärung mit nummerierten Quellen.
Die abgerufenen Details und Quellen bleiben auch bei fehlgeschlagener Erklärung
sichtbar. Feldgruppen, Häufigkeiten und Regelverweise werden als Auszug erhalten;
Regelbedingungen werden nicht ausgewertet. Versionsstand und Freigabestatus sind
getrennte Angaben. FIM-Metadaten oder PDF-Exporte von Leistungsbeschreibungen sind
nicht automatisch ausfüllbare Behördenanträge. Die BA-PDF-Vorbereitung bleibt
unverändert; FIM liefert hier keine lokale Zuständigkeit oder Einreichungsroute.

Die FIM-Suche benötigt **keinen API-Key**. Nur für die Erklärung wird der oben
genannte OpenRouter-Zugang benötigt. Ohne `.env` lässt sich die Suche so starten:

```bash
uv sync --python 3.13
uv run web_chat.py
```

Suchbegriffe gehen an FIM; bitte keine persönlichen Angaben eingeben. Beim
Erklären gehen ausschließlich die ausgewählten öffentlichen Datensätze an
OpenRouter, keine Eingaben aus dem getrennten Formulardialog. Das eigene
FIM-Tracing-Kontrollkästchen aktiviert optional die vorhandene LangSmith-
Konfiguration; Traces enthalten nur technische Namen und Zeiten, keine
Suchbegriffe oder Quelleninhalte. Bei fehlgeschlagener Erklärung oder
Seitennavigation bleiben vorhandene Ergebnisse sichtbar; einzelne ausgefallene
Suchkategorien werden angezeigt. HTTP-Anfragen
haben ein Zeitlimit und höchstens eine Wiederholung bei temporären Fehlern.

Die wiederverwendbaren LangChain-Tools stehen in `fim_client.py`:

```python
from fim_client import fim_search, fim_get_record

result = fim_search.invoke({"query": "Wohngeld", "category": "documents", "offset": 0})
items = result["pages"]["documents"]["items"]
if items:
    record = fim_get_record.invoke({"record_ref": items[0]["record_ref"]})
    print(record["title"], record["source_url"])
```

`fim_research.search(...)` und `fim_research.explain(record_ref, trace=False)`
unterdrücken automatische Inhaltstraces und kapseln die Browser-Abläufe. Die
lokalen Endpunkte `POST /fim/search` (`query`, optional `category`, `offset`) und
`POST /fim/explain` (`record_ref`, optional `trace`) benötigen denselben lokalen
Origin und `X-Chat-Token` wie die bestehende UI. Datensatzreferenzen enthalten
Kategorie und Kennung, bei Dokumenten/Schemata zusätzlich die konkrete Version;
beliebige URLs werden nicht akzeptiert. Die Suche liefert `pages` und `warnings`,
die Erklärung `answer`, `sources`, `records`, `warnings`, `error` und `trace_id`.
Ein Modellfehler lässt die geladenen Quellen im Ergebnis erhalten.

Offline-Regression einschließlich FIM: `uv run python -m unittest -q`.
Für die Live-Demo `Wohngeld` suchen, einen Dokumentsteckbrief oder ein Datenschema
auswählen, Erklärung und Quellen öffnen. Die FIM-Abdeckung und Fassungen können
sich ändern; fehlende Treffer bedeuten nicht, dass kein Antrag existiert.

Die CLI nutzt denselben OpenRouter-Zugang und das Modell aus `.env` mit:

```bash
uv run --env-file .env harness.py wba --testlauf --openrouter --trace
```

`--openrouter` und `--claude` sind Alternativen. Ohne Modelloption läuft die
CLI ohne Modell. `--trace` nutzt die vorhandene LangSmith-Konfiguration
unabhängig vom Modell und fragt vor dem Senden nach.

**Formulare im Chat ausfüllen:** Tippe zum Beispiel „Ich möchte verlängern“
oder wähle eine Chat-Antwort. Der AG-UI-Dialog erklärt die öffentlichen
Formularoptionen, fragt nacheinander nach Angaben und erfasst Nachweisstatus.
Testmodus füllt bekannte Basisfelder mit erfundenen Daten vor und markiert
die Downloads. In **Einstellungen** lässt sich die Antwortsprache ändern.
Deutsch und Englisch funktionieren lokal; weitere angebotene Sprachen
übersetzen ausschließlich öffentliche UI-Texte mit OpenRouter.
Optionale Feldhilfe erhält nur die amtliche Feldbezeichnung. Persönliche
Angaben und PDFs gehen nicht an OpenRouter oder LangSmith.
Der lokale Formularserver verwirft inaktive Dialoge nach 30 Minuten; es gibt
keine automatische Wiederherstellung. Unbekannte Werte leer lassen.

Vor der Freigabe jede PDF-Vorschau prüfen. Ändert sich die amtliche Fassung,
stoppt der Export. Jeder Abschluss bietet eine lokale Zusammenfassung und
To-do-Liste für Nachweise wie Kontoauszüge und Gehaltsnachweise. Nicht
unterstützte Felder, Unterschriften und Einreichung bleiben manuell; die
exportierten Arbeitsentwürfe sind keine freigegebenen Behördenanträge.
Nachweise werden nur als Status erfasst, nie hochgeladen oder versendet.

LangSmith ist im Browser vor dem Start unter **Einstellungen** aktivierbar.
Die dort angezeigte Session-ID gilt für den ganzen Chat. Recherche,
Feldhilfe, Online-Übersetzung und Formularschritte erscheinen unter derselben
LangSmith-Session; die einzelnen Turns bleiben darin als Traces sichtbar.
Ein neuer Chat bekommt eine neue ID. Für die Terminal-CLI gilt weiterhin `--trace`.

Im Chat-Graph nimmt `main_bot` den ausgewählten Schritt entgegen.
`entscheider` leitet ihn an die amtliche Recherche, Feldhilfe oder den lokalen
Formularschritt weiter. In der Recherche entscheidet ein eigener Knoten,
ob das amtliche Tool erneut aufgerufen oder die Antwort zurückgegeben wird.

`uv run harness.py ha` startet den Hauptantrag, `uv run harness.py wba` die
Weiterbewilligung. Benötigt Python ab 3.11, uv, Internet für die öffentlichen
Quellen und einen lokalen PDF-Reader, der Formularfelder speichern kann.

Der LangGraph-Mainbot ruft getrennte Agenten und LangChain-Tools auf. Die
Draft-Recherche benötigt zwei aufeinanderfolgende identische BA-Stände und
bricht nach insgesamt drei Suchrunden ab. Der PDF-Agent liest Felder lokal;
der Ausfüllagent kann bestätigte Basis-Textfelder lokal eintragen. Übrige
Angaben und Unterschriften im PDF-Reader bearbeiten. Separate Agenten prüfen
PDF-Lesbarkeit, Seitenzahl und Seitengröße, melden befüllte digitale Signaturfelder und
erstellen `Fristerinnerung.txt` aus dem Erstellungsdatum und den freiwillig
eingegebenen Bescheid-Daten. Sichtbare Unterschriften müssen von Hand geprüft
werden; eine technische Signaturprüfung ersetzt diese Bestätigung nicht.
Ohne bestätigte Einreichfrist wird keine erfunden.

**Direkt in Claude Code (macOS):** `claude` im Projektordner starten und im
Chat `/antrag wba --testlauf --trace` eingeben. Für den echten Hauptantrag
`/antrag ha` verwenden. Der Projekt-Skill öffnet Terminal.app für den privaten
Dialog; macOS kann beim ersten Start um Erlaubnis zur Terminal-Steuerung bitten.
Claude Code erklärt öffentliche Formularbegriffe im Chat, ohne einen zweiten
Modell-Login zu benötigen. Persönliche Angaben und Freigaben bleiben außerhalb
des Chats. `--trace` nutzt die vorhandene `.env` und fragt im Terminal nach
Zustimmung. Ohne macOS-Terminal steht die normale CLI zur Verfügung.

Für einen [Probelauf mit LangSmith](testlauf/README.md) `--testlauf --trace`
verwenden. Testakten liegen separat; Test-Traces tragen den Tag `testlauf`.

Die CLI lädt das aktuell im [BA-Download-Center](https://www.arbeitsagentur.de/arbeitslos-arbeit-finden/downloads-arbeitslos-arbeit-finden)
gelistete Formular und zeigt die öffentlichen [Hamburger Hinweise zu Unterlagen](https://www.hamburg.de/service/info/11985503/n0/).
Die Hamburger Liste betrifft den Hauptantrag; für die Weiterbewilligung
gelten die Nachweise im WBA. Die separaten LangChain-Tools `hauptantrag` und
`weiterbewilligungsantrag` lesen bei Start und Freigabe den BA-Katalog neu.
Die CLI lädt auch die PDF-Formulare der SGB-II-Anlagenrubriken; die lokalen
Auswahlentscheidungen sind deshalb nicht aus einzelnen Abrufen ablesbar.
Welche Anlagen nötig sind, anhand der Hinweise im amtlichen Antrag prüfen.

Nach Zustimmung archiviert die CLI jede amtliche PDF-Fassung einmal unter
`~/Anträge/Originalformulare/` (schreibgeschützt, SHA-256 im Dateinamen).
Sie überschreibt frühere Fassungen nicht. Jeder Vorgang bekommt einen privaten
Ordner `~/Anträge/Hauptanträge/JJJJ-MM-TT-…/` bzw.
`~/Anträge/Weiterbewilligungsanträge/JJJJ-MM-TT-…/`, auch bei mehreren
Anträgen am selben Tag. Nur dort liegen die datierten Arbeitskopien und
geprüften Entwürfe mit Formularbezeichnung und optionalem Namen/Kürzel.
Nur mit einem **lokalen** PDF-Reader bearbeiten, nicht mit einem Onlinedienst.
Nach dem Speichern die Datei erneut öffnen und tatsächlich prüfen. Eine Freigabe
erzeugt eine separate Kopie genau dieses Dateistands. Die CLI prüft Änderungen,
nicht die inhaltliche Vollständigkeit oder den Rechtsanspruch. Bei geändertem
amtlichem Original neu starten. Nach Abbruch bleibt die Arbeitskopie erhalten;
den Fallordner nach Gebrauch selbst löschen, nicht in Cloud-Backups synchronisieren.

Jeder Fallordner enthält eine editierbare `Unterlagen-Checkliste.txt`. Trage
zusätzliche Nachweise nach Status ein: **fehlt / nachzureichen**, **für die
nächste Einreichung vorgesehen** oder **bereits eingereicht**. Verschiebe
Einträge erst nach dem tatsächlichen Versand. Die Liste bleibt lokal, auch
wenn du keinen E-Mail-Entwurf erstellst.

Ein optionaler `.eml`-Entwurf enthält weder Adresse noch Anhang. Zuständiges
Jobcenter und zulässigen Einreichungskanal selbst prüfen. Nichts wird eingereicht;
ein lokaler Entwurf wahrt keine Frist.

**LangSmith:** Standardmäßig aus. Optional in der lokalen, von Git ignorierten
`.env` im Projektordner `LANGSMITH_API_KEY=` ergänzen und das Agentenziel setzen:

```dotenv
LANGSMITH_ENDPOINT=https://eu.api.smith.langchain.com
LANGSMITH_AGENT_ID=bureaucracy-assistant
LANGSMITH_AGENT_ENVIRONMENT=production
```

Der Agent muss im Workspace des Schlüssels am gewählten Endpunkt bereits existieren. Mit
`uv run --env-file .env harness.py wba --trace` starten (`ha` für den Hauptantrag).
Bei `401`/`403` Key und Schreibrechte im Workspace dieser Region prüfen;
für einen organisationsweiten Schlüssel zusätzlich `LANGSMITH_WORKSPACE_ID`
in der `.env` setzen. Der Harness wechselt nicht auf einen anderen Endpoint.
Alternativ den Schlüssel als Umgebungsvariable setzen. Erst nach Zustimmung
werden technische Schritte und öffentliche Ein-/Ausgaben übertragen: Modellprompts
und Antworten für Recherche, Feldhilfe und Übersetzung sowie Aufruf und Ergebnis
der amtlichen Recherchetools. Private Schritte wie PDF-Ausfüllen und menschliche
Prüfpunkte erscheinen nur als technische Ereignisse. Freitext, Formularwerte
(auch im Testmodus), Nachweisstatus, Dateipfade und PDFs bleiben lokal.
Kein Schlüssel für den normalen Betrieb erforderlich.

Der Root-Trace beginnt nach Zustimmung beim ersten Server-Schritt.
Unter **Production → Traces** im Browserfall nach der Session-ID suchen,
bei einem CLI-Lauf nach der ausgegebenen Trace-ID. Recherche-Agent, Tools, PDF-Agenten,
Reminder und menschliche Prüfpunkte erscheinen als verschachtelte Schritte.
Die LangSmith-Skills für Claude Code liegen projektlokal unter `.claude/skills/`.
Sie sind keine Chat-UI-Tools und werden nicht vom Harness benötigt.
Für Skill-Aufgaben, die das `langsmith`-CLI verwenden (z. B. Traces abfragen),
muss es separat installiert und konfiguriert werden. Die Skills entsprechen dem letzten vollständigen
Stand des [Upstreams](https://github.com/langchain-ai/langsmith-skills/tree/cfb02724463d2280a19b11e6e81328998ce5de6b).

**Claude als Modell:** Die optionale Ausfüllhilfe benötigt eine aktuelle
[Claude-Code-CLI](https://code.claude.com/docs/de/autication) mit `--safe-mode`.
Es gibt zwei getrennte Zugänge:

| Zugang | Einmalig | Start (auch mit `ha` möglich) |
|---|---|---|
| Privates Claude-Abo mit Claude Code, z. B. Pro oder Max | `claude auth login` mit dem persönlichen Claude-Konto, nicht der API-Console | `uv run harness.py wba --claude abo` |
| Separat abgerechnete Anthropic-API | `ANTHROPIC_API_KEY` in `.env` eintragen | `uv run --env-file .env harness.py wba --claude api` |

Vor der Erfassung persönlicher Daten fragt die CLI nach Zustimmung und lässt
Claude die öffentlichen Formularbeschreibungen und Hamburger Hinweise erläutern.
Kein Freitext, keine ausgewählten Anlagen, Checklisten oder ausgefüllten PDFs
gehen ins Modell. Der Aufruf erfolgt ohne Dateitools in einem leeren temporären
Ordner. Die Antwort ist eine Lesehilfe, keine Anweisung an den Graphen.
Ohne `--claude` oder bei abgelehnter Zustimmung wird kein Modell aufgerufen.
Ein Abo ist kein API-Guthaben; im Abo-Modus wird kein API-Key weitergereicht.

Schnittstellenabgrenzung: [.agents-cli-spec.md](.agents-cli-spec.md).
Lokaler Regressionstest ohne Netz: `uv run python -m unittest -q`.
