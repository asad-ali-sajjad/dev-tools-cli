const filterInput = document.getElementById("cmdFilter");
const cards = Array.from(document.querySelectorAll("[data-cmd]"));
if (filterInput) {
  filterInput.addEventListener("input", () => {
    const q = filterInput.value.trim().toLowerCase();
    for (const card of cards) {
      const hay = (card.dataset.cmd + " " + card.textContent).toLowerCase();
      card.style.display = !q || hay.includes(q) ? "" : "none";
    }
  });
}
