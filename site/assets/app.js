const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const make = (tag, text) => {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  return el;
};
const still = matchMedia("(prefers-reduced-motion: reduce)");

const COMMANDS = {
  snap: {
    group: "Maintain",
    desc: "Creates a clean, versioned zip of your source.",
    points: ["Skips heavy build folders", "Leaves out .env files", "Warns about possible secrets"],
    flags: [["-y", "No questions"], ["--scan-only", "Secret scan only"], ["--env-only", "Update .env.example only"]],
    out: "Scanning project...\nSnapshot created: my-app-v1-snapshot.zip",
  },
  "tree-md": {
    group: "Understand",
    desc: "Maps your folders into Markdown and HTML.",
    points: ["Sorted, readable tree", "Keeps earlier versions", "Interactive HTML viewer"],
    flags: [["-p", "Preview only"], ["-d 2", "Two levels deep"], ["--no-html", "Markdown only"], ["--no-archive", "Skip history"]],
    out: "my-app/\n├── src/\n│   └── main.py\n└── README.md",
  },
  ctx: {
    group: "Understand",
    desc: "Packs source files into one bundle for an AI model.",
    points: ["Markdown or tagged text", "Copies to the clipboard", "Skips lockfiles and binaries"],
    flags: [["-g", "Git changes"], ["--staged", "Staged only"], ["-i", "Pick files"], ["-n", "Line numbers"], ["--txt", "Tagged text"], ["-o", "Save to file"], ["--no-clip", "Don't copy"]],
    out: "Packing source files...\nCopied to clipboard.",
  },
  "clean-repo": {
    group: "Maintain",
    desc: "Frees disk space from dependencies, builds and caches.",
    points: ["Shows sizes first", "Skips Git-tracked content", "Asks before deleting"],
    flags: [["-d", "Dry run"], ["-r", "All folder depths"], ["--keep-venv", "Keep virtual environments"], ["--cache-only", "Keep dependencies"]],
    out: "Found: dist/, __pycache__/\nSimulation only: nothing deleted.",
  },
  todo: {
    group: "Understand",
    desc: "Collects action comments from your code.",
    points: ["Six comment tags", "Grouped by file and line", "Markdown checklist export"],
    flags: [["-t fixme bug", "Urgent tags only"], ["-g", "Git changes"], ["-o", "Export TODOS.md"], ["--strict", "Fail on FIXME or BUG"]],
    out: "src/main.py\n  L12 [TODO] add retry\n  L40 [BUG]  handle empty input",
  },
  grab: {
    group: "Files & HTML",
    desc: "Pick files by number and bundle only those.",
    points: ["Search and select", "Cart with size estimate", "Markdown or text output"],
    flags: [["--txt", "Plain text"], ["-n", "Line numbers"], ["--no-clip", "Don't copy"]],
    out: "Picker opened. Type file numbers, then press Enter.",
  },
  bundle: {
    group: "Files & HTML",
    desc: "Combines HTML, CSS and JavaScript into one file.",
    points: ["Single file to share", "Resolves partials", "Can embed local images"],
    flags: [["--compact", "Trim blank lines"], ["--portable", "Embed images"], ["--dry-run", "Preview only"], ["-y", "No questions"]],
    out: "Bundling HTML and assets...",
  },
  split: {
    group: "Files & HTML",
    desc: "Breaks a large HTML file into separate files.",
    points: ["Separate CSS and JavaScript", "Optional page partials", "Keeps your original"],
    flags: [["--deep", "Partials too"], ["--dry-run", "Preview only"], ["-y", "No questions"]],
    out: "Splitting HTML into files...",
  },
};
const names = Object.keys(COMMANDS);

// Theme toggle with persistence + cross-tab & bfcache sync
const root = document.documentElement;
const dark = matchMedia("(prefers-color-scheme: dark)");
const themeBtn = $("#theme");

const readTheme = () => {
  try {
    const v = localStorage.getItem("theme");
    return v === "dark" || v === "light" ? v : null;
  } catch {
    return null;
  }
};
const writeTheme = (v) => {
  try {
    localStorage.setItem("theme", v);
  } catch {}
};
const applyTheme = (mode) => {
  const next = mode === "dark" ? "dark" : "light";
  root.dataset.theme = next;
  if (themeBtn) {
    themeBtn.setAttribute("aria-pressed", String(next === "dark"));
    themeBtn.setAttribute("aria-label", next === "dark" ? "Switch to light theme" : "Switch to dark theme");
  }
};

applyTheme(root.dataset.theme === "dark" || root.dataset.theme === "light" ? root.dataset.theme : readTheme() || (dark.matches ? "dark" : "light"));

if (themeBtn) {
  themeBtn.addEventListener("click", () => {
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(next);
    writeTheme(next);
  });
}
addEventListener("storage", (e) => {
  if (e.key === "theme" && (e.newValue === "dark" || e.newValue === "light")) applyTheme(e.newValue);
});
addEventListener("pageshow", () => {
  const saved = readTheme();
  if (saved) applyTheme(saved);
});

// Responsive mobile navigation
const menu = $("#menu"), nav = $("#nav");
const setMenu = (open) => {
  if (!menu || !nav) return;
  nav.classList.toggle("open", open);
  menu.setAttribute("aria-expanded", String(open));
  menu.textContent = open ? "Close" : "Menu";
};
if (menu && nav) {
  menu.addEventListener("click", () => setMenu(!nav.classList.contains("open")));
  nav.addEventListener("click", (e) => { if (e.target.closest("a")) setMenu(false); });
  addEventListener("keydown", (e) => {
    if (e.key === "Escape" && nav.classList.contains("open")) { setMenu(false); menu.focus(); }
  });
}

// Clipboard copy feedback
const copyTimers = new WeakMap();
document.addEventListener("click", async (e) => {
  const button = e.target.closest("[data-copy]");
  if (!button) return;
  const target = document.getElementById(button.dataset.copy || "");
  if (!target) return;

  const label = button.dataset.label || (button.dataset.label = button.textContent);
  let message = "Copied";
  try { await navigator.clipboard.writeText(target.textContent || ""); }
  catch { message = "Select the text to copy"; }

  const announce = $("#announce");
  button.textContent = message;
  if (announce) announce.textContent = message;

  const prev = copyTimers.get(button);
  if (prev) clearTimeout(prev);
  const timer = setTimeout(() => {
    button.textContent = label;
    if (announce) announce.textContent = "";
    copyTimers.delete(button);
  }, 1800);
  copyTimers.set(button, timer);
});

// Interactive command explorer
let current = names[0];
const list = $("#cmd-tabs"), panel = $("#cmd-panel");
const updateLine = () => {
  const line = $("#cmd-line");
  if (!line) return;
  const chosen = $$("#cmd-flags input:checked").map((box) => box.value);
  line.textContent = [current, ...chosen].join(" ");
};
function show(name) {
  if (!list || !panel || !Object.hasOwn(COMMANDS, name)) return;
  current = name;
  const c = COMMANDS[name];
  [...list.children].forEach((tab) => {
    const on = tab.textContent === name;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
    if (on) panel.setAttribute("aria-labelledby", tab.id);
  });
  if ($("#cmd-group")) $("#cmd-group").textContent = c.group;
  if ($("#cmd-name")) $("#cmd-name").textContent = name;
  if ($("#cmd-desc")) $("#cmd-desc").textContent = c.desc;
  if ($("#cmd-points")) $("#cmd-points").replaceChildren(...c.points.map((p) => make("li", p)));

  const flagsBox = $("#cmd-flags");
  if (flagsBox) {
    const rows = c.flags.map(([flag, text]) => {
      const label = make("label"), box = make("input");
      box.type = "checkbox";
      box.value = flag;
      box.addEventListener("change", updateLine);
      label.append(box, make("code", flag), text);
      return label;
    });
    flagsBox.replaceChildren(make("legend", "Options"), ...rows);
    flagsBox.hidden = !rows.length;
  }
  updateLine();

  const docsLink = $("#cmd-docs");
  if (docsLink) {
    docsLink.hidden = false;
    docsLink.href = `docs/${name}.html`;
    docsLink.textContent = `Read ${name} docs →`;
  }

  panel.classList.remove("swap");
  void panel.offsetWidth;
  if (!still.matches) panel.classList.add("swap");
}
if (list && panel) {
  names.forEach((name) => {
    const tab = make("button", name);
    tab.type = "button";
    tab.id = `tab-${name}`;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", "cmd-panel");
    tab.addEventListener("click", () => show(name));
    list.append(tab);
  });
  list.addEventListener("keydown", (e) => {
    const i = names.indexOf(current);
    const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: names.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    const name = names[(next + names.length) % names.length];
    show(name);
    document.getElementById(`tab-${name}`)?.focus();
  });
  show(current);
}

// Simulated terminal playground
const log = $("#log"), input = $("#input"), form = $("#form"), quick = $("#quick"), history = [];
let cursor = 0;
function print(text) {
  if (!log) return;
  log.append(text + "\n");
  log.scrollTop = log.scrollHeight;
}
function run(raw) {
  const line = raw.trim();
  if (!line) return;
  history.push(line);
  cursor = history.length;
  if (line === "clear") { if (log) log.textContent = ""; return; }
  print(`> ${line}`);
  let [name, ...args] = line.split(/\s+/);
  if (name === "dev-tools") name = args.shift();
  if (line === "help") print(`Commands: ${names.join(", ")}\nAlso: clear, or add --help to any command.`);
  else if (!name || !Object.hasOwn(COMMANDS, name)) print("Unknown command. Type help.");
  else if (args.includes("--help") || args.includes("-h")) {
    const c = COMMANDS[name];
    print(`${name}: ${c.desc}\n${c.flags.map((f) => `  ${f[0]}  ${f[1]}`).join("\n")}`);
  } else print(COMMANDS[name].out);
  print("");
}
if (form && input) {
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    run(input.value);
    input.value = "";
  });
  input.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
    e.preventDefault();
    cursor = Math.max(0, Math.min(history.length, cursor + (e.key === "ArrowUp" ? -1 : 1)));
    input.value = history[cursor] || "";
  });
}
if (quick) {
  ["help", "tree-md -p", "ctx -g", "clean-repo -d", "todo", "grab --txt", "bundle --compact", "split --dry-run", "clear"].forEach((command) => {
    const button = make("button", command);
    button.type = "button";
    button.addEventListener("click", () => run(command));
    quick.append(button);
  });
}
print("Simulated terminal. Type help.\n");

// Animated hero terminal
const script = ["tree-md -p", "ctx -g", "clean-repo -d", "todo", "grab --txt", "bundle --compact", "split --dry-run"]
  .map((c) => ({ command: `> ${c}\n`, output: COMMANDS[c.split(" ")[0]].out }));
const hero = $("#hero-term"), pause = $("#pause");
let step = 0, chars = 0, paused = still.matches, timer;
function tick() {
  clearTimeout(timer);
  if (paused || !hero) return;
  const { command, output } = script[step];
  if (chars < command.length) {
    hero.textContent = command.slice(0, ++chars);
    timer = setTimeout(tick, 70);
  } else {
    hero.textContent = command + output;
    step = (step + 1) % script.length;
    chars = 0;
    timer = setTimeout(tick, 2600);
  }
}
if (hero) {
  if (paused) hero.textContent = script[0].command + script[0].output;
  if (pause) {
    pause.textContent = paused ? "Play" : "Pause";
    pause.addEventListener("click", () => {
      paused = !paused;
      pause.textContent = paused ? "Play" : "Pause";
      clearTimeout(timer);
      if (!paused) tick();
    });
  }
  tick();
}

// Architecture flow buttons
const steps = $$("#flow button");
const flowInfo = $("#flow-info");
const pick = (button) => {
  if (!button) return;
  steps.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
  if (flowInfo) flowInfo.textContent = button.dataset.info || "";
};
if (steps.length) {
  steps.forEach((b) => { b.type = "button"; b.addEventListener("click", () => pick(b)); });
  pick(steps[0]);
}

// Repository explorer
const FILES = {
  "Root": { "README.md": "Overview and quick start", "pyproject.toml": "Packaging, scripts and tool settings", "CHANGELOG.md": "Release history", "CONTRIBUTING.md": "How to contribute", "LICENSE": "MIT license", ".gitignore": "Files Git skips", ".gitattributes": "Line-ending rules", ".python-version": "Pinned Python version" },
  "src/dev_tools/": { "cli.py": "Routes dev-tools subcommands", "__init__.py": "Package root" },
  "src/dev_tools/commands/": { "snap.py": "Zip snapshots", "tree_md.py": "Directory trees", "ctx.py": "LLM context packer", "clean_repo.py": "Cleanup", "todo.py": "Comment scanner", "grab_files.py": "File collector", "bundle_html.py": "HTML bundler", "split_html.py": "HTML splitter", "__init__.py": "Package marker" },
  "src/dev_tools/_core/": { "safety.py": "Blocks unsafe folders", "ignores.py": "Shared ignore rules", "formatting.py": "Size and text formatting", "ui.py": "Terminal colours", "__init__.py": "Package marker" },
  "bin/": Object.fromEntries(names.map((n) => [`${n}.bat`, `Windows launcher for ${n}`])),
  "tests/": { "test_commands_smoke.py": "Command wiring smoke test", "test_ignores.py": "Ignore rule tests", "test_safety.py": "Safety guard tests", "test_split_html.py": "HTML split regressions" },
  "scripts, docs, CI": { "scripts/install.ps1": "Windows installer", "docs/architecture.md": "Design notes", ".github/workflows/ci.yml": "Lint and test workflow" },
  "site/": { "index.html": "Home page", "assets/styles.css": "Shared design", "assets/app.js": "Home interactivity", "assets/docs.css": "Docs layout", "assets/docs.js": "Docs interactivity", "vercel.json": "Hosting settings" },
  "site/docs/": Object.fromEntries(names.map((n) => [`${n}.html`, `Guide for ${n}`])),
};
const searchEl = $("#search"), treeEl = $("#tree"), fileCountEl = $("#file-count");
function drawTree() {
  if (!treeEl) return;
  const query = (searchEl?.value || "").trim().toLowerCase();
  let total = 0;
  const groups = Object.entries(FILES).flatMap(([folder, files]) => {
    const hits = Object.entries(files).filter(([file, desc]) => `${folder} ${file} ${desc}`.toLowerCase().includes(query));
    if (!hits.length) return [];
    total += hits.length;
    const box = make("details"), items = make("ul");
    box.open = Boolean(query) || folder.endsWith("commands/");
    items.append(...hits.map(([file, desc]) => {
      const li = make("li");
      li.append(make("code", file), make("span", desc));
      return li;
    }));
    box.append(make("summary", `${folder} (${hits.length})`), items);
    return [box];
  });
  treeEl.replaceChildren(...groups);
  if (fileCountEl) fileCountEl.textContent = total ? `${total} files shown` : "No files match.";
}
if (searchEl) searchEl.addEventListener("input", drawTree);
drawTree();

// Scroll progress, active section & reveal observer
const links = $$('nav a[href^="#"]');
const progress = $("#progress");
const sections = $$("main section[id]");
function onScroll() {
  if (progress) {
    const max = root.scrollHeight - innerHeight;
    progress.style.transform = `scaleX(${max > 0 ? Math.min(1, Math.max(0, scrollY / max)) : 0})`;
  }
  const active = sections.filter((s) => s.getBoundingClientRect().top < innerHeight * 0.4).pop();
  links.forEach((a) => {
    if (active && a.hash === `#${active.id}`) a.setAttribute("aria-current", "location");
    else a.removeAttribute("aria-current");
  });
}
addEventListener("scroll", onScroll, { passive: true });
onScroll();

if ("IntersectionObserver" in window && sections.length) {
  const reveal = new IntersectionObserver((entries) => {
    entries.filter((e) => e.isIntersecting).forEach(({ target }) => {
      if (!still.matches) target.classList.add("reveal");
      reveal.unobserve(target);
    });
  }, { threshold: 0.05 });
  sections.forEach((s) => reveal.observe(s));
}