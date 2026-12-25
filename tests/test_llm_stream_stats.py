from __future__ import annotations

import unittest

from magent.core.llm_stream_stats import (
    SessionTokenTotals,
    StreamProgress,
    apply_prompt_progress,
    apply_server_timings,
    apply_usage,
    format_token_count,
    progress_status_suffix,
    prompt_progress_hint,
)


class LlmStreamStatsTests(unittest.TestCase):
    def test_format_token_count(self) -> None:
        self.assertEqual(format_token_count(42), "42")
        self.assertEqual(format_token_count(2400), "2.4k")
        self.assertEqual(format_token_count(15_000), "15.0k")
        self.assertEqual(format_token_count(2_876_000), "2.88M")
        self.assertEqual(format_token_count(20_000), "20.0k")

    def test_progress_suffix_with_usage(self) -> None:
        p = StreamProgress(
            completion_tokens=120,
            elapsed_sec=6.0,
            tokens_per_sec=20.0,
        )
        s = progress_status_suffix(p)
        self.assertIn("120 out", s)
        self.assertIn("tok/s", s)
        self.assertTrue(s.startswith("6s"))
        self.assertEqual(progress_status_suffix(p, elapsed=False), "120 out · 20.0 tok/s")

    def test_session_totals_add(self) -> None:
        t = SessionTokenTotals()
        p = StreamProgress(prompt_tokens=100, completion_tokens=40)
        t.add(p)
        self.assertEqual(t.prompt_in, 100)
        self.assertEqual(t.completion_out, 40)
        self.assertEqual(t.llm_calls, 1)

    def test_apply_usage_object(self) -> None:
        class U:
            prompt_tokens = 1000
            completion_tokens = 50
            total_tokens = 1050

        p = StreamProgress()
        apply_usage(p, U())
        self.assertEqual(p.prompt_tokens, 1000)
        self.assertEqual(p.completion_tokens, 50)

    def test_llama_prompt_progress_hint(self) -> None:
        p = StreamProgress()
        self.assertTrue(
            apply_prompt_progress(p, {"total": 6900, "cache": 0, "processed": 3105, "time_ms": 9000})
        )
        self.assertEqual(prompt_progress_hint(p), "Reading prompt 45% (3.1k/6.9k tok) · ~11s left")
        done = StreamProgress()
        apply_prompt_progress(done, {"total": 1000, "cache": 400, "processed": 1000, "time_ms": 100})
        self.assertEqual(
            prompt_progress_hint(done),
            "Reading prompt 100% (1.0k/1.0k tok, 400 cached) · model is thinking…",
        )
        self.assertFalse(apply_prompt_progress(StreamProgress(), None))

    def test_llama_timings_win_over_elapsed_speed(self) -> None:
        p = StreamProgress(elapsed_sec=30.0)
        apply_server_timings(
            p,
            {"prompt_n": 909, "prompt_per_second": 31.5, "predicted_n": 6, "predicted_per_second": 2.45},
        )
        apply_usage(p, {"prompt_tokens": 909, "completion_tokens": 6, "total_tokens": 915})
        self.assertAlmostEqual(p.tokens_per_sec or 0, 2.45)
        self.assertAlmostEqual(p.prompt_per_sec or 0, 31.5)
        self.assertEqual(p.completion_tokens, 6)

    def test_live_est_speed_matches_out_over_gen_time(self) -> None:
        p = StreamProgress(
            completion_est=100,
            elapsed_sec=50.0,
            first_token_sec=10.0,
            tokens_per_sec=3.7,
            server_timings=True,
        )
        self.assertAlmostEqual(p.speed_display() or 0, 100 / 40.0)


class StreamChatSpeedTests(unittest.TestCase):
    """Reasoning + tool-call-only streams must not report a deflated live tok/s."""

    def test_reasoning_then_tool_call_counts_all_output(self) -> None:
        from types import SimpleNamespace
        from unittest import mock

        from magent.core import llm_chat

        def chunk(reasoning=None, args=None):
            tcs = None
            if args is not None:
                tcs = [SimpleNamespace(index=0, id="c1", type="function",
                                       function=SimpleNamespace(name="write_file", arguments=args))]
            delta = SimpleNamespace(content=None, tool_calls=tcs,
                                    model_extra={"reasoning_content": reasoning} if reasoning else {})
            return SimpleNamespace(usage=None, model_extra={},
                                   choices=[SimpleNamespace(finish_reason=None, delta=delta)])

        chunks = [chunk(reasoning="x" * 400), chunk(args="y" * 400)]
        client = SimpleNamespace(chat=SimpleNamespace(
            completions=SimpleNamespace(create=lambda **kw: iter(chunks))))
        with mock.patch.object(llm_chat, "_llama_extras", return_value=False), \
                mock.patch.object(llm_chat, "LLM_STREAM_INCLUDE_USAGE", False):
            _msg, _err, progress = llm_chat.complete_chat(
                client, model="m", messages=[], tools=None, stream=True
            )
        self.assertIsNotNone(progress.first_token_sec)
        self.assertEqual(progress.completion_est, 200)


if __name__ == "__main__":
    unittest.main()