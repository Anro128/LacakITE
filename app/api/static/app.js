"use strict";

// All server text is inserted with textContent, so nothing is interpreted as HTML.
const OUTCOMES = {
  answered: ["Dijawab", "success"],
  not_found: ["Tidak ditemukan", "attention"],
  clarification: ["Perlu diperjelas", "accent"],
  refused: ["Di luar cakupan", "neutral"],
};
const STATUSES = {
  in_force: ["Berlaku", "success"],
  amended: ["Diubah", "accent"],
  revoked: ["Dicabut", "danger"],
  unverified: ["Belum diverifikasi", "attention"],
};
const WEB_LABEL = "Temuan web (belum diverifikasi di database):";
const MARKER = /^\[([VCRW]\d+)\]$/;
const TIMEOUT_MS = 35000;
const RETRYABLE = new Set([429, 503]);

const log = document.getElementById("log");
const welcome = document.getElementById("welcome");
const form = document.getElementById("form");
const input = document.getElementById("question");
const asOfInput = document.getElementById("as-of");
const submit = document.getElementById("submit");
const reset = document.getElementById("reset");
const counter = document.getElementById("counter");

let busy = false;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function label(text, tone) {
  return el("span", `label ${tone}`, text);
}

function scrollToEnd() {
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  log.scrollTo({ top: log.scrollHeight, behavior: calm ? "auto" : "smooth" });
}

function message(kind, author, headExtras, body, foot) {
  const box = el("div", "box");
  const head = el("div", "box-head");
  head.append(el("strong", "", author), ...headExtras);
  box.append(head, body);
  if (foot) box.append(foot);
  const row = el("article", `msg ${kind}`);
  row.append(el("div", "avatar", author[0]), box);
  log.append(row);
  scrollToEnd();
  return row;
}

function body(...children) {
  const node = el("div", "box-body");
  node.append(...children);
  return node;
}

// Readers see 1, 2, 3 in order of first mention; the API codes (V11, C87) stay internal.
function numberSources(data) {
  const numbers = {};
  const add = (id) => {
    if (!(id in numbers)) numbers[id] = Object.keys(numbers).length + 1;
  };
  for (const part of data.answer.split(/(\[[VCRW]\d+\])/)) {
    const match = MARKER.exec(part);
    if (match) add(match[1]);
  }
  for (const source of data.sources) add(source.id);
  return numbers;
}

// Turns "[V11]" markers into numbered chips that highlight the source they point to.
function paragraph(text, view) {
  const node = el("p");
  for (const part of text.split(/(\[[VCRW]\d+\])/)) {
    const match = MARKER.exec(part);
    if (!match) {
      node.append(part);
      continue;
    }
    const id = match[1];
    const chip = el("button", `ref${id[0] === "W" ? " web" : ""}`, view.numbers[id] ?? id);
    chip.type = "button";
    chip.title = "Lihat sumber";
    chip.addEventListener("click", () => highlight(view.rows[id]));
    node.append(chip);
  }
  return node;
}

function highlight(item) {
  if (!item) return;
  item.scrollIntoView({ block: "nearest" });
  item.classList.add("hit");
  setTimeout(() => item.classList.remove("hit"), 1600);
}

function textBlocks(text, view) {
  return text.split(/\n{2,}/).filter(Boolean).map((chunk) => paragraph(chunk, view));
}

function answerBody(data, view) {
  const [main, web] = data.answer.split(WEB_LABEL);
  const nodes = textBlocks(main.trim(), view);
  if (web !== undefined) {
    const quote = el("blockquote", "web-findings");
    quote.append(el("strong", "", WEB_LABEL), ...textBlocks(web.trim(), view));
    nodes.push(quote);
  }
  return nodes;
}

function statusList(statuses) {
  const list = el("ul", "statuses");
  for (const s of statuses) {
    const [text, tone] = STATUSES[s.status];
    const row = el("li");
    row.append(el("span", "name mono", s.reference), label(text, tone));
    if (s.replaced_by.length) row.append(el("span", "muted", `diganti ${s.replaced_by.join(", ")}`));
    list.append(row);
  }
  return list;
}

function sourceList(items, numbers) {
  const list = el("ul", "sources");
  const byId = {};
  const ordered = [...items].sort((a, b) => numbers[a.id] - numbers[b.id]);
  for (const s of ordered) {
    const row = el("li");
    const text = el("div", "src");
    const url = new URL(s.url);
    if (url.protocol === "https:") {
      const link = el("a", "", s.title);
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      text.append(link);
    } else {
      text.append(s.title);
    }
    if (s.origin === "web") text.append(" ", label("web, belum diverifikasi", "attention"));
    const number = el("span", "id mono", `[${numbers[s.id]}]`);
    number.title = `Kode API: ${s.id}`;
    row.append(number, text);
    list.append(row);
    byId[s.id] = row;
  }
  return [list, byId];
}

function renderAnswer(data) {
  const [text, tone] = OUTCOMES[data.outcome];
  const numbers = numberSources(data);
  const [sourcesNode, rows] = data.sources.length ? sourceList(data.sources, numbers) : [null, {}];
  const parts = answerBody(data, { numbers, rows });
  if (data.statuses.length) parts.push(el("h3", "", "Status ketentuan"), statusList(data.statuses));
  if (sourcesNode) parts.push(el("h3", "", "Sumber"), sourcesNode);
  const foot = el("div", "box-foot");
  foot.append(
    el("span", "", data.disclaimer),
    el("span", "", data.web_checked ? "Web sudah dicek" : "Web tidak dicek"),
    el("span", "mono", `ID ${data.request_id}`),
  );
  return message("bot", "LacakITE", [label(text, tone)], body(...parts), foot);
}

function renderProblem(text, retry) {
  const parts = [el("p", "", text)];
  if (retry) {
    const button = el("button", "btn", "Coba lagi");
    button.type = "button";
    button.addEventListener("click", retry);
    parts.push(button);
  }
  return message("bot problem", "LacakITE", [label("Gagal", "danger")], body(...parts));
}

function renderPending() {
  const dots = el("span", "dots");
  dots.append(el("span", "", "."), el("span", "", "."), el("span", "", "."));
  const text = el("p");
  text.append("Mencari jawaban", dots);
  const row = message("bot", "LacakITE", [], body(text));
  row.setAttribute("aria-busy", "true");
  return row;
}

function setBusy(state) {
  busy = state;
  submit.disabled = state;
}

async function send(question, asOf, echo = true) {
  if (busy) return;
  welcome.hidden = true;
  reset.hidden = false;
  if (echo) {
    const extras = asOf ? [label(`Per ${asOf}`, "accent")] : [];
    message("user", "Anda", extras, body(el("p", "", question)));
  }
  setBusy(true);
  const pending = renderPending();
  const again = () => send(question, asOf, false);
  try {
    const payload = asOf ? { question, as_of: asOf } : { question };
    const response = await fetch("/v1/questions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const data = await response.json();
    pending.remove();
    if (response.ok) renderAnswer(data);
    else renderProblem(`${data.message} (ID: ${data.request_id})`, RETRYABLE.has(response.status) ? again : null);
  } catch {
    pending.remove();
    renderProblem("Server tidak dapat dihubungi atau terlalu lama merespons.", again);
  } finally {
    setBusy(false);
    input.focus();
  }
}

function resize() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 200)}px`;
  counter.textContent = input.value.length >= 800 ? `${input.value.length}/1000` : "";
}

function ask() {
  const question = input.value.trim();
  if (!question || busy) return;
  const asOf = asOfInput.value;
  input.value = "";
  resize();
  send(question, asOf);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  ask();
});
input.addEventListener("input", resize);
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    ask();
  }
});
for (const button of document.querySelectorAll(".example")) {
  button.addEventListener("click", () => {
    input.value = button.textContent;
    ask();
  });
}
reset.addEventListener("click", () => {
  if (busy) return;
  for (const row of log.querySelectorAll(".msg")) row.remove();
  welcome.hidden = false;
  reset.hidden = true;
  input.focus();
});
input.focus();
