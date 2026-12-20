# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Does a canvas show a picture, does it move, and if not, what did the page do with it?

A blank canvas raises no error, so a text model cannot see the problem. The probe turns it into
facts: no context was ever requested, nothing was drawn, a shader reads a texture without content.
"""

from __future__ import annotations

from typing import Any

# Runs before the page's own scripts and only counts; calls are passed on unchanged.
INIT_SCRIPT = r"""(() => {
  const info = new WeakMap();
  const stats = { frames: 0, info };
  Object.defineProperty(window, '__magentCanvas', { value: stats });
  const raf = window.requestAnimationFrame.bind(window);
  stats.raf = raf;
  window.requestAnimationFrame = (cb) => { stats.frames++; return raf(cb); };
  const of = (canvas) => {
    if (!info.has(canvas)) info.set(canvas, {
      context: '', refused: '', screen: 0, buffer: 0, made: 0, filled: new WeakSet(), fills: 0,
      unit: 0, bound: {}, target: null, program: null, empty: new Set(), offscreen: false });
    return info.get(canvas);
  };
  const getContext = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
    const ctx = getContext.call(this, type, ...rest);
    const s = of(this);
    if (ctx) s.context = String(type); else s.refused = String(type);
    return ctx;
  };
  const transfer = HTMLCanvasElement.prototype.transferControlToOffscreen;
  if (transfer) HTMLCanvasElement.prototype.transferControlToOffscreen = function () {
    of(this).offscreen = true;
    return transfer.call(this);
  };
  const samplers = new WeakMap();
  const samplersOf = (gl, program) => {
    if (!samplers.has(program)) {
      const list = [];
      const n = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS) || 0;
      for (let i = 0; i < n; i++) {
        const u = gl.getActiveUniform(program, i);
        if (u && u.type === gl.SAMPLER_2D) list.push([u.name, gl.getUniformLocation(program, u.name)]);
      }
      samplers.set(program, list);
    }
    return samplers.get(program);
  };
  const onDraw = (gl, s) => {
    if (s.target) s.buffer++; else s.screen++;
    if (!s.program || s.screen + s.buffer > 600) return;
    for (const [name, loc] of samplersOf(gl, s.program)) {
      const tex = s.bound[gl.getUniform(s.program, loc) || 0];
      if (tex && s.filled.has(tex)) s.empty.delete(name); else s.empty.add(name);
    }
  };
  for (const Type of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
    if (!Type) continue;
    const proto = Type.prototype;
    const wrap = (name, after) => {
      const original = proto[name];
      if (!original) return;
      proto[name] = function (...args) {
        const out = original.apply(this, args);
        try { if (this.canvas) after(this, of(this.canvas), args, out); } catch (e) { /* count only */ }
        return out;
      };
    };
    wrap('createTexture', (gl, s) => { s.made++; });
    wrap('activeTexture', (gl, s, a) => { s.unit = a[0] - gl.TEXTURE0; });
    wrap('bindTexture', (gl, s, a) => { if (a[0] === gl.TEXTURE_2D) s.bound[s.unit] = a[1]; });
    for (const name of ['texImage2D', 'texStorage2D', 'copyTexImage2D', 'compressedTexImage2D'])
      wrap(name, (gl, s) => {
        const tex = s.bound[s.unit];
        if (tex && !s.filled.has(tex)) { s.filled.add(tex); s.fills++; }
      });
    wrap('bindFramebuffer', (gl, s, a) => { if (a[0] !== gl.READ_FRAMEBUFFER) s.target = a[1]; });
    wrap('useProgram', (gl, s, a) => { s.program = a[0]; });
    for (const name of ['drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced'])
      wrap(name, (gl, s) => onDraw(gl, s));
  }
})()"""

# Reads inside an animation frame: a WebGL canvas is empty again once the frame was shown.
_PROBE = r"""async ({ selector, samples, gap }) => {
  const stats = window.__magentCanvas;
  const raf = stats ? stats.raf : window.requestAnimationFrame.bind(window);
  const frame = () => new Promise((done) => raf(done));
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
  const area = (c) => { const r = c.getBoundingClientRect(); return r.width * r.height; };
  const list = [...document.querySelectorAll(selector)]
    .filter((c) => c instanceof HTMLCanvasElement)
    .sort((a, b) => area(b) - area(a)).slice(0, 4);
  const grab = (c) => {
    if (!c.width || !c.height) return null;
    const scale = Math.min(1, 1024 / Math.max(c.width, c.height));
    const copy = document.createElement('canvas');
    copy.width = Math.max(1, Math.round(c.width * scale));
    copy.height = Math.max(1, Math.round(c.height * scale));
    const ctx = copy.getContext('2d', { willReadFrequently: true });
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(c, 0, 0, copy.width, copy.height);
    return ctx.getImageData(0, 0, copy.width, copy.height).data;
  };
  const rows = list.map((c) => ({ c, flat: true, moved: false, color: null, unreadable: '', last: null }));
  for (let n = 0; n < samples; n++) {
    if (n) await sleep(gap);
    await frame();
    for (const row of rows) {
      if (row.unreadable) continue;
      let data;
      try { data = grab(row.c); } catch (e) { row.unreadable = String(e.message || e); continue; }
      if (!data) continue;
      const lo = [255, 255, 255, 255], hi = [0, 0, 0, 0];
      for (let i = 0; i < data.length; i += 4) for (let k = 0; k < 4; k++) {
        const v = data[i + k];
        if (v < lo[k]) lo[k] = v;
        if (v > hi[k]) hi[k] = v;
      }
      if (hi.some((v, k) => v - lo[k] >= 6)) row.flat = false;
      row.color = [...data.slice(0, 4)];
      if (row.last && row.last.length === data.length) {
        let changed = 0;
        for (let i = 0; i < data.length && changed < 4; i += 4)
          if ([0, 1, 2, 3].some((k) => Math.abs(data[i + k] - row.last[i + k]) >= 3)) changed++;
        if (changed >= 4) row.moved = true;
      }
      row.last = data;
    }
  }
  return rows.map(({ c, flat, moved, color, unreadable }) => {
    const s = stats && stats.info.get(c);
    const r = c.getBoundingClientRect();
    return {
      name: c.id ? '#' + c.id : 'canvas' + (c.className ? '.' + String(c.className).split(' ')[0] : ''),
      width: c.width, height: c.height, shown: [Math.round(r.width), Math.round(r.height)],
      flat, moved, color, unreadable, frames: stats ? stats.frames : -1,
      context: s ? s.context : '', refused: s ? s.refused : '', offscreen: !!(s && s.offscreen),
      screen: s ? s.screen : 0, buffer: s ? s.buffer : 0, made: s ? s.made : 0,
      fills: s ? s.fills : 0, empty: s ? [...s.empty] : [],
    };
  });
}"""


def probe_canvases(page: Any, selector: str, *, motion: bool) -> list[dict[str, Any]]:
    """Largest canvases first. ``INIT_SCRIPT`` must have been added before the page was opened."""
    page.wait_for_timeout(600)
    return page.evaluate(
        _PROBE, {"selector": selector, "samples": 4 if motion else 2, "gap": 450}
    )


def _state(row: dict[str, Any], *, motion: bool) -> str:
    if not (row["width"] and row["height"]):
        return f"has no size ({row['width']}×{row['height']} pixels)"
    if row["flat"]:
        color = row["color"] or [0, 0, 0, 0]
        look = "empty (transparent)" if color[3] == 0 else f"one flat colour, rgb({color[0]},{color[1]},{color[2]})"
        return f"is {look}"
    return "shows a picture that does not change" if motion else "shows a picture"


def describe(row: dict[str, Any], *, motion: bool, chain: str = "") -> str:
    """What is on the canvas and what the page's scripts did to it."""
    parts = [f"Canvas {row['name']} ({row['width']}×{row['height']}) {_state(row, motion=motion)}."]
    if 0 in row["shown"]:
        parts.append(f"Its size on the page is {row['shown'][0]}×{row['shown'][1]}, so it is not visible.")
    if not row["context"]:
        if row["refused"]:
            parts.append(f"getContext('{row['refused']}') returned null.")
        elif chain:
            parts.append(f"No script ever called getContext() on it. {chain}")
        else:
            parts.append(
                "No script ever called getContext() on it, so the drawing code was never started. "
                "Find the function that calls getContext and follow its callers up to the page "
                "start; one of them is not called."
            )
        return " ".join(parts)
    if row["context"].startswith(("webgl", "experimental-webgl")):
        parts.append(
            f"Context {row['context']}: {row['screen']} draw calls to the screen, "
            f"{row['buffer']} into a framebuffer; {row['made']} textures created, "
            f"{row['fills']} given an image or size."
        )
        if not row["screen"]:
            parts.append("Nothing is drawn to the screen.")
        if row["empty"]:
            parts.append(
                f"Shader sampler {', '.join(row['empty'])} reads a texture without content, which is "
                "always black. Each pass that should fill it must draw into a framebuffer with that "
                "texture attached (texImage2D for the size, framebufferTexture2D), and the texture "
                "must be bound before the pass that reads it."
            )
    else:
        parts.append(f"Context {row['context']}.")
    if row["frames"] == 0:
        parts.append("requestAnimationFrame was never called, so there is no animation loop.")
    return " ".join(parts)


def canvas_failure(rows: list[dict[str, Any]], *, motion: bool, chain: str = "") -> str | None:
    """None when one canvas passes (or cannot be judged), else the facts."""
    if not rows:
        return "There is no canvas on the page."
    for row in rows:
        if row["unreadable"] or row["offscreen"]:
            return None
        if not row["flat"] and 0 not in row["shown"] and (row["moved"] or not motion):
            return None
    return " ".join(describe(row, motion=motion, chain=chain) for row in rows[:2])
