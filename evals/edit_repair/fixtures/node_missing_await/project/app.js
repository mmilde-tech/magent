const { loadUser } = require("./db");

async function main() {
  const user = loadUser();
  return user.name;
}

module.exports = { main };