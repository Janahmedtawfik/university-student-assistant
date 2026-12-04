// The conversation. All text is inserted with textContent, never as HTML.
const chat = document.querySelector(".chat");
const log = document.getElementById("log");
const composer = document.getElementById("composer");
const input = document.getElementById("message");
const send = document.getElementById("send");

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function bubble(who, cls) {
  const message = el("div", null, "message " + cls);
  const body = el("div", null, "body");
  message.append(el("div", who, "who"), body);
  log.appendChild(message);
  return body;
}

function listOf(items) {
  const list = el("ul", null, "plain");
  items.forEach((item) => list.appendChild(el("li", item)));
  return list;
}

function tableOf(table) {
  const wrap = el("div", null, "table-wrap");
  const node = el("table", null, "stack");
  const head = node.createTHead().insertRow();
  table.columns.forEach((c) => head.appendChild(el("th", c)));
  const body = node.createTBody();
  table.rows.forEach((values) => {
    const row = body.insertRow();
    values.forEach((value, i) => { const cell = row.insertCell(); cell.textContent = value; cell.dataset.label = table.columns[i]; });
  });
  wrap.appendChild(node);
  return wrap;
}

function expandable(title, content) {
  const details = el("details");
  details.append(el("summary", title, "small"), content);
  return details;
}

function showReply(reply) {
  const body = bubble("Assistant", "assistant");
  body.appendChild(el("p", reply.text));
  if (reply.table) body.appendChild(tableOf(reply.table));
  if (reply.chart && window.Plotly) {
    const node = el("div", null, "chart");
    body.appendChild(node);
    CHART.gpa(node, reply.chart);
  }
  if (reply.items.length) body.appendChild(listOf(reply.items));
  if (reply.note) body.appendChild(el("p", reply.note, "small muted"));
  if (reply.links.length) {
    const line = el("p", null, "small");
    reply.links.filter((url) => url.startsWith("https://")).forEach((url, i) => {
      const link = el("a", `Source ${i + 1}`);
      link.href = url; link.target = "_blank"; link.rel = "noopener noreferrer";
      line.append(link, " ");
    });
    body.appendChild(line);
  }
  if (reply.calculation.length) body.appendChild(expandable("How this was calculated", listOf(reply.calculation)));
  if (Object.keys(reply.details).length) body.appendChild(expandable("Technical details", listOf(Object.entries(reply.details).map(([k, v]) => `${k}: ${v}`))));
  log.querySelectorAll(".chips.follow").forEach((n) => n.remove());
  if (reply.suggestions.length) {
    const chips = el("div", null, "chips follow");
    reply.suggestions.forEach((text) => { const b = el("button", text); b.type = "button"; b.dataset.ask = text; chips.appendChild(b); });
    body.appendChild(chips);
  }
}

function showStudent(text) { bubble("You", "student").textContent = text; }

async function ask(text) {
  if (!text.trim() || send.disabled) return;
  showStudent(text);
  const own = log.lastElementChild.querySelector(".body");
  const waiting = el("p", "Looking up your answer...", "thinking");
  log.appendChild(waiting);
  send.disabled = true;
  input.value = "";
  log.scrollTop = log.scrollHeight;
  try {
    const response = await fetch(chat.dataset.endpoint, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": chat.dataset.token }, body: JSON.stringify({ message: text }) });
    if (response.status === 401) { window.location.href = "/login"; return; }
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    own.textContent = data.message;
    waiting.remove();
    const before = log.scrollHeight;
    showReply(data.reply);
    log.scrollTop = before - 80;
  } catch (error) {
    waiting.remove();
    bubble("Assistant", "assistant").appendChild(el("div", error.message || "The answer could not be loaded. Check your connection and try again.", "notice danger"));
    input.value = text;
  } finally {
    send.disabled = false;
    input.focus();
  }
}

composer.addEventListener("submit", (event) => { event.preventDefault(); ask(input.value); });
input.addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); ask(input.value); } });
log.addEventListener("click", (event) => { const button = event.target.closest("button[data-ask]"); if (button) ask(button.dataset.ask); });

JSON.parse(document.getElementById("history").textContent).forEach((item) => {
  if (item.role === "student") showStudent(item.text); else showReply(item);
});
log.scrollTop = log.scrollHeight;
