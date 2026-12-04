{
  const el = (id) => document.getElementById(id);
  const log = el("chat");
  const choices = el("choices");
  const reply = el("reply");
  const status = el("status");
  const token = document.querySelector('meta[name="chat-token"]').content;
  const basic = {
    txtfPersonVorname: "firstName", txtfPersonNachname: "lastName",
    txtfPersonStr: "street", txtfPersonHausNr: "house", txtfPersonPlz: "zip", txtfPersonOrt: "city",
  };
  let copies, language = "de", busy = false, composer = false, urls = [];
  let state;
  const t = (key, vars = {}) => copies[language][key].replace(/\{([a-z]+)\}/g, (_, name) => String(vars[name] ?? ""));

  function message(text, user = false) {
    const bubble = document.createElement("article");
    bubble.textContent = text;
    if (user) bubble.className = "user";
    log.append(bubble);
    bubble.scrollIntoView({block: "nearest"});
    return bubble;
  }

  function action(label, fn) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.disabled = busy;
    button.onclick = () => { if (!busy) void fn(); };
    choices.append(button);
    return button;
  }

  function controls(text) {
    choices.replaceChildren();
    composer = text;
    syncControls();
  }

  function syncControls() {
    for (const button of choices.querySelectorAll("button")) button.disabled = busy;
    el("stop").disabled = el("language").disabled = busy;
    reply.disabled = el("send").disabled = busy || !composer;
  }

  async function request(path, data) {
    const response = await fetch(path, {method: "POST",
      headers: {"Content-Type": "application/json", "X-Chat-Token": token},
      body: JSON.stringify(data)});
    if (!response.ok) throw new Error((await response.json()).error);
    return response;
  }

  async function agent(props) {
    const response = await request("/agent", {
      threadId: state.thread, runId: crypto.randomUUID(), state: {},
      messages: [], tools: [], context: [], forwardedProps: props,
    });
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "", answer = "", result;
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
          if (event.type === "TEXT_MESSAGE_CHUNK" || event.type === "TEXT_MESSAGE_CONTENT") answer += event.delta;
          if (event.type === "RUN_FINISHED") result = event.result;
        }
      }
    } finally {
      await reader.cancel();
    }
    if (!result) throw new Error(t("error"));
    return {...result, answer};
  }

  async function perform(task, apply, errorKey = "error") {
    busy = true;
    syncControls();
    status.textContent = t("working");
    try {
      const result = await task();
      apply(result);
      status.textContent = "";
    } catch (error) {
      status.textContent = language === "de" && errorKey === "error" ? error.message : t(errorKey);
    } finally {
      busy = false;
      syncControls();
      if (composer) reply.focus();
    }
  }

  function paintLanguage() {
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
    el("language").value = language;
    for (const [id, key] of Object.entries({title: "title", subtitle: "subtitle", "settings-label": "settings",
      "language-label": "language", "trace-label": "trace", "language-note": "languageNote", privacy: "privacy",
      stop: "stop", send: "send"})) el(id).textContent = t(key);
    reply.placeholder = t("type");
    reply.setAttribute("aria-label", t("type"));
  }

  async function switchLanguage(target, redraw = true) {
    if (!target || target === language) return;
    function apply() {
      const pending = state.stage === "fields" && composer ? reply.value : "";
      language = target;
      paintLanguage();
      if (redraw) prompt();
      if (pending) reply.value = pending;
    }
    if (copies[target]) return apply();
    await perform(async () => (await request("/language", {
      language: target, trace: el("trace").checked, thread_id: state.thread,
    })).json(), (strings) => {
      copies[target] = strings;
      apply();
    }, "langError");
    el("language").value = language;
  }

  function detect(text) {
    if (/[\u0600-\u06ff]/u.test(text)) return "ar";
    if (/[іїєґ]|\bзаява\b/iu.test(text)) return "uk";
    if (/\b(başvuru|merhaba|yenilemek|hangi)\b/iu.test(text)) return "tr";
    if (/\b(hola|necesito|solicitud|renovar|formularios)\b/iu.test(text)) return "es";
    if (/\b(bonjour|renouveler|demande|formulaires)\b/iu.test(text)) return "fr";
    if (/\b(hello|hi|which|what|need|apply|renew|renewal|first|help)\b/i.test(text)) return "en";
    if (/\b(hallo|welche|brauche|verlängern|antrag|zum ersten|benötige)\b/iu.test(text)) return "de";
    return null;
  }

  function reset() {
    urls.forEach((url) => URL.revokeObjectURL(url));
    urls = [];
    log.replaceChildren();
    reply.value = "";
    state = {thread: crypto.randomUUID(), stage: "intro", demo: false, requested: new Set()};
    el("stop").hidden = true;
    el("trace").disabled = false;
    paintSession();
    prompt();
  }

  function paintSession() {
    el("trace-session").textContent = el("trace").checked ? `LangSmith · ${state.thread}` : "";
  }

  function start(kind) {
    message(t(kind === "ha" ? "first" : "renew"), true);
    const trace = el("trace").checked;
    return perform(() => agent({action: "start", kind, demo: state.demo, trace}), (result) => {
      Object.assign(state, {catalog: result.forms, main: result.main, stage: "select"});
      el("stop").hidden = false;
      el("trace").disabled = true;
      prompt();
    });
  }

  function officialLink(form) {
    const link = document.createElement("a");
    link.href = form.url;
    link.textContent = form.title;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  }

  function selectPrompt() {
    log.querySelectorAll("input[type=checkbox]").forEach((input) => { input.disabled = true; });
    const main = state.catalog.find((form) => form.id === state.main);
    const bubble = message(t("main", {form: main.title}));
    bubble.append(officialLink(main));
    const extras = document.createElement("details");
    const title = document.createElement("summary");
    title.textContent = t("extras");
    extras.append(title);
    for (const form of state.catalog.filter((item) => item.id !== state.main)) {
      const label = document.createElement("label");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.checked = state.requested.has(form.id);
      box.onchange = () => {
        if (box.checked) state.requested.add(form.id);
        else state.requested.delete(form.id);
      };
      label.append(box, ` ${form.title}`);
      extras.append(label, officialLink(form));
    }
    bubble.append(extras);
    message(t("localNote"));
    action(t("research"), research);
    action(t("local") + (["en", "de"].includes(language) ? "" : " / I agree to enter details locally"), select);
  }

  function research() {
    message(t("researchIntro"));
    return perform(() => agent({action: "research", topic: "forms", language}), (result) => message(result.answer));
  }

  function select() {
    return perform(() => agent({action: "select", forms: [...state.requested], confirm: true}), (result) => {
      const data = Object.create(null);
      const before = [];
      const rest = [];
      for (const [form, fields] of Object.entries(result.fields)) {
        const prefilled = result.prefilled[form] || {};
        data[form] = Object.assign(Object.create(null), prefilled);
        for (const [key, label] of Object.entries(fields)) {
          (form === state.main && Object.hasOwn(basic, key) ? before : rest).push({form, key, label});
        }
      }
      before.sort((a, b) => Object.keys(basic).indexOf(a.key) - Object.keys(basic).indexOf(b.key));
      const docs = Object.fromEntries(result.documents.map((name) => [name, result.statuses[0]]));
      const count = Object.values(data).reduce((total, items) => total + Object.keys(items).length, 0);
      Object.assign(state, {data, before, rest, queue: before.filter(({form, key}) => !data[form][key]),
        docs, names: result.documents, statuses: result.statuses, pos: 0, doc: 0, extra: false, stage: "fields"});
      log.querySelectorAll("input[type=checkbox]").forEach((input) => { input.disabled = true; });
      if (count) message(t("prefill", {n: count}));
      prompt();
    });
  }

  function fieldPrompt() {
    const field = state.queue[state.pos];
    if (!field) {
      controls(false);
      message(t(state.extra ? "fieldsDone" : "basicDone"));
      if (!state.extra && state.rest.length) action(t("more"), () => {
        state.extra = true; state.queue = state.rest; state.pos = 0; prompt();
      });
      if (!state.extra && state.demo && state.before.length) action(t("revise"), () => {
        state.queue = state.before; state.pos = 0; prompt();
      });
      action(t("evidence"), toDocuments);
      return;
    }
    const simple = Object.hasOwn(basic, field.key);
    message(simple ? t(basic[field.key]) : t("unknown", {field: field.label}));
    reply.value = state.data[field.form][field.key] || "";
    action(t("help"), () => perform(() => agent({action: "help", form: field.form, field: field.key, language}),
      (result) => message(result.answer)));
    action(t("skip"), () => { state.pos++; prompt(); });
    if (state.pos) action(t("back"), () => { state.pos--; prompt(); });
    action(t("evidence"), toDocuments);
  }

  function toDocuments() {
    reply.value = "";
    state.stage = "documents";
    prompt();
  }

  function documentPrompt() {
    if (state.doc >= state.names.length) {
      message(t("docsDone"));
      action(t("prepare"), () => perform(() => agent({action: "preview", values: state.data, documents: state.docs}),
        (result) => { state.preview = result; state.stage = "review"; prompt(); }));
      action(t("back"), () => { state.doc = 0; prompt(); });
      return;
    }
    message(t("docQuestion", {doc: t(`doc${state.doc}`)}));
    for (const [i, value] of state.statuses.entries()) action(t(`status${i}`), () => {
      state.docs[state.names[state.doc++]] = value;
      message(t(`status${i}`), true);
      prompt();
    });
    action(t("docSkip"), () => { state.doc = state.names.length; prompt(); });
    if (state.doc) action(t("back"), () => { state.doc--; prompt(); });
  }

  function reportText(info) {
    const infoLines = Object.keys(info.documents).map((name, i) => {
      const code = state.statuses.indexOf(info.documents[name]);
      return {code, text: `${t(`doc${i}`)}: ${t(`status${code}`)}`};
    });
    return [info.demo ? t("demoExport") : "", t("summary"),
      t("counts", {date: info.date, pdfs: info.pdf_count, fields: info.field_count}),
      ...infoLines.map(({text}) => `- ${text}`), "", t("todo"),
      ...[t("unfinished"), t("sign"), t("deadline"), ...infoLines.filter(({code}) => code < 3)
        .map(({text}) => text)].map((text) => `- ${text}`)].join("\n").trim();
  }

  function blobLink(blob, label, file) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    urls.push(link.href);
    link.textContent = label;
    if (file) link.download = file;
    else { link.target = "_blank"; link.rel = "noopener noreferrer"; }
    return link;
  }

  function addPDFs(bubble, pdfs, download) {
    const demo = state.preview.report.demo;
    for (const [key, encoded] of Object.entries(pdfs)) {
      const blob = new Blob([Uint8Array.from(atob(encoded), (char) => char.charCodeAt(0))],
        {type: "application/pdf"});
      const label = state.catalog.find(({id}) => id === key).title;
      const title = t(download ? "download" : "preview", {form: label});
      const safe = key.replace(/[^A-Za-z0-9_-]/g, "-");
      bubble.append(blobLink(blob, title, download ? `${demo ? "TEST-" : ""}${safe}-${state.preview.report.date}.pdf` : null));
    }
  }

  function reviewPrompt() {
    const bubble = message(t("review"));
    addPDFs(bubble, state.preview.pdfs, false);
    message(reportText(state.preview.report));
    action(t("approve") + (["en", "de"].includes(language) ? "" : " / I checked the previews"),
      () => perform(() => agent({action: "finish", confirm: true}), (result) => {
        if (!result.export) return;
        state.data = null;
        reply.value = "";
        state.stage = "done";
        el("stop").hidden = true;
        prompt();
      }));
    action(t("revise"), () => perform(() => agent({action: "revise"}), () => {
      state.preview = null;
      state.stage = "fields";
      state.queue = [...state.before, ...state.rest];
      state.extra = true;
      state.pos = 0;
      prompt();
    }));
  }

  function prompt(introText = "welcome") {
    controls(["intro", "fields", "select"].includes(state.stage));
    if (state.stage === "intro") {
      message(t(introText));
      if (state.demo && introText !== "sampleOn") message(t("sampleOn"));
      action(t("first"), () => start("ha"));
      action(t("renew"), () => start("wba"));
      if (!state.demo) action(t("sample"), () => { state.demo = true; prompt("sampleOn"); });
    } else if (state.stage === "select") selectPrompt();
    else if (state.stage === "fields") fieldPrompt();
    else if (state.stage === "documents") documentPrompt();
    else if (state.stage === "review") reviewPrompt();
    else if (state.stage === "done") {
      const bubble = message(t("done"));
      addPDFs(bubble, state.preview.pdfs, true);
      const text = reportText(state.preview.report);
      message(text).append(blobLink(new Blob([text], {type: "text/plain;charset=utf-8"}),
        t("downloadReport"), `${state.demo ? "TEST-" : ""}summary-todo.txt`));
      action(t("restart"), reset);
    }
    if (composer && !busy) reply.focus();
  }

  el("composer").onsubmit = async (event) => {
    event.preventDefault();
    if (busy) return;
    const input = reply.value.trim();
    reply.value = "";
    if (!input) { status.textContent = t("empty"); return; }
    if (state.stage === "fields") {
      const field = state.queue[state.pos];
      if (!field) return;
      if (input.length > 160 || /[\u0000-\u001f\u007f]/u.test(input)) { status.textContent = t("tooLong"); return; }
      state.data[field.form][field.key] = input;
      message(t("privateAck"), true);
      state.pos++;
      prompt();
    } else {
      await switchLanguage(detect(input), false);
      if (state.stage === "intro") {
        if (/\b(test|probelauf|testdaten|demo|fictional)\b/iu.test(input)) state.demo = true;
        if (/wba|weiterbewillig|verlänger|renew|extend|renovar|renouvel|yenile|продовж|تجديد/iu.test(input)) await start("wba");
        else if (/hauptantrag|zum ersten|erste[rmn]? antrag|first|new application|première|primera|ilk başvuru/iu.test(input)) {
          await start("ha");
        } else prompt("choose");
      } else if (state.stage === "select") {
        controls(false);
        await research();
        prompt();
      }
    }
  };
  el("stop").onclick = () => {
    if (window.confirm(t("cancel"))) void perform(() => agent({action: "cancel"}), () => {
      reset();
      message(t("cancelled"));
    });
  };
  el("language").onchange = (event) => { void switchLanguage(event.target.value); };
  el("trace").onchange = paintSession;
  fetch("/copy.json").then((response) => response.json()).then(async (strings) => {
    copies = strings;
    const preferred = navigator.language.toLowerCase().split("-")[0];
    language = preferred === "de" ? "de" : "en";
    paintLanguage();
    reset();
    if ([...el("language").options].some((option) => option.value === preferred)) {
      await switchLanguage(preferred);
    }
  }).catch(() => { status.textContent = "The local chat could not start."; });
}
