const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

// Theme: follow the system until the visitor chooses
const root = document.documentElement;
const themeButton = document.getElementById("theme");
const system = matchMedia("(prefers-color-scheme: dark)");
let chosen = root.dataset.theme;
const setTheme = (theme) => {
  root.dataset.theme = theme;
  themeButton.textContent = theme === "dark" ? "Light theme" : "Dark theme";
};
setTheme(chosen || (system.matches ? "dark" : "light"));
system.addEventListener("change", (e) => chosen || setTheme(e.matches ? "dark" : "light"));
themeButton.addEventListener("click", () => {
  chosen = root.dataset.theme === "dark" ? "light" : "dark";
  setTheme(chosen);
  try { localStorage.setItem("theme", chosen); } catch {}
});

// Accessible tabs with arrow, Home and End keys
$$(".tabs").forEach((box, n) => {
  const panels = $$("[data-tab]", box);
  const list = document.createElement("div");
  list.setAttribute("role", "tablist");
  list.setAttribute("aria-label", box.dataset.label);
  const tabs = panels.map((panel, i) => {
    const tab = document.createElement("button");
    tab.type = "button";
    tab.id = `tab-${n}-${i}`;
    tab.textContent = panel.dataset.tab;
    tab.setAttribute("role", "tab");
    panel.id = `panel-${n}-${i}`;
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", tab.id);
    panel.tabIndex = 0;
    tab.setAttribute("aria-controls", panel.id);
    tab.addEventListener("click", () => select(i));
    list.append(tab);
    return tab;
  });
  function select(index) {
    tabs.forEach((tab, i) => {
      tab.setAttribute("aria-selected", i === index);
      tab.tabIndex = i === index ? 0 : -1;
      panels[i].hidden = i !== index;
    });
  }
  list.addEventListener("keydown", (e) => {
    const i = tabs.indexOf(document.activeElement);
    const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    const index = (next + tabs.length) % tabs.length;
    select(index);
    tabs[index].focus();
  });
  box.prepend(list);
  select(0);
});

// Copy buttons
const announcer = document.createElement("p");
announcer.setAttribute("role", "status");
announcer.style.cssText = "position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)";
document.body.append(announcer);

$$("pre[data-copy]").forEach((pre) => {
  const command = pre.textContent.trim();
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Copy";
  button.setAttribute("aria-label", `Copy: ${command.split("\n")[0]}`);
  button.addEventListener("click", async () => {
    let message = "Copied";
    try { await navigator.clipboard.writeText(command); }
    catch { message = "Select the text to copy"; }
    button.textContent = announcer.textContent = message;
    setTimeout(() => { button.textContent = "Copy"; announcer.textContent = ""; }, 1800);
  });
  pre.after(button);
});

// Search and category filter
const search = document.getElementById("search");
const cards = $$("#commands .cards li");
const filters = $$("[data-filter]");
let category = "all";
function applyFilter() {
  const query = search.value.trim().toLowerCase();
  let shown = 0;
  cards.forEach((card) => {
    const match = (category === "all" || card.dataset.cat === category) &&
      card.textContent.toLowerCase().includes(query);
    card.hidden = !match;
    if (match) shown++;
  });
  document.getElementById("count").textContent =
    shown ? `Showing ${shown} of ${cards.length} commands` : "No commands match. Try another word.";
}
search.addEventListener("input", applyFilter);
filters.forEach((button) => button.addEventListener("click", () => {
  category = button.dataset.filter;
  filters.forEach((b) => b.setAttribute("aria-pressed", b === button));
  applyFilter();
}));
applyFilter();

// Highlight the current section and reveal sections once
const links = $$('nav a[href^="#"]');
const spy = new IntersectionObserver((entries) => {
  entries.forEach(({ target, isIntersecting }) => {
    const link = links.find((a) => a.hash === `#${target.id}`);
    if (!link) return;
    if (isIntersecting) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  });
}, { rootMargin: "-30% 0px -60% 0px" });
const reveal = new IntersectionObserver((entries) => {
  entries.filter((e) => e.isIntersecting).forEach(({ target }) => {
    target.classList.add("reveal");
    reveal.unobserve(target);
  });
}, { threshold: 0.08 });
$$("main section[id]").forEach((section) => { spy.observe(section); reveal.observe(section); });