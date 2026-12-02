const btn = document.getElementById("run");
const out = document.getElementById("count");
let n = 0;

function render() {
  btn.addEventListener("click", () => {
    n += 1;
    out.textContent = String(n);
  });
}

render();
render();