(function () {
  "use strict";

  var year = document.getElementById("y");
  if (year) year.textContent = String(new Date().getFullYear());

  var heroTerm = document.getElementById("hero-term");
  if (heroTerm) initHeroTerminal(heroTerm);

  document.querySelectorAll(".copy").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var text = btn.getAttribute("data-copy") || "";
      if (!text) {
        var pre = btn.parentElement;
        text = pre ? pre.innerText.replace(/^copy\s*/, "") : "";
      }
      navigator.clipboard.writeText(text).then(function () {
        var prev = btn.textContent;
        btn.textContent = "copied";
        setTimeout(function () { btn.textContent = prev; }, 1200);
      });
    });
  });

  var scenes = {
    page: {
      title: "Named files have to land.",
      lead: "Ask for a page. The turn cannot pass on css/js only. index.html must exist, parse, and match the delivery hash.",
      bar: "session · delivery",
      term:
        "<span class=\"prompt\">></span> <span class=\"cmd\">Create index.html, css/site.css. Tight, grainy, professional.</span>\n\n" +
        "write_file    index.html      <span class=\"ok\">created</span>\n" +
        "write_file    css/site.css    <span class=\"ok\">created</span>\n" +
        "syntax_check  index.html      <span class=\"ok\">ok</span>\n" +
        "delivery      index.html      required — present\n" +
        "html_smoke    index.html      <span class=\"ok\">pass</span>\n\n" +
        "<span class=\"ok\">Gate: passed</span>\n" +
        "<span class=\"dim\">A css-only turn would have been blocked.</span>"
    },
    patch: {
      title: "Surgical edits. Context first.",
      lead: "repo_map ranks symbols; read_block or read_file pins the span. apply_patch fuzzy-locates hunks. replace_block when exact strings drift. Syntax regression can revert before the turn continues.",
      bar: "session · Harness EDIT",
      term:
        "<span class=\"prompt\">></span> <span class=\"cmd\">Fix the hero overlap. Minimal diff.</span>\n\n" +
        "<span class=\"dim\">[mAgent repo_map] top files…</span>\n" +
        "read_block    index.html      .stage\n" +
        "apply_patch   index.html      <span class=\"ok\">@@ fuzzy  +6  −4</span>\n" +
        "syntax_check  index.html      <span class=\"ok\">ok</span>\n\n" +
        "<span class=\"ok\">Gate: passed</span>\n" +
        "<span class=\"dim\">Baseline: pre-existing smoke not nudged.</span>"
    },
    vision: {
      title: "A still in. A patch out.",
      lead: "VLM on :8081 describes the screenshot once. Qwen Coder gets text. Describe stays Q&A. “Fix this” opens edit tools — intent from your words, not from the caption.",
      bar: "session · vision :8081",
      term:
        "<span class=\"dim\">Loaded 1 image from your message</span>\n" +
        "<span class=\"dim\">Describing image(s) with vision model…</span>\n\n" +
        "<span class=\"prompt\">></span> <span class=\"cmd\">\"C:\\shots\\nav.png\" fix the overlapping header.</span>\n\n" +
        "vision        overlap at 48px  sticky nav vs hero\n" +
        "read_file     css/site.css     :root, .nav\n" +
        "apply_patch   css/site.css     <span class=\"ok\">+8  −3</span>\n" +
        "html_smoke    /               <span class=\"ok\">pass</span>\n\n" +
        "<span class=\"ok\">Gate: passed</span>\n" +
        "<span class=\"dim\">Image Q&A would have used no tools.</span>"
    },
    modes: {
      title: "An autonomy slider, not a takeover.",
      lead: "PLAN writes the approach with tools stripped. ASK may read. ACT may patch, and FULL may run a shell command after you confirm it.",
      bar: "session · modes",
      term:
        "<span class=\"prompt\">/plan</span>  How should we split the CSS without a rewrite?\n" +
        "<span class=\"dim\">tools: none</span>\n\n" +
        "<span class=\"prompt\">/ask</span>   Where is --nav defined, and who reads it?\n" +
        "read_file     css/site.css     1–80\n" +
        "<span class=\"dim\">tools: read only</span>\n\n" +
        "<span class=\"prompt\">/act</span>   Extract tokens. Confirm npm if needed.\n" +
        "apply_patch   css/site.css     <span class=\"ok\">+18  −9</span>\n" +
        "<span class=\"ok\">Gate: passed</span>"
    }
  };

  var term = document.getElementById("scene-term");
  var title = document.getElementById("scene-title");
  var lead = document.getElementById("scene-lead");
  var bar = document.getElementById("scene-bar");
  var tabs = document.querySelectorAll(".scene-nav [data-scene]");

  function show(id) {
    var s = scenes[id];
    if (!s || !term) return;
    title.textContent = s.title;
    lead.textContent = s.lead;
    bar.textContent = s.bar;
    term.innerHTML = s.term;
    tabs.forEach(function (t) {
      t.setAttribute("aria-selected", t.getAttribute("data-scene") === id ? "true" : "false");
    });
  }

  if (term) {
    show("page");
    tabs.forEach(function (t) {
      t.addEventListener("click", function () {
        show(t.getAttribute("data-scene"));
      });
    });
  }

  var sliderRoot = document.getElementById("why-slider");
  if (sliderRoot) initWhySlider(sliderRoot);

  function initHeroTerminal(termEl) {
    var titleEl = document.getElementById("hero-win-title");
    var gateRoot = document.getElementById("hero-gate");
    var gatePass = document.getElementById("hero-gate-pass");
    var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var lastScenario = -1;

    var scenarios = [
      {
        mode: "ACT",
        bar: "session · delivery",
        cwd: "~/projects/site",
        cmd: "Build index.html. Grainy B&W. Prove it.",
        steps: [
          { ms: 520, line: "apply_patch    index.html    <span class=\"ok\">+84 −0</span>", gate: { file: ["index.html", "on disk"] } },
          { ms: 440, line: "syntax_check   index.html    <span class=\"ok\">ok</span>", gate: { syntax: ["Syntax", "passed"] } },
          { ms: 380, line: "delivery       index.html    12.4kb", gate: { delivery: ["Delivery", "hash match"] } },
          { ms: 420, line: "html_smoke     3 pages       <span class=\"ok\">pass</span>", gate: { work: ["Work-claim", "write seen"] } },
          { ms: 360, line: "<span class=\"ok\">Gate: passed</span>" },
          { ms: 280, line: "<span class=\"dim\">Named paths match the task.</span>" }
        ],
        pass: "Turn can end. Bytes, not the story."
      },
      {
        mode: "ACT",
        bar: "session · apply_patch",
        cwd: "~/projects/site",
        cmd: "Tighten the hero. No full rewrite.",
        steps: [
          { ms: 420, line: "<span class=\"dim\">Harness EDIT — step budget 28</span>" },
          { ms: 480, line: "repo_map      (task)          6 files ranked" },
          { ms: 500, line: "read_block    index.html      .stage", gate: { work: ["Work-claim", "read seen"] } },
          { ms: 620, line: "apply_patch   index.html      <span class=\"ok\">@@ fuzzy  +6  −4</span>", gate: { file: ["index.html", "patched"] } },
          { ms: 400, line: "syntax_check  index.html      <span class=\"ok\">ok</span>", gate: { syntax: ["Syntax", "passed"] } },
          { ms: 320, line: "<span class=\"ok\">Gate: passed</span>", gate: { delivery: ["Delivery", "n/a"] } },
          { ms: 260, line: "<span class=\"dim\">Whole-file rewrite was not required.</span>" }
        ],
        pass: "Surgical edit held."
      },
      {
        mode: "ACT",
        bar: "session · vision :8081",
        cwd: "~/projects/site",
        cmd: "\"nav.png\" — fix the overlapping header.",
        steps: [
          { ms: 400, line: "<span class=\"dim\">Loaded 1 image from your message</span>" },
          { ms: 680, line: "<span class=\"dim\">Describing image(s) with vision model…</span>" },
          { ms: 520, line: "vision        overlap 48px    sticky nav vs hero" },
          { ms: 460, line: "read_file     css/site.css     :root, .nav", gate: { work: ["Work-claim", "read seen"] } },
          { ms: 540, line: "apply_patch   css/site.css     <span class=\"ok\">+8  −3</span>", gate: { file: ["css/site.css", "on disk"] } },
          { ms: 380, line: "html_smoke    /               <span class=\"ok\">pass</span>", gate: { syntax: ["Syntax", "passed"] } },
          { ms: 300, line: "<span class=\"ok\">Gate: passed</span>", gate: { delivery: ["Delivery", "n/a"] } }
        ],
        pass: "Still in. Patch out."
      },
      {
        mode: "ASK",
        bar: "session · read-only",
        cwd: "~/projects/api",
        cmd: "Where is TRUST_GATES defined?",
        steps: [
          { ms: 420, line: "<span class=\"dim\">tools: read only</span>" },
          { ms: 560, line: "search        TRUST_GATES     src/", gate: { work: ["Work-claim", "no writes"] } },
          { ms: 480, line: "read_file     gates.py        1–120", gate: { file: ["gates.py", "read"] } },
          { ms: 520, line: "read_file     runner.py       88–140", gate: { syntax: ["Syntax", "n/a"] } },
          { ms: 360, line: "<span class=\"ok\">Gate: passed</span>", gate: { delivery: ["Delivery", "n/a"] } },
          { ms: 280, line: "<span class=\"dim\">Answer returned — zero files touched.</span>" }
        ],
        pass: "ASK held the disk still."
      },
      {
        mode: "PLAN",
        bar: "session · no tools",
        cwd: "~/projects/site",
        cmd: "Split site.css tokens without a rewrite.",
        steps: [
          { ms: 380, line: "<span class=\"dim\">tools: none</span>", gate: { work: ["Work-claim", "no tools"] } },
          { ms: 900, line: "<span class=\"dim\">→ outline :root block, component layers</span>" },
          { ms: 700, line: "<span class=\"dim\">→ apply_patch per section, syntax after each</span>" },
          { ms: 520, line: "<span class=\"ok\">Gate: passed</span>", gate: { syntax: ["Syntax", "n/a"], delivery: ["Delivery", "n/a"], file: ["—", "planned"] } },
          { ms: 300, line: "<span class=\"dim\">Switch to /act when ready to write.</span>" }
        ],
        pass: "Plan only — no phantom files."
      },
      {
        mode: "ACT",
        bar: "session · work-claim",
        cwd: "~/projects/app",
        cmd: "Wire the auth middleware.",
        steps: [
          { ms: 500, line: "apply_patch   middleware.ts   <span class=\"ok\">+42 −0</span>", gate: { file: ["middleware.ts", "on disk"] } },
          { ms: 620, line: "<span class=\"warn\">work_claim    auth.ts         no write seen</span>", gate: { work: ["Work-claim", "blocked"] } },
          { ms: 480, line: "apply_patch   auth.ts         <span class=\"ok\">+18 −2</span>", gate: { work: ["Work-claim", "write seen"] } },
          { ms: 400, line: "syntax_check  auth.ts         <span class=\"ok\">ok</span>", gate: { syntax: ["Syntax", "passed"] } },
          { ms: 340, line: "<span class=\"ok\">Gate: passed</span>", gate: { delivery: ["Delivery", "n/a"] } },
          { ms: 280, line: "<span class=\"dim\">Named path cross-check cleared the turn.</span>" }
        ],
        pass: "Story rejected until bytes exist."
      }
    ];

    function wait(ms) {
      return new Promise(function (resolve) {
        window.setTimeout(resolve, ms);
      });
    }

    function pickScenario() {
      var idx = Math.floor(Math.random() * scenarios.length);
      if (scenarios.length > 1 && idx === lastScenario) {
        idx = (idx + 1 + Math.floor(Math.random() * (scenarios.length - 1))) % scenarios.length;
      }
      lastScenario = idx;
      return scenarios[idx];
    }

    var gateLabels = {
      file: "—",
      syntax: "Syntax",
      delivery: "Delivery",
      work: "Work-claim"
    };

    function resetGate() {
      if (!gateRoot) return;
      gateRoot.querySelectorAll(".gate-row").forEach(function (row) {
        row.className = "gate-row is-pending";
        var spans = row.querySelectorAll("span");
        var key = row.getAttribute("data-gate");
        if (spans.length >= 2 && key) {
          spans[0].textContent = gateLabels[key] || "—";
          spans[1].textContent = "waiting";
        }
      });
      if (gatePass) gatePass.innerHTML = "<span class=\"dim\">Watching the disk…</span>";
    }

    function setGate(key, label, value, state) {
      if (!gateRoot) return;
      var row = gateRoot.querySelector('.gate-row[data-gate="' + key + '"]');
      if (!row) return;
      var spans = row.querySelectorAll("span");
      if (label) spans[0].textContent = label;
      spans[1].textContent = value;
      row.className = "gate-row is-" + (state || "ok");
    }

    function applyGatePatch(patch) {
      if (!patch) return;
      Object.keys(patch).forEach(function (key) {
        var pair = patch[key];
        var state = "ok";
        if (/block|fail/i.test(pair[1])) state = "fail";
        else if (/wait/i.test(pair[1])) state = "wait";
        setGate(key, pair[0], pair[1], state);
      });
    }

    function appendLine(html, animate) {
      var block = document.createElement("span");
      block.className = animate ? "term-line" : "";
      block.innerHTML = html;
      termEl.appendChild(block);
      termEl.appendChild(document.createTextNode("\n"));
      termEl.scrollTop = termEl.scrollHeight;
    }

    async function typeCommand(cwd, cmd) {
      var header = '<span class="dim">' + cwd + "</span>\n" + '<span class="prompt">&gt;</span> ';
      if (reduceMotion) {
        termEl.innerHTML = header + '<span class="cmd">' + escapeHtml(cmd) + "</span>\n\n";
        return;
      }
      termEl.innerHTML = header;
      for (var i = 0; i <= cmd.length; i++) {
        if (document.hidden) return;
        termEl.innerHTML =
          header +
          '<span class="cmd">' +
          escapeHtml(cmd.slice(0, i)) +
          '</span><span class="term-cursor">▌</span>';
        await wait(22 + Math.random() * 26);
      }
      termEl.innerHTML = header + '<span class="cmd">' + escapeHtml(cmd) + "</span>\n\n";
    }

    function escapeHtml(s) {
      return s
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    }

    async function playScenario(s) {
      if (titleEl) {
        titleEl.textContent = "mAgent · " + s.mode + " · llama :8080";
      }
      resetGate();
      termEl.innerHTML = "";
      await typeCommand(s.cwd, s.cmd);

      for (var i = 0; i < s.steps.length; i++) {
        if (document.hidden) return;
        var step = s.steps[i];
        await wait(reduceMotion ? Math.min(step.ms, 80) : step.ms);
        if (step.gate) {
          if (reduceMotion) applyGatePatch(step.gate);
          else {
            Object.keys(step.gate).forEach(function (key) {
              setGate(key, step.gate[key][0], step.gate[key][1], "wait");
            });
            await wait(reduceMotion ? 0 : 120 + Math.random() * 180);
            applyGatePatch(step.gate);
          }
        }
        appendLine(step.line, !reduceMotion);
      }

      if (gatePass) gatePass.textContent = s.pass || "Gate cleared.";
    }

    var heroVisible = true;
    var stageEl = termEl.closest(".stage");
    if (stageEl && "IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        heroVisible = entries[0].isIntersecting;
        stageEl.classList.toggle("is-paused", !heroVisible);
      }).observe(stageEl);
    }

    async function loop() {
      while (true) {
        if (document.hidden || !heroVisible) {
          await wait(500);
          continue;
        }
        var s = pickScenario();
        await playScenario(s);
        await wait(reduceMotion ? 7000 : 2400 + Math.random() * 1200);
      }
    }

    loop();
  }

  function initWhySlider(root) {
    var viewport = root.querySelector(".why-viewport");
    var track = root.querySelector(".why-track");
    if (!viewport || !track) return;

    var originals = Array.prototype.slice.call(track.querySelectorAll(".why-card"));
    var count = originals.length;
    if (count < 2) return;

    function cloneSet(cards, where) {
      cards.forEach(function (card) {
        var copy = card.cloneNode(true);
        copy.setAttribute("data-clone", "1");
        copy.setAttribute("aria-hidden", "true");
        if (where === "before") track.insertBefore(copy, track.firstChild);
        else track.appendChild(copy);
      });
    }

    cloneSet(originals.slice().reverse(), "before");
    cloneSet(originals, "after");
    cloneSet(originals, "after");

    originals = Array.prototype.slice.call(
      track.querySelectorAll('.why-card:not([data-clone])')
    );

    var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var loopWidth = 0;
    var segmentStart = 0;
    var autoPos = 0;
    var dragging = false;
    var paused = false;
    var pointerDown = false;
    var startX = 0;
    var startScroll = 0;
    var autoPxPerSec = reduceMotion ? 0 : 36;

    function mod(n, m) {
      return ((n % m) + m) % m;
    }

    function measure() {
      if (!originals.length) return;
      var first = originals[0];
      var last = originals[originals.length - 1];
      segmentStart = first.offsetLeft;
      loopWidth = last.offsetLeft + last.offsetWidth - first.offsetLeft;
      if (loopWidth <= 0) return;

      var inited = viewport.dataset.inited === "1";
      if (!inited) {
        autoPos = 0;
        viewport.scrollLeft = segmentStart;
        viewport.dataset.inited = "1";
      } else {
        autoPos = mod(viewport.scrollLeft - segmentStart, loopWidth);
        viewport.scrollLeft = segmentStart + autoPos;
      }
    }

    function normalizeScroll() {
      if (loopWidth <= 0) return;
      var sl = viewport.scrollLeft;
      while (sl < segmentStart - 0.5) sl += loopWidth;
      while (sl >= segmentStart + loopWidth - 0.5) sl -= loopWidth;
      viewport.scrollLeft = sl;
      autoPos = mod(sl - segmentStart, loopWidth);
    }

    viewport.addEventListener("pointerdown", function (e) {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      pointerDown = true;
      dragging = false;
      paused = true;
      normalizeScroll();
      startX = e.clientX;
      startScroll = viewport.scrollLeft;
      viewport.classList.add("is-dragging");
      if (viewport.setPointerCapture) viewport.setPointerCapture(e.pointerId);
    });

    viewport.addEventListener("pointermove", function (e) {
      if (!pointerDown) return;
      var dx = e.clientX - startX;
      if (Math.abs(dx) > 4) dragging = true;
      viewport.scrollLeft = startScroll - dx;
      normalizeScroll();
    });

    function endPointer(e) {
      if (!pointerDown) return;
      pointerDown = false;
      viewport.classList.remove("is-dragging");
      if (viewport.releasePointerCapture) {
        try { viewport.releasePointerCapture(e.pointerId); } catch (err) { /* noop */ }
      }
      normalizeScroll();
      window.setTimeout(function () {
        if (!root.matches(":hover")) paused = false;
      }, dragging ? 900 : 200);
      dragging = false;
    }

    viewport.addEventListener("pointerup", endPointer);
    viewport.addEventListener("pointercancel", endPointer);

    root.addEventListener("mouseenter", function () { paused = true; });
    root.addEventListener("mouseleave", function () {
      if (!pointerDown) paused = false;
    });

    var sliderVisible = true;
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        sliderVisible = entries[0].isIntersecting;
      }).observe(root);
    }

    var lastT = performance.now();
    function autoFrame(now) {
      if (document.hidden || !sliderVisible) {
        lastT = now;
        requestAnimationFrame(autoFrame);
        return;
      }
      if (autoPxPerSec > 0 && !paused && !pointerDown && loopWidth > 0) {
        var dt = Math.min(48, now - lastT);
        autoPos += (autoPxPerSec * dt) / 1000;
        if (autoPos >= loopWidth) autoPos -= loopWidth;
        viewport.scrollLeft = segmentStart + autoPos;
      }
      lastT = now;
      requestAnimationFrame(autoFrame);
    }

    measure();
    window.addEventListener("resize", measure);
    if (typeof ResizeObserver !== "undefined") {
      var ro = new ResizeObserver(function () { measure(); });
      ro.observe(track);
    }
    requestAnimationFrame(autoFrame);
  }
})();
