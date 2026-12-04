# Hamburger SGB-II-Antragsassistent

**Browser-Chat mit OpenRouter:** `OPENROUTER_API_KEY=` in der ignorierten
`.env` ausfüllen und im Projektstamm starten:

```bash
uv run --env-file .env web_chat.py
```

Dann [127.0.0.1:8765](http://127.0.0.1:8765) öffnen. Der geführte Chat
akzeptiert bewusst nur öffentliche Fragen zur Auswahl, keinen Freitext oder
Dateiupload. Ein LangGraph-Tool liest live den BA-Formularkatalog und die
amtlichen Angebotsseiten von BA und Hamburg. Pro Frage sind höchstens drei
Toolaufrufe möglich. Optional wählt `OPENROUTER_MODEL` ein anderes
Tool-fähiges Modell; die Standard-ID ist `openai/gpt-5.4-mini`.

Die Quellen und der Wechsel zur privaten Bearbeitung müssen selbst bestätigt
werden. Der Chat zeigt dann den Befehl für den lokalen Antragsdialog, der
weiterhin vor persönlichen Angaben und vor der endgültigen Freigabe pausiert.
LangSmith bleibt für den lokalen Antragsdialog separat per `--trace` verfügbar;
der Browser-Chat überträgt keine Traces.

`uv run harness.py ha` startet den Hauptantrag, `uv run harness.py wba` die
Weiterbewilligung. Benötigt Python ab 3.11, uv, Internet für die öffentlichen
Quellen und einen lokalen PDF-Reader, der Formularfelder speichern kann.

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
werden technische Knotennamen, Zeiten und zufällige Laufkennungen übertragen.
Kein Schlüssel für den normalen Betrieb erforderlich.

Der Root-Trace beginnt direkt nach Zustimmung. Unter **Production → Traces**
nach der ausgegebenen Trace-ID suchen; `quellen`, ggf. `claude-hilfe` und die
besuchten Graphknoten sind untergeordnete Schritte. Die LangSmith-Skills für
Claude Code liegen projektlokal unter `.claude/skills/` (letzter vollständiger
Stand des [Upstreams](https://github.com/langchain-ai/langsmith-skills/tree/cfb02724463d2280a19b11e6e81328998ce5de6b)).

**Claude als Modell:** Die optionale Ausfüllhilfe benötigt eine aktuelle
[Claude-Code-CLI](https://code.claude.com/docs/de/authentication) mit `--safe-mode`.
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
