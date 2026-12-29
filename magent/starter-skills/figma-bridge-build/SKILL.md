---
name: figma-bridge-build
description: Build your own small bridge between a CLI (and mAgent) and Figma — a development plugin plus a local WebSocket relay. No opencode-figma, no MCP.
---

# Build a Figma bridge (plugin + local CLI)

Only code running **inside Figma as a plugin** can create pages, frames, text or variables (the
Plugin API). The Figma REST API can read files and post comments but cannot create layers. So a
bridge that changes designs has three small parts:

```
cli.mjs  ──ws──▶  server.mjs (127.0.0.1:3055)  ◀──ws──  ui.html ⇄ code.js  (plugin inside Figma)
```

Write these files in the workspace (e.g. `figma-bridge/`). Node 18+, one dependency: `npm install ws`.

## 1. `plugin/manifest.json`

```json
{
  "name": "Local Bridge",
  "id": "local-bridge-dev",
  "api": "1.0.0",
  "main": "code.js",
  "ui": "ui.html",
  "editorType": ["figma"],
  "documentAccess": "dynamic-page",
  "networkAccess": {
    "allowedDomains": ["none"],
    "devAllowedDomains": ["http://localhost:3055", "ws://localhost:3055"],
    "reasoning": "Talks to the bridge CLI on this computer."
  }
}
```

## 2. `plugin/ui.html` — the only part that can open a socket

```html
<script>
let ws;
function connect() {
  ws = new WebSocket("ws://localhost:3055");
  ws.onopen = () => ws.send(JSON.stringify({ role: "plugin" }));
  ws.onmessage = (e) => parent.postMessage({ pluginMessage: JSON.parse(e.data) }, "*");
  ws.onclose = () => setTimeout(connect, 1000);
}
connect();
onmessage = (e) => { const msg = e.data.pluginMessage; if (msg && ws.readyState === 1) ws.send(JSON.stringify(msg)); };
</script>
```

## 3. `plugin/code.js` — one handler per command

```js
figma.showUI(__html__, { visible: false });

const hex = (h) => { const n = parseInt(h.replace("#", ""), 16);
  return { r: ((n >> 16) & 255) / 255, g: ((n >> 8) & 255) / 255, b: (n & 255) / 255 }; };
const parentOf = async (id) => (id ? await figma.getNodeByIdAsync(id) : figma.currentPage);

const handlers = {
  ping: async () => ({ file: figma.root.name, page: figma.currentPage.name }),
  create_page: async ({ name }) => {
    const page = figma.createPage(); page.name = name;
    await figma.setCurrentPageAsync(page); return { id: page.id };
  },
  create_frame: async ({ name = "Frame", x = 0, y = 0, width = 400, height = 300, fill, parentId }) => {
    const f = figma.createFrame(); f.name = name; f.x = x; f.y = y; f.resize(width, height);
    if (fill) f.fills = [{ type: "SOLID", color: hex(fill) }];
    (await parentOf(parentId)).appendChild(f); return { id: f.id };
  },
  create_text: async ({ text, x = 0, y = 0, size = 16, color, parentId }) => {
    const t = figma.createText(); await figma.loadFontAsync(t.fontName);
    t.characters = text; t.fontSize = size; t.x = x; t.y = y;
    if (color) t.fills = [{ type: "SOLID", color: hex(color) }];
    (await parentOf(parentId)).appendChild(t); return { id: t.id };
  },
  // colors: { "background": ["#ffffff", "#09090b"], ... } — one value per mode
  create_color_variables: async ({ collection, modes = ["Light"], colors = {} }) => {
    const col = figma.variables.createVariableCollection(collection);
    col.renameMode(col.modes[0].modeId, modes[0]);
    const ids = [col.modes[0].modeId, ...modes.slice(1).map((m) => col.addMode(m))];
    for (const [name, values] of Object.entries(colors)) {
      const v = figma.variables.createVariable(name, col, "COLOR");
      values.forEach((value, i) => ids[i] && v.setValueForMode(ids[i], hex(value)));
    }
    return { id: col.id, variables: Object.keys(colors).length };
  },
};

figma.ui.onmessage = async ({ id, command, params = {} }) => {
  try {
    if (!handlers[command]) throw new Error(`Unknown command ${command}. Known: ${Object.keys(handlers).join(", ")}`);
    figma.ui.postMessage({ id, ok: true, result: await handlers[command](params) });
  } catch (e) {
    figma.ui.postMessage({ id, ok: false, error: String((e && e.message) || e) });
  }
};
```

## 4. `server.mjs` — relays CLI requests to the plugin (local only)

```js
import { WebSocketServer } from "ws";
const wss = new WebSocketServer({ host: "127.0.0.1", port: 3055 });
let plugin = null;
const waiting = new Map();
wss.on("connection", (sock) => {
  sock.on("message", (raw) => {
    const msg = JSON.parse(raw);
    if (msg.role === "plugin") { plugin = sock; console.log("Figma plugin connected"); return; }
    if (sock === plugin) { waiting.get(msg.id)?.send(JSON.stringify(msg)); waiting.delete(msg.id); return; }
    if (!plugin || plugin.readyState !== 1) {
      sock.send(JSON.stringify({ id: msg.id, ok: false,
        error: "Figma plugin not connected: in Figma run Plugins → Development → Local Bridge." }));
      return;
    }
    waiting.set(msg.id, sock); plugin.send(JSON.stringify(msg));
  });
  sock.on("close", () => { if (sock === plugin) plugin = null; });
});
console.log("Figma bridge on ws://127.0.0.1:3055");
```

## 5. `cli.mjs` — `node cli.mjs <command> '<json>'` or `node cli.mjs <command> @params.json`

```js
import { readFileSync } from "fs";
import WebSocket from "ws";
const [command = "ping", arg = "{}"] = process.argv.slice(2);
const params = JSON.parse(arg.startsWith("@") ? readFileSync(arg.slice(1), "utf8") : arg);
const id = Math.random().toString(36).slice(2);
const ws = new WebSocket("ws://127.0.0.1:3055");
const timer = setTimeout(() => { console.error("No answer in 20 s — is the plugin running in Figma?"); process.exit(2); }, 20000);
ws.on("open", () => ws.send(JSON.stringify({ id, command, params })));
ws.on("message", (raw) => {
  const msg = JSON.parse(raw); if (msg.id !== id) return;
  clearTimeout(timer);
  console.log(JSON.stringify(msg.ok ? msg.result : { error: msg.error }, null, 2));
  process.exit(msg.ok ? 0 : 1);
});
ws.on("error", (e) => { console.error(`Bridge server not running (node server.mjs): ${e.message}`); process.exit(2); });
```

On Windows PowerShell, JSON quoting is fragile: write the params to a file and pass `@params.json`.

## Steps

1. Write the files, a `package.json` with `"type": "module"`, then `npm install ws`.
2. Start `node server.mjs` with `background_process` (it must keep running).
3. Tell the user the one manual step: Figma Desktop → **Plugins → Development → Import plugin from
   manifest…** → choose `plugin/manifest.json`; then open a design file and run **Local Bridge**.
4. `node cli.mjs ping` must print the file name. Then try one real command (`create_page`).
5. Add commands by adding handlers in `code.js` (rectangles, auto-layout, components …). Reload the
   plugin in Figma after editing it.
6. Write a short `README.md` with the commands and an example per command.

## Rules

- Do not use figma_* tools, mcp__ Figma tools or opencode-figma, and do not copy their code.
- Keep the server on 127.0.0.1. Any local program can send it commands: it is a development tool.
- Several variable modes (light + dark) need a paid Figma plan; on the free plan `addMode` fails —
  then make one collection per theme.
