from core.verify_loop_guard import (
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
    from core.verify_loop_guard import should_stop_redundant_verify_loop

    names = ["verify_runtime"]
    results = [{"success": True, "passed": True, "skipped_redundant": True}]
    assert should_stop_redundant_verify_loop(names, results)
    assert not should_stop_redundant_verify_loop(
        ["verify_runtime"], [{"success": True, "passed": True}]
    )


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
    from core.verify_loop_guard import verify_tool_result_ok

    assert not verify_tool_result_ok(
        "verify_runtime", {"success": True, "passed": False, "failures": ["x"]}
    )