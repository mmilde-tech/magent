# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Provider layer: env-only compatibility, config.toml providers, cloud consent/lock, request extras."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from magent import providers
from magent.core import user_config
from magent.providers.base import Provider
from magent.providers.registry import ProviderError, check_usable


class _Env(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        root = Path(self._td.name)
        self.cfg = root / "config.toml"
        self._patches = [
            patch.dict(os.environ, {"MAGENT_CONFIG_FILE": str(self.cfg)}),
            patch("magent.config.AGENT_STATE_DIR", root / "state"),
        ]
        for p in self._patches:
            p.start()
        for k in ("MAGENT_PROVIDER", "MAGENT_ALLOW_CLOUD", "OPENROUTER_API_KEY"):
            os.environ.pop(k, None)

    def tearDown(self) -> None:
        for p in reversed(self._patches):
            p.stop()
        self._td.cleanup()

    def write(self, data: dict) -> None:
        user_config.save_data(self.cfg, data)


class ResolveTests(_Env):
    def test_env_only_setup_is_implicit_provider(self) -> None:
        from magent import config

        with patch("magent.config.LLAMA_SERVER_ENABLED", True):
            p = providers.active_provider()
            self.assertTrue(p.implicit)
            self.assertEqual(p.kind, "llama-server")
            self.assertTrue(p.llama_extras)
            self.assertTrue(p.is_local)
            client = providers.create_client(p)
            self.assertEqual(str(client.base_url).rstrip("/"), config.LM_STUDIO_BASE_URL.rstrip("/"))
        with patch("magent.config.LLAMA_SERVER_ENABLED", False):
            self.assertEqual(providers.active_provider().kind, "lmstudio")
            self.assertFalse(providers.active_provider().llama_extras)

    def test_preset_and_default(self) -> None:
        self.write(
            {
                "default": {"provider": "router"},
                "providers": {"router": {"kind": "openai-compatible", "preset": "openrouter", "model": "a/b"}},
            }
        )
        p = providers.active_provider()
        self.assertEqual(p.base_url, "https://openrouter.ai/api/v1")
        self.assertEqual(p.api_key_env, "OPENROUTER_API_KEY")
        self.assertEqual(p.model, "a/b")
        self.assertFalse(p.is_local)
        self.assertFalse(p.llama_extras)
        self.assertEqual(p.label, "cloud: router")

    def test_ollama_default_url_is_local(self) -> None:
        self.write({"providers": {"oll": {"kind": "ollama", "model": "qwen2.5-coder:7b"}}})
        p = providers.configured_providers()["oll"]
        self.assertEqual(p.base_url, "http://127.0.0.1:11434/v1")
        self.assertTrue(p.is_local)

    def test_env_override_and_unknown(self) -> None:
        self.write({"providers": {"a": {"kind": "openai-compatible", "base_url": "http://10.0.0.5:8000/v1"}}})
        with patch.dict(os.environ, {"MAGENT_PROVIDER": "a"}):
            self.assertEqual(providers.active_provider().name, "a")
        with patch.dict(os.environ, {"MAGENT_PROVIDER": "nope"}):
            with self.assertRaises(ProviderError):
                providers.active_provider()

    def test_bad_kind_and_missing_url(self) -> None:
        self.write({"default": {"provider": "x"}, "providers": {"x": {"kind": "weird"}}})
        with self.assertRaises(ProviderError):
            providers.active_provider()
        self.write({"default": {"provider": "y"}, "providers": {"y": {"kind": "openai-compatible"}}})
        with self.assertRaises(ProviderError):
            providers.active_provider()

    def test_locality(self) -> None:
        mk = lambda url: Provider(name="t", kind="openai-compatible", base_url=url)  # noqa: E731
        self.assertTrue(mk("http://127.0.0.1:8000/v1").is_local)
        self.assertTrue(mk("http://192.168.1.20:8000/v1").is_local)
        self.assertTrue(mk("http://localhost:4000").is_local)
        self.assertFalse(mk("https://api.openai.com/v1").is_local)
        self.assertFalse(Provider(name="c", kind="anthropic").is_local)

    def test_llama_keys_follow_selected_provider(self) -> None:
        data = {
            "default": {"provider": "router"},
            "providers": {
                "local": {"kind": "llama-server", "server": "s", "model": "m"},
                "router": {"kind": "openai-compatible", "preset": "openrouter"},
            },
        }
        self.assertNotIn("MAGENT_LLAMA_MODEL", user_config.env_from_config(data))
        with patch.dict(os.environ, {"MAGENT_PROVIDER": "local"}):
            self.assertEqual(user_config.env_from_config(data)["MAGENT_LLAMA_MODEL"], "m")


class PrivacyTests(_Env):
    def setUp(self) -> None:
        super().setUp()
        self.write({"providers": {"router": {"kind": "openai-compatible", "preset": "openrouter"}}})
        self.p = providers.configured_providers()["router"]

    def test_consent_then_key(self) -> None:
        self.assertIn("magent provider use router", check_usable(self.p) or "")
        providers.record_consent(self.p)
        self.assertTrue(providers.has_consent(self.p))
        with patch("magent.providers.registry._keyring", return_value=None):
            self.assertIn("OPENROUTER_API_KEY", check_usable(self.p) or "")
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-test"}):
                self.assertIsNone(check_usable(self.p))

    def test_consent_is_per_url(self) -> None:
        providers.record_consent(self.p)
        moved = Provider(name="router", kind="openai-compatible", base_url="https://elsewhere.example/v1")
        self.assertFalse(providers.has_consent(moved))

    def test_cloud_lock(self) -> None:
        providers.record_consent(self.p)
        with patch.dict(os.environ, {"MAGENT_ALLOW_CLOUD": "0", "OPENROUTER_API_KEY": "k"}):
            self.assertIn("turned off", check_usable(self.p) or "")
        data = user_config.load(self.cfg)
        data["privacy"] = {"allow_cloud_providers": False}
        self.write(data)
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            self.assertFalse(providers.cloud_allowed())
            self.assertIn("turned off", check_usable(self.p) or "")

    def test_local_needs_nothing(self) -> None:
        self.assertIsNone(check_usable(Provider(name="o", kind="ollama", base_url="http://127.0.0.1:11434/v1")))

    def test_key_never_written_to_config(self) -> None:
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-secret-123"}):
            providers.record_consent(self.p)
            self.assertEqual(providers.api_key(self.p), "sk-secret-123")
        self.assertNotIn("sk-secret-123", self.cfg.read_text(encoding="utf-8"))
        state = Path(os.environ.get("MAGENT_CONFIG_FILE", "")).parent / "state"
        for f in state.rglob("*"):
            if f.is_file():
                self.assertNotIn("sk-secret-123", f.read_text(encoding="utf-8", errors="replace"))


class CliTests(_Env):
    def test_use_with_yes_records_consent_and_default(self) -> None:
        from magent.core import provider_cli

        self.write({"providers": {"router": {"kind": "openai-compatible", "preset": "openrouter"}}})
        with redirect_stdout(io.StringIO()) as out:
            rc = provider_cli.run(["use", "router", "--yes"])
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("sends", out.getvalue())
        self.assertEqual(user_config.load(self.cfg)["default"]["provider"], "router")
        self.assertTrue(providers.has_consent(providers.configured_providers()["router"]))
        with redirect_stdout(io.StringIO()) as out:
            provider_cli.run(["list"])
        self.assertIn("* router", out.getvalue())

    def test_use_unknown(self) -> None:
        from magent.core import provider_cli

        with redirect_stdout(io.StringIO()):
            self.assertEqual(provider_cli.run(["use", "missing", "--yes"]), 1)


class _FakeCompletions:
    def __init__(self) -> None:
        self.kwargs: dict = {}

    def create(self, **kwargs):
        self.kwargs = kwargs
        msg = SimpleNamespace(content="ok", tool_calls=None, role="assistant")
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")], usage=None)


def _fake_client(provider: Provider):
    comp = _FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=comp), _magent_provider=provider)
    return client, comp


class RequestExtrasTests(unittest.TestCase):
    def _send(self, provider: Provider) -> dict:
        from magent.core.llm_chat import complete_chat

        client, comp = _fake_client(provider)
        msg, err, _ = complete_chat(
            client, model="m", messages=[{"role": "user", "content": "hi"}], tools=None, stream=False, thinking=False
        )
        self.assertIsNone(err)
        return comp.kwargs

    def test_cloud_gets_no_llama_fields(self) -> None:
        kw = self._send(Provider(name="r", kind="openai-compatible", base_url="https://api.example/v1"))
        self.assertNotIn("extra_body", kw)

    def test_llama_server_gets_template_kwargs(self) -> None:
        kw = self._send(Provider(name="l", kind="llama-server", base_url="http://127.0.0.1:8080/v1"))
        self.assertEqual(kw["extra_body"]["chat_template_kwargs"], {"enable_thinking": False})


if __name__ == "__main__":
    unittest.main()
