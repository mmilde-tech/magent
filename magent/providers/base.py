# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Provider description: kind, endpoint, credentials reference — never the secret itself."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from urllib.parse import urlparse

# llama-server / lmstudio: today's local servers. openai-compatible: any /v1/chat/completions endpoint
# (OpenAI, OpenRouter, Groq, DeepSeek, Mistral, Together, vLLM, LiteLLM ...). ollama: Ollama's /v1 endpoint.
# anthropic: Claude Messages API (magent/providers/anthropic_adapter.py).
KINDS = ("llama-server", "lmstudio", "openai-compatible", "ollama", "anthropic")

# Known OpenAI-compatible services: base URL and the environment variable that holds the key.
PRESETS: dict[str, dict[str, str]] = {
    "openai": {"base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY"},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY"},
    "groq": {"base_url": "https://api.groq.com/openai/v1", "api_key_env": "GROQ_API_KEY"},
    "deepseek": {"base_url": "https://api.deepseek.com/v1", "api_key_env": "DEEPSEEK_API_KEY"},
    "mistral": {"base_url": "https://api.mistral.ai/v1", "api_key_env": "MISTRAL_API_KEY"},
    "together": {"base_url": "https://api.together.xyz/v1", "api_key_env": "TOGETHER_API_KEY"},
    "ollama": {"base_url": "http://127.0.0.1:11434/v1", "api_key_env": ""},
    "vllm": {"base_url": "http://127.0.0.1:8000/v1", "api_key_env": ""},
    "litellm": {"base_url": "http://127.0.0.1:4000/v1", "api_key_env": "LITELLM_API_KEY"},
    # Claude: credentials from ANTHROPIC_API_KEY, else the `ant auth login` profile, else the OS keychain.
    "claude": {"base_url": "", "api_key_env": "ANTHROPIC_API_KEY"},
    # Claude through a cloud account (kind = "anthropic"): AWS credentials / Google ADC, never a key here.
    "bedrock": {"base_url": "", "api_key_env": "", "platform": "bedrock"},
    "vertex": {"base_url": "", "api_key_env": "", "platform": "vertex"},
}

# Where an "anthropic" provider runs: "" = Claude API, "bedrock" = Amazon Bedrock (bedrock-mantle),
# "vertex" = Claude on Google Cloud (Google managed, AnthropicVertex).
PLATFORMS = ("", "bedrock", "vertex")
PLATFORM_LABELS = {"": "Claude API", "bedrock": "Amazon Bedrock", "vertex": "Google Cloud Vertex AI"}

_LOCAL_KINDS = ("llama-server", "lmstudio", "ollama")


def _is_local_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in ("localhost", "") or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


@dataclass(frozen=True)
class Provider:
    name: str
    kind: str
    base_url: str = ""
    model: str = ""  # default model id; "" = ask the server
    api_key_env: str = ""  # name of the env var holding the key (the key itself is never stored here)
    headers: dict[str, str] = field(default_factory=dict)
    implicit: bool = False  # built from MAGENT_* env (pre-provider setups)
    platform: str = ""  # anthropic kind only: "", "bedrock" or "vertex" (see PLATFORMS)
    options: dict[str, str] = field(default_factory=dict)  # region, project_id, aws_profile (no secrets)

    @property
    def where(self) -> str:
        """Human-readable endpoint for notices."""
        if self.kind == "anthropic" and not self.base_url:
            label = PLATFORM_LABELS.get(self.platform, self.platform)
            region = self.options.get("region", "")
            return f"{label} ({region})" if region else label
        return self.base_url or self.kind

    @property
    def is_local(self) -> bool:
        """Runs on this machine or the local network: no consent needed, nothing leaves the network."""
        if self.kind == "anthropic":
            return False
        if self.kind in _LOCAL_KINDS and not self.base_url:
            return True
        return _is_local_url(self.base_url)

    @property
    def llama_extras(self) -> bool:
        """llama.cpp request extras (top_k, repeat_penalty, cache_prompt, chat_template_kwargs ...)."""
        return self.kind == "llama-server"

    @property
    def label(self) -> str:
        return "local" if self.is_local else f"cloud: {self.name}"
