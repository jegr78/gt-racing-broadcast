#!/usr/bin/env python3
"""Playwright waits pass a function, never a bare expression."""
import ast
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
# Playwright's own test for a function body: an arrow, `function` or `async`.
FUNCTION = re.compile(r"\s*(async\s+)?(function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)")


def expression_waits(source, name="<source>"):
    """(line, text) of each wait_for_function call whose first argument is a string
    that is not a function. Playwright polls such an expression with eval, which a page
    without 'unsafe-eval' in its Content-Security-Policy refuses."""
    found = []
    for node in ast.walk(ast.parse(source, name)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "wait_for_function" and node.args):
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            text = first.value
        elif isinstance(first, ast.JoinedStr):
            text = "".join(v.value for v in first.values if isinstance(v, ast.Constant))
        else:
            continue
        if not FUNCTION.match(text):
            found.append((node.lineno, text[:80]))
    return found


def t_an_expression_is_found_and_a_function_is_not():
    assert expression_waits("page.wait_for_function('!busy')") == [(1, "!busy")]
    assert expression_waits("page.wait_for_function(f\"x === {n}\")") == [(1, "x === ")]
    for ok in ("'() => !busy'", "'id=>jobId===id'", "'async () => x'", "'function () { return x }'",
               "'(a, b) => a'", "predicate"):
        assert expression_waits(f"page.wait_for_function({ok})") == [], ok


def t_no_script_waits_on_an_expression():
    bad = []
    for path in sorted([*ROOT.glob("tools/**/*.py"), *ROOT.glob("tests/**/*.py")]):
        if "__pycache__" in path.parts or path.name == Path(__file__).name:
            continue
        for line, text in expression_waits(path.read_text(encoding="utf-8"), str(path)):
            bad.append(f"{path.relative_to(ROOT)}:{line}: {text!r}")
    assert not bad, "wait_for_function needs a function, e.g. '() => ...':\n" + "\n".join(bad)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
    sys.exit(0)
