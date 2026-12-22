const form = document.getElementById("signup");
const status = document.getElementById("status");

form.addEventListener("submit", (event) => {
  const email = new FormData(form).get("email");
  status.textContent = "Saved: " + email;
});