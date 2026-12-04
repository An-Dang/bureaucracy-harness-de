# Probelauf mit LangSmith

`WBA-BA-Original.pdf` ist, sofern lokal heruntergeladen, die leere
[amtliche WBA-Testvorlage](https://www.arbeitsagentur.de/datei/weiterbewilligung-sgb2_ba042699.pdf).
Sie ist absichtlich nicht in Git und dient zum manuellen Prüfen der PDF-Felder.
Der Testlauf bezieht die amtliche Fassung weiterhin live. Das Original nicht
bearbeiten; die CLI erzeugt eine datierte Arbeitskopie.

Im Projektstamm den **LangSmith-Key** in der ignorierten `.env` bei
`LANGSMITH_API_KEY=` eintragen. Im selben Verzeichnis starten:

```bash
uv run --env-file .env harness.py wba --testlauf --trace
```

1. Tracing mit `ja` bestätigen. Der Lauf zeigt Agent, Umgebung und Trace-ID an.
2. Nur erfundene Angaben verwenden, etwa Kürzel `Muster` und fehlender Nachweis
   `Beispielbeleg.pdf`. Für einen kurzen technischen Test alle optionalen Anlagen
   ablehnen. Jeder Lauf erhält einen neuen Fallordner hier unter `Anträge/`.
3. **Nur Tracing ausprobieren:** Bei „Jetzt prüfen?“ `nein` eingeben. Der
   `human_pdf_bearbeitung` erscheint in LangSmith, der Antrag bleibt ohne Freigabe.
   **Ganzer Ablauf:** Die angezeigte Arbeitskopie im PDF-Reader mit Testdaten
   bearbeiten, speichern, die erforderlichen Unterschriften prüfen und
   freigeben. Dann erscheinen auch Format-, Unterschrifts- und Reminder-Agent
   sowie Schlussfreigabe und optionaler E-Mail-Entwurf.
4. [LangSmith EU](https://eu.smith.langchain.com) im Workspace des Keys öffnen:
   Beim Agenten **bureaucracy-assistant** die Umgebung **Production** und die
   Traces öffnen. Nach `testlauf` oder der ausgegebenen Trace-ID filtern.
   Amtliche Quellen und öffentliche Modellprompts und -antworten erscheinen
   bei den jeweiligen Schritten. Lokale Angaben, Nachweise und PDFs bleiben
   auch im Testlauf auf dem Gerät.

Für den Hauptantrag `ha` statt `wba` verwenden. Optional `--claude abo`
ergänzen; für das Tracing allein ist kein Modellzugang nötig. Ohne `--trace`
läuft derselbe Test ohne LangSmith. Die amtlichen Quellen werden live abgerufen;
es wird nichts bei einer Behörde eingereicht.
