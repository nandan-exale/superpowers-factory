import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "plugin" / "tools"))

import factory_files as ff  # noqa: E402


class ManifestTest(unittest.TestCase):
    def test_every_listed_file_exists_in_vendor(self):
        for rel in ff.FILES:
            self.assertTrue((ff.VENDOR / rel).is_file(), rel)

    def test_every_vendored_lib_file_is_listed(self):
        lib = ff.VENDOR / "factory" / "lib"
        for path in sorted(lib.rglob("*.py")):
            self.assertIn(path.relative_to(ff.VENDOR).as_posix(), ff.FILES)

    def test_install_guide_lists_exactly_the_manifest_files(self):
        text = (ff.VENDOR / "INSTALL.md").read_text()
        step_one = text.split("## 1.", 1)[1].split("```bash", 1)[0]
        listed = step_one.split("```")[1].split()
        self.assertEqual(sorted(listed), sorted(ff.FILES))

    def test_install_skill_copies_every_listed_file(self):
        text = (REPO / "plugin/skills/factory-install/SKILL.md").read_text()
        for rel in ff.FILES:
            self.assertIn(rel, text)

    def test_vendor_hash_is_deterministic_and_content_sensitive(self):
        self.assertEqual(ff.vendor_hash(), ff.vendor_hash())
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "factory"
            shutil.copytree(ff.VENDOR, copy)
            self.assertEqual(ff.vendor_hash(copy), ff.vendor_hash())
            (copy / "factory/bin/job").write_text("changed\n")
            self.assertNotEqual(ff.vendor_hash(copy), ff.vendor_hash())

    def test_manifest_records_vendored_hashes(self):
        data = ff.manifest_data()
        self.assertEqual(data["vendor_hash"], ff.vendor_hash())
        self.assertEqual(set(data["files"]), set(ff.FILES))
        for rel in ff.FILES:
            want = hashlib.sha256((ff.VENDOR / rel).read_bytes()).hexdigest()
            self.assertEqual(data["files"][rel], want)

    def test_settings_core_ignores_only_the_network_domains(self):
        settings = json.loads((ff.VENDOR / ff.SETTINGS).read_text())
        core = ff.settings_core(settings)
        self.assertEqual(ff.manifest_data()["settings_core"], core)
        settings["sandbox"]["network"]["allowedDomains"].append("registry.npmjs.org")
        self.assertEqual(ff.settings_core(settings), core)
        settings["permissions"]["deny"].append("Bash(sudo *)")
        self.assertNotEqual(ff.settings_core(settings), core)

    def test_script_writes_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "factory").mkdir()
            res = subprocess.run([sys.executable, str(REPO / "plugin/tools/factory-manifest"), tmp],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            written = json.loads((Path(tmp) / "factory/manifest.json").read_text())
            self.assertEqual(written, ff.manifest_data())

    def test_script_refuses_without_factory_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run([sys.executable, str(REPO / "plugin/tools/factory-manifest"), tmp],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 1)
            self.assertIn("has no factory/ directory", res.stderr)


if __name__ == "__main__":
    unittest.main()
