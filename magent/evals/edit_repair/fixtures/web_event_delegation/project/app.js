const preview = document.getElementById("preview");
const stopsEl = document.getElementById("stops");
const stops = [
  { color: "#f00", stop: 0 },
  { color: "#00f", stop: 100 },
];

function render() {
  stopsEl.innerHTML = "";
  stops.forEach((s, i) => {
    const row = document.createElement("div");
    row.className = "stop-row";
    row.setAttribute("data-index", String(i));
    row.innerHTML =
      '<input type="range" class="stop-slider" min="0" max="100" value="' +
      s.stop +
      '">';
    stopsEl.appendChild(row);
  });
}

function rowIndex(event) {
  const raw = event.target.getAttribute("data-index");
  return raw === null ? -1 : parseInt(raw, 10);
}

function onInput(event) {
  const i = rowIndex(event);
  if (i < 0 || i >= stops.length) return;
  stops[i].stop = parseInt(event.target.value, 10);
  updatePreview();
}

function updatePreview() {
  const parts = stops.map((s) => `${s.color} ${s.stop}%`);
  preview.style.backgroundImage = `linear-gradient(90deg, ${parts.join(", ")})`;
}

stopsEl.addEventListener("input", onInput);
document.addEventListener("DOMContentLoaded", () => {
  render();
  updatePreview();
});