class Counter {
  constructor() {
    this.value = 0;
  }

  inc() {
    this.value += 1;
  }

  handlers() {
    return [
      function onClick() {
        return this.value;
      },
    ];
  }
}

module.exports = { Counter };