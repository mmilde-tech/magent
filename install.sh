#!/bin/sh
# mAgent installer for macOS and Linux.
# SPDX-License-Identifier: Apache-2.0
#
#   curl -fsSL https://raw.githubusercontent.com/mmilde-tech/magent/main/install.sh | sh
#   # or, from a downloaded copy of the repository:
#   ./install.sh
#
# What it does (nothing needs sudo):
#   1. finds Python 3.11+            4. links the `magent` command into ~/.local/bin
#   2. creates a private venv         5. runs `magent setup` (llama.cpp + a model that fits your computer)
#   3. installs mAgent into it
#
# Options (environment variables):
#   MAGENT_SOURCE=<pip source>   what to install (default: this checkout, else the GitHub main branch)
#   MAGENT_HOME=<dir>            where the venv goes (default: ~/.local/share/magent)
#   MAGENT_BIN_DIR=<dir>         where the `magent` link goes (default: ~/.local/bin)
#   MAGENT_WITH_BROWSER=1        also install Playwright + Chromium (browser checks for web pages)
#   MAGENT_SKIP_SETUP=1          do not run `magent setup` at the end
#   MAGENT_NO_PATH=1             do not offer to change your shell profile
set -eu

say() { printf '%s\n' "$*"; }
fail() { printf 'mAgent install: %s\n' "$*" >&2; exit 1; }

OS="$(uname -s)"
case "$OS" in
  Darwin) OS_NAME="macOS" ;;
  Linux) OS_NAME="Linux" ;;
  *) fail "unsupported system: $OS (use install.ps1 on Windows)" ;;
esac

MAGENT_HOME="${MAGENT_HOME:-$HOME/.local/share/magent}"
BIN_DIR="${MAGENT_BIN_DIR:-$HOME/.local/bin}"
VENV="$MAGENT_HOME/venv"

# --- 1. Python ---------------------------------------------------------------
PY=""
for cand in python3.13 python3.12 python3.11 python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      PY="$(command -v "$cand")"
      break
    fi
  fi
done
if [ -z "$PY" ]; then
  say "mAgent needs Python 3.11 or newer."
  if [ "$OS_NAME" = "macOS" ]; then
    say "  Install it from https://www.python.org/downloads/macos/  or with Homebrew:  brew install python@3.12"
  elif command -v apt-get >/dev/null 2>&1; then
    say "  sudo apt-get install -y python3 python3-venv python3-pip"
  elif command -v dnf >/dev/null 2>&1; then
    say "  sudo dnf install -y python3 python3-pip"
  elif command -v pacman >/dev/null 2>&1; then
    say "  sudo pacman -S python python-pip"
  fi
  fail "then run this installer again."
fi
if ! "$PY" -c 'import venv, ensurepip' >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    PYV="$("$PY" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
    fail "Python's venv module is missing. Install it with:  sudo apt-get install -y python${PYV}-venv"
  fi
  fail "Python's venv module is missing; install the venv package for $PY."
fi
say "Using $("$PY" --version 2>&1) at $PY"

# --- 2./3. venv + mAgent -----------------------------------------------------
SCRIPT_DIR=""
case "$0" in
  */install.sh) SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)" ;;
esac
if [ -z "${MAGENT_SOURCE:-}" ]; then
  if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/pyproject.toml" ] && [ -d "$SCRIPT_DIR/magent" ]; then
    MAGENT_SOURCE="$SCRIPT_DIR"
  else
    MAGENT_SOURCE="https://github.com/mmilde-tech/magent/archive/refs/heads/main.zip"
  fi
fi

say "Creating $VENV"
mkdir -p "$MAGENT_HOME"
"$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip
say "Installing mAgent from $MAGENT_SOURCE"
"$VENV/bin/python" -m pip install --quiet --upgrade "$MAGENT_SOURCE"

if [ "${MAGENT_WITH_BROWSER:-0}" = "1" ]; then
  say "Installing browser checks (Playwright + Chromium, ~150 MB)"
  "$VENV/bin/python" -m pip install --quiet "playwright>=1.49,<2"
  "$VENV/bin/python" -m playwright install chromium
fi

# --- 4. command on PATH ------------------------------------------------------
mkdir -p "$BIN_DIR"
ln -sf "$VENV/bin/magent" "$BIN_DIR/magent"
say "Linked $BIN_DIR/magent"
"$BIN_DIR/magent" --version

case ":$PATH:" in
  *":$BIN_DIR:"*) ON_PATH=1 ;;
  *) ON_PATH=0 ;;
esac
if [ "$ON_PATH" = "0" ] && [ "${MAGENT_NO_PATH:-0}" != "1" ]; then
  SHELL_NAME="$(basename "${SHELL:-sh}")"
  case "$SHELL_NAME" in
    zsh) PROFILE="$HOME/.zprofile" ;;
    bash) if [ "$OS_NAME" = "macOS" ]; then PROFILE="$HOME/.bash_profile"; else PROFILE="$HOME/.bashrc"; fi ;;
    *) PROFILE="$HOME/.profile" ;;
  esac
  LINE="export PATH=\"$BIN_DIR:\$PATH\""
  say ""
  say "$BIN_DIR is not on your PATH yet."
  ADD="n"
  if [ -r /dev/tty ] && [ -w /dev/tty ]; then
    printf 'Add it to %s now? [Y/n] ' "$PROFILE" > /dev/tty
    read -r ADD < /dev/tty || ADD="n"
    [ -z "$ADD" ] && ADD="y"
  fi
  case "$ADD" in
    y|Y|yes|YES)
      printf '\n# Added by the mAgent installer\n%s\n' "$LINE" >> "$PROFILE"
      say "Added to $PROFILE (open a new terminal to use \`magent\`)."
      ;;
    *)
      say "Add this line to $PROFILE yourself:"
      say "  $LINE"
      ;;
  esac
  PATH="$BIN_DIR:$PATH"
  export PATH
fi

# --- 5. model setup ----------------------------------------------------------
if [ "${MAGENT_SKIP_SETUP:-0}" != "1" ]; then
  say ""
  if [ -r /dev/tty ] && [ -w /dev/tty ]; then
    "$BIN_DIR/magent" setup < /dev/tty || say "Setup did not finish. Run \`magent setup\` again at any time."
  else
    "$BIN_DIR/magent" setup --yes || say "Setup did not finish. Run \`magent setup\` again at any time."
  fi
fi

say ""
say "mAgent is installed. Start it in a project folder:"
say "  cd ~/my-project && magent"
say "Check the install any time with:  magent doctor"
say "Uninstall:  rm -rf \"$MAGENT_HOME\" \"$BIN_DIR/magent\""
