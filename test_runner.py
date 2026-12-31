"""Controller checks; no course dependencies or external network required."""
import argparse
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

import run_labs as runner


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        for name in ("logs", "junit", "evidence"):
            (self.out / name).mkdir()
        args = argparse.Namespace(repo_url="https://github.com/example/example.git", ref=None,
                                  timeout=10, setup_timeout=10)
        self.r = runner.Runner(args, self.out)

    def command(self, script, **kw):
        with redirect_stdout(io.StringIO()):
            return self.r.run("test-command", [sys.executable, "-c", script], **kw)

    def test_failure_does_not_prevent_next_command_and_reports_escape_html(self):
        self.assertFalse(self.command("print('<script>alert(1)</script>'); raise SystemExit(7)"))
        self.assertTrue(self.command("print('next lab ran')"))
        data = json.loads((self.out / "report.json").read_text())
        self.assertEqual([s["returncode"] for s in data["steps"]], [7, 0])
        html = (self.out / "report.html").read_text()
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>alert", html)

    def test_expected_rejection_is_exact(self):
        self.assertTrue(self.command("raise SystemExit(1)", expected=(1,)))
        self.assertFalse(self.command("raise SystemExit(2)", expected=(1,)))

    def test_negative_fixture_requires_semantic_rejection_not_exception(self):
        pattern = r"^3 events, 1 violating the contract$"
        self.assertTrue(self.command("print('3 events, 1 violating the contract'); raise SystemExit(1)",
                                     expected=(1,), require_output=pattern))
        self.assertFalse(self.command("raise ValueError('broken fixture')", expected=(1,), require_output=pattern))

    def test_timeout_stops_descendant_process(self):
        marker = self.out / "should-not-exist"
        child = f"import time; from pathlib import Path; time.sleep(2); Path({str(marker)!r}).touch()"
        script = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{child!r}]); time.sleep(20)"
        self.assertFalse(self.command(script, timeout=0.2))
        self.assertEqual(self.r.steps[0]["status"], "TIMEOUT")
        time.sleep(2.2)
        self.assertFalse(marker.exists())

    def test_missing_executable_produces_error_report(self):
        with redirect_stdout(io.StringIO()):
            self.assertFalse(self.r.run("missing", ["/no-such-runner-command"]))
        self.assertEqual(self.r.steps[0]["status"], "ERROR")
        self.assertTrue((self.out / "report.md").exists())

    def test_junit_counts_failures_skips_and_collection_errors(self):
        xml = self.out / "junit/example.xml"
        xml.write_text('''<testsuites><testsuite name="example"><testcase classname="m" name="ok" time=".1"/>
          <testcase classname="m" name="bad"><failure message="bad result">details</failure></testcase>
          <testcase classname="m" name="skip"><skipped message="missing Feast"/></testcase>
          <error message="collection failed">import error</error></testsuite></testsuites>''')
        cases = runner.junit_cases(xml)
        self.assertEqual([c["status"] for c in cases], ["PASSED", "FAILED", "SKIPPED", "ERROR"])
        self.r.cases = cases
        self.r.write_report()
        self.assertIn("collection failed", (self.out / "report.md").read_text())
        self.assertTrue((self.out / "junit.xml").exists())

    def test_all_labs_present_and_no_false_full_pass(self):
        self.r.cases = [{"name": "tests.test_cuda_compat", "status": "PASSED"}]
        labs = self.r.summaries()
        self.assertEqual(len(labs), 23)
        self.assertEqual(len({l["lab"] for l in labs}), 23)
        self.assertEqual(labs[0]["automated_status"], "PARTIAL")
        self.assertTrue(all(l["full_lab_status"] == "INCOMPLETE" for l in labs))

    def test_failed_test_overrides_successful_lab_command(self):
        self.r.cases = [{"name": "tests.test_cuda_compat", "status": "FAILED"}]
        self.r.steps = [{"lab": "C01.1", "label": "ok", "status": "PASSED"}]
        self.assertEqual(self.r.summaries()[0]["automated_status"], "FAILED")

    def test_plan_never_invokes_subprocess_and_writes_outputs(self):
        from unittest.mock import patch
        with patch("run_labs.subprocess.Popen", side_effect=AssertionError("must not execute")):
            with redirect_stdout(io.StringIO()):
                code = runner.main(["--plan", "--work-dir", str(self.out / "plans")])
        self.assertEqual(code, 0)
        folder = next((self.out / "plans").iterdir())
        data = json.loads((folder / "report.json").read_text())
        self.assertIn("PLAN ONLY", data["metadata"]["mode"])
        self.assertGreater(len(data["steps"]), 100)
        self.assertTrue(all(s["status"] == "PLANNED" for s in data["steps"]))
        for name in ("report.html", "report.md", "report.json", "labs.csv", "junit.xml"):
            self.assertTrue((folder / name).exists())


if __name__ == "__main__":
    unittest.main()
