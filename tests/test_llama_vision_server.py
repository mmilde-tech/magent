import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent import config
from magent.core import llama_server


class LlamaVisionServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.exe = root / "llama-server.exe"
        self.coder = root / "Qwen3-Coder.gguf"
        self.vlm = root / "Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"
        self.mmproj = root / "mmproj-model-f16.gguf"
        for p in (self.exe, self.coder, self.vlm, self.mmproj):
            p.write_bytes(b"")
        self.patches = [
            patch.object(config, "LLAMA_SERVER_ENABLED", True),
            patch.object(config, "LLAMA_SERVER_EXE", str(self.exe)),
            patch.object(config, "LLAMA_MODEL_PATH", str(self.coder)),
            patch.object(config, "LLAMA_SERVER_ARGS", "--jinja -c 8192"),
            patch.object(config, "LLAMA_START_TIMEOUT_SEC", 5),
            patch.object(config, "LM_STUDIO_HOST", "http://127.0.0.1:8080"),
            patch.object(config, "VISION_LLAMA_ENABLED", True),
            patch.object(config, "VISION_LLAMA_MODEL_PATH", str(self.vlm)),
            patch.object(config, "VISION_LLAMA_MMPROJ", str(self.mmproj)),
            patch.object(config, "VISION_LLAMA_ARGS", "--jinja -c 4096 -ngl 0"),
            patch.object(config, "VISION_LM_HOST", "http://127.0.0.1:8081"),
            patch.object(config, "VISION_MODEL_ID", "qwen2.5-vl-3b-instruct-q4_k_m"),
            patch.object(config, "AGENT_STATE_DIR", root),
            patch.object(llama_server, "LOG_PATH", root / "llama-server.log"),
            patch.object(llama_server, "VISION_LOG_PATH", root / "llama-vision-server.log"),
            patch.object(llama_server, "_kill_with_parent"),
            patch.object(llama_server, "_server_help", return_value=""),
            patch.object(llama_server.atexit, "register"),
            patch.object(llama_server.time, "sleep"),
        ]
        for p in self.patches:
            p.start()
        llama_server._proc = None
        llama_server._vision_proc = None

    def tearDown(self) -> None:
        for p in reversed(self.patches):
            p.stop()
        llama_server._proc = None
        llama_server._vision_proc = None
        self.tmp.cleanup()

    def _servers(self):
        """Popen stub: a started port is healthy until its process is stopped."""
        self.up: set[str] = set()

        def popen(cmd, **_kw):
            port = cmd[cmd.index("--port") + 1]
            self.up.add(port)
            proc = MagicMock()
            proc.poll.return_value = None
            proc.terminate.side_effect = lambda: self.up.discard(port)
            return proc

        return patch("subprocess.Popen", side_effect=popen), patch.object(
            llama_server,
            "_health_status",
            side_effect=lambda host: 200 if host.rsplit(":", 1)[1] in self.up else None,
        )

    def test_startup_loads_only_the_coder(self) -> None:
        popen, health = self._servers()
        with popen as started, health:
            self.assertIsNone(llama_server.ensure_all_running(lambda _m: None))
        self.assertEqual(started.call_count, 1)
        self.assertEqual(self.up, {"8080"})

    def test_vision_loads_for_the_job_and_unloads_after_it(self) -> None:
        popen, health = self._servers()
        with popen as started, health:
            llama_server.ensure_all_running(lambda _m: None)
            with self.assertRaises(ValueError), llama_server.vision_server() as err:
                self.assertIsNone(err)
                self.assertIn("8081", self.up)
                self.assertIn("--mmproj", started.call_args.args[0])
                with llama_server.vision_server():
                    pass
                self.assertIn("8081", self.up)  # still needed by the outer block
                raise ValueError
        self.assertEqual(self.up, {"8080"})
        self.assertIsNone(llama_server._vision_proc)

    def test_foreign_vision_server_is_left_running(self) -> None:
        popen, health = self._servers()
        with popen as started, health:
            self.up.add("8081")
            with llama_server.vision_server() as err:
                self.assertIsNone(err)
            self.assertEqual(started.call_count, 0)
        self.assertIn("8081", self.up)

    def test_vision_failure_keeps_the_coder(self) -> None:
        self.mmproj.unlink()
        popen, health = self._servers()
        with popen, health:
            llama_server.ensure_all_running(lambda _m: None)
            with llama_server.vision_server() as err:
                self.assertIn("mmproj not found", err)
        self.assertEqual(self.up, {"8080"})


if __name__ == "__main__":
    unittest.main()
