const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const make = (tag, text) => {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  return el;
};
const still = matchMedia("(prefers-reduced-motion: reduce)");

const COMMANDS = {
  snap: { group: "Maintain", desc: "Creates a clean, versioned zip of your source.",
    points: ["Skips heavy build folders", "Leaves out secret .env files", "Useful before a risky change"],
    flags: [["-y", "No questions"], ["--scan-only", "Secret scan only"], ["--env-only", "Update .env.example only"]], out: "Scanning project...\nSnapshot created: my-app-v1.zip" },
  "tree-md": { group: "Understand", desc: "Maps your folders into STRUCTURE.md.",
    points: ["Sorted, readable tree", "Keeps earlier versions", "Optional HTML viewer"],
    flags: [["-p", "Preview only"], ["-d 2", "Two levels deep"], ["--html", "HTML viewer"], ["--no-archive", "Skip history"]],
    out: "my-app/\n├── src/\n│   └── main.py\n└── README.md" },
  ctx: { group: "Understand", desc: "Packs source files into one prompt-ready text for an LLM.",
    points: ["Markdown or XML-tagged text", "Copies to the Windows clipboard", "Skips lockfiles and binaries"],
    flags: [["-g", "Changed files only"], ["-i", "Pick files"], ["-n", "Line numbers"], ["--txt", "XML-tagged text"]],
    out: "Packing source files...\nCopied to clipboard." },
  "clean-repo": { group: "Maintain", desc: "Reclaims disk space from dependencies, builds and caches.",
    points: ["Shows sizes", "Dry run available", "Asks before deleting"],
    flags: [["-d", "Dry run"], ["-r", "Several projects"], ["--keep-venv", "Keep virtual environments"], ["--cache-only", "Only builds and caches"]],
    out: "Found: dist/, __pycache__/\nSimulation only: nothing deleted." },
  todo: { group: "Understand", desc: "Collects action comments from your code.",
    points: ["TODO, FIXME, HACK, BUG, OPTIMIZE, NOTE", "Grouped by file and line", "Markdown checklist export"],
    flags: [["-t fixme bug", "Urgent tags only"], ["-g", "Changed files only"], ["-o", "Export TODOS.md"], ["--strict", "Fail on FIXME or BUG"]],
    out: "src/main.py\n  L12 [TODO] add retry\n  L40 [BUG]  handle empty input" },
  grab: { group: "Files & HTML", desc: "Collects a focused set of files into a bundle.",
    points: ["Share only what matters", "Avoids full-repo noise", "Run grab --help for options"],
    flags: [["--help", "Show options"]], out: "Collecting selected files..." },
  bundle: { group: "Files & HTML", desc: "Bundles HTML and its assets into one file.",
    points: ["Single file to share", "Handy for offline pages", "Run bundle --help for options"],
    flags: [["--help", "Show options"]], out: "Bundling HTML and assets..." },
  split: { group: "Files & HTML", desc: "Splits a single HTML file back into its parts.",
    points: ["Separates HTML, CSS and JS", "Easier editing", "Run split --help for options"],
    flags: [["--help", "Show options"]], out: "Splitting HTML into parts..." },
};
const names = Object.keys(COMMANDS);

// Theme
const root = document.documentElement;
const dark = matchMedia("(prefers-color-scheme: dark)");
if (!root.dataset.theme) root.dataset.theme = dark.matches ? "dark" : "light";
$("#theme").onclick = () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch {}
};

// Mobile menu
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

// Copy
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

// Command explorer
let current = names[0];
const list = $("#cmd-tabs"), panel = $("#cmd-panel");
const updateLine = () => {
  const chosen = $$("#cmd-flags input:checked").map((box) => box.value);
  $("#cmd-line").textContent = [current, ...chosen].join(" ");
};
function show(name) {
  current = name;
  const c = COMMANDS[name];
  [...list.children].forEach((tab) => {
    const on = tab.textContent === name;
    tab.setAttribute("aria-selected", on);
    tab.tabIndex = on ? 0 : -1;
    if (on) panel.setAttribute("aria-labelledby", tab.id);
  });
  $("#cmd-group").textContent = c.group;
  $("#cmd-name").textContent = name;
  $("#cmd-desc").textContent = c.desc;
  $("#cmd-points").replaceChildren(...c.points.map((p) => make("li", p)));
  const rows = c.flags.map(([flag, text]) => {
    const label = make("label"), box = make("input");
    box.type = "checkbox";
    box.value = flag;
    box.onchange = updateLine;
    label.append(box, make("code", flag), text);
    return label;
  });
  $("#cmd-flags").replaceChildren(make("legend", "Options"), ...rows);
  $("#cmd-flags").hidden = !rows.length;
  updateLine();
  const docsLink = $("#cmd-docs");
  docsLink.hidden = !["snap", "tree-md", "clean-repo", "todo", "ctx", "grab","bundle","split"].includes(name);
  docsLink.href = `docs/${name}.html`;
  docsLink.textContent = `Read ${name} docs →`;
  panel.classList.remove("swap");
  void panel.offsetWidth;
  panel.classList.add("swap");
}
names.forEach((name) => {
  const tab = make("button", name);
  tab.type = "button";
  tab.id = `tab-${name}`;
  tab.setAttribute("role", "tab");
  tab.setAttribute("aria-controls", "cmd-panel");
  tab.onclick = () => show(name);
  list.append(tab);
});
list.addEventListener("keydown", (e) => {
  const i = names.indexOf(current);
  const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: names.length - 1 }[e.key];
  if (next === undefined) return;
  e.preventDefault();
  const name = names[(next + names.length) % names.length];
  show(name);
  document.getElementById(`tab-${name}`).focus();
});
show(current);

// Playground
const log = $("#log"), input = $("#input"), history = [];
let cursor = 0;
function print(text) {
  log.append(text + "\n");
  log.scrollTop = log.scrollHeight;
}
function run(raw) {
  const line = raw.trim();
  if (!line) return;
  history.push(line);
  cursor = history.length;
  if (line === "clear") { log.textContent = ""; return; }
  print(`> ${line}`);
  let [name, ...args] = line.split(/\s+/);
  if (name === "dev-tools") name = args.shift();
  if (line === "help") print(`Commands: ${names.join(", ")}\nAlso: clear, or add --help to any command.`);
  else if (!Object.hasOwn(COMMANDS, name)) print("Unknown command. Type help.");
  else if (args.includes("--help") || args.includes("-h")) {
    const c = COMMANDS[name];
    print(`${name}: ${c.desc}\n${c.flags.map((f) => `  ${f[0]}  ${f[1]}`).join("\n")}`);
  } else print(COMMANDS[name].out);
  print("");
}
$("#form").onsubmit = (e) => {
  e.preventDefault();
  run(input.value);
  input.value = "";
};
input.addEventListener("keydown", (e) => {
  if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
  e.preventDefault();
  cursor = Math.max(0, Math.min(history.length, cursor + (e.key === "ArrowUp" ? -1 : 1)));
  input.value = history[cursor] || "";
});
["help", "tree-md -p", "ctx -g", "clean-repo -d", "todo", "clear"].forEach((command) => {
  const button = make("button", command);
  button.type = "button";
  button.onclick = () => run(command);
  $("#quick").append(button);
});
print("Simulated terminal. Type help.\n");

// Animated hero terminal
const script = ["tree-md -p", "ctx -g", "clean-repo -d", "todo", "grab-files", "bundle-html", "split-html"]
  .map((c) => ({ command: `> ${c}\n`, output: COMMANDS[c.split(" ")[0]].out }));
const hero = $("#hero-term"), pause = $("#pause");
let step = 0, chars = 0, paused = still.matches, timer;
function tick() {
  clearTimeout(timer);
  if (paused) return;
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
if (paused) hero.textContent = script[0].command + script[0].output;
pause.textContent = paused ? "Play" : "Pause";
pause.onclick = () => {
  paused = !paused;
  pause.textContent = paused ? "Play" : "Pause";
  tick();
};
tick();

// Architecture steps
const steps = $$("#flow button");
const pick = (button) => {
  steps.forEach((b) => b.setAttribute("aria-pressed", b === button));
  $("#flow-info").textContent = button.dataset.info;
};
steps.forEach((b) => { b.type = "button"; b.onclick = () => pick(b); });
pick(steps[0]);

// Repository explorer
const FILES = {
  "Root": { "README.md": "Overview and quick start", "pyproject.toml": "Packaging, scripts and tool settings", "CHANGELOG.md": "Release history", "CONTRIBUTING.md": "How to contribute", "LICENSE": "MIT license", ".gitignore": "Files Git skips", ".gitattributes": "Line-ending rules", ".python-version": "Pinned Python version" },
  "src/dev_tools/": { "cli.py": "Routes dev-tools subcommands", "__init__.py": "Package root" },
  "src/dev_tools/commands/": { "snap.py": "Zip snapshots", "tree_md.py": "Directory trees", "ctx.py": "LLM context packer", "clean_repo.py": "Cleanup", "todo.py": "Comment scanner", "grab_files.py": "File collector", "bundle_html.py": "HTML bundler", "split_html.py": "HTML splitter", "__init__.py": "Package marker" },
  "src/dev_tools/_core/": { "safety.py": "Blocks unsafe folders", "ignores.py": "Shared ignore rules", "formatting.py": "Size and text formatting", "ui.py": "Terminal colours", "__init__.py": "Package marker" },
  "bin/": Object.fromEntries(names.map((n) => [`${n}.bat`, `Windows launcher for ${n}`])),
  "tests/": { "test_commands_smoke.py": "Command wiring smoke test", "test_ignores.py": "Ignore rule tests", "test_safety.py": "Safety guard tests" },
  "scripts, docs, CI": { "scripts/install.ps1": "Windows installer", "docs/architecture.md": "Design notes", ".github/workflows/ci.yml": "Lint and test workflow" },
  "site/": { "index.html": "This website", "assets/styles.css": "Design and themes", "assets/app.js": "Interactivity", "vercel.json": "Hosting settings" },
};
function drawTree() {
  const query = $("#search").value.trim().toLowerCase();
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
  $("#tree").replaceChildren(...groups);
  $("#file-count").textContent = total ? `${total} files shown` : "No files match.";
}
$("#search").oninput = drawTree;
drawTree();

// Scroll progress, current section, reveal
const links = $$('nav a[href^="#"]');
function onScroll() {
  const max = root.scrollHeight - innerHeight;
  $("#progress").style.transform = `scaleX(${max > 0 ? scrollY / max : 0})`;
  const active = $$("main section[id]").filter((s) => s.getBoundingClientRect().top < innerHeight * 0.4).pop();
  links.forEach((a) => {
    if (active && a.hash === `#${active.id}`) a.setAttribute("aria-current", "location");
    else a.removeAttribute("aria-current");
  });
}
addEventListener("scroll", onScroll, { passive: true });
onScroll();
const reveal = new IntersectionObserver((entries) => {
  entries.filter((e) => e.isIntersecting).forEach(({ target }) => {
    if (!still.matches) target.classList.add("reveal");
    reveal.unobserve(target);
  });
}, { threshold: 0.05 });
$$("main section[id]").forEach((s) => reveal.observe(s));