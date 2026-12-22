---
name: canvas-svg-interaction
description: Dragging, resizing, drawing and animating on canvas or SVG without coordinate bugs.
version: 1.0.0
triggers: drag, resiz, rotat, canvas, svg, bezier, curve, overlay, keyframe, animat, timeline, zoom, viewport, hit test, pointer
---

# canvas-svg-interaction

Most bugs here mix up two coordinate systems or update only half of the state.

## Coordinates
- **Screen → scene:** take `clientX/Y`, subtract `getBoundingClientRect()`, then undo pan and zoom. For SVG: `new DOMPoint(x, y).matrixTransform(svg.getScreenCTM().inverse())`.
- Convert once, at the start of the handler. Use one helper for it everywhere.
- A rotated or scaled element has its own local space. Apply the **inverse** of its transform to the pointer before you change its points or size.
- Canvas: CSS size and `canvas.width/height` differ on HiDPI screens. Scale by `devicePixelRatio` once.

## Drag and resize
- On pointer down, save the start pointer **and a copy of the start geometry**. On move, compute from that copy, never from the last frame (errors add up).
- Use `setPointerCapture`, so the drag survives leaving the element. End it on `pointerup` and `pointercancel`.
- When a resize changes width and height, move the points of paths and curves with the same scale. Then redraw shape, handles and overlay **from the same state**.
- The fixed side stays fixed: dragging the left handle changes both `x` and `width`.

## Animation
- One function gives the state at a time `t`. Playback, scrubbing, editing and export all use it.
- Every animated property must be written by the keyframe code, interpolated, drawn and exported. If one property does not animate, check these four places in this order.
- Colours: convert to RGB numbers before interpolating. `none` and named colours need a rule.
- Use the `requestAnimationFrame` timestamp, not a fixed step per frame.

## Check it
`verify_runtime` with `drag` on the handle, then `evaluate` to read the new geometry. Test once with zoom ≠ 1 and once with a rotated element.
