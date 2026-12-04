{
  const el = (id) => document.getElementById(id);
  const dialog = el("form-chat");
  const status = el("form-status");
  const options = el("form-options");
  const editor = el("form-values");
  const preview = el("form-review");
  const start = el("form-start");
  const cancel = el("form-cancel");
  const fields = el("form-fields");
  const documents = el("form-documents");
  let thread = crypto.randomUUID();
  let titles = {};
  let urls = [];
  let busy = false;
  let fieldHelp = null;

  function button(text, fn) {
    const node = document.createElement("button");
    node.type = "button";
    node.textContent = text;
    node.addEventListener("click", fn);
    return node;
  }

  function say(text) {
    const row = document.createElement("article");
    row.textContent = text;
    dialog.append(row);
  }

  function clearPreview() {
    for (const url of urls) URL.revokeObjectURL(url);
    urls = [];
    preview.replaceChildren();
    preview.hidden = true;
  }

  function reset() {
    clearPreview();
    fields.replaceChildren();
    documents.replaceChildren();
    options.replaceChildren();
    options.hidden = editor.hidden = cancel.hidden = true;
    thread = crypto.randomUUID();
    fieldHelp = null;
    start.hidden = false;
  }

  async function send(props, apply) {
    if (busy) return;
    busy = true;
    status.textContent = "Formulardialog arbeitet …";
    const controls = [...start.closest("section").querySelectorAll("button,input,select")];
    const previous = controls.map((control) => control.disabled);
    controls.forEach((control) => { control.disabled = true; });
    try {
      const response = await fetch("/agent", {
        method: "POST",
        headers: {"Accept": "text/event-stream", "Content-Type": "application/json",
          "X-Chat-Token": document.querySelector('meta[name="chat-token"]').content},
        body: JSON.stringify({threadId: thread, runId: crypto.randomUUID(), state: {},
          messages: [], tools: [], context: [], forwardedProps: props}),
      });
      if (!response.ok) throw new Error((await response.json()).error);
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      let result;
      try {
        while (true) {
          const {value, done} = await reader.read();
          if (done) break;
          buffer += value;
          let boundary;
          while ((boundary = buffer.indexOf("\n\n")) !== -1) {
            const frame = buffer.slice(0, boundary);
            buffer = buffer.slice(boundary + 2);
            if (!frame.startsWith("data: ")) continue;
            const event = JSON.parse(frame.slice(6));
            if (event.type === "RUN_ERROR") throw new Error(event.message);
            if (event.type === "STEP_STARTED") status.textContent = `Schritt: ${event.stepName}`;
            if (event.type === "TEXT_MESSAGE_CHUNK" || event.type === "TEXT_MESSAGE_CONTENT") say(event.delta);
            if (event.type === "RUN_FINISHED") result = event.result;
          }
        }
      } finally {
        await reader.cancel();
      }
      if (!result) throw new Error("Verbindung unterbrochen. Keine neue Freigabe bestätigt.");
      apply(result);
      status.textContent = result.trace_id ? `LangSmith Trace-ID: ${result.trace_id}` : "";
    } catch (error) {
      status.textContent = error.message || "Formulardialog fehlgeschlagen.";
    } finally {
      controls.forEach((control, index) => { control.disabled = previous[index]; });
      busy = false;
    }
  }

  function labeled(text, control) {
    const label = document.createElement("label");
    label.append(document.createTextNode(text), control);
    return label;
  }

  function selectForms(result) {
    start.hidden = true;
    options.hidden = cancel.hidden = false;
    titles = Object.fromEntries(result.forms.map(({id, title}) => [id, title]));
    const choices = [];
    for (const form of result.forms) {
      const row = document.createElement("div");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = box.disabled = form.id === result.main;
      choices.push({box, id: form.id});
      const link = document.createElement("a");
      link.href = form.url;
      link.textContent = form.title;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const choice = document.createElement("label");
      choice.append(box, " Aufnehmen: ", link);
      row.append(choice);
      options.append(row);
    }
    const confirm = document.createElement("input");
    confirm.type = "checkbox";
    const next = button("Ausgewählte Formulare lokal öffnen", () => send({
      action: "select", confirm: confirm.checked,
      forms: choices.filter(({box}) => box.checked).map(({id}) => id),
    }, showFields));
    next.disabled = true;
    confirm.addEventListener("change", () => { next.disabled = !confirm.checked; });
    options.append(labeled(" Ich habe die Auswahl geprüft und bestätige die lokale Dateneingabe. ", confirm), next);
  }

  function showFields(result) {
    options.hidden = true;
    editor.hidden = false;
    for (const [id, names] of Object.entries(result.fields)) {
      const group = document.createElement("details");
      group.dataset.form = id;
      group.open = fields.childElementCount === 0;
      const title = document.createElement("summary");
      title.textContent = titles[id];
      group.append(title);
      for (const [key, name] of Object.entries(names)) {
        const input = document.createElement("input");
        input.type = "text";
        input.maxLength = 160;
        input.name = key;
        input.addEventListener("focus", () => { fieldHelp = {form: id, field: key}; });
        group.append(labeled(name, input));
      }
      fields.append(group);
    }
    for (const name of result.documents) {
      const select = document.createElement("select");
      select.name = name;
      for (const value of result.statuses) select.add(new Option(value, value));
      documents.append(labeled(name, select));
    }
  }

  function localLink(blob, text, file) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    urls.push(link.href);
    link.textContent = text;
    if (file) link.download = file;
    else {
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    }
    return link;
  }

  function showPreview(result) {
    clearPreview();
    editor.hidden = true;
    preview.hidden = false;
    const list = document.createElement("ul");
    const PDFs = [];
    for (const [key, encoded] of Object.entries(result.pdfs)) {
      const blob = new Blob([Uint8Array.from(atob(encoded), (char) => char.charCodeAt(0))],
        {type: "application/pdf"});
      PDFs.push({key, blob});
      const row = document.createElement("li");
      row.append(localLink(blob, `${titles[key]} – Vorschau`));
      list.append(row);
    }
    const summary = document.createElement("pre");
    summary.textContent = result.summary;
    const confirmed = document.createElement("input");
    confirmed.type = "checkbox";
    const finish = button("Geprüften Arbeitsentwurf freigeben", () => send({
      action: "finish", confirm: confirmed.checked,
    }, (done) => {
      if (!done.export) return;
      reset();
      preview.hidden = false;
      const downloads = document.createElement("ul");
      for (const {key, blob} of PDFs) {
        const row = document.createElement("li");
        const label = key.replace(/[^A-Za-z0-9_-]/g, "-");
        row.append(localLink(blob, `${titles[key]} – Arbeitsentwurf speichern`, `${label}-Arbeitsentwurf.pdf`));
        downloads.append(row);
      }
      const text = document.createElement("pre");
      text.textContent = done.summary;
      preview.append(downloads, text, localLink(new Blob([done.summary], {type: "text/plain;charset=utf-8"}),
        "Zusammenfassung und To-do-Liste speichern", "Zusammenfassung-To-do.txt"));
    }));
    finish.disabled = true;
    confirmed.addEventListener("change", () => { finish.disabled = !confirmed.checked; });
    const back = button("Zurück zu den Eingaben", () => send({action: "revise"}, () => {
      clearPreview();
      editor.hidden = false;
    }));
    preview.append(list, summary, labeled(" Ich habe Vorschau und Nachweisstatus geprüft. ", confirmed), finish, back);
  }

  editor.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = {};
    for (const group of fields.querySelectorAll("details")) {
      values[group.dataset.form] = Object.fromEntries([...group.querySelectorAll("input")]
        .map((input) => [input.name, input.value.trim()]).filter(([, value]) => value));
    }
    const docs = Object.fromEntries([...documents.querySelectorAll("select")].map((select) => [select.name, select.value]));
    send({action: "preview", values, documents: docs}, showPreview);
  });
  const help = button("Zuletzt gewähltes Feld mit OpenRouter erklären", () => {
    if (!fieldHelp) {
      status.textContent = "Wähle zuerst ein Textfeld aus.";
      return;
    }
    send({action: "help", ...fieldHelp}, () => {});
  });
  editor.prepend(help);
  start.addEventListener("click", () => {
    clearPreview();
    send({action: "start", kind: el("kind").value, trace: el("trace").checked}, selectForms);
  });
  cancel.addEventListener("click", () => send({action: "cancel"}, reset));
}
