import hashlib
import os
import tempfile
import unittest
from pathlib import Path

import installed_project  # noqa: F401  puts the vendored factory/lib on sys.path
import state_hash


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CodeHashTest(unittest.TestCase):
    def test_is_sha256_over_sha256sum_lines_sorted_bytewise(self):
        files = {"lib/x.py": b"1", "bin/job": b"2", "Z.md": b"3"}
        lines = f"{sha(b'3')}  Z.md\n{sha(b'2')}  bin/job\n{sha(b'1')}  lib/x.py\n"
        self.assertEqual(state_hash.code_hash(files), sha(lines.encode()))

    def test_ignores_jobs_and_insertion_order(self):
        base = {"a": b"1", "b": b"2"}
        self.assertEqual(state_hash.code_hash(base), state_hash.code_hash({"b": b"2", "a": b"1"}))
        self.assertEqual(state_hash.code_hash(base), state_hash.code_hash({**base, "jobs/001/job.json": b"{}"}))
        self.assertNotEqual(state_hash.code_hash(base), state_hash.code_hash({**base, "jobsx": b""}))

    def test_changes_with_any_path_or_content(self):
        base = state_hash.code_hash({"a": b"1", "b": b"2"})
        for other in ({"a": b"1", "b": b"3"}, {"a": b"1", "c": b"2"}, {"a": b"1"},
                      {"a": b"1", "b": b"2", "c": b""}):
            self.assertNotEqual(state_hash.code_hash(other), base, other)

    def test_refuses_newline_and_nul_in_paths(self):
        for bad in ("a\nb", "a\0b"):
            with self.assertRaises(ValueError):
                state_hash.code_hash({bad: b""})

    def test_non_ascii_paths_hash_as_utf8(self):
        lines = f"{sha(b'x')}  café.md\n".encode()
        self.assertEqual(state_hash.code_hash({"café.md": b"x"}), sha(lines))


class CodeTreeTest(unittest.TestCase):
    def test_takes_what_publish_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory = Path(tmp) / "factory"
            for rel, data in (("bin/job", b"j"), ("config.json", b"{}"), ("jobs/001/job.json", b"{}"),
                              ("lib/__pycache__/x.pyc", b"c"), ("bin/.lock", b""), ("x.lock", b""),
                              ("big.bin", b"x" * (state_hash.MAX_BYTES + 1)),
                              ("edge.bin", b"x" * state_hash.MAX_BYTES)):
                (factory / rel).parent.mkdir(parents=True, exist_ok=True)
                (factory / rel).write_bytes(data)
            os.symlink(factory / "config.json", factory / "link.json")
            tree = state_hash.code_tree(factory)
        self.assertEqual(sorted(tree), ["bin/job", "config.json", "edge.bin"])
        self.assertEqual(tree["bin/job"], b"j")


class PinnedHashTest(unittest.TestCase):
    def test_reads_the_pin_from_a_workflow(self):
        pin = "ab" * 32
        self.assertEqual(state_hash.pinned_hash(f"        env:\n          FACTORY_CODE_SHA256: {pin}\n"), pin)
        self.assertIsNone(state_hash.pinned_hash("name: factory-runner\n"))


if __name__ == "__main__":
    unittest.main()
