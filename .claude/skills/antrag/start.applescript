on run argv
    if (count of argv) < 2 then error "Projektpfad und Verfahren fehlen."
    set verfahren to item 2 of argv
    if verfahren is not in {"ha", "wba"} then error "Verfahren muss ha oder wba sein."
    set cmd to "cd " & quoted form of (item 1 of argv) & " && uv run"
    set optionen to ""
    repeat with i from 3 to count of argv
        set opt to item i of argv
        if opt is not in {"--testlauf", "--trace"} then error "Unbekannte Antragsoption."
        if opt is "--trace" then set cmd to cmd & " --env-file .env"
        set optionen to optionen & " " & opt
    end repeat
    tell application "Terminal"
        do script cmd & " harness.py " & verfahren & optionen
        activate
    end tell
    return "Antragsdialog im lokalen Terminal gestartet."
end run
