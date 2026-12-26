# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""``magent provider list | use NAME | test [NAME] | key NAME`` — choose where the agent's requests go."""

from __future__ import annotations

import argparse
import getpass
import sys

from magent import paths, providers
from magent.core import user_config
from magent.providers.registry import (
    ProviderError,
    check_usable,
    consent_text,
    record_consent,
    store_api_key,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="magent provider", description="Choose the model provider.")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("list", help="show configured providers")
    use = sub.add_parser("use", help="make a provider the default (asks consent for cloud providers)")
    use.add_argument("name")
    use.add_argument("-y", "--yes", action="store_true", help="accept the cloud notice without asking")
    test = sub.add_parser("test", help="check that a provider answers")
    test.add_argument("name", nargs="?", default="")
    key = sub.add_parser("key", help="store an API key in the OS keychain")
    key.add_argument("name")
    return p


def _all() -> dict[str, providers.Provider]:
    found = providers.configured_providers()
    if not found:
        found = {"local": providers.implicit_provider()}
    return found


def _cmd_list() -> int:
    try:
        active = providers.active_provider().name
    except ProviderError as exc:
        print(f"Active provider: error - {exc}")
        active = ""
    print(f"Config file: {paths.user_config_file()}")
    for name, p in _all().items():
        mark = "*" if name == active else " "
        where = p.where
        model = f"  model={p.model}" if p.model else ""
        print(f" {mark} {name:<12} {p.kind:<18} {p.label:<16} {where}{model}")
    if not providers.cloud_allowed():
        print("Cloud providers are turned off on this computer.")
    print("Add providers in config.toml - see docs/PROVIDERS.md.")
    return 0


def _cmd_use(name: str, assume_yes: bool) -> int:
    found = providers.configured_providers()
    if name not in found:
        print(f"No [providers.{name}] in {paths.user_config_file()}. See docs/PROVIDERS.md.")
        return 1
    p = found[name]
    if not p.is_local:
        if not providers.cloud_allowed():
            print("Cloud providers are turned off on this computer.")
            return 1
        if not providers.has_consent(p):
            print(consent_text(p))
            if not assume_yes:
                if not sys.stdin.isatty():
                    print("Run in a terminal to confirm, or pass --yes.")
                    return 1
                if input("Use this provider? [y/N] ").strip().lower() not in ("y", "yes"):
                    print("Not changed.")
                    return 1
            record_consent(p)
    path = paths.user_config_file()
    data = user_config.load(path) if path.is_file() else {}
    data.setdefault("default", {})["provider"] = name
    user_config.save_data(path, data)
    print(f"Default provider: {name} ({p.label}). Saved in {path}")
    problem = check_usable(p)
    if problem:
        print(f"Note: {problem}")
    return 0


def test_lines(name: str) -> list[tuple[bool, str]]:
    """(ok, line) results of checking a provider (default: the active one); no model call is made."""
    try:
        p = _all()[name] if name else providers.active_provider()
    except (KeyError, ProviderError) as exc:
        return [(False, f"Unknown provider: {exc}")]
    problem = check_usable(p)
    if problem:
        return [(False, f"FAIL  {problem}")]
    try:
        client = providers.create_client(p)
        if p.platform:  # Bedrock / Vertex: no Models API; the client was built, credentials found
            from magent.providers.anthropic_adapter import default_model

            return [(True, f"OK    {p.name}: client ready on {p.where}; model {p.model or default_model(p.platform)}"
                           " (checked on the first request)")]
        ids = [m.id for m in client.models.list()]
    except Exception as exc:
        return [(False, f"FAIL  {p.name}: {exc}")]
    shown = ", ".join(ids[:8]) + (" ..." if len(ids) > 8 else "")
    out = [(True, f"OK    {p.name}: {len(ids)} model(s){': ' + shown if ids else ''}")]
    if p.model and ids and p.model not in ids:
        out.append((True, f"Note: configured model '{p.model}' is not in the list."))
    return out


def _cmd_test(name: str) -> int:
    results = test_lines(name)
    for _ok, line in results:
        print(line)
    return 0 if all(ok for ok, _ in results) else 1


def _cmd_key(name: str) -> int:
    if not sys.stdin.isatty():
        print("Run this in a terminal (the key is typed, not passed as an argument).")
        return 1
    key = getpass.getpass(f"API key for '{name}' (input hidden): ").strip()
    if not key:
        print("Not changed.")
        return 1
    if not store_api_key(name, key):
        print("No OS keychain available. Install it with:  pip install keyring  - or set the key's env variable.")
        return 1
    print(f"Stored in the OS keychain (service 'mAgent', account '{name}').")
    return 0


def run(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "use":
        return _cmd_use(args.name, args.yes)
    if args.cmd == "test":
        return _cmd_test(args.name)
    if args.cmd == "key":
        return _cmd_key(args.name)
    return _cmd_list()
