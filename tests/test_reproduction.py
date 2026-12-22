"""The declaration in build.md's `## Reproduction`: what the builder may write there."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin/vendor/factory/factory/lib"))

import reproduction  # noqa: E402
from reproduction import Declaration  # noqa: E402


def build_md(*lines):
    return "\n".join(["STATUS: READY", "", "## Summary", "- fixed", "", "## Reproduction", *lines, "",
                      "## Validation", "Test: not/this/one.py", ""])


class ParseTest(unittest.TestCase):
    def refused(self, *lines):
        with self.assertRaises(reproduction.Invalid) as ctx:
            reproduction.parse(build_md(*lines))
        return str(ctx.exception)

    def test_reads_every_declaration_line_and_ignores_the_prose_after_them(self):
        declared = reproduction.parse(build_md(
            "Test: tests/a.py", "Test: tests/b.py", "Support: tests/data.json",
            "Fails with: AssertionError: 'a--b' != 'a-b'", "", "I ran it before the fix.", "Test: tests/c.py"))
        self.assertEqual(declared, Declaration(tests=("tests/a.py", "tests/b.py"), support=("tests/data.json",),
                                               fails_with="AssertionError: 'a--b' != 'a-b'"))

    def test_no_test_takes_a_reason(self):
        self.assertEqual(reproduction.parse(build_md("No test: the installer has no test runner")),
                         Declaration(no_test="the installer has no test runner"))

    def test_a_section_without_a_declaration_is_refused(self):
        for text in ("STATUS: READY\n", build_md(), build_md("I ran the test.", "Test: tests/a.py")):
            with self.assertRaisesRegex(reproduction.Invalid, "must start with `Test:`"):
                reproduction.parse(text)

    def test_each_mistake_names_its_line(self):
        self.assertIn("no `Test:` line", self.refused("Fails with: x"))
        self.assertIn("exactly one `Fails with:` line, not 0", self.refused("Test: tests/a.py"))
        self.assertIn("exactly one `Fails with:` line, not 2",
                      self.refused("Test: tests/a.py", "Fails with: x", "Fails with: y"))
        self.assertIn("`No test:` in build.md's `## Reproduction` is empty", self.refused("No test:"))
        self.assertIn("`Fails with:` in build.md's `## Reproduction` is empty",
                      self.refused("Test: tests/a.py", "Fails with:"))
        self.assertIn("must be the only declaration line", self.refused("No test: none", "Test: tests/a.py"))


if __name__ == "__main__":
    unittest.main()
