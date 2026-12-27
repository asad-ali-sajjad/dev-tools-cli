const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const root = document.documentElement;

// Theme and mobile menu
if (!root.dataset.theme) root.dataset.theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
$("#theme").onclick = () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch {}
};
const menu = $("#menu"), nav = $("#nav");
const setMenu = (open) => {
  nav.classList.toggle("open", open);
  menu.setAttribute("aria-expanded", open);
  menu.textContent = open ? "Close" : "Menu";
};
menu.onclick = () => setMenu(!nav.classList.contains("open"));
nav.addEventListener("click", (e) => e.target.closest("a") && setMenu(false));
addEventListener("keydown", (e) => {
  if (e.key === "Escape" && nav.classList.contains("open")) { setMenu(false); menu.focus(); }
});

// Copy buttons
document.addEventListener("click", async (e) => {
  const button = e.target.closest("[data-copy]");
  if (!button) return;
  const label = button.dataset.label || (button.dataset.label = button.textContent);
  let message = "Copied";
  try { await navigator.clipboard.writeText(document.getElementById(button.dataset.copy).textContent); }
  catch { message = "Select the text to copy"; }
  button.textContent = $("#announce").textContent = message;
  setTimeout(() => { button.textContent = label; $("#announce").textContent = ""; }, 1800);
});

// Scroll progress & TOC highlight
function onScroll() {
  const max = root.scrollHeight - innerHeight;
  $("#progress").style.transform = `scaleX(${max > 0 ? Math.min(1, Math.max(0, scrollY / max)) : 0})`;
  const active = $$("main section[id]").filter((s) => s.getBoundingClientRect().top < innerHeight * 0.4).pop();
  $$(".toc a").forEach((a) => {
    if (active && a.hash === `#${active.id}`) a.setAttribute("aria-current", "location");
    else a.removeAttribute("aria-current");
  });
}
addEventListener("scroll", onScroll, { passive: true });
onScroll();

// Builder 1: tree-md command builder
if ($("#sample")) {
  const sample = JSON.parse($("#sample").textContent);
  const skipped = ["node_modules", ".git", "dist", "build", "__pycache__"];

  function draw(folder, ignored, max, depth = 1, prefix = "") {
    const entries = Object.entries(folder)
      .filter(([name, child]) => !ignored.has(name) && (child ? !skipped.includes(name) : !/\.(log|pyc|zip)$/i.test(name)))
      .sort(([a, x], [b, y]) => Number(!x) - Number(!y) || a.toLowerCase().localeCompare(b.toLowerCase()));
    return entries.flatMap(([name, child], i) => {
      const last = i === entries.length - 1;
      const line = `${prefix}${last ? "└── " : "├── "}${name}${child ? "/" : ""}`;
      if (!child || (max && depth >= max)) return [line];
      return [line, ...draw(child, ignored, max, depth + 1, prefix + (last ? "    " : "│   "))];
    });
  }

  function update() {
    const preview = $("#b-preview").checked;
    $$("[data-writes]").forEach((el) => { el.disabled = preview; });
    const parts = ["tree-md"];
    $$("[data-flag]:checked:not(:disabled)").forEach((el) => parts.push(el.dataset.flag));
    const depth = $("#b-depth").value;
    const names = $("#b-ignore").value.trim().split(/\s+/).filter(Boolean);
    const out = $("#b-out").value.trim();
    if (depth) parts.push("-d", depth);
    if (out && !preview) parts.push("-o", /\s/.test(out) ? `"${out}"` : out);
    if (names.length) parts.push("-i", ...names);
    $("#b-line").textContent = parts.join(" ");
    const ignored = new Set(names.map((n) => n.replace(/\/$/, "")));
    $("#b-tree").textContent = ["my-app/", ...draw(sample, ignored, Number(depth))].join("\n");
  }
  $("#builder").addEventListener("input", update);
  $("#builder").addEventListener("change", update);
  update();
}

// Builder 2: snap command builder
if ($("#snap-line")) {
  const clean = (text, fallback) =>
    text.trim().replace(/[^a-zA-Z0-9._-]+/g, "-").replace(/^-+|-+$/g, "") || fallback;
  function updateSnap() {
    const mode = $('input[name="mode"]:checked').value;
    ["#s-tag", "#s-name", "#s-yes"].forEach((id) => { $(id).disabled = Boolean(mode); });
    const tag = $("#s-tag").value.trim() ? clean($("#s-tag").value, "v1") : "";
    const parts = ["snap"];
    if (mode) parts.push(mode);
    else {
      if (tag) parts.push(tag);
      if ($("#s-yes").checked) parts.push("-y");
    }
    $("#snap-line").textContent = parts.join(" ");
    const project = clean($("#s-name").value.toLowerCase(), "project");
    const date = new Date().toLocaleDateString("en-CA");
    $("#snap-result").textContent = mode === "--scan-only" ? "Reports possible secrets. No zip is made."
      : mode === "--env-only" ? "Updates .env.example. No zip is made."
      : `Default file name: ${project}-${tag || "v1"}-${date}.zip`;
  }
  $("#builder").addEventListener("input", updateSnap);
  $("#builder").addEventListener("change", updateSnap);
  updateSnap();
}

// Builder 3: simple [data-builder] command builders
$$("[data-builder]").forEach((box) => {
  const update = () => {
    const parts = [box.dataset.builder, box.querySelector("[data-path]")?.value.trim()];
    box.querySelectorAll("[data-flag]:checked").forEach((el) => parts.push(el.dataset.flag));
    box.querySelectorAll("[data-arg]").forEach((el) => {
      if (el.value.trim()) parts.push(el.dataset.arg, el.value.trim());
    });
    box.querySelector("[data-line]").textContent = parts.filter(Boolean).join(" ");
  };
  box.addEventListener("input", update);
  box.addEventListener("change", update);
  update();
});

// Links to all tool guides
const more = document.createElement("div");
more.className = "pills";
["snap", "tree-md", "ctx", "clean-repo", "todo", "grab", "bundle", "split"].forEach((tool) => {
  const link = document.createElement("a");
  link.className = "btn";
  link.href = `${tool}.html`;
  link.textContent = tool;
  if (location.pathname.includes(`/${tool}`)) link.setAttribute("aria-current", "page");
  more.append(link);
});
$("#main")?.append(more);