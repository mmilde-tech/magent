# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from magent.core import coder_model_catalog as cat


class CoderModelCatalogTests(unittest.TestCase):
    def test_entry_id_from_stem(self) -> None:
        e = cat.CoderModelEntry.from_path(Path("Qwen3-Coder-Q4_K_S.gguf"))
        self.assertEqual(e.id, "qwen3-coder-q4_k_s")

    def test_catalog_from_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gguf = root / "alpha.gguf"
            gguf.write_bytes(b"x")
            catalog_path = root / "coder_models.json"
            catalog_path.write_text(
                json.dumps({"paths": [str(gguf)]}), encoding="utf-8"
            )
            with patch.object(cat, "CATALOG_FILE", catalog_path):
                with patch.object(cat.config, "LLAMA_MODEL_PATH", ""), patch.dict(
                    os.environ, {"MAGENT_CODER_MODELS": ""}
                ):
                    entries = cat.catalog_entries()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].id, "alpha")