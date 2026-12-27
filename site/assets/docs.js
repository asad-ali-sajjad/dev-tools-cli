const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const root = document.documentElement;

// Theme sync (initial, toggle, cross-tab storage, and bfcache restore)
const themeBtn = $("#theme");
const applyTheme = (mode) => {
  const next = mode === "dark" ? "dark" : "light";
  root.dataset.theme = next;
  if (themeBtn) {
    themeBtn.setAttribute("aria-pressed", String(next === "dark"));
    themeBtn.setAttribute("aria-label", next === "dark" ? "Switch to light theme" : "Switch to dark theme");
  }
};
const readSavedTheme = () => {
  try {
    const saved = localStorage.getItem("theme");
    return saved === "dark" || saved === "light" ? saved : null;
  } catch {
    return null;
  }
};
const writeSavedTheme = (mode) => {
  try {
    localStorage.setItem("theme", mode);
  } catch {}
};

applyTheme(
  root.dataset.theme === "dark" || root.dataset.theme === "light"
    ? root.dataset.theme
    : readSavedTheme() || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")
);

if (themeBtn) {
  themeBtn.addEventListener("click", () => {
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(next);
    writeSavedTheme(next);
  });
}

addEventListener("storage", (e) => {
  if (e.key === "theme" && (e.newValue === "dark" || e.newValue === "light")) {
    applyTheme(e.newValue);
  }
});

addEventListener("pageshow", () => {
  const saved = readSavedTheme();
  if (saved) applyTheme(saved);
});

// Mobile menu
const menu = $("#menu");
const nav = $("#nav");
const setMenu = (open) => {
  if (!menu || !nav) return;
  nav.classList.toggle("open", open);
  menu.setAttribute("aria-expanded", String(open));
  menu.textContent = open ? "Close" : "Menu";
};

if (menu && nav) {
  menu.addEventListener("click", () => setMenu(!nav.classList.contains("open")));
  nav.addEventListener("click", (e) => {
    if (e.target.closest("a")) setMenu(false);
  });
  addEventListener("keydown", (e) => {
    if (e.key === "Escape" && nav.classList.contains("open")) {
      setMenu(false);
      menu.focus();
    }
  });
}

// Copy buttons
const copyTimers = new WeakMap();
document.addEventListener("click", async (e) => {
  const button = e.target.closest("[data-copy]");
  if (!button) return;
  const target = document.getElementById(button.dataset.copy || "");
  if (!target) return;

  const label = button.dataset.label || (button.dataset.label = button.textContent);
  let message = "Copied";
  try {
    await navigator.clipboard.writeText(target.textContent || "");
  } catch {
    message = "Select the text to copy";
  }

  const announce = $("#announce");
  button.textContent = message;
  if (announce) announce.textContent = message;

  const prevTimer = copyTimers.get(button);
  if (prevTimer) clearTimeout(prevTimer);
  const timer = setTimeout(() => {
    button.textContent = label;
    if (announce) announce.textContent = "";
    copyTimers.delete(button);
  }, 1800);
  copyTimers.set(button, timer);
});

// Scroll progress & TOC highlight
const progress = $("#progress");
const sections = $$("main section[id]");
const tocLinks = $$(".toc a");

function onScroll() {
  if (progress) {
    const max = root.scrollHeight - innerHeight;
    progress.style.transform = `scaleX(${max > 0 ? Math.min(1, Math.max(0, scrollY / max)) : 0})`;
  }
  const active = sections.filter((s) => s.getBoundingClientRect().top < innerHeight * 0.4).pop();
  tocLinks.forEach((a) => {
    if (active && a.hash === `#${active.id}`) a.setAttribute("aria-current", "location");
    else a.removeAttribute("aria-current");
  });
}
addEventListener("scroll", onScroll, { passive: true });
onScroll();

// Builder 1: tree-md command builder
const sampleEl = $("#sample");
const builderEl = $("#builder");
if (sampleEl && builderEl && $("#b-line") && $("#b-tree")) {
  const sample = JSON.parse(sampleEl.textContent || "{}");
  const skipped = new Set(["node_modules", ".git", "dist", "build", "__pycache__"]);

  function draw(folder, ignored, max, depth = 1, prefix = "") {
    const entries = Object.entries(folder)
      .filter(([name, child]) => !ignored.has(name) && (child ? !skipped.has(name) : !/\.(log|pyc|zip)$/i.test(name)))
      .sort(([a, x], [b, y]) => Number(!x) - Number(!y) || a.toLowerCase().localeCompare(b.toLowerCase()));
    return entries.flatMap(([name, child], i) => {
      const last = i === entries.length - 1;
      const line = `${prefix}${last ? "└── " : "├── "}${name}${child ? "/" : ""}`;
      if (!child || (max && depth >= max)) return [line];
      return [line, ...draw(child, ignored, max, depth + 1, prefix + (last ? "    " : "│   "))];
    });
  }

  function updateTree() {
    const preview = Boolean($("#b-preview")?.checked);
    $$("[data-writes]").forEach((el) => { el.disabled = preview; });
    const parts = ["tree-md"];
    $$("[data-flag]:checked:not(:disabled)").forEach((el) => parts.push(el.dataset.flag));
    const depth = $("#b-depth")?.value || "";
    const names = ($("#b-ignore")?.value || "").trim().split(/\s+/).filter(Boolean);
    const out = ($("#b-out")?.value || "").trim();
    if (depth) parts.push("-d", depth);
    if (out && !preview) parts.push("-o", /\s/.test(out) ? `"${out}"` : out);
    if (names.length) parts.push("-i", ...names);
    $("#b-line").textContent = parts.join(" ");
    const ignored = new Set(names.map((n) => n.replace(/\/$/, "")));
    $("#b-tree").textContent = ["my-app/", ...draw(sample, ignored, Number(depth))].join("\n");
  }
  builderEl.addEventListener("input", updateTree);
  builderEl.addEventListener("change", updateTree);
  updateTree();
}

// Builder 2: snap command builder
const snapLine = $("#snap-line");
if (builderEl && snapLine) {
  const clean = (text, fallback) =>
    text.trim().replace(/[^a-zA-Z0-9._-]+/g, "-").replace(/^-+|-+$/g, "") || fallback;

  function updateSnap() {
    const mode = $('input[name="mode"]:checked')?.value || "";
    const tagInput = $("#s-tag");
    const nameInput = $("#s-name");
    const yesInput = $("#s-yes");
    [tagInput, nameInput, yesInput].forEach((el) => { if (el) el.disabled = Boolean(mode); });

    const rawTag = (tagInput?.value || "").trim();
    const tag = rawTag ? clean(rawTag, "v1") : "";
    const parts = ["snap"];
    if (mode) {
      parts.push(mode);
    } else {
      if (tag) parts.push(tag);
      if (yesInput?.checked) parts.push("-y");
    }
    snapLine.textContent = parts.join(" ");

    const resultEl = $("#snap-result");
    if (resultEl) {
      const project = clean((nameInput?.value || "").toLowerCase(), "project");
      const date = new Date().toLocaleDateString("en-CA");
      resultEl.textContent =
        mode === "--scan-only" ? "Reports possible secrets. No zip is made."
          : mode === "--env-only" ? "Updates .env.example. No zip is made."
          : `Default file name: ${project}-${tag || "v1"}-${date}.zip`;
    }
  }
  builderEl.addEventListener("input", updateSnap);
  builderEl.addEventListener("change", updateSnap);
  updateSnap();
}

// Builder 3: simple [data-builder] command builders
$$("[data-builder]").forEach((box) => {
  const lineEl = box.querySelector("[data-line]");
  if (!lineEl) return;
  const update = () => {
    const parts = [box.dataset.builder, box.querySelector("[data-path]")?.value.trim()];
    box.querySelectorAll("[data-flag]:checked").forEach((el) => parts.push(el.dataset.flag));
    box.querySelectorAll("[data-arg]").forEach((el) => {
      if (el.value.trim()) parts.push(el.dataset.arg, el.value.trim());
    });
    lineEl.textContent = parts.filter(Boolean).join(" ");
  };
  box.addEventListener("input", update);
  box.addEventListener("change", update);
  update();
});

// Links to all tool guides (guarded against duplicates)
const mainEl = $("#main");
if (mainEl && !mainEl.querySelector(".pills")) {
  const more = document.createElement("div");
  more.className = "pills";
  const currentSlug = location.pathname.split("/").pop()?.replace(/\.html$/, "") || "";
  ["snap", "tree-md", "ctx", "clean-repo", "todo", "grab", "bundle", "split"].forEach((tool) => {
    const link = document.createElement("a");
    link.className = "btn";
    link.href = `${tool}.html`;
    link.textContent = tool;
    if (currentSlug === tool) link.setAttribute("aria-current", "page");
    more.append(link);
  });
  mainEl.append(more);
}