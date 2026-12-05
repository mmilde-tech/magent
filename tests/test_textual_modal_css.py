# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import re
import unittest
from pathlib import Path

from textual.css.parse import parse


def _extract(name: str, text: str) -> str:
    m = re.search(rf'{name} = """(.*?)"""', text, re.S)
    assert m, name
    return m.group(1)


class TextualModalCssTests(unittest.TestCase):
    def test_busy_prompt_css_parses(self) -> None:
        src = (
            Path(__file__).resolve().parent.parent / "interface" / "textual_app.py"
        ).read_text(encoding="utf-8")
        btn = _extract("_MODAL_ACTION_BTN", src)
        css = f"""
BusyPromptScreen {{
    align: center middle;
}}
#busy-prompt-buttons Button {{
    {btn}
}}
"""
        list(parse("", css, ("test", None, css)))


if __name__ == "__main__":
    unittest.main()