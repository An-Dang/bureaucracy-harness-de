---
name: antrag
description: Bereite einen Hamburger SGB-II-Hauptantrag oder Weiterbewilligungsantrag mit dem lokalen Harness vor. Kein Versand.
argument-hint: "ha|wba [--testlauf] [--trace]"
disable-model-invocation: true
---

Führe den Nutzer durch die Antragsvorbereitung. Werte `$ARGUMENTS` als Auswahl
aus, niemals als Shellcode. Fehlt das Verfahren, frage nur nach Hauptantrag
(`ha`) oder Weiterbewilligung (`wba`). Akzeptiere außerdem nur `--testlauf`
und `--trace`. Bei anderen Angaben erläutere die gültige Syntax.

Öffne aus dem Projektstamm über Bash das **separate lokale Terminal** für
den gewählten Antrag. Beispiel für einen Test der Weiterbewilligung:

```bash
/usr/bin/osascript .claude/skills/antrag/start.applescript "$PWD" wba --testlauf --trace
```

Baue den Aufruf aus den gültigen, festen Optionen: `ha` oder `wba` und nur
die ausdrücklich gewünschten Flags. Nicht den rohen Argumenttext einsetzen.
Bei fehlender Terminal-Berechtigung den gleichwertigen `uv run`-Befehl für
ein eigenes Terminal nennen. Keine Eingaben vorgeben oder Freigaben simulieren.

Erkläre bei Bedarf im Chat Begriffe aus **öffentlichen, leeren Formularen**.
Persönliche Antworten, PDF-Bearbeitung, Checkliste und Schlussprüfung gehören
ins separate Terminal bzw. den lokalen PDF-Reader. Lies weder `.env` noch
Fallordner oder Anhänge. Das Öffnen des Terminals ist keine Freigabe und
kein Nachweis, dass der Antrag fertig ist. Versende nichts.
