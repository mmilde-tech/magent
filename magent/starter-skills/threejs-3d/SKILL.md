---
name: threejs-3d
description: 3D scenes and games with three.js — setup from a CDN import map, render loop, lights, resize, performance.
triggers: three.js, threejs, 3d game, 3d scene, webgl, 3d model, gltf, glb, orbitcontrols, shader
version: 1.0.0
---

# threejs-3d

## Setup without a build step (works from `index.html`)
```html
<script type="importmap">
{ "imports": { "three": "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js",
               "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/" } }
</script>
<script type="module" src="js/main.js"></script>
```
Pin one version for `three` and `three/addons/` (mixing versions breaks). If the project has `package.json`
with `three`, import from the package instead and run it with the dev server.

## Skeleton
```js
import * as THREE from "three";
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
document.body.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(60, 1, 0.1, 1000);
function resize() { const w = innerWidth, h = innerHeight; renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); }
addEventListener("resize", resize); resize();
const clock = new THREE.Clock();
renderer.setAnimationLoop(() => { const dt = Math.min(clock.getDelta(), 0.05); update(dt); renderer.render(scene, camera); });
```
- **Black screen?** Usually: no light for `MeshStandardMaterial` (add `AmbientLight` + `DirectionalLight`),
  camera inside/behind the object, or an import error in the console. Check the console first.
- Movement and animation use `dt`. Gameplay rules live in plain JS state; meshes only mirror it.
- Collisions: `Box3`/`Sphere.intersectsSphere` or distance checks — no physics engine unless asked.
- Reuse geometries and materials; for many copies (bullets, stars, asteroids) use `InstancedMesh` or a pool.
  Remove objects with `scene.remove` and call `dispose()` on geometry/material you will not reuse.
- Visual polish: fog, `renderer.toneMapping = THREE.ACESFilmicToneMapping`, emissive materials, a starfield
  of `Points`, bloom via `three/addons/postprocessing/` only after the game works.

## Check
- Use the **browser-game** test hook (`window.__game`) for rules. `verify_runtime`: wait for the canvas,
  `evaluate` `renderer.info.render.calls > 0` and the game state; zero console errors.
- WebGL may be missing in headless browsers — if the check says so, report it instead of claiming success.
