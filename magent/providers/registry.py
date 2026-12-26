# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Which provider is active, its credentials, the client for it, and cloud consent.

Precedence for the active provider: ``MAGENT_PROVIDER`` env → ``[default] provider`` in config.toml → the
implicit provider from ``MAGENT_LLAMA_*`` / ``MAGENT_LM_STUDIO_HOST`` (unchanged pre-provider behaviour).
Keys come from the env var named by ``api_key_env``, else the OS keychain (``keyring``) — never from config.toml.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from magent.providers.base import KINDS, PLATFORMS, PRESETS, Provider

KEYRING_SERVICE = "mAgent"


class ProviderError(RuntimeError):
    pass


def _config():
    from magent import config

    return config


def _config_data() -> dict[str, Any]:
    from magent import paths
    from magent.core import user_config

    path = paths.user_config_file()
    if not path.is_file():
        return {}
    try:
        return user_config.load(path)
    except Exception:
        return {}


def implicit_provider(name: str = "local") -> Provider:
    """Today's env-based setup: managed llama-server, or an LM Studio / other server at MAGENT_LM_STUDIO_HOST."""
    cfg = _config()
    kind = "llama-server" if cfg.LLAMA_SERVER_ENABLED else "lmstudio"
    return Provider(name=name, kind=kind, base_url=cfg.LM_STUDIO_BASE_URL, implicit=True)


def _from_entry(name: str, entry: dict[str, Any]) -> Provider:
    kind = str(entry.get("kind") or "").strip().lower()
    preset = PRESETS.get(str(entry.get("preset") or "").strip().lower(), {})
    if kind not in KINDS:
        raise ProviderError(f"Provider '{name}': unknown kind '{kind}' (one of {', '.join(KINDS)})")
    if kind in ("llama-server", "lmstudio"):
        # Paths/host of these flow through MAGENT_* (config.toml [providers.<default>] is applied to env).
        return implicit_provider(name)
    if kind == "ollama" and not preset:
        preset = PRESETS["ollama"]
    if kind == "anthropic" and not preset:
        preset = PRESETS["claude"]
    base_url = str(entry.get("base_url") or preset.get("base_url") or "").rstrip("/")
    if kind != "anthropic" and not base_url:
        raise ProviderError(f"Provider '{name}': base_url is missing")
    headers = entry.get("headers") if isinstance(entry.get("headers"), dict) else {}
    platform = ""
    options: dict[str, str] = {}
    if kind == "anthropic":
        platform = str(entry.get("platform") or preset.get("platform") or "").strip().lower()
        if platform not in PLATFORMS:
            raise ProviderError(
                f"Provider '{name}': unknown platform '{platform}' (one of: bedrock, vertex, or leave it out)"
            )
        for key in ("region", "project_id", "aws_profile"):
            if entry.get(key):
                options[key] = str(entry[key])
    return Provider(
        name=name,
        kind=kind,
        base_url=base_url,
        model=str(entry.get("model") or ""),
        api_key_env=str(entry.get("api_key_env") or preset.get("api_key_env") or ""),
        headers={str(k): str(v) for k, v in headers.items()},
        platform=platform,
        options=options,
    )


def configured_providers() -> dict[str, Provider]:
    """All ``[providers.*]`` entries of config.toml (bad entries are skipped; doctor reports them)."""
    out: dict[str, Provider] = {}
    entries = _config_data().get("providers")
    if isinstance(entries, dict):
        for name, entry in entries.items():
            if isinstance(entry, dict):
                try:
                    out[str(name)] = _from_entry(str(name), entry)
                except ProviderError:
                    continue
    return out


def active_provider() -> Provider:
    wanted = os.environ.get("MAGENT_PROVIDER", "").strip()
    data = _config_data()
    if not wanted:
        default = data.get("default")
        wanted = str(default.get("provider") or "") if isinstance(default, dict) else ""
    if not wanted:
        return implicit_provider()
    entries = data.get("providers") if isinstance(data.get("providers"), dict) else {}
    entry = entries.get(wanted)
    if not isinstance(entry, dict):
        if os.environ.get("MAGENT_PROVIDER", "").strip():
            raise ProviderError(f"MAGENT_PROVIDER={wanted}: no [providers.{wanted}] in config.toml")
        return implicit_provider(wanted)
    return _from_entry(wanted, entry)


def provider_of(client: Any) -> Provider:
    """The provider a client was created for (clients made elsewhere count as the implicit provider)."""
    p = getattr(client, "_magent_provider", None)
    return p if isinstance(p, Provider) else implicit_provider()


# --- credentials -------------------------------------------------------------------------------------


def _keyring():
    try:
        import keyring  # optional dependency: pip install keyring
    except Exception:
        return None
    return keyring


def api_key(provider: Provider) -> str:
    if provider.implicit or provider.kind in ("llama-server", "lmstudio"):
        return _config().LM_STUDIO_API_KEY
    if provider.api_key_env:
        val = os.environ.get(provider.api_key_env, "").strip()
        if val:
            return val
    kr = _keyring()
    if kr is not None:
        try:
            val = kr.get_password(KEYRING_SERVICE, provider.name) or ""
        except Exception:
            val = ""
        if val:
            return val
    return ""


def store_api_key(provider_name: str, key: str) -> bool:
    """Save a key in the OS keychain. False when no keychain backend is available."""
    kr = _keyring()
    if kr is None:
        return False
    try:
        kr.set_password(KEYRING_SERVICE, provider_name, key)
    except Exception:
        return False
    return True


# --- privacy: cloud lock and consent ----------------------------------------------------------------


def cloud_allowed() -> bool:
    """False when cloud providers are locked (company setting): config.toml [privacy] or MAGENT_ALLOW_CLOUD=0."""
    privacy = _config_data().get("privacy")
    if isinstance(privacy, dict) and privacy.get("allow_cloud_providers") is False:
        return False
    return os.environ.get("MAGENT_ALLOW_CLOUD", "1").strip().lower() not in ("0", "false", "no", "off")


def _consent_file() -> Path:
    return Path(_config().AGENT_STATE_DIR) / "cloud_consent.json"


def _consent_key(provider: Provider) -> str:
    key = f"{provider.name}|{provider.kind}|{provider.base_url}"
    if provider.platform:  # a new destination (cloud account, region) needs its own consent
        key += f"|{provider.platform}|{provider.options.get('region', '')}"
    return key


def has_consent(provider: Provider) -> bool:
    if provider.is_local:
        return True
    try:
        data = json.loads(_consent_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return _consent_key(provider) in (data.get("granted") or {})


def record_consent(provider: Provider) -> None:
    path = _consent_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    granted = data.setdefault("granted", {})
    granted[_consent_key(provider)] = time.strftime("%Y-%m-%dT%H:%M:%S")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


CONSENT_TEXT = (
    "This provider runs outside your computer. While you use it, mAgent sends to {where}:\n"
    "  - your messages and the system prompt,\n"
    "  - contents of files the agent reads, and output of commands it runs,\n"
    "  - images you attach.\n"
    "The provider's own terms and privacy policy apply. Local providers send nothing."
)


def consent_text(provider: Provider) -> str:
    return CONSENT_TEXT.format(where=f"{provider.name} ({provider.where})")


def check_usable(provider: Provider) -> str | None:
    """Error text when the provider may not be used (cloud lock, no consent, no key); None when fine."""
    if provider.is_local:
        return None
    if not cloud_allowed():
        return f"Cloud providers are turned off on this computer (provider '{provider.name}')."
    from magent.security import internet

    if not internet.allows_cloud_models():
        return (
            f"Internet is off (private mode): cloud provider '{provider.name}' is not used. "
            "Switch to a local provider, or turn internet on with /internet ask."
        )
    if not has_consent(provider):
        return (
            f"Provider '{provider.name}' sends your code to {provider.where}. "
            f"Confirm once with:  magent provider use {provider.name}"
        )
    if provider.kind != "anthropic" and provider.api_key_env and not api_key(provider):
        return f"Provider '{provider.name}': no API key (set {provider.api_key_env} or run `magent provider key {provider.name}`)."
    return None


# --- clients ------------------------------------------------------------------------------------------


def create_client(provider: Provider | None = None):
    """OpenAI-SDK client for ``provider`` (default: active). No SDK retries — see core/llm_retry."""
    provider = provider or active_provider()
    cfg = _config()
    if provider.kind == "anthropic":
        from magent.providers.anthropic_adapter import AnthropicChatClient

        client = AnthropicChatClient(
            api_key="" if provider.platform else api_key(provider),
            base_url=provider.base_url,
            timeout=cfg.LLM_TIMEOUT_SEC,
            platform=provider.platform,
            options=provider.options,
        )
        client._magent_provider = provider
        return client
    from openai import OpenAI

    base_url = cfg.LM_STUDIO_BASE_URL if provider.implicit else provider.base_url
    client = OpenAI(
        base_url=base_url,
        api_key=api_key(provider) or "not-needed",
        timeout=cfg.LLM_TIMEOUT_SEC,
        max_retries=0,
        default_headers=provider.headers or None,
    )
    client._magent_provider = provider  # read back by provider_of()
    return client
