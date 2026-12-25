from magent.tools.patch_apply import apply_unified_patch_to_text


def test_apply_simple_hunk():
    original = "alpha\nbeta\ngamma\n"
    patch = """@@ -1,3 +1,3 @@
 alpha
-beta
+beta2
 gamma"""
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert err is None
    assert new_text == "alpha\nbeta2\ngamma\n"


def test_apply_fails_on_mismatch():
    original = "one\ntwo\n"
    patch = """@@ -1,2 +1,2 @@
 one
-nope
+two"""
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert new_text is None
    assert err


def test_apply_no_hunks():
    new_text, err = apply_unified_patch_to_text("x\n", "no hunks here")
    assert new_text is None
    assert "hunk" in (err or "").lower()


def test_fuzzy_blank_context_line():
    """Context lines align with disk (strict anchor — no blind remove-only hunks)."""
    original = "/* indicator */\n.accordion-content {\n  max-height: 0;\n  overflow: hidden;\n}\n"
    patch = (
        "@@ -1,4 +1,4 @@\n"
        " /* indicator */\n"
        " .accordion-content {\n"
        "-  max-height: 0;\n"
        "+  max-height: 1px;\n"
        "   overflow: hidden;\n"
        " }\n"
    )
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert err is None
    assert "max-height: 1px" in (new_text or "")


def test_tabs_and_spaces_context():
    original = ".x {\n\tcolor: red;\n}\n"
    patch = """@@ -1,2 +1,2 @@
 .x {
-    color: red;
+    color: blue;
 }"""
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert err is None
    assert "color: blue" in (new_text or "")


def test_remove_anchor_when_context_wrong():
    original = "a\nb\ntarget-old\nb\nc\n"
    patch = """@@ -99,1 +99,1 @@
 wrong-context
-target-old
+target-new
 also-wrong"""
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert new_text is None
    assert err


def test_remove_line_no_css_shorthand_mismatch():
    original = ".x {\n    background: red;\n}\n"
    patch = """@@ -1,2 +1,2 @@
 .x {
-    background-color: red;
+    background-color: blue;
 }"""
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert new_text is None
    assert err


def test_extra_blank_line_before_selector():
    """@@ line off by one blank (common when models omit an empty line)."""
    original = (
        "  transform: translateY(-3px);\n"
        "  box-shadow: 0 4px 8px rgba(0, 0, 0, 0.1);\n"
        "}\n"
        "\n"
        ".metric-card h4 {\n"
        "  font-size: 0.9rem;\n"
        "  color: var(--gray-color);\n"
        "  margin-bottom: 5px;\n"
        "}\n"
    )
    patch = (
        "@@ -5,5 +5,5 @@\n"
        " .metric-card h4 {\n"
        "   font-size: 0.9rem;\n"
        "-  color: var(--gray-color);\n"
        "+  color: var(--text-primary);\n"
        "   margin-bottom: 5px;\n"
        " }\n"
    )
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert err is None, err
    assert "var(--text-primary)" in (new_text or "")
    assert "var(--gray-color)" not in (new_text or "")


def test_ambiguous_identical_blocks():
    original = ".dup {\n  color: red;\n}\n\n.top {\n  margin: 0;\n}\n\n.dup {\n  color: red;\n}\n"
    patch = """@@ -10,2 +10,2 @@
 .dup {
-  color: red;
+  color: blue;
 }"""
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert new_text is None
    assert err and "ambiguous patch" in err.lower()


def test_read_window_breaks_identical_blocks():
    original = ".dup {\n  color: red;\n}\n\n.top {\n  margin: 0;\n}\n\n.dup {\n  color: red;\n}\n"
    patch = """@@ -10,2 +10,2 @@
 .dup {
-  color: red;
+  color: blue;
 }"""
    new_text, err = apply_unified_patch_to_text(original, patch, read_window=(7, 9))
    assert err is None, err
    assert new_text
    assert new_text.count("color: red") == 1
    assert "color: blue" in new_text


def test_remove_lines_disambiguate_duplicate_context():
    original = (
        ".card {\n  color: var(--a);\n}\n"
        ".card {\n  color: var(--b);\n}\n"
    )
    patch = """@@ -5,2 +5,2 @@
 .card {
-  color: var(--b);
+  color: var(--c);
 }"""
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert err is None, err
    assert "var(--c)" in (new_text or "")
    assert "var(--b)" not in (new_text or "")
    assert "var(--a)" in (new_text or "")


def test_apply_wrong_line_number_but_matching_context():
    original = "line1\nalpha\nbeta\ngamma\n"
    patch = """--- a/x
+++ b/x
@@ -99,2 +99,3 @@
 alpha
-beta
+beta2
 gamma"""
    new_text, err = apply_unified_patch_to_text(original, patch)
    assert err is None
    assert "beta2" in (new_text or "")