# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from magent.tools.css_form_controls import lint_css_form_controls


def test_flags_padding_on_range() -> None:
    css = """
    .control-group input[type="range"] {
        width: 100%;
        padding: 12px;
        border: 2px solid #ccc;
    }
    """
    issues = lint_css_form_controls(css, "styles.css")
    assert any("padding" in i for i in issues)


def test_child_range_no_broad_warning() -> None:
    css = """
    .color-stop-item > .stop-slider {
        flex: 1;
        padding: 0;
    }
    """
    issues = lint_css_form_controls(css, "styles.css")
    assert not any("broad descendant" in i for i in issues)


def test_user_form_control_intent() -> None:
    from magent.core.intent_signals import user_form_control_repair_turn

    assert user_form_control_repair_turn("opacity slider broken, fix styles.css")
    assert not user_form_control_repair_turn("add a hero section to index.html")


def test_angle_id_ok() -> None:
    css = """
    #angle {
        width: 100%;
        padding: 0;
    }
    """
    issues = lint_css_form_controls(css, "styles.css")
    assert not any("padding" in i for i in issues)