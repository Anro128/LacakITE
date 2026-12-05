"use strict";

// All server text is inserted with textContent, so nothing is interpreted as HTML.
const OUTCOMES = {
  answered: "Jawaban",
  not_found: "Tidak ditemukan",
  clarification: "Perlu diperjelas",
  refused: "Di luar cakupan",
};
const STATUSES = {
  in_force: "Berlaku",
  amended: "Diubah",
  revoked: "Dicabut",
  unverified: "Belum diverifikasi",
};
const TIMEOUT_MS = 35000;

const element = (id) => document.getElementById(id);

function show(state) {
  for (const id of ["empty", "loading", "error", "result"]) {
    element(id).hidden = id !== state;
  }
}

function showError(message) {
  element("error").textContent = message;
  show("error");
}

function item(text, className) {
  const node = document.createElement("li");
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function sourceItem(source) {
  const node = item(`[${source.id}] `, source.origin);
  const url = new URL(source.url);
  const label = document.createElement(url.protocol === "https:" ? "a" : "span");
  label.textContent = source.title;
  if (label.tagName === "A") {
    label.href = url.href;
    label.target = "_blank";
    label.rel = "noopener noreferrer";
  }
  node.append(label);
  if (source.origin === "web") node.append(" (web, belum diverifikasi)");
  return node;
}

function render(data) {
  element("outcome").textContent = OUTCOMES[data.outcome];
  element("answer").textContent = data.answer;
  element("statuses").replaceChildren(
    ...data.statuses.map((s) => {
      const replaced = s.replaced_by.length ? `, diganti ${s.replaced_by.join(", ")}` : "";
      return item(`${s.reference}: ${STATUSES[s.status]}${replaced}`, s.status);
    }),
  );
  element("status-block").hidden = data.statuses.length === 0;
  element("sources").replaceChildren(...data.sources.map(sourceItem));
  element("source-block").hidden = data.sources.length === 0;
  element("web").textContent = data.web_checked ? "Web sudah dicek." : "Web tidak dicek.";
  element("disclaimer").textContent = data.disclaimer;
  element("request-id").textContent = `ID permintaan: ${data.request_id}`;
  show("result");
}

element("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = element("question").value.trim();
  if (!question) return showError("Pertanyaan tidak boleh kosong.");
  const body = { question };
  if (element("as-of").value) body.as_of = element("as-of").value;
  element("submit").disabled = true;
  show("loading");
  try {
    const response = await fetch("/v1/questions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const data = await response.json();
    if (!response.ok) return showError(`${data.message} (ID: ${data.request_id})`);
    render(data);
  } catch {
    showError("Server tidak dapat dihubungi atau terlalu lama merespons.");
  } finally {
    element("submit").disabled = false;
  }
});
