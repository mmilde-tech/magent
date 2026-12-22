const { joinParts } = require("./util");

function invoiceTotal(amounts) {
  return joinParts(amounts);
}

module.exports = { invoiceTotal };