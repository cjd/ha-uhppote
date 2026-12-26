"""Contract and static checks for the bundled Lovelace custom card."""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest

from _loader import load_modules

REPO_ROOT = Path(__file__).resolve().parent.parent
INTEGRATION_DIR = REPO_ROOT / "custom_components" / "uhppote"
CARD_JS = INTEGRATION_DIR / "frontend" / "uhppote-card.js"
WS_PY = INTEGRATION_DIR / "websocket_api.py"
MANIFEST_JSON = INTEGRATION_DIR / "manifest.json"

const, _, _ = load_modules()


def _check_js_balance(source: str) -> None:
    """Verify balanced delimiters, quotes, template literals, and comments in JS."""
    pairs = {"{": "}", "[": "]", "(": ")"}
    closers = set(pairs.values())
    stack: list[tuple[str, int]] = []
    # Track active template literal interpolation depths so `}` closes `${...}`.
    template_expr_stack: list[int] = []

    i = 0
    n = len(source)
    state = "code"  # code | line_comment | block_comment | s_quote | d_quote | template | regex
    in_regex_class = False
    last_sig = ""

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if state == "line_comment":
            if ch == "\n":
                state = "code"
            i += 1
            continue

        if state == "block_comment":
            if ch == "*" and nxt == "/":
                state = "code"
                i += 2
            else:
                i += 1
            continue

        if state == "s_quote":
            if ch == "\\":
                i += 2
            elif ch == "'":
                state = "code"
                last_sig = "'"
                i += 1
            elif ch == "\n":
                raise AssertionError(f"Unclosed single quote at offset {i}")
            else:
                i += 1
            continue

        if state == "d_quote":
            if ch == "\\":
                i += 2
            elif ch == '"':
                state = "code"
                last_sig = '"'
                i += 1
            elif ch == "\n":
                raise AssertionError(f"Unclosed double quote at offset {i}")
            else:
                i += 1
            continue

        if state == "regex":
            if ch == "\\":
                i += 2
            elif ch == "[":
                in_regex_class = True
                i += 1
            elif ch == "]":
                in_regex_class = False
                i += 1
            elif ch == "/" and not in_regex_class:
                state = "code"
                last_sig = "/"
                i += 1
                while i < n and source[i].isalpha():
                    i += 1
            elif ch == "\n":
                raise AssertionError(f"Unclosed regex literal at offset {i}")
            else:
                i += 1
            continue

        if state == "template":
            if ch == "\\":
                i += 2
            elif ch == "`":
                state = "code"
                last_sig = "`"
                i += 1
            elif ch == "$" and nxt == "{":
                template_expr_stack.append(len(stack))
                stack.append(("{", i))
                state = "code"
                last_sig = "{"
                i += 2
            else:
                i += 1
            continue

        # state == "code"
        if ch == "/" and nxt == "/":
            state = "line_comment"
            i += 2
        elif ch == "/" and nxt == "*":
            state = "block_comment"
            i += 2
        elif ch == "/" and last_sig in ("", "(", "[", "{", ",", ";", ":", "=", "!", "&", "|", "?", "+", "-", "*", "%", "<", ">", "~", "^"):
            state = "regex"
            in_regex_class = False
            i += 1
        elif ch == "'":
            state = "s_quote"
            i += 1
        elif ch == '"':
            state = "d_quote"
            i += 1
        elif ch == "`":
            state = "template"
            i += 1
        elif ch in pairs:
            stack.append((ch, i))
            last_sig = ch
            i += 1
        elif ch in closers:
            if not stack:
                raise AssertionError(f"Unmatched closing {ch!r} at offset {i}")
            opener, pos = stack.pop()
            if pairs[opener] != ch:
                raise AssertionError(
                    f"Mismatched {opener!r} (offset {pos}) with {ch!r} (offset {i})"
                )
            if (
                ch == "}"
                and template_expr_stack
                and len(stack) == template_expr_stack[-1]
            ):
                template_expr_stack.pop()
                state = "template"
                last_sig = "}"
            else:
                last_sig = ch
            i += 1
        else:
            if not ch.isspace():
                last_sig = ch
            i += 1

    if state != "code":
        raise AssertionError(f"Unterminated JS lexer state at EOF: {state}")
    if stack:
        raise AssertionError(f"Unclosed delimiters at EOF: {stack}")


class TestFrontendContract(unittest.TestCase):
    def test_manifest_dependencies_and_version(self) -> None:
        manifest = json.loads(MANIFEST_JSON.read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], const.INTEGRATION_VERSION)
        self.assertTrue(manifest["config_flow"])
        for dep in ("frontend", "http", "websocket_api"):
            self.assertIn(dep, manifest["dependencies"])

    def test_card_js_structure_and_balance(self) -> None:
        self.assertTrue(CARD_JS.is_file(), f"Missing {CARD_JS}")
        js = CARD_JS.read_text(encoding="utf-8")
        self.assertGreater(len(js), 1000)
        self.assertIn("uhppote-door-card", js)
        self.assertIn("uhppote-door-card-editor", js)
        self.assertIn("window.customCards", js)
        self.assertNotRegex(js, r"\bon(?:click|change|input|submit)\s*=")
        _check_js_balance(js)

    def test_js_ws_commands_match_python_handlers(self) -> None:
        js = CARD_JS.read_text(encoding="utf-8")
        ws_py = WS_PY.read_text(encoding="utf-8")

        js_cmds = set(re.findall(r'type:\s*"(uhppote/[a-z0-9_]+)"', js))
        py_cmds = set(re.findall(r'"type":\s*"(uhppote/[a-z0-9_]+)"', ws_py))

        self.assertGreaterEqual(len(py_cmds), 16)
        self.assertTrue(js_cmds, "No WS commands detected in uhppote-card.js")
        missing_in_py = js_cmds - py_cmds
        self.assertEqual(
            missing_in_py,
            set(),
            f"JS calls unregistered WS commands: {sorted(missing_in_py)}",
        )


if __name__ == "__main__":
    unittest.main()
