import json
import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BenchmarkToolTests(unittest.TestCase):
    def run_tool(self, *arguments):
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(ROOT / "src")
        return subprocess.run(
            [sys.executable, str(ROOT / "benchmarks" / "benchmark.py"), *arguments],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def test_json_benchmark_compares_engines(self):
        result = self.run_tool(
            "--program", "arithmetic", "--repeat", "1", "--warmup", "0", "--json"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["program"], "arithmetic")
        self.assertEqual(
            payload["engines"]["interpreter"]["output_sha256"],
            payload["engines"]["vm"]["output_sha256"],
        )
        self.assertIn("median", payload["engines"]["vm"]["seconds"])

    def test_memory_profile_reports_peak(self):
        result = self.run_tool(
            "--program", "collections", "--repeat", "1", "--warmup", "0",
            "--memory", "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["memory_profile"])
        self.assertGreaterEqual(
            payload["engines"]["interpreter"]["peak_python_bytes"], 0
        )
        self.assertGreaterEqual(payload["engines"]["vm"]["peak_python_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
