# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from core import kit_config


class KitConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_root = kit_config.KIT_ROOT
        self._saved_path = kit_config.KIT_CONFIG_PATH

    def tearDown(self) -> None:
        kit_config.KIT_ROOT = self._saved_root
        kit_config.KIT_CONFIG_PATH = self._saved_path

    def test_discover_parent_kit_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            magent = root / "magent"
            magent.mkdir()
            (root / kit_config.KIT_CONFIG_FILENAME).write_text("{}", encoding="utf-8")
            found = kit_config.discover_kit_root(magent)
            self.assertEqual(found, root.resolve())

    def test_apply_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            magent = root / "magent"
            magent.mkdir()
            llama_dir = root / "runtime" / "llama"
            llama_dir.mkdir(parents=True)
            coder_dir = root / "models" / "coder"
            coder_dir.mkdir(parents=True)
            exe = llama_dir / "llama-server.exe"
            exe.write_text("stub", encoding="utf-8")
            model = coder_dir / "Qwen3-Coder-test.gguf"
            model.write_text("stub", encoding="utf-8")
            cfg = {
                "version": 1,
                "llama_server": "runtime/llama/llama-server.exe",
                "coder_model": "models/coder",
            }
            (root / kit_config.KIT_CONFIG_FILENAME).write_text(
                json.dumps(cfg), encoding="utf-8"
            )
            keys = (
                "MAGENT_KIT_ROOT",
                "MAGENT_LLAMA_SERVER",
                "MAGENT_LLAMA_MODEL",
                "MAGENT_VISION_LLAMA_MODEL",
                "MAGENT_VISION_MMPROJ",
            )
            backup = {k: os.environ.get(k) for k in keys}
            try:
                for k in keys:
                    os.environ.pop(k, None)
                os.environ["MAGENT_KIT_ROOT"] = str(root)
                result = kit_config.apply_kit_environment(magent)
                self.assertEqual(result.kit_root, root.resolve())
                self.assertIn("MAGENT_LLAMA_SERVER", result.applied)
                self.assertIn("MAGENT_LLAMA_MODEL", result.applied)
                self.assertTrue(Path(os.environ["MAGENT_LLAMA_MODEL"]).is_file())
            finally:
                for k, v in backup.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

    def test_env_override_wins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            magent = root / "magent"
            magent.mkdir()
            (root / kit_config.KIT_CONFIG_FILENAME).write_text(
                json.dumps({"llama_server": "missing.exe"}), encoding="utf-8"
            )
            custom = str(root / "custom.exe")
            backup_srv = os.environ.get("MAGENT_LLAMA_SERVER")
            backup_root = os.environ.get("MAGENT_KIT_ROOT")
            try:
                os.environ["MAGENT_KIT_ROOT"] = str(root)
                os.environ["MAGENT_LLAMA_SERVER"] = custom
                result = kit_config.apply_kit_environment(magent)
                self.assertNotIn("MAGENT_LLAMA_SERVER", result.applied)
                self.assertEqual(os.environ.get("MAGENT_LLAMA_SERVER"), custom)
            finally:
                if backup_srv is None:
                    os.environ.pop("MAGENT_LLAMA_SERVER", None)
                else:
                    os.environ["MAGENT_LLAMA_SERVER"] = backup_srv
                if backup_root is None:
                    os.environ.pop("MAGENT_KIT_ROOT", None)
                else:
                    os.environ["MAGENT_KIT_ROOT"] = backup_root


if __name__ == "__main__":
    unittest.main()