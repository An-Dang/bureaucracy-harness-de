const byId = (id) => document.getElementById(id);
const chat = byId("chat");
const review = byId("review");
const next = byId("continue");
const handoff = byId("handoff");

function resetReview() {
  review.checked = false;
  review.disabled = true;
  next.disabled = true;
  handoff.hidden = true;
}

function bubble(label, message) {
  const article = document.createElement("article");
  const title = document.createElement("strong");
  title.textContent = label;
  const text = document.createElement("p");
  text.textContent = message;
  article.append(title, text);
  chat.append(article);
  return article;
}

byId("ask").addEventListener("submit", async (event) => {
  event.preventDefault();
  resetReview();
  const kind = byId("kind");
  const topic = byId("topic");
  const submit = byId("submit");
  bubble("Du", `${kind.selectedOptions[0].textContent}: ${topic.selectedOptions[0].textContent}`);
  kind.disabled = topic.disabled = submit.disabled = true;
  byId("status").textContent = "Amtliche Quellen werden abgefragt …";
  try {
    const response = await fetch("/research", {
      method: "POST",
      headers: {"Content-Type": "application/json",
        "X-Chat-Token": document.querySelector('meta[name="chat-token"]').content},
      body: JSON.stringify({kind: kind.value, topic: topic.value}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    const article = bubble("Antragslotse · Hinweise bitte prüfen", result.answer);
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = `Amtliche Quellen (${result.sources.length})`;
    details.append(summary);
    const list = document.createElement("ul");
    for (const source of result.sources) {
      const link = document.createElement("a");
      link.href = source.url;
      link.textContent = source.titel;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const item = document.createElement("li");
      item.append(link);
      list.append(item);
    }
    details.append(list);
    article.append(details);
    review.disabled = false;
    byId("status").textContent = "Recherche abgeschlossen. Die Quellen bitte selbst prüfen.";
  } catch (error) {
    byId("status").textContent = error.message || "Recherche fehlgeschlagen.";
  } finally {
    kind.disabled = topic.disabled = submit.disabled = false;
  }
});

byId("kind").addEventListener("change", resetReview);
byId("topic").addEventListener("change", resetReview);
review.addEventListener("change", () => {
  next.disabled = !review.checked;
  handoff.hidden = true;
});
next.addEventListener("click", () => {
  byId("command").textContent = `uv run harness.py ${byId("kind").value}`;
  handoff.hidden = false;
});
