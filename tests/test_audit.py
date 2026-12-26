import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_robustness
from ia import child_process
from ia.cli import main


class PlantedModuleTests(unittest.TestCase):
    """Un faux module dans le dossier du projet ne doit jamais s’exécuter."""

    def run_in_hostile_directory(self, source, *flags):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "execute"
            payload = f"open({str(marker)!r}, 'w').close()\n"
            for name in ("argparse.py", "json.py", "multiprocessing.py", "re.py"):
                (root / name).write_text(payload, encoding="utf-8")
            (root / "p.ia").write_text(source, encoding="utf-8")
            environment = dict(os.environ)
            environment["PYTHONPATH"] = child_process.PACKAGE_ROOT
            # Le lanceur parent reproduit la commande installée `ia`.
            command = child_process.python_command(
                "ia.cli", *flags, "--timeout", "10", "p.ia"
            )
            result = subprocess.run(
                command,
                cwd=root,
                env=environment,
                capture_output=True,
                text=True,
                timeout=30,
            )
            return result, marker.exists()

    def test_isolated_mode_ignores_planted_modules(self):
        result, executed = self.run_in_hostile_directory('print "ok";', "--isolated")
        self.assertFalse(executed)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "ok\n")

    def test_regex_worker_ignores_planted_modules(self):
        result, executed = self.run_in_hostile_directory(
            'let r = import "regex"; print r.match("a", "a");'
        )
        self.assertFalse(executed)
        self.assertEqual(result.stdout, "true\n", result.stderr)


class HostileInputTests(unittest.TestCase):
    def assert_ia_error(self, source, *flag_sets):
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as directory:
            os.chdir(directory)
            try:
                Path("bin.dat").write_bytes(b"\xff\xfe")
                Path("p.ia").write_text(source, encoding="utf-8")
                for flags in ([], ["--vm"]):
                    with self.subTest(source=source, flags=flags):
                        errors = io.StringIO()
                        with contextlib.redirect_stderr(errors):
                            code = main([*flags, "p.ia"])
                        self.assertEqual(code, 1)
                        self.assertTrue(errors.getvalue().startswith("ia: "))
            finally:
                os.chdir(previous)

    def test_hostile_values_give_ia_errors(self):
        for source in (
            'let f = import "files"; print f.read("bin.dat");',
            'let m = import "bin.dat";',
            'let f = import "files"; print f.exists("a\0b");',
            'let m = import "a\0b";',
            'let j = import "json"; print j.parse("\\"\\\\ud800\\"");',
        ):
            self.assert_ia_error(source)

    def test_memory_amplification_is_bounded(self):
        self.assert_ia_error('let s = "aaaaaaaa"; while (true) { s += s; }')
        self.assert_ia_error(
            'let s = "a"; for (let i = 0; i < 30; i += 1) { s = s.replace("a", "aaaa"); }'
        )


if __name__ == "__main__":
    unittest.main()
