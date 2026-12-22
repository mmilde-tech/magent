const { joinParts } = require("./util");

function label(parts) {
  return joinParts(parts);
}

module.exports = { label };