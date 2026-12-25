from magent.core.verify_loop_guard import (
    assistant_claims_done,
    should_finish_after_verify_tools,
    verify_batch_all_ok,
)


def test_assistant_claims_done():
    assert assistant_claims_done("I've successfully completed the task.")
    assert assistant_claims_done("I've successfully fixed the gradient reorder stack.")
    assert assistant_claims_done("Here's my complete solution:")
    assert not assistant_claims_done("Let me read the file next.")


def test_stop_redundant_verify_loop():
    from magent.core.verify_loop_guard import should_stop_redundant_verify_loop

    names = ["verify_runtime"]
    results = [{"success": True, "passed": True, "skipped_redundant": True}]
    assert should_stop_redundant_verify_loop(names, results, successful_edits=1)
    assert not should_stop_redundant_verify_loop(
        ["verify_runtime"], [{"success": True, "passed": True}], successful_edits=1
    )


def test_redundant_probe_before_any_edit_does_not_end_turn():
    """A repeated diagnostic probe before any edit is not verification of a fix."""
    from magent.core.verify_loop_guard import (
        redundant_runtime_verify_result,
        should_stop_redundant_verify_loop,
    )

    result = redundant_runtime_verify_result(0)
    assert result["skipped_redundant"]
    assert "passed" not in result
    assert "no file has been edited" in result["message"]
    assert not should_stop_redundant_verify_loop(
        ["verify_runtime"], [result], successful_edits=0
    )


def test_redundant_verify_after_edit_keeps_passed_result():
    from magent.core.verify_loop_guard import redundant_runtime_verify_result

    result = redundant_runtime_verify_result(2)
    assert result["passed"] is True
    assert result["skipped_redundant"]


def test_finish_when_done_and_smoke_green():
    names = ["run_web_smoke"]
    results = [{"success": True, "passed": True}]
    assert verify_batch_all_ok(names, results)
    assert should_finish_after_verify_tools(
        enabled=True,
        assistant_text="Task is complete.",
        tool_names=names,
        tool_results=results,
        successful_edits=2,
        smoke_passed_since_edit=True,
        syntax_ok_since_edit=False,
        runtime_passed_since_edit=False,
        verify_only_steps_since_edit=1,
        max_verify_only_steps=4,
    )


def test_finish_when_verify_cap_without_done_phrase():
    names = ["validate_syntax"]
    results = [{"success": True, "valid": True, "path": "styles.css"}]
    assert should_finish_after_verify_tools(
        enabled=True,
        assistant_text="Checking syntax again.",
        tool_names=names,
        tool_results=results,
        successful_edits=1,
        smoke_passed_since_edit=True,
        syntax_ok_since_edit=False,
        runtime_passed_since_edit=False,
        verify_only_steps_since_edit=4,
        max_verify_only_steps=4,
    )


def test_no_finish_without_smoke_pass():
    names = ["validate_syntax"]
    results = [{"success": True, "valid": True}]
    assert not should_finish_after_verify_tools(
        enabled=True,
        assistant_text="Done.",
        tool_names=names,
        tool_results=results,
        successful_edits=1,
        smoke_passed_since_edit=False,
        syntax_ok_since_edit=False,
        runtime_passed_since_edit=False,
        verify_only_steps_since_edit=1,
        max_verify_only_steps=4,
    )


def test_finish_syntax_only_no_smoke():
    names = ["validate_syntax"]
    results = [{"success": True, "valid": True, "path": "styles.css"}]
    assert should_finish_after_verify_tools(
        enabled=True,
        assistant_text="Done.",
        tool_names=names,
        tool_results=results,
        successful_edits=1,
        smoke_passed_since_edit=False,
        syntax_ok_since_edit=True,
        runtime_passed_since_edit=False,
        verify_only_steps_since_edit=1,
        max_verify_only_steps=4,
    )


def test_finish_when_runtime_verify_green():
    names = ["verify_runtime"]
    results = [{"success": True, "passed": True}]
    assert verify_batch_all_ok(names, results)
    assert should_finish_after_verify_tools(
        enabled=True,
        assistant_text="Done.",
        tool_names=names,
        tool_results=results,
        successful_edits=1,
        smoke_passed_since_edit=False,
        syntax_ok_since_edit=False,
        runtime_passed_since_edit=True,
        verify_only_steps_since_edit=1,
        max_verify_only_steps=4,
    )


def test_runtime_verify_fail_not_ok():
    from magent.core.verify_loop_guard import verify_tool_result_ok

    assert not verify_tool_result_ok(
        "verify_runtime", {"success": True, "passed": False, "failures": ["x"]}
    )