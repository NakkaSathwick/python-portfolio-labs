import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
FIXTURE = PROJECT / "demo" / "usage.csv"


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(PROJECT / "cloud_cost.py"), *map(str, args)],
            capture_output=True, text=True, check=False,
        )

    def test_report_and_comparison(self):
        proc = self.run_cli(FIXTURE, "--compare-to", "2026-10", "--budget", "90", "--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["month"], "2026-11")
        self.assertEqual(report["total"], "90.05")
        self.assertEqual(report["change"], "18.30")
        self.assertTrue(report["over_budget"])
        self.assertEqual(report["remaining_budget"], "-0.05")
        services = {item["name"]: item for item in report["services"]}
        self.assertEqual(services["Compute"]["cost"], "59.25")
        self.assertEqual(services["Legacy Queue"]["change"], "-5.00")
        self.assertEqual(services["Managed DB"]["baseline_cost"], "0.00")

    def test_inclusive_budget_and_alert(self):
        same = self.run_cli(FIXTURE, "--budget", "90.05", "--fail-on-budget")
        lower = self.run_cli(FIXTURE, "--budget", "90.04", "--fail-on-budget")
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertIn("Within budget", same.stdout)
        self.assertEqual(lower.returncode, 2)
        self.assertIn("OVER BUDGET", lower.stdout)

    def test_malformed_cost(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.csv"
            path.write_text("date,service,cost\n2026-11-01,Compute,0.001\n", encoding="utf-8")
            proc = self.run_cli(path)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("CSV line 2", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_missing_month_not_silently_zero(self):
        proc = self.run_cli(FIXTURE, "--month", "2025-09")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("no billing rows for 2025-09", proc.stderr)


if __name__ == "__main__":
    unittest.main()
