{
  const el = (id) => document.getElementById(id);
  const section = el("fim-section");
  const status = el("fim-status");
  const results = el("fim-results");
  const explanation = el("fim-explanation");
  const labels = {services: "Leistungen", documents: "Dokumentsteckbriefe", schemas: "Datenschemata"};
  let busy = false;
  let currentQuery = "";

  function node(tag, text) {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
  }

  function sourceLink(title, url) {
    const link = node("a", title);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  }

  function button(label, action) {
    const element = node("button", label);
    element.type = "button";
    element.addEventListener("click", action);
    return element;
  }

  async function request(path, data) {
    const response = await fetch(path, {
      method: "POST",
      headers: {"Content-Type": "application/json",
        "X-Chat-Token": document.querySelector('meta[name="chat-token"]').content},
      body: JSON.stringify(data),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Recherche fehlgeschlagen.");
    return result;
  }

  async function run(message, action) {
    if (busy) return;
    busy = true;
    const controls = [...section.querySelectorAll("button,input,select")];
    const previous = controls.map((control) => control.disabled);
    controls.forEach((control) => { control.disabled = true; });
    section.setAttribute("aria-busy", "true");
    status.textContent = message;
    try {
      await action();
    } catch (error) {
      status.textContent = error.message || "Recherche fehlgeschlagen. Bitte erneut versuchen.";
    } finally {
      controls.forEach((control, index) => { control.disabled = previous[index]; });
      section.setAttribute("aria-busy", "false");
      busy = false;
    }
  }

  function metadata(record) {
    return `${record.record_ref.id}${record.version ? ` · Version ${record.version}` : ""}`
      + ` · Freigabestatus: ${record.status}`
      + ` · Gültigkeit: ${record.valid_from || "Beginn nicht angegeben"} – ${record.valid_until || "Ende nicht angegeben"}`
      + (record.updated_at ? ` · Geändert: ${record.updated_at}` : "");
  }

  function fieldList(fields) {
    const list = node("ul", "");
    for (const field of fields) {
      const item = node("li", "");
      if (typeof field !== "object" || !field.definition) {
        item.textContent = typeof field === "string" ? field : field.note;
      } else {
        const definition = field.definition;
        item.append(node("strong", definition.bezeichnung || definition.name || field.occurrence.fim_id));
        if (field.occurrence.anzahl) item.append(node("span", ` · Anzahl in dieser Gruppe: ${field.occurrence.anzahl}`));
        if (definition.beschreibung || definition.definition) item.append(node("p", definition.beschreibung || definition.definition));
        if (definition.regeln?.length) item.append(node("p", "Enthält Regelverweise; Bedingungen nicht ausgewertet."));
        if (field.note) item.append(node("p", field.note));
        if (Array.isArray(field.children)) item.append(fieldList(field.children));
      }
      list.append(item);
    }
    return list;
  }

  function recordDetails(record) {
    const box = node("div", "");
    box.append(node("h4", record.title), node("p", metadata(record)), node("p", `Abgerufen: ${record.retrieved_at}`));
    const names = {definition: "Definition", beschreibung: "Beschreibung", hilfetext: "Hilfe", kurztext: "Kurzbeschreibung",
      volltext: "Leistungsbeschreibung", rechtsgrundlagen: "Rechtsgrundlagen", versionshinweis: "Versionshinweis",
      status_gesetzt_durch: "Verantwortliche Redaktion"};
    for (const [key, label] of Object.entries(names)) {
      if (record.details[key]) box.append(node("strong", label), node("p", record.details[key]));
    }
    if (record.details.ist_abstrakt === true) box.append(node("p", "Abstrakte Vorlage für konkrete Dokumentsteckbriefe."));
    if (Array.isArray(record.details.bezug)) {
      box.append(node("strong", "Handlungsgrundlagen"));
      for (const reference of record.details.bezug) box.append(node("p", typeof reference === "string" ? reference : reference.text));
    }
    if (Array.isArray(record.details.field_structure)) {
      box.append(node("strong", "Felder und Gruppen (Auszug)"),
        node("p", "Anzahl min:max gilt innerhalb der jeweiligen Gruppe; * bedeutet beliebig oft. Daraus allein ergibt sich keine Pflichtangabe für deinen Fall."),
        fieldList(record.details.field_structure));
    }
    return box;
  }

  function explain(record) {
    return run("FIM-Eintrag und verknüpfte Quellen werden gelesen …", async () => {
      explanation.replaceChildren(node("h3", `Erklärung: ${record.title}`));
      const result = await request("/fim/explain", {record_ref: record.record_ref, trace: el("fim-trace").checked});
      const article = node("article", "");
      if (result.answer) article.append(node("p", result.answer));
      if (result.error) article.append(node("p", result.error));
      for (const warning of result.warnings) article.append(node("p", warning));
      article.append(node("p", result.records[0].coverage_note));
      const sources = node("ul", "");
      for (const source of result.sources) {
        const item = node("li", "");
        item.append(sourceLink(`[${source.id}] ${source.title}`, source.url));
        sources.append(item);
      }
      article.append(sources);
      const details = node("details", "");
      details.append(node("summary", "Abgerufene FIM-Informationen anzeigen"));
      for (const item of result.records) {
        details.append(recordDetails(item));
      }
      article.append(details);
      explanation.append(article);
      status.textContent = (result.error ? "Quellen geladen; Erklärung nicht verfügbar." : "Erklärung abgeschlossen. Quellen bitte prüfen.")
        + (result.trace_id ? ` LangSmith Trace-ID: ${result.trace_id}` : "");
    });
  }

  function renderPage(category, page) {
    const group = node("div", "");
    group.id = `fim-page-${category}`;
    group.append(node("h3", `${labels[category]} (${page.total_count} Treffer)`));
    if (!page.items.length) group.append(node("p", "Keine passenden Einträge auf dieser Seite. Suchbegriff ggf. verkürzen."));
    for (const record of page.items) {
      const article = node("article", "");
      article.append(sourceLink(record.title, record.source_url), node("p", metadata(record)));
      if (record.description) article.append(node("p", record.description));
      article.append(button("Mit OpenRouter erklären", () => explain(record)));
      group.append(article);
    }
    const navigation = node("p", "");
    if (page.offset > 0) navigation.append(button("Vorherige Treffer", () => search(category, Math.max(0, page.offset - page.limit))));
    if (page.has_more) navigation.append(button("Weitere Treffer", () => search(category, page.offset + page.limit)));
    group.append(navigation);
    const previous = el(group.id);
    if (previous) previous.replaceWith(group);
    else results.append(group);
  }

  function search(category, offset, fresh = false) {
    return run("FIM-Portal wird durchsucht …", async () => {
      const result = await request("/fim/search", {query: currentQuery, category, offset});
      if (fresh) results.replaceChildren();
      explanation.replaceChildren();
      for (const [name, page] of Object.entries(result.pages)) renderPage(name, page);
      status.textContent = result.warnings.length ? result.warnings.join(" ")
        : "Suche abgeschlossen. Wähle einen Eintrag zum Erklären. Neueste Version bedeutet nicht automatisch fachlich freigegeben.";
    });
  }

  el("fim-search").addEventListener("submit", (event) => {
    event.preventDefault();
    if (busy) return;
    currentQuery = el("fim-query").value.trim();
    // Clear old results immediately so pagination never mixes different queries.
    results.replaceChildren();
    explanation.replaceChildren();
    search(el("fim-category").value, 0, true);
  });
}
