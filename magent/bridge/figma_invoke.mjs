#!/usr/bin/env node
/**
 * Invoke opencode-figma plugin tools outside OpenCode (used by mAgent).
 * Usage:
 *   node figma_invoke.mjs list
 *   node figma_invoke.mjs invoke <toolName> <argsJsonFile>
 *
 * Env: MAGENT_FIGMA_ROOT — path to opencode-figma clone (with src/index.js).
 */
import { readFileSync } from "fs";
import { dirname, join, resolve } from "path";
import { fileURLToPath, pathToFileURL } from "url";

const __dirname = dirname(fileURLToPath(import.meta.url));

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

  if (cmd !== "invoke") {
    throw new Error("Usage: figma_invoke.mjs list | invoke <toolName> <argsJsonFile>");
  }

  const toolName = process.argv[3];
  const argsFile = process.argv[4];
  if (!toolName || !argsFile) {
    throw new Error("invoke requires <toolName> and <argsJsonFile>");
  }

  let args = {};
  const raw = readFileSync(argsFile, "utf8");
  if (raw.trim()) {
    args = JSON.parse(raw);
  }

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