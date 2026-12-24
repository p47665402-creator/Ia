import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CarnetAppTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        (self.root / "apps").mkdir()
        shutil.copytree(ROOT / "apps" / "carnet", self.root / "apps" / "carnet")

    def tearDown(self):
        self.temporary_directory.cleanup()

    def run_app(self, input_text, vm=False):
        command = [sys.executable, "-m", "ia"]
        if vm:
            command.append("--vm")
        command.append("apps/carnet/main.ia")
        environment = os.environ.copy()
        source_path = str(ROOT / "src")
        if environment.get("PYTHONPATH"):
            source_path += os.pathsep + environment["PYTHONPATH"]
        environment["PYTHONPATH"] = source_path
        return subprocess.run(
            command,
            cwd=self.root,
            env=environment,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_add_notes_list_and_reload(self):
        first = self.run_app("1\nMoussa\n12\n4\n")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("Étudiant ajouté.", first.stdout)

        second = self.run_app("2\n0\n16\n3\n4\n", vm=True)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("Note ajoutée.", second.stdout)
        self.assertIn("Moussa : 14.0", second.stdout)

        third = self.run_app("3\n4\n")
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertIn("Moussa : 14.0", third.stdout)
        data = json.loads(
            (self.root / "apps" / "carnet" / "data.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(data, [{"nom": "Moussa", "notes": [12, 16]}])

    def test_invalid_note_is_not_saved(self):
        result = self.run_app("1\nTest\n25\n4\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Opération invalide", result.stdout)
        self.assertFalse((self.root / "apps" / "carnet" / "data.json").exists())


if __name__ == "__main__":
    unittest.main()
