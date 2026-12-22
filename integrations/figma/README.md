# Figma Integration Setup

This document explains how to connect mAgent to Figma using the opencode-figma plugin.

## Prerequisites

1. **opencode-figma clone** - You already have this at `E:\work\oc-f-cli`
2. **Node.js** - Must be installed and available in PATH
3. **Figma Desktop** - Must be running with a design file open (not just the home screen)

## Setup Steps

### 1. Set Environment Variable

The `MAGENT_FIGMA_ROOT` environment variable must point to your opencode-figma clone:

```bash
set MAGENT_FIGMA_ROOT=E:\work\oc-f-cli
```

Or use the provided batch script:
```bash
configure_figma.bat
```

### 2. Install Dependencies

Navigate to your opencode-figma directory and run:
```bash
cd E:\work\oc-f-cli
npm install
```

### 3. Verify Setup

1. Start Figma Desktop
2. Open a design file (not just the home screen)
3. Run the setup script:
```bash
python setup_figma_env.py
```

## Using Figma Tools

Once properly configured, you can use mAgent's Figma tools such as:
- `figma_preflight` or `figma_context` - Confirm CDP and selection
- `figma_build` / `figma_recipe` - Create UI components
- `figma_render` - Render JSX components
- `figma_tokens` - Get design tokens
- `figma_export` / `figma_screenshot` - Export designs

## Troubleshooting

If you encounter issues:
1. Ensure Figma Desktop is running with an open design file
2. Verify Node.js is installed (`node --version`)
3. Confirm `npm install` has been run in the opencode-figma directory
4. Check that `MAGENT_FIGMA_ROOT` points to the correct path

## Note

The first Figma tool call will automatically connect when Figma has a design file open.