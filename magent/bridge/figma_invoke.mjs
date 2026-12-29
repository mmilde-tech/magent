#!/usr/bin/env node
/**
 * Invoke opencode-figma plugin tools outside OpenCode (used by mAgent).
 * Usage:
 *   node figma_invoke.mjs list
 *   node figma_invoke.mjs describe                 — every tool: name, description, JSON-schema parameters
 *   node figma_invoke.mjs hints <argsJsonFile>     — the plugin's system hints for {"brief": "..."}
 *   node figma_invoke.mjs invoke <toolName> <argsJsonFile>
 *
 * Env: MAGENT_FIGMA_ROOT — path to opencode-figma clone (with src/index.js).
 */
import { readFileSync } from "fs";
import { createRequire } from "module";
import { join, resolve } from "path";
import { pathToFileURL } from "url";

function figmaRoot() {
  const raw = (process.env.MAGENT_FIGMA_ROOT || "").trim().replace(/^["']|["']$/g, "");
  if (!raw) {
    throw new Error("MAGENT_FIGMA_ROOT is not set (path to opencode-figma / oc-f-cli).");
  }
  return resolve(raw);
}

async function loadPlugin() {
  const root = figmaRoot();
  const entry = join(root, "src", "index.js");
  const mod = await import(pathToFileURL(entry).href);
  const factory = mod.OpenCodeFigmaPlugin || mod.default;
  if (typeof factory !== "function") {
    throw new Error("opencode-figma entry does not export OpenCodeFigmaPlugin.");
  }
  return await factory();
}

function readArgs(file) {
  const raw = file ? readFileSync(file, "utf8").replace(/^\uFEFF/, "") : "";
  return raw.trim() ? JSON.parse(raw) : {};
}

/** zod as the plugin resolves it (its own node_modules), or null. */
async function pluginZod() {
  try {
    const req = createRequire(join(figmaRoot(), "package.json"));
    const mod = await import(pathToFileURL(req.resolve("zod")).href);
    const z = mod.z || mod.default || mod;
    return typeof z.toJSONSchema === "function" && typeof z.object === "function" ? z : null;
  } catch {
    return null;
  }
}

/** Plugin args (zod shape) → JSON schema; a loose object schema when zod cannot convert it. */
function argsSchema(z, args) {
  const shape = args && typeof args === "object" ? args : {};
  if (z) {
    try {
      const schema = z.toJSONSchema(z.object(shape), { unrepresentable: "any" });
      delete schema.$schema;
      return schema;
    } catch {
      /* fall through */
    }
  }
  const properties = {};
  for (const [key, val] of Object.entries(shape)) {
    properties[key] = val && typeof val.description === "string" ? { description: val.description } : {};
  }
  return { type: "object", properties, additionalProperties: true };
}

function jsonOut(obj) {
  process.stdout.write(JSON.stringify(obj));
}

const cmd = process.argv[2];

try {
  if (cmd === "list") {
    const plugin = await loadPlugin();
    const tools = plugin.tool || {};
    const names = Object.keys(tools).sort();
    jsonOut({ success: true, tools: names, count: names.length });
    process.exit(0);
  }

  if (cmd === "describe") {
    const plugin = await loadPlugin();
    const z = await pluginZod();
    const tools = Object.entries(plugin.tool || {})
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([name, t]) => ({
        name,
        description: String(t?.description || "").trim(),
        parameters: argsSchema(z, t?.args),
      }));
    jsonOut({ success: true, version: plugin.version || "", tools });
    process.exit(0);
  }

  if (cmd === "hints") {
    const { brief = "" } = readArgs(process.argv[3]);
    const plugin = await loadPlugin();
    const hook = plugin["experimental.chat.system.transform"];
    const out = { system: [] };
    if (typeof hook === "function") {
      await hook({ prompt: String(brief) }, out);
    }
    const blocks = (Array.isArray(out.system) ? out.system : []).map(String).filter(Boolean);
    jsonOut({ success: true, blocks });
    process.exit(0);
  }

  if (cmd !== "invoke") {
    throw new Error("Usage: figma_invoke.mjs list | describe | hints <argsJsonFile> | invoke <toolName> <argsJsonFile>");
  }

  const toolName = process.argv[3];
  const argsFile = process.argv[4];
  if (!toolName || !argsFile) {
    throw new Error("invoke requires <toolName> and <argsJsonFile>");
  }

  const args = readArgs(argsFile);
  const plugin = await loadPlugin();
  const tool = plugin.tool?.[toolName];
  if (!tool?.execute) {
    throw new Error(`Unknown figma tool: ${toolName}`);
  }

  const output = await tool.execute(args, {});
  const text =
    output === undefined || output === null
      ? ""
      : typeof output === "string"
        ? output
        : JSON.stringify(output, null, 2);
  jsonOut({ success: true, output: text });
  process.exit(0);
} catch (e) {
  const msg = e?.message || String(e);
  jsonOut({ success: false, error: msg });
  process.exit(1);
}
