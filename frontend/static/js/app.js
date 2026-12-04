// Mobile navigation.
const menu = document.getElementById("menu");
const sidebar = document.getElementById("sidebar");
if (menu && sidebar) {
  const set = (open) => { sidebar.classList.toggle("open", open); menu.setAttribute("aria-expanded", String(open)); };
  menu.addEventListener("click", () => set(!sidebar.classList.contains("open")));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && sidebar.classList.contains("open")) { set(false); menu.focus(); } });
}

// What-if calculator.
const form = document.getElementById("whatif");
if (form) {
  const result = document.getElementById("whatif-result");
  const line = (tag, text, cls) => { const node = document.createElement(tag); node.textContent = text; if (cls) node.className = cls; return node; };
  document.getElementById("add-row").addEventListener("click", () => {
    const rows = form.querySelectorAll(".scenario-row");
    if (rows.length < 8) document.getElementById("scenario").appendChild(rows[0].cloneNode(true));
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const changes = {};
    form.querySelectorAll(".scenario-row").forEach((row) => { changes[row.querySelector(".course").value] = row.querySelector(".grade").value; });
    result.replaceChildren(line("p", "Calculating...", "muted"));
    try {
      const response = await fetch(form.dataset.endpoint, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": form.dataset.token }, body: JSON.stringify({ changes }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "The calculation failed.");
      const headline = data.before === null ? `Estimated cumulative GPA: ${data.after.toFixed(2)}`
        : `Cumulative GPA ${data.before.toFixed(2)} to ${data.after.toFixed(2)} (${data.difference >= 0 ? "+" : ""}${data.difference.toFixed(2)})`;
      const list = line("ul", "", "plain muted");
      data.assumptions.forEach((text) => list.appendChild(line("li", text)));
      const box = line("div", "", "notice");
      box.append(line("strong", headline), list);
      result.replaceChildren(box);
    } catch (error) {
      result.replaceChildren(line("div", error.message || "The calculation failed.", "notice danger"));
    }
  });
}
