# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Which shell commands use the network (for the internet switch, security/internet.py).

Recognises commands by name and sub-command — downloads (curl, wget, Invoke-WebRequest …), remote shells
(ssh, scp, rsync …), git network sub-commands, package installs, publishing, cloud CLIs — also behind
wrappers such as ``env``, ``bash -c "…"``, ``powershell -Command …``, paths and ``.exe``. It is not a firewall:
a script that opens a connection itself is not seen (documented in docs/PRIVACY.md).
"""

from __future__ import annotations

import re

# kinds: "git_network" (fetch/pull/clone), "git_push", "publish" (push code/packages out), "install"
# (downloads code), "network_shell" (any other network program)
_SPLIT = re.compile(r"\|\||&&|[;|\n]|(?<![<>0-9])&(?!&)")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_WRAPPERS = {"env", "command", "time", "nohup", "exec", "start", "call", "sudo", "doas", "nice", "timeout", "xargs"}
_SHELLS = {"bash", "sh", "zsh", "dash", "fish", "ksh", "pwsh", "powershell", "cmd", "wsl"}
_NETWORK_PROGRAMS = {
    "curl", "wget", "invoke-webrequest", "iwr", "invoke-restmethod", "irm", "start-bitstransfer", "aria2c",
    "ssh", "scp", "sftp", "rsync", "nc", "ncat", "netcat", "telnet", "ftp", "http", "https", "xh",
    "gh", "glab", "aws", "az", "gcloud", "gsutil", "kubectl", "helm", "terraform", "ngrok", "tailscale",
    "ping", "nslookup", "dig", "traceroute", "tracert", "test-netconnection", "certutil",
}
_GIT_NETWORK = {"fetch", "pull", "clone", "ls-remote"}
# git sub-commands that go online only with these words (``git remote -v`` stays local)
_GIT_SOMETIMES = {"remote": {"update", "show", "prune"}, "submodule": {"update", "add"},
                  "lfs": {"fetch", "pull", "clone"}}
# program -> sub-commands that download/install (None: any use downloads)
_INSTALLERS: dict[str, set[str] | None] = {
    "pip": {"install", "download", "wheel"},
    "pip3": {"install", "download", "wheel"},
    "pipx": {"install", "run", "inject", "upgrade", "reinstall"},
    "uv": {"add", "sync", "pip", "tool", "lock", "python"},
    "uvx": None,
    "poetry": {"add", "install", "update", "lock"},
    "conda": {"install", "create", "update", "env"},
    "mamba": {"install", "create", "update", "env"},
    "micromamba": {"install", "create", "update", "env"},
    "npm": {"install", "i", "add", "ci", "update", "up", "exec", "init", "create", "audit"},
    "npx": None,
    "pnpm": {"add", "install", "i", "update", "up", "dlx", "create"},
    "yarn": {"add", "install", "upgrade", "up", "dlx", "create", ""},
    "bun": {"add", "install", "i", "update", "x", "create"},
    "bunx": None,
    "deno": {"install", "add", "cache"},
    "cargo": {"install", "add", "fetch", "update", "search"},
    "go": {"get", "install", "mod"},
    "gem": {"install", "update", "fetch"},
    "bundle": {"install", "update", ""},
    "composer": {"install", "require", "update", "create-project"},
    "dotnet": {"add", "restore", "tool"},
    "nuget": {"install", "restore"},
    "brew": {"install", "upgrade", "update", "tap", "reinstall"},
    "apt": {"install", "update", "upgrade", "dist-upgrade", "full-upgrade"},
    "apt-get": {"install", "update", "upgrade", "dist-upgrade"},
    "dnf": {"install", "update", "upgrade"},
    "yum": {"install", "update", "upgrade"},
    "pacman": {"-s", "-sy", "-syu", "-su"},
    "zypper": {"install", "in", "update", "up"},
    "apk": {"add", "update", "upgrade"},
    "snap": {"install", "refresh"},
    "flatpak": {"install", "update"},
    "winget": {"install", "upgrade", "update"},
    "choco": {"install", "upgrade"},
    "scoop": {"install", "update", "bucket"},
    "docker": {"pull", "build", "run", "compose"},
    "podman": {"pull", "build", "run"},
    "ollama": {"pull", "run"},
    "huggingface-cli": {"download"},
}
_PUBLISH: dict[str, set[str]] = {
    "npm": {"publish"},
    "pnpm": {"publish"},
    "yarn": {"publish", "npm"},
    "cargo": {"publish"},
    "gem": {"push"},
    "twine": {"upload"},
    "poetry": {"publish"},
    "uv": {"publish"},
    "docker": {"push"},
    "podman": {"push"},
    "dotnet": {"nuget"},
}


_ANYWHERE = {"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod", "start-bitstransfer"}
_ANYWHERE_TEXT = re.compile(r"(?i)net\.webclient|\.download(string|file|data)\s*\(|system\.net\.http|"
                            r"\bsocket\.connect\b|/dev/tcp/")


def _word(token: str) -> str:
    t = token.strip().lstrip("$(").rstrip(")").strip("'\"`").lower()
    t = re.split(r"[\\/]", t)[-1]
    for ext in (".exe", ".cmd", ".bat", ".ps1", ".sh"):
        if t.endswith(ext):
            t = t[: -len(ext)]
    return t


def _tokens(segment: str) -> list[str]:
    return [t for t in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", segment) if t]


def _first_sub(args: list[str]) -> str:
    """First argument that is not an option (skips ``-C dir`` / ``-c k=v`` of git too)."""
    skip = False
    for a in args:
        w = a.strip("'\"").lower()
        if skip:
            skip = False
            continue
        if w in ("-c", "-C".lower(), "--git-dir", "--work-tree", "--prefix", "--cwd", "--dir"):
            skip = True
            continue
        if w.startswith("-") and w not in ("-s", "-sy", "-syu", "-su"):
            continue
        return w
    return ""


def _classify_tokens(tokens: list[str], depth: int) -> tuple[str, str] | None:
    i = 0
    while i < len(tokens) and (_ENV_ASSIGN.match(tokens[i]) or _word(tokens[i]) in _WRAPPERS or tokens[i] == "&"):
        i += 1
    if i >= len(tokens):
        return None
    prog = _word(tokens[i])
    args = tokens[i + 1:]
    if prog in _SHELLS and depth < 3:
        inner = " ".join(a.strip("'\"") for a in args if a.lower() not in ("-c", "/c", "-lc", "-command", "-noprofile",
                                                                           "-nologo", "-noninteractive", "/k", "-exec"))
        return classify_command(inner, _depth=depth + 1)
    if prog in ("python", "python3", "py") and len(args) >= 2 and _word(args[0]) == "-m":
        prog, args = _word(args[1]), args[2:]
    if prog == "git":
        sub = _first_sub(args)
        rest = [a.strip("'\"").lower() for a in args]
        if sub == "push" or (sub == "lfs" and "push" in rest):
            return "git_push", "git push"
        if sub in _GIT_NETWORK:
            return "git_network", f"git {sub}"
        for name, subs in _GIT_SOMETIMES.items():
            if sub == name and any(s in rest for s in subs):
                return "git_network", f"git {sub}"
        return None
    sub = _first_sub(args)
    if prog in _PUBLISH and sub in _PUBLISH[prog]:
        return "publish", f"{prog} {sub}"
    if prog in _INSTALLERS:
        subs = _INSTALLERS[prog]
        if subs is None or sub in subs:
            return "install", f"{prog} {sub}".strip()
        return None
    if prog in _NETWORK_PROGRAMS:
        if prog == "certutil" and not any("urlcache" in a.lower() for a in args):
            return None
        return "network_shell", prog
    return None


# Order of concern when one command line has several parts.
_RANK = {"git_push": 5, "publish": 5, "network_shell": 4, "install": 3, "git_network": 2}


def classify_command(command: str, *, _depth: int = 0) -> tuple[str, str] | None:
    """(kind, short label) when the command uses the network, else None."""
    found: tuple[str, str] | None = None
    for segment in _SPLIT.split(command or ""):
        tokens = _tokens(segment)
        hit = _classify_tokens(tokens, _depth)
        if hit is None:
            word = next((w for w in map(_word, tokens) if w in _ANYWHERE), "")
            if word:
                hit = ("network_shell", word)
            elif _ANYWHERE_TEXT.search(segment):
                hit = ("network_shell", "download in script")
        if hit and (found is None or _RANK[hit[0]] > _RANK[found[0]]):
            found = hit
    return found
