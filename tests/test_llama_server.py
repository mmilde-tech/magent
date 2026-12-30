import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent import config
from magent.core import coder_model_catalog, llama_server


class LlamaPortParseTests(unittest.TestCase):
    def test_port_from_host(self) -> None:
        self.assertEqual(llama_server._port_from_host("http://127.0.0.1:8080"), 8080)
        self.assertEqual(llama_server._port_from_host("127.0.0.1:8081"), 8081)


class LlamaServerStartTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.exe = root / "llama-server.exe"
        self.model = root / "Qwen3-Coder-30B-A3B-Instruct-Q4_K_S.gguf"
        self.exe.write_bytes(b"")
        self.model.write_bytes(b"")
        self.patches = [
            patch.object(config, "LLAMA_SERVER_ENABLED", True),
            patch.object(config, "LLAMA_SERVER_EXE", str(self.exe)),
            patch.object(config, "LLAMA_MODEL_PATH", str(self.model)),
            patch.object(config, "LLAMA_SERVER_ARGS", "--jinja -c 8192"),
            patch.object(config, "LLAMA_START_TIMEOUT_SEC", 5),
            patch.object(config, "LM_STUDIO_HOST", "http://127.0.0.1:8080"),
            patch.object(config, "VISION_LLAMA_ENABLED", False),
            patch.object(config, "AGENT_STATE_DIR", root),
            patch.object(coder_model_catalog, "ACTIVE_FILE", root / "active_coder_model.json"),
            patch.object(llama_server, "_runtime_coder_model", ""),
            patch.object(llama_server, "LOG_PATH", root / "llama-server.log"),
            patch.object(llama_server, "_kill_with_parent"),
            patch.object(llama_server, "_server_help", return_value=""),
            patch.object(llama_server.atexit, "register"),
            patch.object(llama_server.time, "sleep"),
        ]
        for p in self.patches:
            p.start()
        llama_server._proc = None

    def tearDown(self) -> None:
        for p in reversed(self.patches):
            p.stop()
        llama_server._proc = None
        self.tmp.cleanup()

    def test_disabled_does_nothing(self) -> None:
        with patch.object(config, "LLAMA_SERVER_ENABLED", False), patch(
            "subprocess.Popen"
        ) as popen:
            self.assertIsNone(llama_server.ensure_running(lambda _m: None))
        popen.assert_not_called()

    def test_already_running_is_reused(self) -> None:
        with patch.object(llama_server, "_health_status", return_value=200), patch(
            "subprocess.Popen"
        ) as popen:
            self.assertIsNone(llama_server.ensure_running(lambda _m: None))
        popen.assert_not_called()

    def test_missing_model_reports_error(self) -> None:
        self.model.unlink()
        with patch.object(llama_server, "_health_status", return_value=None):
            err = llama_server.ensure_running(lambda _m: None)
        self.assertIn("MAGENT_LLAMA_MODEL", err or "")

    def test_starts_server_and_waits_until_ready(self) -> None:
        proc = MagicMock()
        proc.poll.return_value = None

        def health_for(host: str | None = None) -> int | None:
            _ = host
            health_for.n = getattr(health_for, "n", 0) + 1
            if health_for.n <= 3:
                return None
            if health_for.n == 4:
                return 503
            return 200

        with patch.object(llama_server, "_health_status", side_effect=health_for), patch(
            "subprocess.Popen", return_value=proc
        ) as popen:
            self.assertIsNone(llama_server.ensure_running(lambda _m: None))
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[0], str(self.exe))
        self.assertIn(str(self.model), cmd)
        self.assertEqual(cmd[cmd.index("--alias") + 1], "qwen3-coder-30b-a3b-instruct-q4_k_s")
        self.assertEqual(cmd[cmd.index("--port") + 1], "8080")
        self.assertIn("--jinja", cmd)

    def test_recover_reuses_when_already_online(self) -> None:
        with patch.object(llama_server, "_health_status", return_value=200), patch(
            "subprocess.Popen"
        ) as popen:
            self.assertIsNone(llama_server.recover_all_running(lambda _m: None))
        popen.assert_not_called()

    def test_recover_restarts_when_child_alive_but_offline(self) -> None:
        proc = MagicMock()
        proc.poll.return_value = None
        llama_server._proc = proc

        def health_for(host: str | None = None) -> int | None:
            _ = host
            health_for.n = getattr(health_for, "n", 0) + 1
            if health_for.n < 6:
                return None
            if health_for.n == 6:
                return 503
            return 200

        new_proc = MagicMock()
        new_proc.poll.return_value = None
        with patch.object(llama_server, "_health_status", side_effect=health_for), patch(
            "subprocess.Popen", return_value=new_proc
        ) as popen, patch.object(llama_server, "stop") as stop:
            self.assertIsNone(llama_server.recover_all_running(lambda _m: None))
        stop.assert_called_once()
        popen.assert_called_once()

    def test_server_crash_returns_log_tail(self) -> None:
        proc = MagicMock()
        proc.poll.return_value = 1

        def fake_popen(cmd, stdout, **_kw):
            stdout.write("error: out of memory\n")
            return proc

        with patch.object(llama_server, "_health_status", return_value=None), patch(
            "subprocess.Popen", side_effect=fake_popen
        ):
            err = llama_server.ensure_running(lambda _m: None)
        self.assertIn("out of memory", err or "")

    def _crash_then(self, log_lines: list[str], ready_after: int | None):
        """Popen fakes: the first ``len(log_lines)`` starts crash with that log text; then one comes up."""
        starts: list[list[str]] = []
        ready = {"on": False}

        def fake_popen(cmd, stdout, **_kw):
            starts.append(cmd)
            proc = MagicMock()
            if len(starts) <= len(log_lines):
                stdout.write(log_lines[len(starts) - 1] + "\n")
                proc.poll.return_value = 1
            else:
                proc.poll.return_value = None
                ready["on"] = True
            return proc

        def health(host: str | None = None) -> int | None:
            _ = host
            return 200 if ready["on"] else None

        return starts, fake_popen, health

    def test_oom_retries_with_half_context(self) -> None:
        notes: list[str] = []
        starts, fake_popen, health = self._crash_then(["ggml_backend_cuda_buffer_type_alloc_buffer: failed to allocate"], 1)
        with (
            patch.object(config, "LLAMA_SERVER_ARGS", "--jinja -c 32768 -fa auto"),
            patch.object(llama_server, "_health_status", side_effect=health),
            patch("subprocess.Popen", side_effect=fake_popen),
        ):
            self.assertIsNone(llama_server.ensure_running(notes.append))
            self.assertEqual(config.LLAMA_SERVER_ARGS, "--jinja -c 16384 -fa auto")
        self.assertEqual(len(starts), 2)
        self.assertEqual(starts[1][starts[1].index("-c") + 1], "16384")
        self.assertTrue(any("retrying with 16,384" in n for n in notes))

    def test_oom_ladder_stops_after_max_retries(self) -> None:
        oom = "CUDA error: out of memory"
        starts, fake_popen, health = self._crash_then([oom, oom, oom, oom], None)
        with (
            patch.object(config, "LLAMA_SERVER_ARGS", "--jinja -c 65536"),
            patch.object(llama_server, "_health_status", side_effect=health),
            patch("subprocess.Popen", side_effect=fake_popen),
        ):
            err = llama_server.ensure_running(lambda _m: None)
        self.assertEqual(len(starts), 3)  # first try + 2 retries (65536 → 32768 → 16384)
        self.assertIn("stopped while loading", err or "")

    def test_other_crash_is_not_retried(self) -> None:
        starts, fake_popen, health = self._crash_then(["error: unknown model architecture"], None)
        with (
            patch.object(config, "LLAMA_SERVER_ARGS", "--jinja -c 32768"),
            patch.object(llama_server, "_health_status", side_effect=health),
            patch("subprocess.Popen", side_effect=fake_popen),
        ):
            err = llama_server.ensure_running(lambda _m: None)
        self.assertEqual(len(starts), 1)
        self.assertIn("unknown model architecture", err or "")


class LlamaOomLadderTests(unittest.TestCase):
    def test_pure_helpers(self) -> None:
        from magent.core import llama_oom

        self.assertTrue(llama_oom.is_oom_log("vk::Device::allocateMemory: ErrorOutOfDeviceMemory"))
        self.assertTrue(llama_oom.is_oom_log("llama_init_from_model: failed to initialize the context"))
        self.assertFalse(llama_oom.is_oom_log("main: server is listening on http://127.0.0.1:8080"))
        self.assertEqual(llama_oom.next_ctx(49152), 24576)
        self.assertEqual(llama_oom.next_ctx(12000), 8192)
        self.assertIsNone(llama_oom.next_ctx(8192))
        self.assertEqual(llama_oom.next_ctx(None), llama_oom.FIRST_STEP_WITHOUT_CTX)
        self.assertEqual(llama_oom.with_ctx("--jinja --ctx-size=65536 -fa auto", 32768), "--jinja --ctx-size=32768 -fa auto")
        self.assertEqual(llama_oom.with_ctx("--jinja", 32768), "--jinja -c 32768")
        # -cb / -cms are other flags, not the context size.
        self.assertEqual(llama_oom.with_ctx("-cb -cms 2048", 16384), "-cb -cms 2048 -c 16384")
        self.assertEqual(llama_oom.ctx_from_args("--jinja -c 49152"), 49152)


class PromptCacheArgsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.exe = Path(self.tmp.name) / "llama-server.exe"
        self.exe.write_bytes(b"")
        llama_server._help_cache.clear()

    def tearDown(self) -> None:
        llama_server._help_cache.clear()
        self.tmp.cleanup()

    def _help(self, text: str):
        return patch.object(llama_server, "_server_help", return_value=text)

    @patch.object(config, "LLAMA_CHECKPOINT_MIN_STEP", 2048)
    def test_added_when_supported(self) -> None:
        with self._help("-cms, --checkpoint-min-step N  minimum spacing"):
            self.assertEqual(
                llama_server.prompt_cache_args(self.exe, "--jinja -c 8192"),
                ["--checkpoint-min-step", "2048"],
            )

    @patch.object(config, "LLAMA_CHECKPOINT_MIN_STEP", 2048)
    def test_not_added_for_older_builds(self) -> None:
        with self._help("--ctx-checkpoints N"):
            self.assertEqual(llama_server.prompt_cache_args(self.exe, "--jinja"), [])

    @patch.object(config, "LLAMA_CHECKPOINT_MIN_STEP", 2048)
    def test_user_setting_wins(self) -> None:
        with self._help("--checkpoint-min-step N"):
            self.assertEqual(llama_server.prompt_cache_args(self.exe, "--jinja -cms 512"), [])
            self.assertEqual(
                llama_server.prompt_cache_args(self.exe, "--checkpoint-min-step 0 -c 4096"), []
            )

    @patch.object(config, "LLAMA_CHECKPOINT_MIN_STEP", 0)
    def test_off(self) -> None:
        with self._help("--checkpoint-min-step N"):
            self.assertEqual(llama_server.prompt_cache_args(self.exe, "--jinja"), [])

    def test_help_failure_is_empty(self) -> None:
        with patch.object(llama_server.subprocess, "run", side_effect=OSError("bad exe")):
            self.assertEqual(llama_server._server_help(self.exe), "")


if __name__ == "__main__":
    unittest.main()
