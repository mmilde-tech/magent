---
name: browser-game
description: Build a playable browser game (2D canvas or DOM) with a real game loop, input, collisions and a test hook.
triggers: game, arcade, shooter, platformer, puzzle game, browser game, html5 game, canvas game, game loop, sprite, high score, enemies, power-up, gameplay
version: 1.0.0
---

# browser-game

Goal: a game the user can **play**, not a screen that looks like one. Every control, enemy, collision and
score change must work.

## Plan in small playable steps (`update_plan`)
1. Empty page + game loop + one thing that moves with the keyboard. Run it.
2. Core rule (shoot / jump / match) + collision + score. Run it.
3. Enemies or obstacles, lose/win state, restart.
4. Levels, power-ups, menus, sound. 5. Polish (particles, screen shake, juice).
Never write the whole game in one file write. Each step must still run.

## Structure (plain files work from `index.html`, no build step)
- `index.html` (canvas + HUD), `css/style.css`, `js/main.js` (boot + loop), `js/input.js`, `js/entities.js`,
  `js/game.js` (state, rules). Use `<script type="module">` and relative imports.
- One `state` object: `{ mode: "menu"|"play"|"over", score, lives, level, entities: [] }`. Rules change
  state; drawing only reads it.

## Game loop — fixed step, never tied to frame rate
```js
let last = performance.now(), acc = 0; const STEP = 1 / 60;
function frame(now) {
  acc += Math.min((now - last) / 1000, 0.25); last = now;
  while (acc >= STEP) { update(STEP); acc -= STEP; }
  render(); requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
```
- Movement = `speed * dt`. Keys go into a `pressed` Set on `keydown`/`keyup`; `update` reads the Set.
- Remove dead entities after the update pass (filter), never while looping over the same array.
- Collisions: circle (`dx*dx + dy*dy < r*r`) or AABB. Keep hitboxes a little smaller than the sprite.
- Canvas: set `canvas.width/height` from CSS size × `devicePixelRatio` on resize; draw in CSS pixels.
- Audio starts only after a user click/key (browser rule) — create the `AudioContext` on the first input.

## Test hook — makes the game checkable
Expose `window.__game = { state, step(n) }` (step runs `n` updates). Then check with `verify_runtime`
(`page` = `index.html`), for example steps:
`[{"wait_for": "canvas"}, {"click": "canvas"}, {"press": "Space"}, {"sleep_ms": 500},
  {"evaluate": "() => JSON.stringify(window.__game.state)"}]`
Look for real changes: score rose, entity count changed, mode became "over" after a hit. A blank or black
canvas is a failure, not a pass.

## Check before claiming done
- `validate_syntax`, then `run_web_smoke` / `verify_runtime` on `index.html`: zero console errors.
- Play-test each feature you claim: start, move, shoot/jump, hit, score, lose, restart.
- Report what you tested and the `__game.state` values you saw.
