# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""magent setup / doctor: config.toml precedence, llama.cpp build choice, safe unpacking, downloads,
model recommendation. No network: GitHub/Hugging Face are replaced by fixtures and a local HTTP server."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from magent.core import llama_install, model_recommend, user_config
from magent.core.downloads import DownloadError, download
from magent.platform.hardware import Gpu, Hardware, parse_nvidia_smi

ROOT = Path(__file__).resolve().parents[1]

# Real asset names from llama.cpp build b13714 (2026-12-25).
_NAMES = [
    "cudart-llama-b13714-bin-ubuntu-cuda-12.8-x64.tar.gz",
    "cudart-llama-bin-win-cuda-12.4-x64.zip",
    "llama-b13714-bin-macos-arm64.tar.gz",
    "llama-b13714-bin-ubuntu-arm64.tar.gz",
    "llama-b13714-bin-ubuntu-cuda-12.8-x64.tar.gz",
    "llama-b13714-bin-ubuntu-vulkan-arm64.tar.gz",
    "llama-b13714-bin-ubuntu-vulkan-x64.tar.gz",
    "llama-b13714-bin-ubuntu-x64.tar.gz",
    "llama-b13714-bin-win-cpu-arm64.zip",
    "llama-b13714-bin-win-cpu-x64.zip",
    "llama-b13714-bin-win-cuda-12.4-x64.zip",
    "llama-b13714-bin-win-cuda-13.5-x64.zip",
    "llama-b13714-bin-win-vulkan-arm64.zip",
    "llama-b13714-bin-win-vulkan-x64.zip",
]


def _release(tag: str = "b13714", names: list[str] = _NAMES) -> llama_install.Release:
    return llama_install.Release(
        tag=tag, assets=tuple(llama_install.Asset(n, f"https://x/{n}", 1, "") for n in names)
    )


def _hw(os_name="windows", arch="x64", ram_gib=32, gpus=()) -> Hardware:
    return Hardware(os=os_name, arch=arch, cpu_cores=8, ram_mib=int(ram_gib * 1024), gpus=tuple(gpus))


class UserConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.path = Path(self._td.name) / "config.toml"

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_round_trip_with_windows_paths(self) -> None:
        llama = {"server": r"C:\llama\llama-server.exe", "model": r"D:\m\a b.gguf", "args": '--jinja -c 4096'}
        user_config.save(self.path, llama, {"MAGENT_MAX_AGENT_ITERATIONS": "60"}, comment="hi")
        env = user_config.env_from_config(user_config.load(self.path))
        self.assertEqual(env["MAGENT_LLAMA_SERVER"], llama["server"])
        self.assertEqual(env["MAGENT_LLAMA_MODEL"], llama["model"])
        self.assertEqual(env["MAGENT_LLAMA_ARGS"], llama["args"])
        self.assertEqual(env["MAGENT_MAX_AGENT_ITERATIONS"], "60")

    def test_save_keeps_backup(self) -> None:
        user_config.save(self.path, {"model": "a"})
        user_config.save(self.path, {"model": "b"})
        self.assertIn('"a"', self.path.with_suffix(".toml.bak").read_text(encoding="utf-8"))

    def test_env_wins_over_file(self) -> None:
        user_config.save(self.path, {"model": "/from/file.gguf", "args": "--x"})
        with patch.dict(os.environ, {"MAGENT_LLAMA_MODEL": "/from/env.gguf"}), patch(
            "magent.core.user_config.user_env", side_effect=lambda n: os.environ.get(n, "")
        ):
            os.environ.pop("MAGENT_LLAMA_ARGS", None)
            res = user_config.apply(self.path)
            self.assertEqual(os.environ["MAGENT_LLAMA_MODEL"], "/from/env.gguf")
            self.assertEqual(os.environ["MAGENT_LLAMA_ARGS"], "--x")
            self.assertNotIn("MAGENT_LLAMA_MODEL", res.applied)
            os.environ.pop("MAGENT_LLAMA_ARGS", None)

    def test_setup_save_keeps_other_providers(self) -> None:
        user_config.save(self.path, {"server": "s", "model": "m"})
        data = user_config.load(self.path)
        data["default"]["provider"] = "router"
        data["providers"]["router"] = {"kind": "openai-compatible", "preset": "openrouter"}
        user_config.save_data(self.path, data)
        user_config.save(self.path, {"server": "s2", "model": "m2"})  # `magent setup` again
        after = user_config.load(self.path)
        self.assertEqual(after["providers"]["router"]["preset"], "openrouter")
        self.assertEqual(after["providers"]["local"]["model"], "m2")
        self.assertEqual(after["default"]["provider"], "router")

    def test_secret_like_keys_ignored(self) -> None:
        data = {"env": {"MAGENT_LM_STUDIO_API_KEY": "s", "OTHER": "x", "MAGENT_OK": True}}
        self.assertEqual(user_config.env_from_config(data), {"MAGENT_OK": "true"})

    def test_bad_file_reports_error(self) -> None:
        self.path.write_text("[[[", encoding="utf-8")
        res = user_config.apply(self.path)
        self.assertFalse(res.loaded)
        self.assertTrue(res.error)

    def test_missing_file(self) -> None:
        self.assertFalse(user_config.apply(self.path).loaded)


class SetupRunTests(unittest.TestCase):
    """The Desktop path: setup with output callbacks, then config reload in the same process."""

    def test_run_with_callbacks_then_reload(self) -> None:
        from magent import config
        from magent.core import setup_wizard

        env_only = lambda n: os.environ.get(n, "")  # noqa: E731 — ignore this machine's setx values
        keys = ("MAGENT_LLAMA_SERVER", "MAGENT_LLAMA_MODEL", "MAGENT_LLAMA_ARGS", "MAGENT_LM_STUDIO_HOST")
        with tempfile.TemporaryDirectory() as td:
            model = Path(td) / "m.gguf"
            model.write_bytes(b"GGUF")
            cfg = Path(td) / "config.toml"
            lines: list[str] = []
            saved_cfg, saved_args = config.USER_CONFIG, config.LLAMA_SERVER_ARGS
            with patch.dict(os.environ, {"MAGENT_CONFIG_FILE": str(cfg)}), patch(
                "magent.core.user_config.user_env", side_effect=env_only
            ), patch("magent.core.setup_wizard.user_env", side_effect=env_only), patch(
                "magent.config._user_env", side_effect=env_only
            ):
                for k in keys:
                    os.environ.pop(k, None)
                try:
                    rc = setup_wizard.run(
                        ["--llama-server", sys.executable, "--model", str(model), "--no-download"],
                        say=lines.append,
                    )
                    self.assertEqual(rc, 0, "\n".join(lines))
                    self.assertTrue(cfg.is_file())
                    self.assertTrue(any("[4/4]" in ln for ln in lines))
                    config.reload_user_config()
                    self.assertEqual(Path(config.LLAMA_MODEL_PATH), model.resolve())
                    self.assertTrue(config.LLAMA_SERVER_ENABLED)
                    self.assertFalse(config.needs_setup())
                    self.assertNotIn("-ngl", config.LLAMA_SERVER_ARGS)
                finally:
                    for k in keys:
                        os.environ.pop(k, None)
                    config.USER_CONFIG = saved_cfg
                    config.refresh_llama_server_settings()
                    config.LLAMA_SERVER_ARGS = saved_args


class VariantTests(unittest.TestCase):
    def test_choose(self) -> None:
        nv = Gpu("RTX", 8192, "nvidia")
        self.assertEqual(llama_install.choose_variant(_hw(gpus=[nv])), "win-cuda")
        self.assertEqual(llama_install.choose_variant(_hw()), "win-vulkan")
        self.assertEqual(llama_install.choose_variant(_hw(arch="arm64")), "win-vulkan-arm64")
        self.assertEqual(llama_install.choose_variant(_hw("macos", "arm64")), "macos-metal")
        self.assertIsNone(llama_install.choose_variant(_hw("macos", "x64")))
        with patch("magent.core.llama_install.has_vulkan_loader", return_value=True):
            self.assertEqual(llama_install.choose_variant(_hw("linux")), "linux-vulkan")
        with patch("magent.core.llama_install.has_vulkan_loader", return_value=False):
            self.assertEqual(llama_install.choose_variant(_hw("linux", "arm64")), "linux-cpu-arm64")

    def test_every_variant_resolves_against_real_names(self) -> None:
        rel = _release()
        for variant in llama_install.VARIANTS:
            assets = llama_install.select_assets(variant, rel)
            self.assertTrue(assets[0].name.startswith("llama-"), variant)
        cuda = [a.name for a in llama_install.select_assets("win-cuda", rel)]
        self.assertEqual(
            cuda, ["llama-b13714-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip"]
        )

    def test_newest_build_skips_marker_release(self) -> None:
        marker = _release("v1.2.0", ["nightly-tag.txt"])
        self.assertEqual(llama_install.newest_build([marker, _release()]).tag, "b13714")
        with self.assertRaises(llama_install.InstallError):
            llama_install.newest_build([marker])

    def test_parse_digest(self) -> None:
        rels = llama_install.parse_releases(
            [{"tag_name": "b1", "assets": [{"name": "a", "browser_download_url": "u", "size": 3,
                                             "digest": "sha256:abc"}]}]
        )
        self.assertEqual(rels[0].assets[0].sha256, "abc")


class ExtractTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_zip_traversal_refused(self) -> None:
        z = self.tmp / "bad.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("../evil.txt", "x")
        with self.assertRaises(llama_install.InstallError):
            llama_install.safe_extract(z, self.tmp / "out")
        self.assertFalse((self.tmp / "evil.txt").exists())

    def test_tar_link_escape_refused(self) -> None:
        t = self.tmp / "bad.tar.gz"
        with tarfile.open(t, "w:gz") as tf:
            info = tarfile.TarInfo("link")
            info.type = tarfile.SYMTYPE
            info.linkname = "../../etc/passwd"
            tf.addfile(info)
        with self.assertRaises(llama_install.InstallError):
            llama_install.safe_extract(t, self.tmp / "out")

    def test_install_from_fake_release(self) -> None:
        exe = "llama-server.exe" if sys.platform == "win32" else "llama-server"
        archive = self.tmp / "src.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            data = b"#!/bin/sh\necho version: test\n"
            info = tarfile.TarInfo(f"build/bin/{exe}")
            info.size = len(data)
            info.mode = 0o755
            tf.addfile(info, io.BytesIO(data))
        rel = _release(names=[f"llama-b1-bin-x{i}.tar.gz" for i in range(5)] + ["llama-b1-bin-macos-arm64.tar.gz"])

        def fake_download(url, dest, **_kw):
            dest.write_bytes(archive.read_bytes())
            return dest

        with patch("magent.core.llama_install.download", side_effect=fake_download):
            server = llama_install.install("macos-metal", self.tmp / "llama", releases=[rel], say=lambda m: None)
            self.assertEqual(server.name, exe)
            self.assertTrue(server.is_file())
            again = llama_install.install("macos-metal", self.tmp / "llama", releases=[rel], say=lambda m: None)
            self.assertEqual(again, server)


class _Files(BaseHTTPRequestHandler):
    payload = b"0123456789" * 1000

    def log_message(self, *_a) -> None:
        pass

    def do_GET(self) -> None:
        data = self.payload
        rng = self.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            self.send_response(206)
            data = data[start:]
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), _Files)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}/f"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.shutdown()

    def test_resume_and_checksum(self) -> None:
        sha = hashlib.sha256(_Files.payload).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "m.gguf"
            dest.with_name("m.gguf.part").write_bytes(_Files.payload[:4000])
            download(self.url, dest, sha256=sha)
            self.assertEqual(dest.read_bytes(), _Files.payload)
            self.assertFalse(dest.with_name("m.gguf.part").exists())

    def test_checksum_mismatch_deletes_part(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "m.gguf"
            with self.assertRaises(DownloadError):
                download(self.url, dest, sha256="0" * 64)
            self.assertFalse(dest.exists())
            self.assertFalse(dest.with_name("m.gguf.part").exists())


class RecommendTests(unittest.TestCase):
    def test_by_memory(self) -> None:
        self.assertEqual(model_recommend.recommend(_hw(ram_gib=8)).key, "3b")
        self.assertEqual(model_recommend.recommend(_hw(ram_gib=16)).key, "7b")
        self.assertEqual(model_recommend.recommend(_hw(ram_gib=32)).key, "30b")
        apple = Gpu("Apple GPU", 0, "apple")
        self.assertEqual(model_recommend.recommend(_hw("macos", "arm64", 16, [apple])).key, "7b")
        self.assertEqual(model_recommend.recommend(_hw("macos", "arm64", 36, [apple])).key, "30b")

    def test_args_leave_gpu_split_to_llama(self) -> None:
        args = model_recommend.llama_args(_hw(ram_gib=64), model_recommend.by_key("30b"))
        self.assertIn("-c 65536", args)
        self.assertNotIn("-ngl", args)
        self.assertNotIn("--n-cpu-moe", args)
        self.assertIn("-c 16384", model_recommend.llama_args(_hw(ram_gib=8), model_recommend.by_key("3b")))

    def test_catalog_urls(self) -> None:
        for m in model_recommend.CATALOG:
            self.assertTrue(m.url.startswith("https://huggingface.co/"))
            self.assertTrue(m.filename.endswith(".gguf"))


class HardwareTests(unittest.TestCase):
    def test_nvidia_smi(self) -> None:
        gpus = parse_nvidia_smi("NVIDIA GeForce RTX 4090, 24564\nbad line\n")
        self.assertEqual(gpus, [Gpu("NVIDIA GeForce RTX 4090", 24564, "nvidia")])

    def test_probe_runs(self) -> None:
        from magent.platform.hardware import probe

        hw = probe()
        self.assertGreater(hw.cpu_cores, 0)
        self.assertIn(hw.os, ("windows", "macos", "linux"))


class CliTests(unittest.TestCase):
    def test_doctor_json(self) -> None:
        env = dict(os.environ, MAGENT_CONFIG_FILE=str(Path(tempfile.gettempdir()) / "magent-none.toml"))
        out = subprocess.run(
            [sys.executable, "-m", "magent", "doctor", "--json"], cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=120,
        )
        data = json.loads(out.stdout)
        self.assertIn("checks", data)
        self.assertTrue(any(c["name"] == "config.toml" for c in data["checks"]))

    def test_setup_help(self) -> None:
        out = subprocess.run(
            [sys.executable, "-m", "magent", "setup", "--help"], cwd=ROOT, capture_output=True, text=True,
            timeout=60,
        )
        self.assertEqual(out.returncode, 0)
        self.assertIn("--model", out.stdout)


if __name__ == "__main__":
    unittest.main()
