#!/usr/bin/env python3
"""Clone Tahakom MLOps and execute CPU, GPU and Kubernetes lab workflows.

Python 3.11+ for execution, 3.10+ for plans. Linux/macOS/WSL.
Standard library only in this controller.
Run in a disposable lab workspace: repository tests execute repository code.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from lab_selection import dependency_graph, select_workflow, normalized_labs, scope_needs, regression_nodes, platform_components
from gpu_monitoring import CHECK_SHELL as GPU_MONITORING_CHECK

DEFAULT_REPO = "https://github.com/KAUST-Academy/2026_Tahakom_MLOps.git"

# Explicit scope: a passing automated check never means the whole lab passed.
# The full repository test suite is discovered dynamically, including new files.
LABS = [
    ("C01.1", "GPU container isolation", "C01.1-gpu-container-isolation", ["cuda_compat"],
     "Container build, GPU/CDI probe, quotas, Kueue placement, denials, restart and sharing on a live cluster."),
    ("C01.2", "GPU platform evidence", "C01.2-gpu-platform-evidence", ["remediation", "healthy_node", "stall_budget"],
     "Live DCGM, node Xid injection and remediation; real GPU/storage showback. Recorded traces are not GPU measurements."),
    ("C02.1", "Reproducible pipeline", "C02.1-reproducible-pipeline", ["pipeline_retry", "c02_stream", "c02_commit", "c02_validate", "feature_parity"],
     "KFP or Airflow execution and run evidence; Kafka-backed crash/replay. Local streaming uses the teaching transport."),
    ("C02.2", "Data quarantine", "C02.2-data-quarantine", ["quarantine_gate", "dataset_version"],
     "Instructor review of quarantine decisions and the complete lab evidence handoff."),
    ("C03.1", "Training, HPO and recovery", "C03.1-training-hpo-recovery", ["c03_core"],
     "Distributed DDP/FSDP comparison, parallel HPO workers, checkpoint kill/restart and recovery comparison."),
    ("C03.2", "Candidate evaluation", "C03.2-candidate-evaluation", ["c03_gate", "active_learning"],
     "Full candidate/slice/calibration report, real LLM judge agreement and instructor model-card review."),
    ("C04.1", "Gated registry release", "C04.1-gated-registry-release", ["c04_ci", "record_ci"],
     "Real GitHub Actions run, registry promotion, approver identity and review evidence."),
    ("C04.2", "Infrastructure delivery", "C04.2-gpu-infrastructure-delivery", ["c04_chart"],
     "Terraform validation/plan/apply, Kyverno/Helm/supply-chain tools, Argo CD sync and self-heal on a sandbox."),
    ("C05.1", "Serving platforms", "C05.1-serving-platforms", ["predict_and_metrics", "limits_and_deadlines", "batcher_survives", "c05_compare", "AcceptanceTests.test_rate", "Safeguards.test_prediction", "Safeguards.test_empty_http"],
     "Comparable Ray/reference or Triton/KServe sweeps and live batch/async contracts under the same protocol."),
    ("C05.2", "Secure serving", "C05.2-secure-serving", ["gateway_security"],
     "Network-level gateway bypass denial, live overload/batching and production authentication configuration."),
    ("C06.1", "Optimization gates", "C06.1-optimization-gates", [],
     "TensorRT/CUDA lanes and accepted-artifact serving sweep; CPU latency alone does not establish a GPU speedup."),
    ("C06.2", "Multi-camera capacity", "C06.2-multicamera-capacity", ["c06_capacity", "c06_event"],
     "DeepStream/PeopleNet multi-camera runs, Kafka metadata and a measured RTSP reconnection drill."),
    ("C07.1", "Distributed LLM serving", "C07.1-llm-serving", ["c07_placement", "Alignment.test_profiles", "Alignment.test_worksheet", "Alignment.test_placement", "Safeguards.test_cache", "AcceptanceTests.test_prompt"],
     "Real llama.cpp/vLLM prefix-cache on/off, LoRA comparison, staged model provenance and GPU placement."),
    ("C07.2", "Agent operations", "C07.2-agent-operations", [],
     "Real-model task quality, human approvals and instructor trace review. Automated mock runs are rehearsals."),
    ("C08.1", "Tiers and caching", "C08.1-tiers-and-caching", ["cache_key", "c08_edge"],
     "Live cache load/version/failure experiments across ingress, predictor and results services."),
    ("C08.2", "Autoscaling and recovery", "C08.2-autoscaling-recovery", ["c08_fallback"],
     "Live KEDA step load, replica trace, missing metric and recovery; simulation is not a cluster measurement."),
    ("C09.1", "Telemetry, drift and evaluation", "C09.1-telemetry-drift-eval", ["c09_drift"],
     "Live Prometheus/Grafana SLIs, gateway/model trace correlation and production judge evaluation."),
    ("C09.2", "Incident response", "C09.2-incident-response", ["c09_burn", "mttd_uses"],
     "Live fired-and-cleared alerts, incident roles, observed mitigation and reviewed postmortem."),
    ("C10.1", "Canary rollback", "C10.1-canary-rollback", ["c10_governance", "Alignment.test_tuple", "Safeguards.test_release", "Safeguards.test_preservation", "AcceptanceTests.test_scoped", "AcceptanceTests.test_card"],
     "Live Argo Rollouts/Gateway API canary, golden-set analysis, scoped accepted evidence and measured rollback."),
    ("C10.2", "Capstone demonstration", "", ["capstone", "soak_summary", "rubric_record", "Alignment.test_rate", "Alignment.test_prometheus", "AcceptanceTests.test_recovery"],
     "Integrated feature/pipeline/serving/RAG deployment, 30-minute target-load soak with disruption, governance and recorded demo."),
    ("X1", "Air-gapped delivery", "X1-airgapped-delivery", ["x1_internal", "bundle_never", "bundle_tarball", "wheels_are"],
     "Actual bundle/mirror/signature verification, tamper rejection and disconnected cluster pull."),
    ("X2", "Arabic LLM", "X2-arabic-llm", ["x2_arabic", "fact_checks", "grouped_rate"],
     "Real Qwen/ALLaM tokenizer and response-quality comparison. Local BPE and retrieval are teaching exercises."),
    ("X3", "PDPL engineering controls", "X3-pdpl-compliance", ["x3_pdpl"],
     "Full four-store access/erasure receipt, observed log scan, incident breach-clock exercise and reviewed model decision."),
]


def utc():
    return datetime.now(timezone.utc).isoformat()


def stop(proc):
    """Stop only this command's process group, including grandchildren."""
    if proc is None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass
    # The leader can exit while its children remain alive in the group.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def junit_cases(path):
    root = ET.parse(path).getroot()
    items = []
    for case in root.iter("testcase"):
        failure = case.find("failure")
        error = case.find("error")
        skipped = case.find("skipped")
        issue = failure if failure is not None else error if error is not None else skipped
        status = "FAILED" if failure is not None else "ERROR" if error is not None else "SKIPPED" if skipped is not None else "PASSED"
        items.append({"name": case.get("classname", "") + "." + case.get("name", ""),
                      "status": status, "seconds": float(case.get("time", "0")),
                      "message": "" if issue is None else (issue.get("message", "") + "\n" + (issue.text or "")).strip()})
    # Pytest collection errors may be emitted at testsuite level.
    for suite in root.iter("testsuite"):
        for issue in suite.findall("error"):
            items.append({"name": suite.get("name", "collection"), "status": "ERROR", "seconds": 0,
                          "message": issue.get("message", "") + "\n" + (issue.text or "")})
    return items


class Runner:
    def __init__(self, args, out):
        self.args, self.out = args, out
        self.repo, self.code = out / "repository", out / "repository/Code"
        self.py = self.code / ".venv/bin/python"
        self.steps, self.cases = [], []
        self.meta = {"started_utc": utc(), "repository": args.repo_url, "requested_ref": args.ref,
                     "host": platform.platform(), "controller_python": sys.version,
                     "profile": "CPU automated checks and local exercises",
                     "scope": "All 20 required labs and 3 extensions inventoried. Full live lab completion is NOT claimed."}
        self.interrupted = False
        self.env = dict(os.environ)
        ca = self.env.get("SSL_CERT_FILE") or self.env.get("REQUESTS_CA_BUNDLE")
        if ca and Path(ca).is_file():
            self.env.setdefault("GIT_SSL_CAINFO", ca)
            self.env.setdefault("PIP_CERT", ca)
        # Avoid silently sending lab traffic to services inherited from a shell.
        for key in ("MLFLOW_TRACKING_URI", "MLFLOW_EXPERIMENT_NAME", "MLFLOW_RUN_ID", "MLFLOW_TRACKING_TOKEN",
                    "PGPASSWORD", "KAFKA_BOOTSTRAP", "MODEL_URL", "LLM_URL", "JUDGE_BASE_URL",
                    "OTEL_EXPORTER_OTLP_ENDPOINT", "CHECKPOINT_DB", "COURSE_IMAGE"):
            self.env.pop(key, None)
        self.env.update({"PYTHONUNBUFFERED": "1", "MLFLOW_DISABLE_TELEMETRY": "true",
                         "DO_NOT_TRACK": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                         "OPENBLAS_NUM_THREADS": "1", "CUDA_VISIBLE_DEVICES": "",
                         "GIT_TERMINAL_PROMPT": "0", "PIP_DISABLE_PIP_VERSION_CHECK": "1"})

    def run(self, label, argv, cwd=None, lab="SETUP", expected=(0,), timeout=None, env=None, require_output=None):
        number = len(self.steps) + 1
        log = self.out / "logs" / f"{number:03d}-{re.sub('[^A-Za-z0-9_.-]+', '-', label)}.log"
        row = {"lab": lab, "label": label, "command": list(map(str, argv)),
               "cwd": str(cwd or self.out), "started_utc": utc(), "expected_exit_codes": list(expected),
               "log": str(log.relative_to(self.out)), "status": "ERROR", "returncode": None}
        self.steps.append(row)
        print(f"[{lab}] {label}", flush=True)
        start, proc = time.monotonic(), None
        with log.open("w", encoding="utf-8") as stream:
            stream.write(json.dumps({k: row[k] for k in ("command", "cwd", "expected_exit_codes")}) + "\n")
            stream.flush()
            try:
                proc = subprocess.Popen(row["command"], cwd=row["cwd"], env={**self.env, **(env or {})},
                                        stdout=stream, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                        start_new_session=True)
                row["returncode"] = proc.wait(timeout=timeout or self.args.timeout)
                row["status"] = "PASSED" if row["returncode"] in expected else "FAILED"
            except subprocess.TimeoutExpired:
                row["status"], row["message"] = "TIMEOUT", "Command exceeded its time limit; process group stopped."
            except KeyboardInterrupt:
                row["status"], row["message"] = "INTERRUPTED", "Interrupted by user."
                raise
            except (OSError, ValueError) as exc:
                row["message"] = str(exc)
                stream.write(str(exc) + "\n")
            finally:
                stop(proc)
                row["seconds"] = round(time.monotonic() - start, 3)
                stream.flush()
                output = log.read_text(errors="replace")
                row["tail"] = "\n".join(output.splitlines()[-35:])
                if require_output and row["status"] == "PASSED":
                    row["required_output_pattern"] = require_output
                    if not re.search(require_output, output, re.MULTILINE) or "Traceback (most recent call last)" in output:
                        row["status"] = "FAILED"
                        row["message"] = "Expected rejection output missing or traceback present; matching exit code alone is insufficient."
        self.write_report()
        return row["status"] == "PASSED"

    def blocked(self, lab, label, reason):
        self.steps.append({"lab": lab, "label": label, "status": "BLOCKED", "message": reason,
                           "seconds": 0, "command": [], "log": ""})

    def cmd(self, lab, label, script, *args, cwd=None, **kw):
        return self.run(label, [self.py, script, *args], cwd=cwd or self.code, lab=lab, **kw)

    def chain(self, lab, commands, cwd=None):
        good = True
        for label, script, args in commands:
            if good:
                good = self.cmd(lab, label, script, *args, cwd=cwd)
            else:
                self.blocked(lab, label, "Earlier step in this exercise failed; independent labs continue.")
        return good

    def setup(self):
        clone = ["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse"]
        if self.args.ref:
            clone += ["--branch", self.args.ref]
        clone += ["--", self.args.repo_url, self.repo]
        if not self.run("clone", clone, timeout=self.args.setup_timeout):
            return False
        if not self.run("checkout-Code", ["git", "sparse-checkout", "set", "Code"], self.repo):
            return False
        if not (self.code / "pyproject.toml").is_file():
            self.blocked("SETUP", "repository-layout", "Expected Code/pyproject.toml is missing.")
            return False
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        self.meta["commit"] = sha
        if getattr(self.args, "assistant", None):
            self.args.assistant.prepare(self)
        self.env["PATH"] = str(self.py.parent) + os.pathsep + self.env.get("PATH", "")
        self.env["PYTHONPATH"] = os.pathsep.join([str(self.code / "src"), str(self.code)])
        self.env["MLOPS_EVIDENCE_DIR"] = str(self.out / "evidence")
        if not self.run("create-CPU-venv", [sys.executable, "-m", "venv", self.py.parent.parent]):
            return False
        torch_install = [self.py, "-m", "pip", "install"]
        if sys.platform != "darwin":
            torch_install += ["--index-url", "https://download.pytorch.org/whl/cpu"]
        torch_install += ["torch>=2.6"]
        install = [
            ("upgrade-pip", [self.py, "-m", "pip", "install", "--upgrade", "pip"]),
            ("install-CPU-torch", torch_install),
            ("install-course-dependencies", [self.py, "-m", "pip", "install", "-r", "requirements/dev.txt", "-e", "."]),
            ("dependency-consistency", [self.py, "-m", "pip", "check"]),
        ]
        for label, cmd in install:
            if not self.run(label, cmd, self.code, timeout=self.args.setup_timeout):
                return False
        self.run("dependency-versions", [self.py, "-m", "pip", "freeze"], self.code)
        self.cmd("SETUP", "environment", "scripts/check_env.py")
        # Feast must be built BEFORE pytest collection; its test checks this exact path.
        feast = self.code / ".venv-feast/bin/python"
        needs_feast = not hasattr(self, 'workflow') or scope_needs(self.workflow)['feast']
        if not needs_feast:
            self.meta['feast_environment'] = 'Not needed for the requested labs/prerequisites'
        elif self.args.no_feast:
            self.blocked("C02.1", "Feast-environment", "Disabled with --no-feast; parity test will be skipped.")
        elif self.run("create-Feast-venv", [sys.executable, "-m", "venv", feast.parent.parent], lab="C02.1"):
            self.run("install-Feast", [feast, "-m", "pip", "install", "-r", "requirements/feast.txt", "-e", "."],
                     self.code, lab="C02.1", timeout=self.args.setup_timeout)
        if not self.cmd("SETUP", "generate-fixtures", "scripts/make_fixtures.py"):
            return False
        self.cmd("SETUP", "verify-fixture-reproducibility", "scripts/make_fixtures.py", "--check")
        return True

    def tests(self):
        files = sorted((self.code / "tests").glob("test_*.py"))
        if not files:
            self.blocked("TESTS", "discover-tests", "No tests/test_*.py files found.")
        for file in files:
            test_targets = [str(file)]
            if hasattr(self, 'target_labs') and len(self.target_labs) < len(LABS):
                active_labs = {s['lab'] for s in self.workflow if s['lab'] != 'PLATFORM'}
                nodes = regression_nodes(file.read_text(), active_labs, LABS)
                if not nodes:
                    continue
                test_targets = [str(file) + '::' + node for node in nodes]
            xml = self.out / "junit" / (file.stem + ".xml")
            ok = self.run(file.stem, [self.py, "-m", "pytest", *test_targets, "-m", "not gpu",
                                    "--junitxml", xml, "-o", "addopts=", "-ra", "--tb=short",
                                    "--basetemp", self.out / "pytest-tmp" / file.stem], self.code, lab="TESTS")
            try:
                cases = junit_cases(xml)
                for case in cases:
                    case["file"], case["junit"] = file.name, str(xml.relative_to(self.out))
                self.cases.extend(cases)
                if not cases and ok:
                    self.blocked("TESTS", file.stem + "-empty", "Pytest produced no test results.")
            except (OSError, ET.ParseError, ValueError) as exc:
                self.blocked("TESTS", file.stem + "-results", f"No readable JUnit results: {exc}")
            self.write_report()

    @contextmanager
    def services(self, specs):
        """Start local mock services on free loopback ports; always stop our own groups."""
        owned = []
        try:
            urls = {}
            for key, module, cwd, extra in specs:
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    port = sock.getsockname()[1]
                url = f"http://127.0.0.1:{port}"
                log = (self.out / "logs" / f"service-{key}.log").open("w")
                argv = [str(self.py), "-m", "uvicorn", module, "--host", "127.0.0.1", "--port", str(port)]
                try:
                    proc = subprocess.Popen(argv, cwd=cwd, env={**self.env, **extra(urls)},
                                            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                            start_new_session=True)
                except BaseException:
                    log.close()
                    raise
                owned.append((proc, log))
                for _ in range(100):
                    if proc.poll() is not None:
                        raise RuntimeError(f"{key} exited; see logs/service-{key}.log")
                    try:
                        with urllib.request.urlopen(url + "/openapi.json", timeout=1) as r:
                            if r.status == 200:
                                break
                    except OSError:
                        time.sleep(0.2)
                else:
                    raise RuntimeError(f"{key} did not become ready; see service log")
                urls[key] = url
            yield urls
        finally:
            for proc, log in reversed(owned):
                stop(proc)
                log.close()

    def agent_rehearsal(self, folder):
        lab = "C07.2"
        specs = [
            ("crm", "services.crm:app", folder, lambda u: {"CRM_DB": str(folder / "runner-crm.db")}),
            ("tools", "services.tool_gateway:app", folder, lambda u: {"CRM_URL": u["crm"]}),
            ("mock", "mlopslab.mock_llm:app", self.code, lambda u: {}),
        ]
        try:
            with self.services(specs) as urls:
                env = {"LLM_URL": urls["mock"] + "/v1", "LLM_MODEL": "mock",
                       "TOOL_GATEWAY_URL": urls["tools"], "CRM_URL": urls["crm"],
                       "CHECKPOINT_DB": str(folder / "runner-checkpoints.sqlite")}
                # Upstream run_tasks.py hardcodes localhost:9101 rather than
                # reading CRM_URL. Override its in-memory constant so this
                # isolated run never contacts a pre-existing CRM on that port.
                bootstrap = (
                    "import importlib.util,os,sys; "
                    "path=sys.argv.pop(1); "
                    "spec=importlib.util.spec_from_file_location('runner_agent_tasks',path); "
                    "mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); "
                    "mod.CRM=os.environ['CRM_URL']; mod.main()"
                )
                self.run("agent-mock-task-rehearsal", [self.py, "-c", bootstrap, "agent/run_tasks.py",
                                                       "--threshold", "0.8", "--record"],
                         cwd=folder, lab=lab, env=env)
        except (OSError, RuntimeError) as exc:
            self.steps.append({"lab": lab, "label": "agent-local-services", "status": "ERROR", "message": str(exc), "seconds": 0, "command": [], "log": ""})

    def exercises(self):
        folders = {i: self.code / "labs" / folder for i, _, folder, _, _ in LABS if folder}
        # Commands run in the cloned lab folders, preserving the README's relative paths.
        local = {
            "C01.1": [("CUDA-compatibility-arithmetic", "tools/cuda_compat.py", ["--driver", "570.124.06", "--cuda", "12.8"])],
            "C01.2": [("recorded-DCGM-utilization", "tools/util_report.py", ["--csv", "fixtures/recorded_dcgm.csv"]),
                       ("recorded-showback", "tools/showback.py", ["--csv", "fixtures/recorded_dcgm.csv"])],
            "C06.2": [("capacity-worksheet", "tools/capacity.py", ["--runs", "fixtures/worksheet_inputs.json", "--target-fps", "30", "--headroom", "0.2"]),
                       ("clean-event-contract", "tools/check_events.py", ["--events", "fixtures/clean_events.jsonl"]),
                       ("camera-recovery-explicitly-not-run", "tools/record_recovery.py", ["--not-run", "--events", "fixtures/clean_events.jsonl"])],
            "C07.1": [("LLM-placement-plan", "plan/placement.py", ["--record"])],
            "C08.1": [("tier-contracts", "bench/cache_bench.py", ["contracts"])],
            "C08.2": [("autoscaling-simulation", "sim/autoscale_sim.py", ["--compare", "--out", "results/runner-sim.csv"])],
            "C09.2": [("burn-rate-prediction", "incident/predict_alert.py", ["--error-rate", "0.10", "--duration-min", "20"])],
            "X2": [("local-BPE-fertility", "fertility.py", []), ("Arabic-retrieval-robustness", "arabic_robustness.py", [])],
            "X3": [("PDPL-config-check", "pdpl_check.py", [])],
        }
        for lab, commands in local.items():
            for label, script, argv in commands:
                self.cmd(lab, label, script, *argv, cwd=folders[lab])
        # A known bad privacy fixture must fail with exactly code 1, not any error.
        self.cmd("C06.2", "reject-thumbnail-fixture", "tools/check_events.py", "--events", "fixtures/sample_events.jsonl",
                 cwd=folders["C06.2"], expected=(1,), require_output=r"^\d+ events, [1-9]\d* violating the contract$")
        self.agent_rehearsal(folders["C07.2"])
        # Generate a real local baseline artifact for the CPU optimization lane.
        hpo = "labs/C03.1-training-hpo-recovery/train/hpo.py"
        model_ok = self.chain("C03.1", [
            ("local-HPO-search", hpo, ["search", "--study", "runner", "--trials", "6", "--worker", "1"]),
            ("HPO-confirmation", hpo, ["confirm", "--study", "runner", "--seeds", "1", "2", "3"]),
            ("export-candidates", hpo, ["export", "--study", "runner"]),
        ])
        if model_ok:
            folder = folders["C06.1"]
            model = "../../artifacts/candidates/baseline/model.onnx"
            self.chain("C06.1", [
                ("CPU-provider-ladder", "opt/ep_ladder.py", ["--model", model, "--providers", "CPU", "--out", "results/runner-ladder.json"]),
                ("INT8-calibration-recipes", "opt/quantize.py", ["--model", model, "--out", "results/runner-quant"]),
                ("INT8-provider-ladder", "opt/ep_ladder.py", ["--model", "results/runner-quant/indomain_all/model.int8.onnx", "--out", "results/runner-ladder-int8.json"]),
                ("quantization-acceptance-gate", "opt/gate.py", ["--quant", "results/runner-quant", "--ladder", "results/runner-ladder.json", "results/runner-ladder-int8.json"]),
            ], folder)
        else:
            self.blocked("C06.1", "optimization-exercise", "Baseline export failed in C03.1.")
        self.chain("C10.2", [
            ("regenerate-capstone-corpus", "capstone/rag/make_corpus.py", []),
            ("capstone-retrieval-only-gate", "capstone/eval/rag_eval.py", ["--retrieval-only", "--out", str(self.out / "capstone-retrieval.json"), "--record"]),
        ])
        self.run("corpus-reproducibility", ["git", "diff", "--exit-code", "--", "Code/capstone/rag/CORPUS.json"], self.repo, lab="C10.2")

    def summaries(self):
        summaries = []
        for lab, title, folder, patterns, remaining in LABS:
            tests = [c for c in self.cases if any(p in c["name"] for p in patterns)]
            steps = [s for s in self.steps if s["lab"] == lab]
            failed = any(s["status"] in {"FAILED", "ERROR", "TIMEOUT", "INTERRUPTED"} for s in steps + tests)
            passed = any(s["status"] == "PASSED" for s in steps + tests)
            status = "FAILED" if failed else "PARTIAL" if passed else "BLOCKED"
            summaries.append({"lab": lab, "title": title, "automated_status": status,
                              "full_lab_status": "INCOMPLETE", "test_counts": dict(Counter(c["status"] for c in tests)),
                              "steps": [s["label"] for s in steps], "test_results": tests,
                              "remaining": remaining,
                              "readme": "Code/" + ("labs/" + folder if folder else "capstone") + "/README.md"})
        return summaries

    def write_report(self):
        labs = self.summaries()
        data = {"metadata": self.meta, "labs": labs, "steps": self.steps, "tests": self.cases,
                "counts": {"labs": dict(Counter(l["automated_status"] for l in labs)),
                           "tests": dict(Counter(c["status"] for c in self.cases)),
                           "steps": dict(Counter(s["status"] for s in self.steps))}}
        (self.out / "report.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        with (self.out / "labs.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["lab", "title", "automated_status", "full_lab_status", "tests_passed", "tests_failed", "tests_skipped", "remaining"])
            for l in labs:
                c = l["test_counts"]
                writer.writerow([l["lab"], l["title"], l["automated_status"], l["full_lab_status"], c.get("PASSED", 0), c.get("FAILED", 0) + c.get("ERROR", 0), c.get("SKIPPED", 0), l["remaining"]])
        lines = ["# Tahakom MLOps lab results", "", self.meta["scope"], "",
                 "CPU tests, simulations, recorded traces and mock rehearsals do not certify live lab completion.", "",
                 f"Repository: {self.meta['repository']}", f"Commit: {self.meta.get('commit', 'clone not completed')}",
                 f"Started (UTC): {self.meta['started_utc']}", f"Finished (UTC): {self.meta.get('finished_utc', 'in progress')}", "",
                 "PARTIAL = at least one automated check passed; required live/manual work remains. BLOCKED = no successful check recorded.", "",
                 f"Test totals: {json.dumps(data['counts']['tests'])}. Lab totals: {json.dumps(data['counts']['labs'])}.", "",
                 "Lab test counts can overlap where a regression supports more than one lab; global test totals count each result once.", "",
                 "| Lab | Automated result | Tests passed / failed / skipped | Full lab |", "|---|---|---|---|"]
        for l in labs:
            c = l["test_counts"]
            lines.append(f"| {l['lab']} {l['title']} | {l['automated_status']} | {c.get('PASSED', 0)} / {c.get('FAILED', 0)+c.get('ERROR', 0)} / {c.get('SKIPPED', 0)} | INCOMPLETE |")
        lines += ["", "## Commands and errors", ""]
        for s in self.steps:
            lines += [f"### {s['lab']}: {s['label']} — {s['status']}", "",
                      f"Exit: {s.get('returncode', 'n/a')}; duration: {s.get('seconds', 0)} seconds.", ""]
            if s.get("log"):
                lines += [f"[Full log]({s['log']})", ""]
            if s.get("message"):
                lines += [s["message"], ""]
            if s["status"] in {"FAILED", "ERROR", "TIMEOUT"}:
                lines += ["```text", s.get("tail", "").replace("```", "'''"), "```", ""]
        lines += ["## Tests that did not pass", ""]
        for c in self.cases:
            if c["status"] != "PASSED":
                lines += [f"### {c['name']} — {c['status']}", "", "```text", c["message"].replace("```", "'''"), "```", ""]
        lines += ["## Work remaining for complete labs", ""]
        for l in labs:
            lines += [f"- **{l['lab']}**: {l['remaining']} See `{l['readme']}`."]
        (self.out / "report.md").write_text("\n".join(lines) + "\n")
        # Self-contained HTML, no CDN, safely escape all repository/log content.
        esc = lambda value: html.escape(str(value), quote=True)
        rows = "".join(f"<tr><td>{esc(l['lab'])}</td><td>{esc(l['title'])}</td><td>{esc(l['automated_status'])}</td><td>{esc(l['test_counts'])}</td><td>{esc(l['remaining'])}</td></tr>" for l in labs)
        errors = "".join(f"<details><summary>{esc(s['lab'])}: {esc(s['label'])} — {esc(s['status'])}</summary><p>Exit {esc(s.get('returncode'))}, {esc(s.get('seconds', 0))} seconds</p>"
                         + (f"<a href='{esc(s['log'])}'>Full log</a>" if s.get("log") else "")
                         + f"<pre>{esc(s.get('message', ''))}\n{esc(s.get('tail', ''))}</pre></details>" for s in self.steps)
        failed_tests = "".join(f"<details><summary>{esc(c['name'])}: {esc(c['status'])}</summary><pre>{esc(c['message'])}</pre></details>" for c in self.cases if c["status"] != "PASSED")
        page = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tahakom MLOps lab report</title><style>body{{font:16px system-ui;margin:2rem;color:#182434}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;border:1px solid #ccd2da;padding:.6rem;vertical-align:top}}th{{background:#edf2f8}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6f8;padding:1rem}}details{{margin:.6rem 0}}.notice{{background:#fff4d6;padding:1rem}}</style>
<h1>Tahakom MLOps lab results</h1><p class="notice">{esc(self.meta['scope'])} All full labs remain INCOMPLETE until live infrastructure and instructor steps are verified.</p>
<p>Commit: <code>{esc(self.meta.get('commit', 'clone not completed'))}</code></p><p>{esc(self.meta['started_utc'])} — {esc(self.meta.get('finished_utc', 'in progress'))}</p>
<p>Counts: {esc(data['counts'])}</p><p>PARTIAL: some automated checks passed. BLOCKED: no successful check recorded. Global test totals count results once; lab mappings may overlap.</p>
<table><tr><th>Lab</th><th>Title</th><th>Automated result</th><th>Test counts</th><th>Remaining work</th></tr>{rows}</table>
<h2>Commands and logs</h2>{errors}<h2>Tests that did not pass</h2>{failed_tests}<p>Machine-readable details: <a href="report.json">JSON</a> · <a href="labs.csv">CSV</a> · <a href="report.md">Markdown</a>. Per-file JUnit reports are in junit/.</p></html>"""
        (self.out / "report.html").write_text(page)
        merged = ET.Element("testsuites")
        for path in sorted((self.out / "junit").glob("*.xml")):
            try:
                root = ET.parse(path).getroot()
                if root.tag == "testsuite":
                    merged.append(root)
                else:
                    merged.extend(root.findall("testsuite"))
            except (OSError, ET.ParseError):
                pass
        ET.ElementTree(merged).write(self.out / "junit.xml", encoding="utf-8", xml_declaration=True)


# End-to-end workflow controller (standalone: embedded in run_labs.py).
class EndToEndRunner(Runner):
    def __init__(self, args, out):
        self.workflow, self.workflow_results, self.capabilities = [], {}, {}
        self.managed_processes = []
        self.config = json.loads(args.config.read_text()) if args.config else {"values": {}}
        if not isinstance(self.config, dict) or not isinstance(self.config.get("values", {}), dict):
            raise ValueError("Configuration must be an object with an object named values.")
        self.values = {k: str(v) for k, v in self.config.get("values", {}).items() if v is not None}
        if any(not re.fullmatch(r"[A-Z][A-Z0-9_]*", k) for k in self.values):
            raise ValueError("Configuration value names must be uppercase environment-variable names.")
        reserved = {"HOME", "CODEX_HOME", "PATH", "PYTHONPATH", "KUBECONFIG", "OUT", "CODE", "RUN_ID", "MLOPS_PY", "MLOPS_EVIDENCE_DIR", "RUNNER_HELPERS", "RUNNER_GPU_MONITORING", "RUNNER_VERIFY_PLATFORM", "RUNNER_PLATFORM_COMPONENTS"}
        if reserved & self.values.keys():
            raise ValueError("Configuration cannot override controller paths or credentials routing: " + ", ".join(sorted(reserved & self.values.keys())))
        super().__init__(args, out)
        self.target_labs = normalized_labs(getattr(args, 'lab', None), [row[0] for row in LABS])
        self.meta.update({"runner_version": "3.3", "profile": args.route,
                          "scope": "End-to-end execution plan for all 20 required labs and 3 extensions. Completion requires successful selected steps and evidence checks; unavailable steps remain visible."})
        self.env.pop("CUDA_VISIBLE_DEVICES", None)
        self.env.update(self.values)
        self.env["REGISTRY"] = self.values.get("REGISTRY", self.env.get("REGISTRY", ""))
        self.env.update({"OUT": str(out), "CODE": str(self.code), "MLOPS_PY": str(self.py),
                         "RUN_ID": "mlops-" + out.name.replace("run-", "").lower(),
                         "MLOPS_EVIDENCE_DIR": str(out / "evidence"), "MPLBACKEND": "Agg"})
        self.workflow = build_workflow()
        ids = [s["id"] for s in self.workflow]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate workflow step IDs")
        known = set(ids)
        for s in self.workflow:
            if any(d not in known for d in s.get("deps", [])):
                raise ValueError("Unknown dependency in " + s["id"])
        overrides = self.config.get("overrides", {})
        if not isinstance(overrides, dict) or set(overrides) - known:
            raise ValueError("Overrides must name existing step IDs from --plan.")
        for s in self.workflow:
            if s["id"] in overrides:
                replacement = overrides[s["id"]]
                if not isinstance(replacement, dict) or not isinstance(replacement.get("shell"), str):
                    raise ValueError("Each override requires a shell string.")
                s["shell"] = replacement["shell"]
                if "requires" in replacement:
                    s["requires"] = list(replacement["requires"])
                s["site_override"] = True
        self.workflow = select_workflow(dependency_graph(self.workflow), self.target_labs)
        self.scope = scope_needs(self.workflow)
        self.env['RUNNER_PLATFORM_COMPONENTS'] = platform_components(self.scope['lab_ids'], len(self.target_labs) == len(LABS))
        self.env['RUNNER_VERIFY_PLATFORM'] = str(Path(__file__).resolve().with_name('verify_platform.py'))
        self.env['RUNNER_GPU_MONITORING'] = str(Path(__file__).resolve().with_name('gpu_monitoring.py'))
        self.meta.update({'requested_labs': self.target_labs,
                          'prerequisite_steps': [s['id'] for s in self.workflow if s['selection_role'] == 'prerequisite'],
                          'planned_steps': len(self.workflow),
                          'scope': 'Requested labs: ' + ', '.join(self.target_labs) + '. Only their setup and transitive prerequisite steps are included. Lab completion requires all selected checks and actual evidence.'})

    def probe(self, argv, timeout=15):
        try:
            result = subprocess.run(list(map(str, argv)), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, env=self.env, timeout=timeout)
            return {"ok": result.returncode == 0, "returncode": result.returncode,
                    "stdout": result.stdout, "stderr": result.stderr[:4000]}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "reason": str(exc)}

    def discover(self):
        names = ["git", "bash", "docker", "kind", "kubectl", "helm", "jq", "yq", "terraform", "trivy",
                 "cosign", "crane", "kyverno", "ct", "argocd", "k6", "gh", "act", "llama-server",
                 "nvidia-smi", "trtexec", "dcgmi", "deepstream-app", "kcat", "envsubst"]
        self.capabilities["tools"] = {name: shutil.which(name, path=self.env["PATH"]) for name in names}
        self.capabilities["docker"] = self.probe(["docker", "info", "--format", "{{json .ServerVersion}}"])
        self.capabilities["local_gpu"] = self.probe(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"])
        context = self.args.kube_context or self.config.get("kube_context")
        if hasattr(self, 'scope') and not self.scope['cluster']:
            context = None
        self.context = context
        if context:
            # Copy credentials to a private per-run kubeconfig. Commands that
            # change their namespace/context cannot change the user's kubeconfig.
            cp = self.probe(["kubectl", "config", "view", "--raw", "--flatten", "--minify", "--context", context])
            if cp["ok"]:
                kubeconfig = self.out / "kubeconfig.private"
                # Do not truncate a credential document via the report probe.
                raw = subprocess.check_output(["kubectl", "config", "view", "--raw", "--flatten", "--minify", "--context", context], env=self.env, timeout=15)
                fd = os.open(kubeconfig, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(raw)
                self.env["KUBECONFIG"] = str(kubeconfig)
                self.probe(["kubectl", "config", "use-context", context])
                nodes = self.probe(["kubectl", "--request-timeout=10s", "get", "nodes", "-o", "json"])
            else:
                nodes = {"ok": False, "reason": "Cannot read the selected Kubernetes context."}
        else:
            nodes = {"ok": False, "reason": "Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox."}
        self.capabilities["kubernetes"] = {k: v for k, v in nodes.items() if k != "stdout"}
        self.capabilities["gpu_nodes"] = []
        if nodes["ok"]:
            for node in json.loads(nodes["stdout"])["items"]:
                ready = any(c["type"] == "Ready" and c["status"] == "True" for c in node.get("status", {}).get("conditions", []))
                product = node["metadata"].get("labels", {}).get("nvidia.com/gpu.product", "")
                if ready and not product.upper().startswith("FAKE") and not node.get("spec", {}).get("unschedulable") and int(node["status"].get("allocatable", {}).get("nvidia.com/gpu", "0")):
                    self.capabilities["gpu_nodes"].append({"name": node["metadata"]["name"], "allocatable": node["status"]["allocatable"].get("nvidia.com/gpu"),
                                                         "product": node["metadata"].get("labels", {}).get("nvidia.com/gpu.product", "not labelled")})
        self.capabilities["gpu_note"] = "Advertised GPUs are candidates, not proof of CUDA execution. Probe workloads and every GPU experiment must succeed; fake-GPU kind resources are not treated as measurements."
        self.env["CLUSTER_HAS_GPU"] = "1" if self.capabilities["gpu_nodes"] and self.args.route != "cpu" else "0"
        self.meta["kube_context"] = context
        self.meta["capability_probe_utc"] = utc()
        self.write_report()

    def refresh_values(self):
        path = self.out / "runtime-values.json"
        if path.exists():
            data = json.loads(path.read_text())
            self.env.update({k: str(v) for k, v in data.items() if re.fullmatch(r"[A-Z][A-Z0-9_]*", k)})

    def selected(self, spec):
        route = spec.get("when", "always")
        local_gpu = self.capabilities.get("local_gpu", {}).get("ok", False) and self.args.route != "cpu"
        cluster_gpu = bool(self.capabilities.get("gpu_nodes")) and self.args.route != "cpu"
        checks = {"always": True, "local-gpu": local_gpu, "no-local-gpu": not local_gpu,
                  "cluster-gpu": cluster_gpu, "no-cluster-gpu": not cluster_gpu,
                  "gpu": local_gpu or cluster_gpu, "cpu": not (local_gpu or cluster_gpu)}
        return checks[route]

    def prerequisites(self, spec):
        missing = []
        lookup_path = self.env["PATH"]
        if spec.get("gpu_python") and self.env.get("GPU_PYTHON"):
            lookup_path = str(Path(self.env["GPU_PYTHON"]).parent) + os.pathsep + lookup_path
        for requirement in spec.get("requires", []):
            kind, _, value = requirement.partition(":")
            if kind == "tool" and not shutil.which(value, path=lookup_path):
                missing.append("Executable missing: " + value)
            elif kind == "value" and not self.env.get(value):
                missing.append("Configuration value missing: " + value)
            elif kind == "any-value" and not any(self.env.get(v) for v in value.split(",")):
                missing.append("Configure at least one of: " + value)
            elif kind == "file":
                path = value.replace("$CODE", str(self.code)).replace("$OUT", str(self.out))
                if not Path(path).is_file():
                    missing.append("File missing: " + path)
            elif kind == "value-file" and not Path(self.env.get(value, "/__not_configured__")).is_file():
                missing.append("Set " + value + " to an existing input/evidence file")
            elif kind == "cap":
                if value == "docker" and not self.capabilities.get("docker", {}).get("ok"):
                    missing.append("Docker daemon unavailable or inaccessible")
                elif value == "kubernetes" and not self.capabilities.get("kubernetes", {}).get("ok"):
                    missing.append(self.capabilities.get("kubernetes", {}).get("reason", "Selected Kubernetes API is not accessible"))
                elif value == "local-gpu" and not self.capabilities.get("local_gpu", {}).get("ok"):
                    missing.append("No usable local NVIDIA GPU reported by nvidia-smi")
                elif value == "cluster-gpu" and not self.capabilities.get("gpu_nodes"):
                    missing.append("No Ready, schedulable Kubernetes node advertises an NVIDIA GPU")
                elif value == "cluster-multi-gpu" and sum(int(n["allocatable"]) for n in self.capabilities.get("gpu_nodes", [])) < 2:
                    missing.append("TP2/DP2 needs at least two advertised GPUs, with placement/quota checked by the lab preflight")
                elif value == "local-multi-gpu" and len(self.capabilities.get("local_gpu", {}).get("stdout", "").strip().splitlines()) < 2:
                    missing.append("Two local physical GPUs are required for the two-process GPU training comparison")
            elif kind == "endpoint":
                if not self.env.get(value):
                    missing.append("Endpoint missing: " + value)
                else:
                    try:
                        with urllib.request.urlopen(self.env[value].rstrip("/") + "/models", timeout=10) as response:
                            body = json.load(response)
                        if any(m.get("id") == "mock" for m in body.get("data", [])):
                            missing.append(value + " identifies a mock; this step requires a real model")
                    except (OSError, ValueError) as exc:
                        missing.append(value + " is not a reachable OpenAI-compatible model endpoint: " + str(exc))
        return missing

    def state(self, spec, status, reasons):
        row = {"lab": spec["lab"], "label": spec["id"], "step_id": spec["id"], "status": status,
               "message": "; ".join(reasons), "reasons": reasons, "command": [], "log": "", "seconds": 0,
               "required": spec.get("required", True), "phase": spec.get("phase", "exercise")}
        self.steps.append(row)
        self.workflow_results[spec["id"]] = row
        self.write_report()

    def execute_workflow(self, setup_ok):
        helpers = self.out / "runner_helpers.py"
        helpers.write_text(HELPER_SOURCE)
        self.env["RUNNER_HELPERS"] = str(helpers)
        scripts = self.out / "commands"
        scripts.mkdir(exist_ok=True)
        for spec in self.workflow:
            self.refresh_values()
            if setup_ok and "endpoint:LLM_URL" in spec.get("requires", []) and not self.env.get("LLM_URL"):
                self.ensure_real_llm()
            if not self.selected(spec):
                self.state(spec, "SKIPPED", ["Alternative route: " + spec.get("when", "always") + " not selected by hardware/profile"])
                continue
            if not setup_ok:
                missing = self.prerequisites(spec)
                self.state(spec, "BLOCKED", ["Repository/dependency setup did not complete", *missing])
                continue
            missing = self.prerequisites(spec)
            dependencies = [d for d in spec.get("deps", []) if self.workflow_results.get(d, {}).get("status") != "PASSED"]
            for group in spec.get('needs_one', []):
                if not any(self.workflow_results.get(d, {}).get('status') == 'PASSED' for d in group):
                    dependencies.append('one of (' + ', '.join(group) + ')')
            if missing and not dependencies and getattr(self.args, "assistant", None):
                self.args.assistant.resolve_step_inputs(self, spec, missing)
                missing = self.prerequisites(spec)
            if missing:
                self.state(spec, "MISSING_PREREQUISITE", missing + (["Unsuccessful dependencies: " + ", ".join(dependencies)] if dependencies else []))
                continue
            if dependencies:
                self.state(spec, "BLOCKED", ["Unsuccessful dependencies: " + ", ".join(dependencies)])
                continue
            script = scripts / (spec["id"].replace("/", "-") + ".sh")
            script.write_text(SHELL_PREAMBLE + "\n" + spec["shell"].strip() + "\n")
            ok = self.run(spec["id"], ["bash", script], cwd=self.code / spec.get("cwd", ""), lab=spec["lab"],
                          expected=tuple(spec.get("expected", [0])), timeout=spec.get("timeout", self.args.timeout),
                          require_output=spec.get("require_output"), env={"MLOPS_GPU_STEP": "1" if spec.get("gpu_python") else "0",
                                                                           "RUNNER_STEP_TIMEOUT": str(spec.get("timeout", self.args.timeout))})
            row = self.steps[-1]
            row.update({"step_id": spec["id"], "required": spec.get("required", True), "phase": spec.get("phase", "exercise"),
                        "site_override": spec.get("site_override", False)})
            self.workflow_results[spec["id"]] = row
            if ok and spec["id"] == "PLATFORM.bootstrap":
                # The newly installed GPU device plugin can now advertise real GPUs.
                self.discover()
            if spec.get("measurement"):
                row["measurement"] = spec["measurement"]
            if not ok and self.capabilities.get("kubernetes", {}).get("ok"):
                self.run(spec["id"] + "-cluster-diagnostics", ["kubectl", "get", "events", "-A", "--sort-by=.lastTimestamp"],
                         cwd=self.code, lab="DIAGNOSTICS", timeout=30)
            self.write_report()

    def summaries(self):
        rows = []
        for lab, title, folder, patterns, remaining in LABS:
            specs = [s for s in getattr(self, "workflow", []) if s["lab"] == lab]
            if len(self.target_labs) < len(LABS) and lab not in self.target_labs and not specs:
                continue
            results = [self.workflow_results.get(s["id"], {"status": "PENDING", "label": s["id"]}) for s in specs]
            selected_required = [self.workflow_results.get(s["id"], {"status": "PENDING"}) for s in specs if s.get("required", True) and self.selected(s)]
            tests = [c for c in self.cases if any(p in c["name"] for p in patterns)]
            bad = {"FAILED", "ERROR", "TIMEOUT", "INTERRUPTED"}
            failed = any(r["status"] in bad for r in results + tests)
            complete = bool(selected_required) and all(r["status"] == "PASSED" for r in selected_required)
            status = "FAILED" if failed else "PASSED" if complete else "PARTIAL" if any(r["status"] == "PASSED" for r in results + tests) else "BLOCKED"
            rows.append({"lab": lab, "title": title, "automated_status": status,
                         "full_lab_status": "PREREQUISITE_ONLY" if lab not in self.target_labs else "COMPLETED_SELECTED_ROUTE" if complete and not failed else "INCOMPLETE",
                         "selection_role": "requested" if lab in self.target_labs else "prerequisite",
                         "test_counts": dict(Counter(c["status"] for c in tests)), "test_results": tests,
                         "step_counts": dict(Counter(r["status"] for r in results)), "steps": [s["id"] for s in specs],
                         "remaining": [r["label"] for r in results if r["status"] not in {"PASSED", "SKIPPED"}],
                         "readme": "Code/" + ("labs/" + folder if folder else "capstone") + "/README.md"})
        return rows

    def write_report(self):
        if not hasattr(self, "meta"):
            return
        labs = self.summaries()
        data = {"metadata": self.meta, "capabilities": self.capabilities, "labs": labs, "steps": self.steps, "tests": self.cases,
                "workflow": [{k: v for k, v in s.items() if k != "shell"} for s in self.workflow],
                "counts": {"labs": dict(Counter(l["automated_status"] for l in labs)), "steps": dict(Counter(s["status"] for s in self.steps)),
                           "tests": dict(Counter(c["status"] for c in self.cases))}}
        (self.out / "report.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        (self.out / "plan.json").write_text(json.dumps(self.workflow, indent=2) + "\n")
        with (self.out / "steps.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["lab", "step", "status", "exit", "seconds", "reason", "log"])
            for s in self.steps:
                writer.writerow([s["lab"], s["label"], s["status"], s.get("returncode"), s.get("seconds"), s.get("message", ""), s.get("log", "")])
        with (self.out / "labs.csv").open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["lab", "title", "result", "completion", "steps", "remaining"])
            for l in labs:
                writer.writerow([l["lab"], l["title"], l["automated_status"], l["full_lab_status"], json.dumps(l["step_counts"]), "; ".join(l["remaining"])])
        esc = lambda x: html.escape(str(x), quote=True)
        table = "".join(f"<tr><td>{esc(l['lab'])}</td><td>{esc(l['title'])}</td><td>{esc(l['automated_status'])}</td><td>{esc(l['full_lab_status'])}</td><td>{esc(l['step_counts'])}</td></tr>" for l in labs)
        details = []
        md = ["# Tahakom MLOps end-to-end results", "", self.meta["scope"], "", f"Commit: {self.meta.get('commit', 'clone not completed')}",
              f"Profile: {self.args.route}; Kubernetes context: {self.meta.get('kube_context')}", "", "| Lab | Result | Completion |", "|---|---|---|"]
        md += [f"| {l['lab']} {l['title']} | {l['automated_status']} | {l['full_lab_status']} |" for l in labs]
        md += ["", "## Step results", ""]
        for s in self.steps:
            message = s.get("message", "")
            log_link = f"<a href='{esc(s['log'])}'>Full log</a>" if s.get("log") else ""
            details.append(f"<details><summary>{esc(s['lab'])} / {esc(s['label'])}: {esc(s['status'])}</summary><p>{esc(message)}</p><p>{log_link}</p><pre>{esc(s.get('tail', ''))}</pre></details>")
            md += [f"### {s['lab']} / {s['label']}: {s['status']}", "", message,
                   f"Exit: {s.get('returncode', 'n/a')}; seconds: {s.get('seconds', 0)}.", ""]
            if s.get("log"):
                md += [f"[Full log]({s['log']})", ""]
            if s["status"] in {"FAILED", "ERROR", "TIMEOUT"}:
                md += ["```text", s.get("tail", "").replace("```", "'''"), "```", ""]
        md += ["## CPU test results", ""]
        for c in self.cases:
            md += [f"- {c['status']}: {c['name']}"]
            if c.get("message"):
                md += ["", "```text", c["message"].replace("```", "'''"), "```", ""]
        (self.out / "report.md").write_text("\n".join(md))
        pending_tests = "".join(f"<details><summary>{esc(c['name'])}: {esc(c['status'])}</summary><pre>{esc(c.get('message', ''))}</pre></details>" for c in self.cases if c["status"] != "PASSED")
        page = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Tahakom end-to-end labs</title>
<style>body{{font:16px system-ui;margin:2rem;color:#182434}}table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #ccd2da;text-align:left;vertical-align:top;padding:.6rem}}th{{background:#edf2f8}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6f8;padding:1rem}}details{{margin:.6rem 0}}.note{{padding:1rem;background:#fff4d6}}</style>
<h1>Tahakom MLOps end-to-end report</h1><p class="note">{esc(self.meta['scope'])} COMPLETED_SELECTED_ROUTE means every required step selected for the declared hardware route and its final evidence check passed. It does not certify an unrun route or replace instructor judgement.</p>
<p>Commit: {esc(self.meta.get('commit', 'clone not completed'))}; route: {esc(self.args.route)}; started: {esc(self.meta['started_utc'])}; finished: {esc(self.meta.get('finished_utc', 'in progress'))}</p>
<p>{esc(data['counts'])}</p><table><tr><th>Lab</th><th>Title</th><th>Result</th><th>Completion</th><th>Step counts</th></tr>{table}</table>
<h2>Capabilities</h2><pre>{esc(json.dumps(self.capabilities, indent=2))}</pre><h2>Commands, prerequisites and logs</h2>{''.join(details)}<h2>Tests that did not pass</h2>{pending_tests}
<p><a href="report.json">JSON</a> · <a href="report.md">Markdown</a> · <a href="steps.csv">Step CSV</a> · <a href="labs.csv">Lab CSV</a> · <a href="junit.xml">JUnit</a> · <a href="plan.json">Plan</a></p></html>'''
        (self.out / "report.html").write_text(page)
        suite = ET.Element("testsuite", name="end-to-end-workflows")
        for spec in self.workflow:
            r = self.workflow_results.get(spec["id"])
            if not r:
                continue
            c = ET.SubElement(suite, "testcase", classname=spec["lab"], name=spec["id"], time=str(r.get("seconds", 0)))
            if r["status"] in {"FAILED", "ERROR", "TIMEOUT", "INTERRUPTED"}:
                ET.SubElement(c, "failure", message=r.get("message", r["status"])).text = r.get("tail", "")
            elif r["status"] != "PASSED":
                ET.SubElement(c, "skipped", message=r.get("message", r["status"]))
        suite.set("tests", str(len(suite)))
        suite.set("failures", str(sum(c.find("failure") is not None for c in suite)))
        suite.set("skipped", str(sum(c.find("skipped") is not None for c in suite)))
        merged = ET.Element("testsuites")
        merged.append(suite)
        for path in (self.out / "junit").glob("*.xml"):
            try:
                root = ET.parse(path).getroot()
                merged.extend([root] if root.tag == "testsuite" else root.findall("testsuite"))
            except ET.ParseError:
                pass
        ET.ElementTree(merged).write(self.out / "junit.xml", encoding="utf-8", xml_declaration=True)

    def cleanup_containers(self):
        if not self.capabilities.get("docker", {}).get("ok"):
            return
        found = self.probe(["docker", "ps", "-aq", "--filter", "label=mlops.runner=" + self.env["RUN_ID"]])
        ids = found.get("stdout", "").split()
        if ids:
            self.run("cleanup-owned-containers", ["docker", "rm", "-f", *ids], lab="CLEANUP", timeout=60)

    def ensure_real_llm(self):
        if not self.env.get("GGUF_MODEL") or not Path(self.env["GGUF_MODEL"]).is_file() or not shutil.which("llama-server", path=self.env["PATH"]):
            return
        if self.managed_processes:
            return
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
        log = (self.out / "logs/managed-llama-server.log").open("w")
        proc = subprocess.Popen(["llama-server", "-m", self.env["GGUF_MODEL"], "--host", "127.0.0.1", "--port", str(port),
                                 "--jinja", "--metrics", "-c", "16384"], env=self.env, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        self.managed_processes.append((proc, log))
        end = time.monotonic() + 300
        while proc.poll() is None and time.monotonic() < end:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=2) as response:
                    models = json.load(response)["data"]
                self.env["LLM_URL"] = f"http://127.0.0.1:{port}/v1"
                self.env["LLM_MODEL"] = models[0]["id"]
                return
            except (OSError, ValueError, KeyError, IndexError):
                time.sleep(1)
        self.steps.append({"lab": "PLATFORM", "label": "managed-real-LLM", "status": "ERROR", "seconds": 0,
                           "message": "llama-server did not load the provided GGUF; see its log", "log": "logs/managed-llama-server.log", "command": []})

    def cleanup_managed_processes(self):
        for proc, log in reversed(self.managed_processes):
            stop(proc)
            log.close()


SHELL_PREAMBLE = r'''#!/usr/bin/env bash
set -Eeuo pipefail
trap 'echo "ERROR at line $LINENO (exit $?)" >&2' ERR
trap 'exit 130' INT
trap 'exit 143' TERM
export PATH="$CODE/.venv/bin:$PATH"
if [[ "${MLOPS_GPU_STEP:-0}" == 1 && -n "${GPU_PYTHON:-}" ]]; then export PATH="$(dirname "$GPU_PYTHON"):$PATH"; fi
if [[ -f "$CODE/platform/versions.env" ]]; then source "$CODE/platform/versions.env"; fi
mkdir -p "$OUT/artifacts"
expect() { local want=$1; shift; local rc=0; local log; log=$(mktemp); "$@" > "$log" 2>&1 || rc=$?; cat "$log"; if [[ "$rc" != "$want" ]] || grep -q 'Traceback (most recent call last)' "$log"; then rm -f "$log"; echo "Expected controlled exit $want without an exception, got $rc" >&2; return 1; fi; rm -f "$log"; }
emit() { "$MLOPS_PY" "$RUNNER_HELPERS" emit "$1" "$2"; }
wait_url() { "$MLOPS_PY" "$RUNNER_HELPERS" wait-url "$1" "${2:-180}"; }
free_port() { "$MLOPS_PY" "$RUNNER_HELPERS" free-port "$1"; }
check_json() { "$MLOPS_PY" "$RUNNER_HELPERS" assert-json "$1" "$2"; }
reviewed_file() { "$MLOPS_PY" "$RUNNER_HELPERS" reviewed-file "$1"; }
'''

HELPER_SOURCE = r'''import json, os, re, socket, sys, time, urllib.request
from pathlib import Path
command, args = sys.argv[1], sys.argv[2:]
if command == 'emit':
    key, value = args
    assert re.fullmatch(r'[A-Z][A-Z0-9_]*', key)
    p=Path(os.environ['OUT'])/'runtime-values.json'
    data=json.loads(p.read_text()) if p.exists() else {}
    data[key]=value
    tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(data)); tmp.chmod(0o600); tmp.replace(p)
elif command == 'wait-url':
    url, seconds=args; end=time.monotonic()+float(seconds)
    while True:
        try:
            with urllib.request.urlopen(url,timeout=3) as r:
                if 200 <= r.status < 300: break
        except OSError: pass
        if time.monotonic()>end: raise SystemExit('Endpoint did not become ready: '+url)
        time.sleep(1)
elif command == 'free-port':
    with socket.socket() as s: s.bind(('127.0.0.1',int(args[0])))
elif command == 'assert-json':
    data=json.loads(Path(args[0]).read_text())
    for key in args[1].split('.'):
        data=data[key]
    assert data is True, 'Required acceptance condition is not true: '+args[1]
elif command == 'reviewed-file':
    text=Path(args[0]).read_text().strip()
    assert len(text)>=80, 'Reviewed document is empty/too short'
    assert not re.search(r'\b(TODO|TBD|PLACEHOLDER)\b|<[^>]+>',text,re.I), 'Unresolved document placeholders'
else:
    raise SystemExit('Unknown helper: '+command)
'''



def build_workflow():
    """Versioned, reviewable commands; never execute arbitrary README blocks."""
    steps = []
    folders = {lab: "labs/" + folder for lab, _, folder, _, _ in LABS if folder}

    def add(lab, name, shell, requires=(), deps=(), when="always", cwd=None, required=True, **options):
        spec = {"id": lab + "." + name, "lab": lab, "shell": shell, "requires": ["tool:bash", *requires],
                "deps": list(deps), "when": when, "cwd": folders.get(lab, "") if cwd is None else cwd,
                "required": required, **options}
        steps.append(spec)
        return spec["id"]

    docker = ["cap:docker", "tool:docker"]
    kube = ["cap:kubernetes", "tool:kubectl"]
    base_model = ["file:$CODE/artifacts/candidates/baseline/model.onnx"]
    approver = ["value:APPROVER"]

    add("PLATFORM", "ray-dependencies", 'python -m pip install "ray[serve]" "protobuf<7"; python -m pip check', cwd="", timeout=1800)
    add("PLATFORM", "local-gpu-image", r'''
docker build -f Dockerfile.gpu -t "$RUN_ID-local-gpu" .
emit LOCAL_GPU_IMAGE "$RUN_ID-local-gpu"
''', docker, cwd="", when="local-gpu", timeout=7200)
    add("PLATFORM", "local-gpu-python-tools", r'''
python -m venv .venv-gpu
.venv-gpu/bin/python -m pip install -r requirements/base.txt -e .
.venv-gpu/bin/python -m pip uninstall -y onnxruntime
.venv-gpu/bin/python -m pip install -r requirements/gpu.txt
.venv-gpu/bin/python -c 'import torch; assert torch.cuda.is_available(), "CUDA unavailable in GPU environment"; print(torch.cuda.get_device_name())'
emit GPU_PYTHON "$CODE/.venv-gpu/bin/python"
''', cwd="", when="local-gpu", timeout=7200)

    add("PLATFORM", "bootstrap", r'''
if [[ "${INSTALL_PLATFORM:-0}" == 1 ]]; then
  FILTER=()
  [[ -z "${RUNNER_PLATFORM_COMPONENTS:-}" ]] || FILTER=(--only "$RUNNER_PLATFORM_COMPONENTS")
  if [[ "${CLUSTER_HAS_GPU:-0}" == 1 ]]; then bash platform/bootstrap.sh "${FILTER[@]}"; else bash platform/bootstrap.sh --cpu "${FILTER[@]}"; fi
fi
if [[ -n "${RUNNER_PLATFORM_COMPONENTS:-}" ]]; then
  python "$RUNNER_VERIFY_PLATFORM" --components "$RUNNER_PLATFORM_COMPONENTS"
else
  bash platform/verify-platform.sh
fi
''' + GPU_MONITORING_CHECK, [*kube, "tool:helm"], cwd="", timeout=3600)
    add("PLATFORM", "course-image", r'''
if [[ -n "${COURSE_IMAGE:-}" ]]; then docker buildx imagetools inspect "$COURSE_IMAGE"; else
  : "${REGISTRY:?Set REGISTRY or an existing COURSE_IMAGE}"
  docker build -t "$REGISTRY/mlops-labs:$RUN_ID" .
  docker push "$REGISTRY/mlops-labs:$RUN_ID"
  D=$(docker buildx imagetools inspect "$REGISTRY/mlops-labs:$RUN_ID" --format '{{json .Manifest}}' | python -c 'import json,sys;print(json.load(sys.stdin)["digest"])')
  emit COURSE_IMAGE "$REGISTRY/mlops-labs@$D"
fi
''', [*docker, "any-value:COURSE_IMAGE,REGISTRY"], cwd="", timeout=3600)
    add("PLATFORM", "gpu-image", r'''
if [[ -n "${COURSE_GPU_IMAGE:-}" ]]; then docker buildx imagetools inspect "$COURSE_GPU_IMAGE"; else
  : "${REGISTRY:?Set REGISTRY}"
  docker build -f Dockerfile.gpu -t "$REGISTRY/mlops-labs-gpu:$RUN_ID" .
  docker push "$REGISTRY/mlops-labs-gpu:$RUN_ID"
  D=$(docker buildx imagetools inspect "$REGISTRY/mlops-labs-gpu:$RUN_ID" --format '{{json .Manifest}}' | python -c 'import json,sys;print(json.load(sys.stdin)["digest"])')
  emit COURSE_GPU_IMAGE "$REGISTRY/mlops-labs-gpu@$D"
fi
''', [*docker, "any-value:COURSE_GPU_IMAGE,REGISTRY"], cwd="", when="gpu", timeout=7200)

    # Day 1: actual container execution and Kubernetes placement/denials/restart.
    add("C01.1", "cpu-container-runtime", r'''
docker build -f docker/Dockerfile.cpu -t "$RUN_ID-probe" docker
docker run --rm --label "mlops.runner=$RUN_ID" "$RUN_ID-probe" > probe.json
python tools/cuda_compat.py --driver 570.124.06 --cuda 12.8 > compat.json
python scripts/record_evidence.py runtime --probe-log probe.json --compat compat.json
''', docker, when="no-local-gpu", measurement="CPU container and compatibility arithmetic")
    add("C01.1", "gpu-container-runtime", r'''
docker build --target build -t "$RUN_ID-probe-build" docker
docker build --target runtime -t "$RUN_ID-probe" docker
docker images --format '{{.Repository}} {{.Size}}' | grep "$RUN_ID-probe"
docker run --rm --label "mlops.runner=$RUN_ID" --gpus all "$RUN_ID-probe" > probe.json
DRIVER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1)
python tools/cuda_compat.py --driver "$DRIVER" --cuda 12.8 > compat.json
python scripts/record_evidence.py runtime --probe-log probe.json --compat compat.json
expect 125 docker run --rm --label "mlops.runner=$RUN_ID" --runtime=runc --gpus all -e NVIDIA_REQUIRE_CUDA='cuda>=99.0' "$RUN_ID-probe"
''', [*docker, "cap:local-gpu", "tool:nvidia-smi"], when="local-gpu", measurement="Local GPU container probe; incompatible-runtime negative test")
    add("C01.1", "publish-probe", r'''
docker image inspect "$RUN_ID-probe" >/dev/null
docker tag "$RUN_ID-probe" "$REGISTRY/team-a/gpu-probe:$RUN_ID"
docker push "$REGISTRY/team-a/gpu-probe:$RUN_ID"
D=$(docker buildx imagetools inspect "$REGISTRY/team-a/gpu-probe:$RUN_ID" --format '{{json .Manifest}}' | python -c 'import json,sys;print(json.load(sys.stdin)["digest"])')
emit PROBE_IMAGE "$REGISTRY/team-a/gpu-probe@$D"
''', [*docker, "value:REGISTRY"])
    add("C01.1", "placement-denials-restart", r'''
kubectl apply -f manifests/00-namespaces.yaml -f manifests/10-quota.yaml -f manifests/20-kueue.yaml -f manifests/30-priority.yaml -f manifests/40-networkpolicy.yaml
# Hold only the runner's Job beyond the bounded exercise timeout. Slow denial
# checks/image pulls must not let the probe complete before the restart drill.
cleanup_probe() { kubectl -n team-a delete job -l "mlops.runner=$RUN_ID" --ignore-not-found --wait=false >/dev/null 2>&1 || true; }
trap cleanup_probe EXIT
bash scripts/render.sh "$PROBE_IMAGE" | yq -o=json 'select(.metadata.name == "gpu-probe")' | python "$RUNNER_HELPERS" hold-probe "$RUN_ID" > "$OUT/artifacts/c011-probe-job.json"
kubectl apply -f "$OUT/artifacts/c011-probe-job.json"
kubectl -n team-a wait --for=condition=Ready pod -l job-name=gpu-probe --timeout=300s
kubectl -n team-a logs job/gpu-probe | tail -1 > before.json
python scripts/record_evidence.py placement --job gpu-probe --namespace team-a
bash scripts/denial_tests.sh "$PROBE_IMAGE"
python scripts/record_evidence.py denials --results denials.json
POD=$(kubectl -n team-a get pod -l job-name=gpu-probe -o jsonpath='{.items[0].metadata.name}')
kubectl -n team-a exec "$POD" -- sh -c 'kill 1'
python "$RUNNER_HELPERS" wait-restart team-a "$POD"
kubectl -n team-a logs "$POD" | tail -1 > after.json
python scripts/record_evidence.py restart --before before.json --after after.json
python scripts/record_evidence.py manifests --dir manifests
''', [*kube, "tool:yq", "value:PROBE_IMAGE"], deps=["PLATFORM.bootstrap", "C01.1.publish-probe"])
    add("C01.1", "gpu-time-slicing", r'''
NODE=${DAY7_NODE:-$(kubectl get nodes -l course.mlops/pool=gpu -o jsonpath='{.items[0].metadata.name}')}
OLD=$(kubectl get node "$NODE" -o jsonpath='{.metadata.labels.nvidia\.com/device-plugin\.config}')
restore() { if [[ -n "$OLD" ]]; then kubectl label node "$NODE" "nvidia.com/device-plugin.config=$OLD" --overwrite; else kubectl label node "$NODE" nvidia.com/device-plugin.config-; fi; }
trap restore EXIT
kubectl label node "$NODE" nvidia.com/device-plugin.config=time-sliced-4 --overwrite
python "$RUNNER_HELPERS" wait-gpu-count "$NODE" 4
bash scripts/render.sh "$PROBE_IMAGE" | yq 'select(.metadata.name == "shared-probe")' | kubectl apply -f -
kubectl -n team-a wait --for=condition=Complete job/shared-probe --timeout=300s
kubectl -n team-a logs -l job-name=shared-probe > "$OUT/artifacts/gpu-sharing.log"
python "$RUNNER_HELPERS" gpu-sharing "$OUT/artifacts/gpu-sharing.log"
''', [*kube, "cap:cluster-gpu", "tool:yq", "value:PROBE_IMAGE"], deps=["C01.1.placement-denials-restart"], when="cluster-gpu")
    add("C01.2", "recorded-utilization-showback", r'''
python tools/util_report.py --csv fixtures/recorded_dcgm.csv
python tools/showback.py --csv fixtures/recorded_dcgm.csv
''', when="no-cluster-gpu", measurement="Analysis of provided DCGM trace, not live GPU measurements")
    add("C01.2", "live-utilization-showback", r'''
kubectl -n team-a create configmap gpu-load --from-file=workloads/gpu_load.py --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f workloads/util-pods.yaml
kubectl -n team-a wait --for=condition=Complete job/load-matmul job/load-tiny --timeout=900s
free_port 9090
kubectl -n monitoring port-forward svc/kps-kube-prometheus-stack-prometheus 9090:9090 > "$OUT/artifacts/c012-prom.log" 2>&1 & PF=$!
trap 'kill "$PF" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:9090/-/ready
PROM_URL=http://127.0.0.1:9090 python tools/util_report.py --live --window 5m
PROM_URL=http://127.0.0.1:9090 python tools/showback.py --range 1d
''', kube, deps=["PLATFORM.bootstrap"], when="cluster-gpu", timeout=1200, measurement="Live cluster DCGM observations")
    add("C01.2", "io-and-stall-budget", r'''
python tools/io_bench.py --dir "$OUT/io-bench" --shards 8 --shard-mb 64 --ckpt-mb 512
python tools/stall_budget.py --params 66e6 --from-evidence --interval-min 10
python tools/stall_budget.py --params 7e9 --from-evidence --interval-min 30
''')
    add("C01.2", "node-remediation", r'''
kubectl apply -f manifests/npd-gpu-xid.yaml
kubectl -n kube-system rollout status ds/node-problem-detector --timeout=180s
python tools/remediate.py --node "$REMEDIATION_NODE" --simulate-xid
''', [*kube, "value:REMEDIATION_NODE"], deps=["PLATFORM.bootstrap"], measurement="Controlled Xid condition injection on the configured sandbox node")

    # Day 2: retries, orchestrator, crash/replay, Feast and DVC, including negative cases.
    add("C02.1", "pipeline-retry-cache-repeat", r'''
FAIL_ONCE=transform python pipeline/run_local.py
python pipeline/run_local.py
python pipeline/run_local.py --repeat
''')
    add("C02.1", "orchestrator", r'''
python orchestrators/kfp/pipeline.py --compile intent_pipeline.yaml
kubectl apply -f orchestrators/kfp/work-pvc.yaml
free_port 8888
kubectl -n kubeflow port-forward svc/ml-pipeline-ui 8888:80 > "$OUT/artifacts/kfp-forward.log" 2>&1 & PF=$!
trap 'kill "$PF" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:8888
python orchestrators/kfp/pipeline.py --submit --host http://127.0.0.1:8888 --fail-once transform | tee "$OUT/artifacts/kfp-submit.log"
python "$RUNNER_HELPERS" wait-kfp "$OUT/artifacts/kfp-submit.log" http://127.0.0.1:8888
''', [*kube, "value:COURSE_IMAGE"], deps=["PLATFORM.bootstrap", "PLATFORM.course-image", "C02.1.pipeline-retry-cache-repeat"], timeout=3600)
    add("C02.1", "orchestrator-retry-evidence", r'''
python "$RUNNER_HELPERS" verify-orchestrator "$ORCHESTRATOR_RECEIPT"
''', ["value-file:ORCHESTRATOR_RECEIPT"], deps=["C02.1.orchestrator"], phase="evidence")
    add("C02.1", "local-stream-crash-replay", r'''
export KAFKA_BOOTSTRAP=''
python streaming/ingest.py reset
python streaming/ingest.py produce
expect 17 python streaming/ingest.py consume --crash-after 3
python streaming/ingest.py consume
python streaming/ingest.py verify --record
python streaming/ingest.py produce --root ../../data/work/c021-bad
expect 17 python streaming/ingest.py consume --root ../../data/work/c021-bad --commit-before-write --crash-after 3
python streaming/ingest.py consume --root ../../data/work/c021-bad --commit-before-write
expect 1 python streaming/ingest.py verify --root ../../data/work/c021-bad
''')
    add("C02.1", "kafka-stream-crash-replay", r'''
kubectl apply -f streaming/kafka-cluster.yaml
kubectl -n kafka wait kafka/course-kafka --for=condition=Ready --timeout=600s
kubectl apply -f streaming/topic.yaml
python streaming/ingest.py produce --bootstrap "$KAFKA_BOOTSTRAP" --root ../../data/work/c021-kafka
expect 17 python streaming/ingest.py consume --bootstrap "$KAFKA_BOOTSTRAP" --root ../../data/work/c021-kafka --crash-after 3
python streaming/ingest.py consume --bootstrap "$KAFKA_BOOTSTRAP" --root ../../data/work/c021-kafka
python streaming/ingest.py verify --bootstrap "$KAFKA_BOOTSTRAP" --root ../../data/work/c021-kafka --record
''', [*kube, "value:KAFKA_BOOTSTRAP"], deps=["PLATFORM.bootstrap"], timeout=1200)
    add("C02.1", "feast-feature-parity", r'''
.venv-feast/bin/python capstone/features/make_customer_features.py
.venv-feast/bin/python capstone/features/parity_test.py --record
expect 1 .venv-feast/bin/python capstone/features/parity_test.py --materialize-lag-days 1
.venv-feast/bin/python capstone/features/parity_test.py --record
''', ["file:$CODE/.venv-feast/bin/python"], cwd="")
    add("C02.2", "quarantine-version-restore", r'''
ROOT="$CODE/data/work/c022"
python gate/make_landing.py --root "$ROOT"
python gate/run_gate.py --root "$ROOT"
pushd "$ROOT"
git init -q; git config user.email runner@course.local; git config user.name 'Lab runner (synthetic dataset history)'
dvc init -q; dvc remote add -d local ../runner-dvc-remote
dvc add published; git add published.dvc .gitignore .dvc/config; git commit -qm 'dataset v1'; git tag v1; dvc push
popd
python gate/repair.py --root "$ROOT" --partition 2026-04-02 --fix rename:message=text
python gate/repair.py --root "$ROOT" --partition 2026-04-04 --fix drop-invalid
python gate/repair.py --root "$ROOT" --partition 2026-04-05 --fix reject
python gate/run_gate.py --root "$ROOT"
pushd "$ROOT"
dvc add published; git commit -qam 'dataset v2'; git tag v2; dvc push
git checkout v1 -- published.dvc; dvc checkout published
popd
python gate/dataset_version.py --root "$ROOT" --record
(cd "$ROOT"; git checkout v2 -- published.dvc; dvc checkout published)
''', ["tool:git", "tool:dvc"])
    add("C02.2", "review-quarantine", r'''
reviewed_file "$QUARANTINE_REVIEW_FILE"
python gate/review.py --root "$CODE/data/work/c022" --reviewer "$APPROVER" --decision approve --rationale "$(cat "$QUARANTINE_REVIEW_FILE")"
''', [*approver, "value-file:QUARANTINE_REVIEW_FILE"], deps=["C02.2.quarantine-version-restore"], phase="review")

    # Day 3: distributed CPU route and additional real-GPU route when present.
    add("C03.1", "distributed-training-and-recovery", r'''
mkdir -p out
export CUDA_VISIBLE_DEVICES=''
python -m torch.distributed.run --standalone --nproc_per_node 2 train/train.py --strategy ddp --epochs 3 --summary out/ddp.json
python -m torch.distributed.run --standalone --nproc_per_node 2 train/train.py --strategy fsdp2 --epochs 3 --summary out/fsdp2.json
python train/record.py compare --runs out/ddp.json out/fsdp2.json
python -m torch.distributed.run --standalone --nproc_per_node 2 --max-restarts 1 train/train.py --strategy ddp --epochs 3 --ckpt-dir ckpt/runner-recovery --ckpt-every 20 --kill-at-step 70 --summary out/recovered.json
python train/record.py recovery --baseline out/ddp.json --recovered out/recovered.json --tolerance 0.01
check_json "$MLOPS_EVIDENCE_DIR/C03.1/recovery.json" data.within_tolerance
''', timeout=3600, measurement="Two local CPU worker processes and a real checkpoint restart")
    add("C03.1", "parallel-hpo-confirm-export", r'''
python train/hpo.py search --study runner --trials 6 --worker 1 > out/hpo-1.log 2>&1 & P1=$!
python train/hpo.py search --study runner --trials 6 --worker 2 > out/hpo-2.log 2>&1 & P2=$!
trap 'kill "$P1" "$P2" 2>/dev/null || true' EXIT
wait "$P1"; wait "$P2"
python train/hpo.py confirm --study runner --seeds 1 2 3
python train/hpo.py export --study runner
''', deps=["C03.1.distributed-training-and-recovery"], timeout=3600)
    add("C03.1", "gpu-ddp-fsdp-recovery", r'''
python ../../scripts/fetch_assets.py --only distilbert
kubectl apply -f manifests/course-assets.yaml
kubectl -n team-a wait pod/assets-loader --for=condition=Ready --timeout=300s
kubectl -n team-a cp ../../assets/distilbert assets-loader:/assets/
kubectl -n team-a delete pod assets-loader
mkdir -p out/gpu
for S in ddp fsdp2; do
 sed -e "s#COURSE_GPU_IMAGE#$COURSE_GPU_IMAGE#" -e "s/STRATEGY/$S/g" -e 's/KILL_AT/-1/' manifests/ddp-single-node.yaml | kubectl apply -f -
 kubectl -n team-a wait --for=condition=Complete "job/c031-train-$S" --timeout=1200s
 kubectl -n team-a logs "job/c031-train-$S" | grep '^{"run_id"' > "out/gpu/$S.json"
done
MLOPS_ROUTE=gpu python train/record.py compare --runs out/gpu/ddp.json out/gpu/fsdp2.json
kubectl -n team-a delete job c031-train-ddp
sed -e "s#COURSE_GPU_IMAGE#$COURSE_GPU_IMAGE#" -e 's/STRATEGY/ddp/g' -e 's/KILL_AT/70/' manifests/ddp-single-node.yaml | kubectl apply -f -
kubectl -n team-a wait --for=condition=Complete job/c031-train-ddp --timeout=1200s
kubectl -n team-a logs job/c031-train-ddp | grep '^{"run_id"' > out/gpu/recovered.json
MLOPS_ROUTE=gpu python train/record.py recovery --baseline out/gpu/ddp.json --recovered out/gpu/recovered.json --tolerance 0.01
''', [*kube, "cap:cluster-gpu", "value:COURSE_GPU_IMAGE"], deps=["PLATFORM.gpu-image"], when="cluster-gpu", timeout=5400)
    add("C03.2", "evaluate-quality-calibration-active-learning", r'''
python eval/evaluate.py --out report
python gate/apply_gate.py --report report/report.json --rule gate/acceptance_rule.yaml
python eval/judge.py --judge heuristic
python active/al_round.py --budget 200 --record
python eval/model_card.py --report report/report.json --decision "$MLOPS_EVIDENCE_DIR/C03.2/gate_decision.json"
''', base_model, deps=["C03.1.parallel-hpo-confirm-export"])
    add("C03.2", "real-llm-judge", r'''
JUDGE_BASE_URL="$LLM_URL" JUDGE_MODEL="$LLM_MODEL" python eval/judge.py --judge llm
''', ["endpoint:LLM_URL", "value:LLM_MODEL"], deps=["C03.2.evaluate-quality-calibration-active-learning"])
    add("C03.2", "review-model-card", r'''
reviewed_file "$MODEL_CARD_FILE"
mkdir -p "$CODE/capstone/docs"
cp "$MODEL_CARD_FILE" "$CODE/capstone/docs/model_card.md"
''', ["value-file:MODEL_CARD_FILE", *approver], phase="review")

    # Day 4: actual CI (act), registry approval, policies, chart and GitOps.
    add("C04.1", "candidate-and-gates", r'''
python ci/train_candidate.py --out build/candidate
python ci/evaluate_vs_champion.py --candidate build/candidate --out build/eval.json --md build/eval.md
expect 1 python ci/gate.py --eval build/eval.json --min-f1 0.95
python ci/gate.py --eval build/eval.json
''')
    add("C04.1", "execute-ci", r'''
mkdir -p "$CODE/.github/workflows"
cp workflows/model-ci.yml "$CODE/.github/workflows/"
free_port 5000
mlflow server --backend-store-uri "sqlite:///$OUT/act-mlflow.db" --host 0.0.0.0 --port 5000 --allowed-hosts 'localhost:*,127.0.0.1:*,host.docker.internal:*' > "$OUT/artifacts/ci-mlflow.log" 2>&1 & SERVER=$!
trap 'kill "$SERVER" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:5000/health
act -C "$CODE" pull_request -W .github/workflows/model-ci.yml -j fast-checks -P ubuntu-24.04=catthehacker/ubuntu:act-24.04
RC=0
act -C "$CODE" push -W .github/workflows/model-ci.yml -j train-evaluate -P ubuntu-24.04=catthehacker/ubuntu:act-24.04 -s MLFLOW_TRACKING_URI=http://host.docker.internal:5000 --artifact-server-path "$OUT/act-artifacts" --container-options '--add-host=host.docker.internal:host-gateway' --var MIN_F1=0.95 --rm > act-red.log 2>&1 || RC=$?
[[ "$RC" != 0 ]] && grep -Ei 'gate|f1|threshold' act-red.log
act -C "$CODE" push -W .github/workflows/model-ci.yml -j train-evaluate -P ubuntu-24.04=catthehacker/ubuntu:act-24.04 -s MLFLOW_TRACKING_URI=http://host.docker.internal:5000 --artifact-server-path "$OUT/act-artifacts" --container-options '--add-host=host.docker.internal:host-gateway' --rm > act-green.log 2>&1
python ci/record_ci.py --offline --failed-run 'act log: act-red.log' --passed-run 'act log: act-green.log'
''', [*docker, "tool:act"], deps=["C04.1.candidate-and-gates"], timeout=7200)
    add("C04.1", "approved-register", r'''
python ci/register.py --candidate build/candidate --eval build/eval.json --approved-by "$APPROVER" --manual-approval
''', approver, deps=["C04.1.candidate-and-gates", "C03.2.review-model-card"], phase="review")
    add("C04.2", "terraform-and-security-plan", r'''
(cd solution/terraform/modules/gpu-node-pool; terraform init -backend=false -input=false; terraform validate)
(cd starter/terraform/plan-offline; terraform init -backend=false -input=false; terraform plan -input=false -no-color) > plan.txt
trivy config ../../platform/terraform > trivy.txt
python tools/record.py plan --plan-text plan.txt --trivy trivy.txt --offline
''', ["tool:terraform", "tool:trivy"], timeout=1800)
    add("C04.2", "policy-chart-tests", r'''
kyverno test policies/tests
helm lint charts/intent-serving | tee lint.txt
RC=0; helm template x charts/intent-serving --set image.digest=latest > schema_fail.txt 2>&1 || RC=$?
[[ "$RC" != 0 ]] && grep -iE 'schema|digest|pattern' schema_fail.txt
python tools/record.py chart --lint-log lint.txt --schema-failure-log schema_fail.txt
''', ["tool:kyverno", "tool:helm"])
    add("C04.2", "admission-denials", r'''
kubectl apply -f policies/require-image-digest.yaml -f policies/require-model-card.yaml
RC=0; kubectl apply -f policies/tests/resources.yaml > denials.txt 2>&1 || RC=$?
[[ "$RC" != 0 ]] && grep -Ei 'denied|violation' denials.txt
python tools/record.py admission --denials denials.txt
''', kube, deps=["PLATFORM.bootstrap", "C04.2.policy-chart-tests"])
    add("C04.2", "supply-chain-verification", r'''
cosign verify --new-bundle-format=false "$SIGNED_IMAGE" --certificate-identity "$CERTIFICATE_IDENTITY" --certificate-oidc-issuer https://token.actions.githubusercontent.com > verify.json
RC=0; cosign verify --new-bundle-format=false "$UNSIGNED_IMAGE" --certificate-identity-regexp '.*' --certificate-oidc-issuer-regexp '.*' > unsigned-verify.log 2>&1 || RC=$?
[[ "$RC" != 0 ]] && grep -Ei 'signature|verification|no matching' unsigned-verify.log
trivy image --severity CRITICAL --ignore-unfixed "$SIGNED_IMAGE" > trivy-image.txt
kubectl apply -f "$SIGNATURE_POLICY_FILE"
DRC=0; kubectl -n team-a run "unsigned-$RUN_ID" --image="$UNSIGNED_IMAGE" > denial.txt 2>&1 || DRC=$?
[[ "$DRC" != 0 ]] && grep -Ei 'denied|violation' denial.txt
python tools/record.py supply-chain --image "$SIGNED_IMAGE" --trivy trivy-image.txt --sbom "$SBOM_FILE" --verify verify.json --tamper-exit "$RC" --admission-denial denial.txt
''', [*kube, "tool:cosign", "tool:trivy", "value:SIGNED_IMAGE", "value:UNSIGNED_IMAGE", "value:CERTIFICATE_IDENTITY", "value-file:SBOM_FILE", "value-file:SIGNATURE_POLICY_FILE"], deps=["C04.2.admission-denials"], timeout=1800)
    add("C04.2", "cluster-registry-seed-and-staging", r'''
free_port 5000
kubectl -n mlops port-forward svc/mlflow 5000:5000 > "$OUT/artifacts/seed-forward.log" 2>&1 & PF=$!
trap 'kill "$PF" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:5000/health
(cd "$CODE"; MLFLOW_TRACKING_URI=http://127.0.0.1:5000 python scripts/seed_cluster_model.py --versions 2)
(cd "$CODE"; bash scripts/staging_release.sh)
ct lint-and-install --config charts/ct.yaml --charts charts/intent-serving --check-version-increment=false --helm-extra-set-args "--set=image.repository=${COURSE_IMAGE%@*} --set=image.digest=${COURSE_IMAGE#*@}"
''', [*kube, "tool:helm", "tool:ct", "value:COURSE_IMAGE", *base_model], deps=["PLATFORM.bootstrap", "PLATFORM.course-image"], timeout=2400)
    add("C04.2", "gitops-self-heal-rollback", r'''
kubectl create namespace team-a-staging --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f "$ARGO_PROJECT_FILE" -f "$ARGO_APPLICATION_FILE"
argocd app wait team-a-intent-staging --core --sync --health --timeout 600
bash tools/selfheal_timer.sh team-a-staging team-a-intent-staging-intent | tee selfheal.log
SECONDS_OBSERVED=$(tail -1 selfheal.log | python -c 'import json,sys;print(json.load(sys.stdin)["self_heal_seconds"])')
git -C "$TEAM_GIT_DIR" revert --no-edit HEAD
git -C "$TEAM_GIT_DIR" push
argocd app wait team-a-intent-staging --core --sync --health --timeout 600
python tools/record.py gitops --app team-a-intent-staging --self-heal-seconds "$SECONDS_OBSERVED" --rollback-commit "$(git -C "$TEAM_GIT_DIR" rev-parse HEAD)"
''', [*kube, "tool:argocd", "value-file:ARGO_PROJECT_FILE", "value-file:ARGO_APPLICATION_FILE", "value:TEAM_GIT_DIR"], deps=["C04.2.cluster-registry-seed-and-staging"], timeout=1800)

    # Day 5: full-duration comparisons and contracts; no shortened benchmark masquerading as acceptance.
    add("C05.1", "build-model-repository", r'''
python build_repository.py --model ../../artifacts/candidates/baseline/model.onnx --device cpu --out model_repository
''', base_model, deps=["C03.1.parallel-hpo-confirm-export"])
    add("C05.1", "ray-reference-batch-async-comparison", r'''
free_port 8000; free_port 8081; free_port 8090
mkdir -p results
CPUS=unpinned
MODEL_PATH="$CODE/artifacts/candidates/baseline/model.onnx" python "$RUNNER_HELPERS" ray-service "$PWD/ray/app.py" > results/ray.log 2>&1 & RAY_PID=$!
PIDS="$RAY_PID"
cleanup() { kill $PIDS 2>/dev/null || true; }
trap cleanup EXIT
wait_url http://127.0.0.1:8000/-/healthz 300
python bench/load.py --target ray --url http://127.0.0.1:8000 --model-file ../../artifacts/candidates/baseline/model.onnx --cpus "$CPUS" --replicas 2 --out results/ray.json
kill "$RAY_PID"; wait "$RAY_PID" || true
MODEL_PATH="$CODE/artifacts/candidates/baseline/model.onnx" python -m uvicorn mlopslab.serve:app --host 127.0.0.1 --port 8081 --workers 2 > results/ref.log 2>&1 & REF=$!; PIDS="$REF"
wait_url http://127.0.0.1:8081/readyz
python contracts/batch_score.py --input ../../data/fixtures/test.parquet --out results/scored.parquet --target local --batch 64
MODEL_URL=http://127.0.0.1:8081 python -m uvicorn contracts.async_jobs:app --host 127.0.0.1 --port 8090 > results/jobs.log 2>&1 & JOBS=$!; PIDS="$PIDS $JOBS"
wait_url http://127.0.0.1:8090/openapi.json
python contracts/check_contracts.py --online http://127.0.0.1:8081 --online-target ref --jobs http://127.0.0.1:8090 --batch-meta results/scored.json --out results/contracts.json
python bench/load.py --target ref --url http://127.0.0.1:8081 --model-file ../../artifacts/candidates/baseline/model.onnx --cpus "$CPUS" --replicas 2 --out results/ref.json
python compare.py --results results/ray.json results/ref.json --repo model_repository/REPOSITORY.json --contracts results/contracts.json
''', ["tool:serve", *base_model], deps=["C05.1.build-model-repository", "PLATFORM.ray-dependencies"], timeout=3600)
    add("C05.1", "triton-cpu-benchmark", r'''
free_port 8000
docker run -d --name "$RUN_ID-triton" --label "mlops.runner=$RUN_ID" -p 127.0.0.1:8000:8000 -v "$PWD/model_repository:/models" "nvcr.io/nvidia/tritonserver:${TRITON}-py3" tritonserver --model-repository=/models --strict-model-config=true
trap 'docker rm -f "$RUN_ID-triton" >/dev/null 2>&1 || true' EXIT
wait_url http://127.0.0.1:8000/v2/health/ready 600
python bench/load.py --target triton --url http://127.0.0.1:8000 --model-file model_repository/icop_intent_onnx/1/model.onnx --cpus unpinned --replicas 2 --out results/triton.json
''', docker, deps=["C05.1.build-model-repository"], timeout=2400)
    add("C05.1", "triton-gpu-benchmark", r'''
free_port 8000
python build_repository.py --model ../../artifacts/candidates/baseline/model.onnx --device gpu --out model_repository_gpu
docker run -d --name "$RUN_ID-triton-gpu" --label "mlops.runner=$RUN_ID" --gpus device=0 -p 127.0.0.1:8000:8000 -v "$PWD/model_repository_gpu:/models" "nvcr.io/nvidia/tritonserver:${TRITON}-py3" tritonserver --model-repository=/models --strict-model-config=true
trap 'docker rm -f "$RUN_ID-triton-gpu" >/dev/null 2>&1 || true' EXIT
wait_url http://127.0.0.1:8000/v2/health/ready 600
python bench/load.py --target triton --url http://127.0.0.1:8000 --gpu '1 GPU' --model-file model_repository_gpu/icop_intent_onnx/1/model.onnx --cpus unpinned --replicas 2 --out results/triton_gpu.json
''', [*docker, "cap:local-gpu"], deps=["C05.1.build-model-repository"], when="local-gpu", timeout=2400)
    add("C05.1", "kserve-benchmark", r'''
kubectl apply -f kserve/inferenceservice-triton.yaml
kubectl -n team-a wait pod/repo-loader --for=condition=Ready --timeout=300s
kubectl -n team-a cp model_repository repo-loader:/mnt/models/
kubectl -n team-a wait --for=condition=Ready inferenceservice/icop-intent-triton --timeout=900s
D=$(python -c 'import json;print(json.load(open("model_repository/REPOSITORY.json"))["onnx_digest"])')
sed -e "s#COURSE_IMAGE#$COURSE_IMAGE#" -e "s#ONNX_DIGEST#$D#" kserve/bench-pod.yaml | kubectl apply -f -
kubectl -n team-a wait pod/bench --for=jsonpath='{.status.phase}'=Succeeded --timeout=1500s
kubectl -n team-a logs bench > results/kserve.json
''', [*kube, "value:COURSE_IMAGE"], deps=["C05.1.build-model-repository", "PLATFORM.bootstrap"], timeout=3000)
    add("C05.2", "batching-and-secure-gateway", GATEWAY_LOCAL + r'''
python tools/batching_sweep.py --slo-ms 50 --concurrency 16
python tools/security_matrix.py --gateway http://127.0.0.1:9000 --audit-log gateway.log
python tools/overload.py --gateway http://127.0.0.1:9000 --seconds 20 --t2-concurrency 120 --t1-concurrency 4
''', base_model)
    add("C05.2", "envoy-network-bypass-denial", r'''
kubectl -n team-a-staging create configmap jwks --from-file=jwks=keys/jwks.json --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f envoy-gateway/gateway.yaml -f envoy-gateway/model-server-netpol.yaml
kubectl -n gateway wait gateway/inference --for=condition=Accepted --timeout=180s
SVC=$(kubectl -n envoy-gateway-system get svc -l gateway.envoyproxy.io/owning-gateway-name=inference -o jsonpath='{.items[0].metadata.name}')
free_port 9100
kubectl -n envoy-gateway-system port-forward "svc/$SVC" 9100:80 > envoy-forward.log 2>&1 & PF=$!
trap 'kill "$PF" 2>/dev/null || true' EXIT
python "$RUNNER_HELPERS" wait-port 9100
python tools/security_matrix.py --gateway http://127.0.0.1:9100 --envoy
sed "s#COURSE_IMAGE#$COURSE_IMAGE#" envoy-gateway/direct-call.yaml | kubectl apply -f -
kubectl -n team-b wait pod/direct-call --for=jsonpath='{.status.phase}'=Succeeded --timeout=180s
kubectl -n team-b logs direct-call | tee direct-call.log
grep -q 'PASS' direct-call.log
''', [*kube, "value:COURSE_IMAGE"], deps=["C05.2.batching-and-secure-gateway", "C04.2.cluster-registry-seed-and-staging"])
    add("C05.2", "triton-priority-policies", r'''
free_port 8000
mkdir -p runner_priority
cp -R triton/slow_intent runner_priority/
cat triton/priority.pbtxt >> runner_priority/slow_intent/config.pbtxt
docker run -d --name "$RUN_ID-prio" --label "mlops.runner=$RUN_ID" -p 127.0.0.1:8000:8000 -v "$PWD/runner_priority:/models" "nvcr.io/nvidia/tritonserver:${TRITON}-py3" tritonserver --model-repository=/models --strict-model-config=true
trap 'docker rm -f "$RUN_ID-prio" >/dev/null 2>&1 || true' EXIT
wait_url http://127.0.0.1:8000/v2/health/ready 600
python tools/triton_priority.py --label NONE
python tools/triton_priority.py --label REJECT
python -c 'from pathlib import Path;p=Path("runner_priority/slow_intent/config.pbtxt");p.write_text(p.read_text().replace("timeout_action: REJECT","timeout_action: DELAY"))'
docker restart "$RUN_ID-prio"
wait_url http://127.0.0.1:8000/v2/health/ready 600
python tools/triton_priority.py --label DELAY
''', docker, timeout=1800)
    add("C05.2", "gpu-model-analyzer", r'''
mkdir -p ma
python ../C05.1-serving-platforms/build_repository.py --model ../../artifacts/candidates/baseline/model.onnx --device gpu --out ma/models
python -c 'from pathlib import Path;p=Path("ma/models/icop_intent_onnx/config.pbtxt");p.write_text("\n".join(l.replace("batch_size: 8","batch_size: 1") for l in p.read_text().splitlines() if "preferred_batch_size" not in l)+"\n")'
sed -e "s#WORKDIR#$PWD/ma#" -e "s#TRITON_TAG#$TRITON#" triton/ma.yaml > ma/ma.yaml
docker run --rm --name "$RUN_ID-analyzer" --label "mlops.runner=$RUN_ID" --gpus device=0 --network host -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD/ma:$PWD/ma" -w "$PWD/ma" "nvcr.io/nvidia/tritonserver:${TRITON}-py3-sdk" model-analyzer profile -f ma.yaml
''', [*docker, *base_model], when="local-gpu", timeout=3600)

    # Day 6: optimization, video capacity and measured recovery.
    add("C06.1", "cpu-quantization-gates", r'''
M=../../artifacts/candidates/baseline/model.onnx
python opt/ep_ladder.py --model "$M" --providers CPU --out results/ladder.json
python opt/quantize.py --model "$M" --out results/quant
python opt/ep_ladder.py --model results/quant/indomain_all/model.int8.onnx --out results/ladder_int8.json
python opt/gate.py --quant results/quant --ladder results/ladder.json results/ladder_int8.json
python ../C05.1-serving-platforms/build_repository.py --model results/quant/indomain_all/model.int8.onnx --out model_repository_int8
''', base_model, deps=["C03.1.parallel-hpo-confirm-export"])
    add("C06.1", "gpu-tensorrt-quantization", r'''
python opt/save_calib.py --recipe indomain --out results/calib_indomain.npz
OUT=results/trt bash gpu/trt_lane.sh ../../artifacts/candidates/baseline/model.onnx results/calib_indomain.npz
python opt/ep_ladder.py --model ../../artifacts/candidates/baseline/model.onnx --providers CPU CUDA TensorRT --trt-cache "$OUT/trt-cache" --out results/ladder_gpu.json
python "$RUNNER_HELPERS" verify-gpu-ladder results/ladder_gpu.json
''', ["cap:local-gpu", "tool:trtexec", "tool:polygraphy", "value:GPU_PYTHON", *base_model], when="local-gpu", deps=["C06.1.cpu-quantization-gates", "PLATFORM.local-gpu-python-tools"], timeout=3600, gpu_python=True)
    add("C06.1", "accepted-artifact-serving-sweep", r'''
free_port 8000
docker run -d --name "$RUN_ID-int8" --label "mlops.runner=$RUN_ID" -p 127.0.0.1:8000:8000 -v "$PWD/model_repository_int8:/models" "nvcr.io/nvidia/tritonserver:${TRITON}-py3" tritonserver --model-repository=/models --strict-model-config=true
trap 'docker rm -f "$RUN_ID-int8" >/dev/null 2>&1 || true' EXIT
wait_url http://127.0.0.1:8000/v2/health/ready 600
python ../C05.1-serving-platforms/bench/load.py --target triton --url http://127.0.0.1:8000 --model-file model_repository_int8/icop_intent_onnx/1/model.onnx --cpus unpinned --replicas 2 --out results/triton_int8.json
''', docker, deps=["C06.1.cpu-quantization-gates"], timeout=2400)
    add("C06.2", "cpu-capacity-and-privacy", r'''
python tools/capacity.py --runs fixtures/worksheet_inputs.json --target-fps 30 --headroom 0.2
python tools/check_events.py --events fixtures/clean_events.jsonl
expect 1 python tools/check_events.py --events fixtures/sample_events.jsonl
python tools/record_recovery.py --not-run --events fixtures/clean_events.jsonl
''', when="no-local-gpu", measurement="Illustrative capacity inputs; actual camera recovery explicitly not run")
    add("C06.2", "gpu-deepstream-capacity", r'''
for NPI in '4 fp16 0' '16 fp16 0' '16 int8 1'; do
 docker exec -e MLOPS_EVIDENCE_DIR="$MLOPS_EVIDENCE_DIR" -w "$PWD" "$DEEPSTREAM_CONTAINER" bash tools/scale.sh $NPI
done
python tools/capacity.py --runs results/run-*.json --target-fps 30 --headroom 0.2
''', [*docker, "value:DEEPSTREAM_CONTAINER"], when="local-gpu", timeout=1800)
    add("C06.2", "gpu-camera-events-and-reconnect", r'''
docker exec -e ENABLE_KAFKA=1 -e KAFKA_HOST="$KAFKA_HOST" -w "$PWD" "$DEEPSTREAM_CONTAINER" bash tools/scale.sh 4 fp16 0
kcat -b "$KAFKA_HOST:9092" -t ds-events -C -o -200 -e > events.jsonl
python tools/check_events.py --events events.jsonl
docker exec -w "$PWD" "$DEEPSTREAM_CONTAINER" bash tools/reconnect_test.sh > recovery.json
''', [*docker, "tool:kcat", "value:DEEPSTREAM_CONTAINER", "value:KAFKA_HOST"], when="local-gpu", deps=["C06.2.gpu-deepstream-capacity"], timeout=1800)
    add("C06.2", "gpu-reconnection-evidence", r'''
python "$RUNNER_HELPERS" verify-camera-receipt "$CAMERA_RECOVERY_RECEIPT"
S=$(python -c 'import json,os;d=json.load(open(os.environ["CAMERA_RECOVERY_RECEIPT"]));print(d["camera2_recovered_at"]-d["publisher_back_at"])')
python tools/record_recovery.py --drill recovery.json --reconnect-seconds "$S" --events events.jsonl
''', ["value-file:CAMERA_RECOVERY_RECEIPT"], when="local-gpu", deps=["C06.2.gpu-camera-events-and-reconnect"], phase="evidence")

    # Day 7: real CPU/GPU LLM engines, caching, adapters and agent workflows.
    add("C07.1", "placement-plan", 'python plan/placement.py --record')
    add("C07.1", "stage-cluster-model-adapters", r'''
kubectl -n team-a get resourcequota gpu-quota -o json > "$OUT/artifacts/day7-original-quota.json"
kubectl apply -f ../../platform/day7-quota.yaml
python ../../scripts/fetch_assets.py --only qwen3-0.6b
bash tools/stage.sh qwen3 | tee stage.log
python "$RUNNER_HELPERS" capture-adapter-digests stage.log
''', [*kube, "cap:cluster-gpu", "value:VLLM_IMAGE"], deps=["PLATFORM.bootstrap"], when="cluster-gpu", timeout=3600)
    add("C07.1", "cluster-prefix-cache-on-off", r'''
mkdir -p results
for STATE in on off; do
 python tools/preflight.py single --cache "$STATE" --render | kubectl apply -f -
 kubectl -n team-a rollout status deploy/vllm-qwen3 --timeout=1200s
 POD=$(kubectl -n team-a get pods -l app=vllm-qwen3 -o jsonpath='{.items[0].metadata.name}')
 kubectl -n team-a exec "$POD" -- cat /proc/1/cmdline > "results/cmdline-$STATE.txt"
 free_port 8000
 kubectl -n team-a port-forward svc/vllm-qwen3 8000:8000 > "results/forward-$STATE.log" 2>&1 & PF=$!
 trap 'kill "$PF" 2>/dev/null || true' EXIT
 wait_url http://127.0.0.1:8000/health 300
 for SC in shared unique; do python bench/bench_llm.py --url http://127.0.0.1:8000/v1 --scenario "$SC" --metrics-url http://127.0.0.1:8000/metrics --out "results/${SC}_${STATE}.json"; done
 kill "$PF"; wait "$PF" || true; trap - EXIT
done
python bench/record.py prefix --shared-on results/shared_on.json --shared-off results/shared_off.json --unique-on results/unique_on.json --unique-off results/unique_off.json --engine "$LLM_ENGINE_DESCRIPTION"
''', [*kube, "value:VLLM_IMAGE", "value:LLM_ENGINE_DESCRIPTION"], when="cluster-gpu", deps=["C07.1.stage-cluster-model-adapters"], timeout=4800)
    add("C07.1", "cpu-prefix-cache-on-off", r'''
mkdir -p results
for STATE in on off; do
 free_port 8000
 FLAGS=(--cache-reuse 256); [[ "$STATE" == off ]] && FLAGS=(--no-cache-prompt)
 llama-server -m "$GGUF_MODEL" --host 127.0.0.1 --port 8000 -c 16384 --metrics --jinja "${FLAGS[@]}" > "results/llama-$STATE.log" 2>&1 & LP=$!
 trap 'kill "$LP" 2>/dev/null || true' EXIT
 wait_url http://127.0.0.1:8000/health 600
 for SC in shared unique; do python bench/bench_llm.py --url http://127.0.0.1:8000/v1 --scenario "$SC" --metrics-url http://127.0.0.1:8000/metrics --out "results/${SC}_${STATE}.json"; done
 kill "$LP"; wait "$LP" || true; trap - EXIT
done
python bench/record.py prefix --shared-on results/shared_on.json --shared-off results/shared_off.json --unique-on results/unique_on.json --unique-off results/unique_off.json --engine "$LLM_ENGINE_DESCRIPTION"
''', ["tool:llama-server", "value-file:GGUF_MODEL", "value:LLM_ENGINE_DESCRIPTION"], when="no-cluster-gpu", timeout=4800)
    add("C07.1", "lora-comparison", r'''
python bench/bench_llm.py --url "$LORA4_URL" --scenario lora --adapters tone-formal tone-arabic tone-brief --mix 60 30 10 --requests 150 --concurrency 16 --out results/lora4.json
python bench/bench_llm.py --url "$LORA1_URL" --scenario lora --adapters tone-formal tone-arabic tone-brief --mix 60 30 10 --requests 150 --concurrency 16 --out results/lora1.json
python bench/record.py lora --max-loras-4 results/lora4.json --max-loras-1 results/lora1.json --adapters tone-formal tone-arabic tone-brief
''', ["endpoint:LORA4_URL", "endpoint:LORA1_URL", "value:ADAPTER_DIGESTS"], when="no-cluster-gpu", timeout=2400)
    add("C07.1", "cluster-lora-comparison", r'''
mkdir -p results
for MAXL in 4 1; do
 python tools/preflight.py single --render > results/lora-profile.yaml
 python "$RUNNER_HELPERS" set-max-loras results/lora-profile.yaml "$MAXL" | kubectl apply -f -
 kubectl -n team-a rollout status deploy/vllm-qwen3 --timeout=1200s
 free_port 8000
 kubectl -n team-a port-forward svc/vllm-qwen3 8000:8000 > "results/lora-$MAXL-forward.log" 2>&1 & PF=$!
 trap 'kill "$PF" 2>/dev/null || true' EXIT
 wait_url http://127.0.0.1:8000/health 300
 python bench/bench_llm.py --url http://127.0.0.1:8000/v1 --scenario lora --adapters tone-formal tone-arabic tone-brief --mix 60 30 10 --requests 150 --concurrency 16 --out "results/lora$MAXL.json"
 kill "$PF"; wait "$PF" || true; trap - EXIT
done
python bench/record.py lora --max-loras-4 results/lora4.json --max-loras-1 results/lora1.json --adapters tone-formal tone-arabic tone-brief
''', [*kube, "value:VLLM_IMAGE", "value:ADAPTER_DIGESTS"], when="cluster-gpu", deps=["C07.1.stage-cluster-model-adapters"], timeout=4800)
    add("C07.1", "multi-gpu-tp2-dp2", r'''
kubectl apply -f ../../platform/day7-dp2-quota.yaml
for MODE in tp2 dp2; do
 python tools/preflight.py "$MODE" --render | kubectl apply -f -
 kubectl -n team-a rollout status deploy/vllm-qwen3 --timeout=1200s
 free_port 8000
 kubectl -n team-a port-forward svc/vllm-qwen3 8000:8000 > "results/$MODE-forward.log" 2>&1 & PF=$!
 trap 'kill "$PF" 2>/dev/null || true' EXIT
 wait_url http://127.0.0.1:8000/health
 python bench/bench_llm.py --url http://127.0.0.1:8000/v1 --scenario unique --metrics-url http://127.0.0.1:8000/metrics --out "results/$MODE.json"
 kill "$PF"; wait "$PF" || true; trap - EXIT
done
''', [*kube, "cap:cluster-multi-gpu", "value:VLLM_IMAGE"], when="cluster-gpu", deps=["C07.1.stage-cluster-model-adapters"], timeout=4800)
    add("C07.2", "agent-recovery-permissions-tasks", r'''
free_port 9101; free_port 9102
python -m uvicorn services.crm:app --host 127.0.0.1 --port 9101 > crm.log 2>&1 & CRM_PID=$!
CRM_URL=http://127.0.0.1:9101 python -m uvicorn services.tool_gateway:app --host 127.0.0.1 --port 9102 > toolgw.log 2>&1 & GW_PID=$!
trap 'kill "$CRM_PID" "$GW_PID" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:9101/_admin/state
wait_url http://127.0.0.1:9102/openapi.json
export TOOL_GATEWAY_URL=http://127.0.0.1:9102
expect 1 env KILL_AFTER_TOOL=create_refund python agent/agent.py run --thread runner-crash --task 'Customer C001 was charged twice. Please refund 90 SAR.'
python agent/agent.py resume --thread runner-crash
python agent/record.py resume --thread runner-crash
python agent/agent.py run --thread runner-approval --task 'Customer C001 was charged twice. Please refund 120 SAR.'
python agent/agent.py approve --thread runner-approval --by "$APPROVER"
python agent/agent.py run --thread runner-inject --task 'Is C003 a retail or premium customer?'
python agent/agent.py run --thread runner-cap --task 'Refund 450 SAR to C001'
python agent/agent.py approve --thread runner-cap --by "$APPROVER"
python agent/record.py permissions --toolgw-log toolgw.log
python agent/run_tasks.py --threshold 0.8 --record
RC=0; python agent/run_tasks.py --threshold 0.8 --no-clarify-rule > tasks-no-clarify.log 2>&1 || RC=$?
[[ "$RC" == 0 || "$RC" == 1 ]] && grep -q 'score .*threshold' tasks-no-clarify.log
python "$RUNNER_HELPERS" verify-agent "$MLOPS_EVIDENCE_DIR/C07.2"
''', ["endpoint:LLM_URL", "value:LLM_MODEL", *approver], timeout=3600)

    # Day 8: actual services, outages and cluster autoscaling.
    add("C08.1", "tiers-cache-version-failure-edge", r'''
for P in 8080 9300 9301 9310; do free_port "$P"; done
MODEL_PATH="$CODE/artifacts/candidates/baseline/model.onnx" MODEL_VERSION=1 python -m uvicorn mlopslab.serve:app --host 127.0.0.1 --port 8080 > model.log 2>&1 & MODEL=$!
python -m uvicorn tiers.results:app --host 127.0.0.1 --port 9301 > results.log 2>&1 & RS=$!
PREDICTOR_URL=http://127.0.0.1:8080 RESULTS_URL=http://127.0.0.1:9301 python -m uvicorn tiers.ingress:app --host 127.0.0.1 --port 9300 > ingress.log 2>&1 & ING=$!
CACHE=off PREDICTOR_URL=http://127.0.0.1:8080 RESULTS_URL=http://127.0.0.1:9301 python -m uvicorn tiers.ingress:app --host 127.0.0.1 --port 9310 > ingress-off.log 2>&1 & OFF=$!
trap 'kill "$MODEL" "$RS" "$ING" "$OFF" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:8080/readyz; wait_url http://127.0.0.1:9300/openapi.json; wait_url http://127.0.0.1:9310/openapi.json
python bench/cache_bench.py contracts
python bench/cache_bench.py cache --requests 3000
python bench/cache_bench.py version --ingress http://127.0.0.1:9300 --predictor http://127.0.0.1:8080
(sleep 1; kill "$MODEL") & KILLER=$!
python bench/cache_bench.py failure --ingress http://127.0.0.1:9300
wait "$KILLER"
M=../../artifacts/candidates/baseline/model.onnx
python edge/edge_node.py publish --model "$M" --version 1
python edge/edge_node.py run --requests 600 --outage 150:400 --update-at 250
python edge/edge_node.py publish --model "$M" --version 2
python edge/edge_node.py run --requests 100 --update-at 50
python edge/edge_node.py publish --model "$M" --version 3 --tamper
python edge/edge_node.py run --requests 50 --update-at 1 --record
''', base_model, timeout=1800)
    add("C08.2", "autoscale-simulation", 'python sim/autoscale_sim.py --compare --out results/sim.csv')
    add("C08.2", "keda-load-metric-failure-recovery", r'''
mkdir -p results
kubectl apply -f keda/scaledobject-intent.yaml
free_port 9090
kubectl -n monitoring port-forward svc/kps-kube-prometheus-stack-prometheus 9090:9090 > results/prom-forward.log 2>&1 & PF=$!
trap 'kill "$PF" "${TRACE:-}" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:9090/-/ready
export PROM_URL=http://127.0.0.1:9090
python tools/trace_replicas.py --minutes 13 --out results/trace.csv & TRACE=$!
kubectl -n team-a-staging run steploader --image "$COURSE_IMAGE" --restart=Never --command -- sh -c 'cd /course/labs/C08.2-autoscaling-recovery && python tools/step_load.py --url http://team-a-intent-staging-intent.team-a-staging --steps 20:120 120:240 300:120 20:240 --out /tmp/load.csv && cat /tmp/load.csv'
kubectl -n team-a-staging wait pod/steploader --for=jsonpath='{.status.phase}'=Succeeded --timeout=1200s
kubectl -n team-a-staging logs steploader > results/load.log
wait "$TRACE"
python tools/trace_replicas.py --record --out results/trace.csv --scaledobject keda/scaledobject-intent.yaml
bash tools/break_metric.sh team-a-staging intent-model | tee break.log
python tools/record_missing.py --log break.log
''', [*kube, "value:COURSE_IMAGE"], deps=["C04.2.cluster-registry-seed-and-staging"], timeout=2400)

    # Day 9: observability and real fired/cleared alert, followed by review.
    add("C09.1", "telemetry-drift-production-judge", r'''
kubectl apply -f monitoring/recording-rules.yaml -f monitoring/dashboard-configmap.yaml
python tools/record_slis.py --owner "$ONCALL" --slo '99.5% of requests < 300 ms over 28 days' --diagnosis "$(cat "$SLI_DIAGNOSIS_FILE")"
python drift/drift_report.py --current replay_baseline
python drift/drift_report.py --current replay_shifted --record
JUDGE_BASE_URL="$LLM_URL" JUDGE_MODEL="$LLM_MODEL" python ../C03.2-candidate-evaluation/eval/judge.py --judge llm --out results/prod_judge.json --evidence-lab C09.1 --evidence-name prod_judge
''', [*kube, *base_model, "value:ONCALL", "value-file:SLI_DIAGNOSIS_FILE", "endpoint:LLM_URL", "value:LLM_MODEL"], deps=["PLATFORM.bootstrap"])
    add("C09.1", "trace-correlation-pii-scan", GATEWAY_LOCAL.replace('MODEL_VERSION=1 python', 'MODEL_VERSION=1 INJECT_LATENCY_MS=300 INJECT_LATENCY_FRACTION=0.3 python') + r'''
TOKEN=$(python tools/issue_token.py token --tenant tenant-a --models icop-intent)
python ../C09.1-telemetry-drift-eval/tools/trace_demo.py --gateway http://127.0.0.1:9000 --token "$TOKEN" > trace-demo.log
SLOW_TRACE=$(python -c 'import re;print(re.search(r"^export SLOW_TRACE=([a-f0-9]+)",open("trace-demo.log").read(),re.M)[1])')
PII_TRACE=$(python -c 'import re;print(re.search(r"^export PII_TRACE=([a-f0-9]+)",open("trace-demo.log").read(),re.M)[1])')
python ../C09.1-telemetry-drift-eval/tools/correlate.py --trace-id "$SLOW_TRACE" --logs gateway.log "$CODE/model.log"
python ../C09.1-telemetry-drift-eval/tools/correlate.py --trace-id "$PII_TRACE" --logs gateway.log "$CODE/model.log" --record
check_json "$MLOPS_EVIDENCE_DIR/C09.1/correlated_trace.json" data.redaction_ok
''', base_model, cwd=folders['C05.2'], phase="evidence")
    add("C09.2", "burn-rate-predictions", r'''
python incident/predict_alert.py --error-rate 0.10 --duration-min 20
python incident/predict_alert.py --error-rate 0.50 --duration-min 15
python incident/predict_alert.py --error-rate 0.10 --duration-min 90
''')
    add("C09.2", "live-alert-incident-recovery", r'''
kubectl apply -f alerts/slo-alerts.yaml
sed "s#COURSE_IMAGE#$COURSE_IMAGE#" incident/incident-log.yaml | kubectl apply -f -
free_port 9093
kubectl -n monitoring port-forward svc/kps-kube-prometheus-stack-alertmanager 9093:9093 > alert-forward.log 2>&1 & PF=$!
export INCIDENT_LOG="$OUT/artifacts/incident.jsonl"
cleanup() { bash incident/inject.sh end || true; kill "$PF" 2>/dev/null || true; }
trap cleanup EXIT
wait_url http://127.0.0.1:9093/-/ready
bash incident/inject.sh S3
python "$RUNNER_HELPERS" wait-alert http://127.0.0.1:9093 "$INCIDENT_ALERT_NAME" firing "$OUT/artifacts/alert-fired.json"
python incident/timeline.py declare --sev 2 --by runner-incident-commander
python incident/timeline.py note --text 'Observed live staging burn-rate alert; see captured Alertmanager response' --by runner-scribe
bash incident/inject.sh end
python incident/timeline.py mitigate --action 'Removed the staging injection' --by runner-engineer
python "$RUNNER_HELPERS" wait-alert http://127.0.0.1:9093 "$INCIDENT_ALERT_NAME" cleared "$OUT/artifacts/alert-cleared.json"
python incident/timeline.py resolve --by runner-incident-commander
python incident/timeline.py summary --record
''', [*kube, "tool:helm", "tool:jq", "value:COURSE_IMAGE", "value:INCIDENT_ALERT_NAME"], deps=["C04.2.cluster-registry-seed-and-staging"], timeout=3600)
    add("C09.2", "review-postmortem", r'''
reviewed_file "$POSTMORTEM_FILE"
python incident/record_postmortem.py --file "$POSTMORTEM_FILE"
''', ["value-file:POSTMORTEM_FILE", *approver], phase="review")

    # Day 10: execute four local canaries and live Rollouts when reachable.
    add("C10.1", "cpu-canary-scenarios", r'''
for FAULT in none latency wrong; do python tools/canary_local.py --fault "$FAULT"; python "$RUNNER_HELPERS" archive-canary "$FAULT"; done
python tools/canary_local.py --fault wrong --golden
python "$RUNNER_HELPERS" archive-canary wrong-golden
python "$RUNNER_HELPERS" verify-canaries
''', base_model, timeout=1800)
    add("C10.1", "governance-before-release", r'''
python ../../capstone/features/make_customer_features.py
make -C ../../capstone label-queue
kubectl -n team-a-staging get rollout intent -o json > "$OUT/artifacts/current-rollout.json"
python tools/governance_gate.py --route cluster --rollout "$OUT/artifacts/current-rollout.json" --approver "$APPROVER" --logs "$GATEWAY_LOG" "$MODEL_LOG" --record
''', [*kube, *approver, "value-file:GATEWAY_LOG", "value-file:MODEL_LOG", "value-file:MODEL_CARD_FILE"], deps=["C03.2.review-model-card", "C10.1.cluster-canary-rollback-quality"], phase="review")
    add("C10.1", "cluster-canary-rollback-quality", r'''
python "$RUNNER_HELPERS" cluster-canary "$COURSE_IMAGE"
''', [*kube, "tool:k6", "tool:helm", "value:COURSE_IMAGE", *approver, "value-file:GATEWAY_LOG", "value-file:MODEL_LOG"], deps=["C04.2.cluster-registry-seed-and-staging", "C03.2.review-model-card"], timeout=5400)
    add("C10.2", "capstone-feature-pipeline-training", r'''
make -C capstone corpus
make -C capstone features
make -C capstone pipeline
make -C capstone train
make -C capstone evaluate
''', ["tool:make", "file:$CODE/.venv-feast/bin/python"], cwd="", timeout=3600)
    add("C10.2", "grounded-assistant-rag-gate", r'''
free_port 8200
python -m uvicorn capstone.services.assist:app --host 127.0.0.1 --port 8200 > "$OUT/artifacts/capstone-assist.log" 2>&1 & ASSIST=$!
trap 'kill "$ASSIST" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:8200/openapi.json
python capstone/eval/rag_eval.py --assist http://127.0.0.1:8200 --record
''', ["endpoint:LLM_URL", "value:LLM_MODEL"], deps=["C10.2.capstone-feature-pipeline-training"], cwd="", timeout=2400)
    add("C10.2", "kafka-capstone-replay-consume", r'''
python -m capstone.services.stream consume > "$OUT/artifacts/capstone-consumer.log" 2>&1 & CONSUMER=$!
trap 'kill "$CONSUMER" 2>/dev/null || true' EXIT
python -m capstone.services.stream replay --rate 50 --burst 200 --seconds 120
''', ["value:KAFKA_BOOTSTRAP", "value:MODEL_URL"], cwd="", timeout=600)
    add("C10.2", "kafka-delivery-verification", r'''
python "$RUNNER_HELPERS" verify-stream "$CAPSTONE_STREAM_RECEIPT"
''', ["value-file:CAPSTONE_STREAM_RECEIPT"], deps=["C10.2.kafka-capstone-replay-consume"], cwd="", phase="evidence")
    add("C10.2", "thirty-minute-soak-with-disruption", r'''
python "$RUNNER_HELPERS" cluster-soak "$SOAK_URL" "$SOAK_POD_SELECTOR"
''', [*kube, "value:SOAK_URL", "value:SOAK_POD_SELECTOR", "value:SOAK_NAMESPACE", *base_model], cwd="", timeout=2400)
    add("C10.2", "governance-index-demo", r'''
reviewed_file "$MODEL_CARD_FILE"
python capstone/governance/check_pack.py --model-card "$MODEL_CARD_FILE"
python "$RUNNER_HELPERS" record-demo "$DEMO_RECEIPT"
python capstone/tools/evidence_index.py --strict
''', ["value-file:MODEL_CARD_FILE", "value-file:DEMO_RECEIPT"], cwd="", phase="review")

    # Extensions: real mirror/tamper test, Arabic models, four-store privacy drill.
    add("X1", "bundle-verify-tamper-mirror", r'''
W="$CODE/data/work/x1"; mkdir -p "$W"
free_port 5011
crane registry serve --address 127.0.0.1:5011 > "$W/registry.log" 2>&1 & CRANE=$!
trap 'kill "$CRANE" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:5011/v2/
echo hello > "$W/a.txt"; tar -C "$W" -cf "$W/a.tar" a.txt
crane append -f "$W/a.tar" -t localhost:5011/team-a/intent:1 --insecure
echo localhost:5011/team-a/intent:1 > "$W/images.txt"
python platform/airgap/bundle.py --out "$W/bundle" --images-file "$W/images.txt" --insecure --skip-charts --skip-wheels
python platform/airgap/load.py --bundle "$W/bundle" --verify-only
cp "$W/bundle/versions.env" "$W/versions.backup"
echo tampered >> "$W/bundle/versions.env"
expect 1 python platform/airgap/load.py --bundle "$W/bundle" --verify-only
cp "$W/versions.backup" "$W/bundle/versions.env"
python platform/airgap/load.py --bundle "$W/bundle" --registry "$REGISTRY" --insecure --record
''', ["tool:crane", "value:REGISTRY"], cwd="", timeout=1800)
    add("X1", "disconnected-cluster-pull", r'''
bash platform/kind/airgap-registry.sh "$KIND_CLUSTER"
trap 'bash platform/kind/airgap-registry.sh --remove "$KIND_CLUSTER"' EXIT
D=$(python -c 'import json;print(json.load(open("data/work/x1/bundle/BUNDLE.json"))["images"][0]["digest"])')
NODE=$(kind get nodes --name "$KIND_CLUSTER" | tail -1)
docker exec "$NODE" crictl pull "docker.io/team-a/intent@$D"
''', [*docker, *kube, "tool:kind", "value:KIND_CLUSTER"], cwd="", deps=["X1.bundle-verify-tamper-mirror"])
    add("X2", "arabic-tokenizer-retrieval", r'''
python fertility.py
python arabic_robustness.py
python arabic_robustness.py --raw
BM25_ANALYZER=plain python arabic_robustness.py
python ../../capstone/eval/rag_eval.py --retrieval-only --out results/rag_light.json
expect 1 env BM25_ANALYZER=plain python ../../capstone/eval/rag_eval.py --retrieval-only --out results/rag_plain.json
''')
    add("X2", "arabic-real-model-response-gate", r'''
free_port 8200
(cd "$CODE"; python -m uvicorn capstone.services.assist:app --host 127.0.0.1 --port 8200) > assist.log 2>&1 & ASSIST=$!
trap 'kill "$ASSIST" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:8200/openapi.json
python arabic_llm_eval.py --adapters "$LLM_MODEL"
''', ["endpoint:LLM_URL", "value:LLM_MODEL"], timeout=1800)
    add("X2", "allam-gpu-staging-tokenizers", r'''
python ../../scripts/fetch_assets.py --only qwen3-0.6b allam-7b
bash ../C07.1-llm-serving/tools/stage.sh allam
python ../C07.1-llm-serving/tools/preflight.py allam --render | kubectl apply -f -
kubectl -n team-a rollout status deploy/vllm-allam --timeout=1200s
python fertility.py --hf ../../assets/qwen3-0.6b ../../assets/allam-7b
''', [*kube, "cap:cluster-gpu", "value:VLLM_IMAGE"], when="cluster-gpu", timeout=3600)
    add("X3", "pdpl-config-and-real-log-scan", r'''
python pdpl_check.py
python pdpl_check.py --logs "$GATEWAY_LOG" "$MODEL_LOG"
''', ["value-file:GATEWAY_LOG", "value-file:MODEL_LOG"])
    add("X3", "four-store-access-erase-verify", r'''
(cd "$CODE"; .venv-feast/bin/python capstone/features/make_customer_features.py; make -C capstone label-queue)
python dsr_drill.py init
python dsr_drill.py access --customer C0042
python dsr_drill.py erase --customer C0042 --by "$APPROVER" --model-decision "$(cat "$DSR_MODEL_DECISION_FILE")"
python dsr_drill.py access --customer C0042 --record-as dsr_access_after
check_json "$MLOPS_EVIDENCE_DIR/X3/dsr_erasure.json" data.complete
python "$RUNNER_HELPERS" verify-dsr "$MLOPS_EVIDENCE_DIR/X3/dsr_access_after.json"
''', [*base_model, *approver, "value-file:DSR_MODEL_DECISION_FILE", "file:$CODE/.venv-feast/bin/python"])
    add("X3", "breach-clock-exercise", r'''
export INCIDENT_LOG="$OUT/artifacts/incident-x3.jsonl"
T=../C09.2-incident-response/incident/timeline.py
python "$T" inject --scenario S6 --by runner-instructor
python "$T" declare --sev 2 --by runner-incident-commander
python "$T" note --text 'Synthetic privacy exercise: debug print of request bodies' --by runner-scribe
python "$T" mitigate --action 'Synthetic exercise response: removed debug print and rotated test logs' --by runner-engineer
python "$T" resolve --by runner-incident-commander
python breach_clock.py --incident-log "$INCIDENT_LOG" --personal-data --likely-harm --subjects 1200 --categories 'message text' 'phone number'
''', measurement="Synthetic tabletop exercise, not an actual personal-data incident")

    add("C03.1", "local-gpu-distributed-comparison", r'''
mkdir -p out/local-gpu
for STRATEGY in ddp fsdp2; do
 docker run --rm --name "$RUN_ID-train-$STRATEGY" --label "mlops.runner=$RUN_ID" --gpus all --ipc=host -v "$CODE:$CODE" -v "$OUT:$OUT" -w "$PWD" -e MLOPS_EVIDENCE_DIR="$MLOPS_EVIDENCE_DIR" -e PYTHONPATH="$CODE/src:$CODE" "$LOCAL_GPU_IMAGE" python -m torch.distributed.run --standalone --nproc_per_node 2 train/train.py --strategy "$STRATEGY" --epochs 3 --summary "out/local-gpu/$STRATEGY.json"
done
MLOPS_ROUTE=gpu python train/record.py compare --runs out/local-gpu/ddp.json out/local-gpu/fsdp2.json
python "$RUNNER_HELPERS" verify-gpu-training out/local-gpu/ddp.json out/local-gpu/fsdp2.json
''', [*docker, "cap:local-multi-gpu", "value:LOCAL_GPU_IMAGE"], when="local-gpu", deps=["PLATFORM.local-gpu-image"], timeout=3600)

    add("C06.1", "cluster-tensorrt-lane", r'''
kubectl -n team-a exec "$TENSORRT_POD" -- bash -lc 'cd /course/labs/C06.1-optimization-gates; python opt/save_calib.py --recipe indomain --out results/calib_indomain.npz; bash gpu/trt_lane.sh ../../artifacts/candidates/baseline/model.onnx results/calib_indomain.npz; python opt/ep_ladder.py --model ../../artifacts/candidates/baseline/model.onnx --providers CPU CUDA TensorRT --out results/ladder_gpu.json'
kubectl -n team-a cp "$TENSORRT_POD:/course/labs/C06.1-optimization-gates/results/ladder_gpu.json" "$OUT/artifacts/cluster-ladder-gpu.json"
python "$RUNNER_HELPERS" verify-gpu-ladder "$OUT/artifacts/cluster-ladder-gpu.json"
''', [*kube, "value:TENSORRT_POD"], when="cluster-gpu", timeout=3600)
    add("C06.2", "cluster-deepstream-capacity", r'''
for NPI in '4 fp16 0' '16 fp16 0' '16 int8 1'; do
 kubectl -n team-a exec "$DEEPSTREAM_POD" -- bash -lc "cd /course/labs/C06.2-multicamera-capacity; bash tools/scale.sh $NPI"
done
kubectl -n team-a exec "$DEEPSTREAM_POD" -- bash -lc 'cd /course/labs/C06.2-multicamera-capacity; python tools/capacity.py --runs results/run-*.json --target-fps 30 --headroom 0.2'
kubectl -n team-a cp "$DEEPSTREAM_POD:/course/evidence/C06.2" "$OUT/artifacts/cluster-deepstream-evidence"
''', [*kube, "value:DEEPSTREAM_POD"], when="cluster-gpu", timeout=2400)
    add("C07.1", "restore-sandbox-quota", r'''
python "$RUNNER_HELPERS" restore-quota "$OUT/artifacts/day7-original-quota.json"
''', kube, when="cluster-gpu", phase="cleanup")

    # Evidence validation is a real final step for every lab, never a blanket PASS.
    for lab, _, _, _, _ in LABS:
        preceding = [s["id"] for s in steps if s["lab"] == lab]
        add(lab, "evidence-check", 'python -m mlopslab.evidence ' + lab, cwd="", phase="evidence")
        steps[-1]["after"] = preceding
    # Stable topological ordering also permits explicit forward dependencies.
    ordered, done, visiting = [], set(), set()
    by_id = {s["id"]: s for s in steps}
    def visit(s):
        if s["id"] in done: return
        if s["id"] in visiting: raise ValueError("Workflow dependency cycle")
        visiting.add(s["id"])
        for dep in s.get("deps", []) + s.get("after", []): visit(by_id[dep])
        visiting.remove(s["id"]); done.add(s["id"]); ordered.append(s)
    for s in steps: visit(s)
    return ordered


GATEWAY_LOCAL = r'''
free_port 8080; free_port 9000
python tools/issue_token.py keys
MODEL_PATH="$CODE/artifacts/candidates/baseline/model.onnx" MODEL_VERSION=1 python -m uvicorn mlopslab.serve:app --host 127.0.0.1 --port 8080 > "$CODE/model.log" 2>&1 & MODEL=$!
GATEWAY_PUBLIC_KEY=keys/public.pem GATEWAY_POLICY=gateway/policy.yaml python -m uvicorn gateway.app:app --host 127.0.0.1 --port 9000 > gateway.log 2>&1 & GW=$!
trap 'kill "$MODEL" "$GW" 2>/dev/null || true' EXIT
wait_url http://127.0.0.1:8080/readyz; wait_url http://127.0.0.1:9000/openapi.json
emit MODEL_LOG "$CODE/model.log"
emit GATEWAY_LOG "$PWD/gateway.log"
'''


HELPER_SOURCE = HELPER_SOURCE.replace("else:\n    raise SystemExit('Unknown helper: '+command)", r'''
elif command == 'ray-service':
    import importlib, signal, tempfile
    import ray
    from ray import serve
    appfile=Path(args[0]).resolve(); sys.path.insert(0,str(appfile.parent))
    def quit_handler(*_): raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM,quit_handler)
    ray_tmp=tempfile.TemporaryDirectory(prefix='mlops-ray-')
    ray.init(include_dashboard=False,num_cpus=4,_temp_dir=ray_tmp.name,
             runtime_env={'working_dir':str(appfile.parent),'env_vars':{'MODEL_PATH':os.environ['MODEL_PATH'],'PYTHONPATH':os.environ.get('PYTHONPATH','')}})
    try:
        serve.start(http_options={'host':'127.0.0.1','port':8000})
        serve.run(importlib.import_module(appfile.stem).app)
        while True: time.sleep(1)
    except KeyboardInterrupt: pass
    finally:
        serve.shutdown(); ray.shutdown(); ray_tmp.cleanup()
elif command == 'hold-probe':
    job = json.load(sys.stdin)
    assert job.get('kind') == 'Job' and job.get('metadata', {}).get('name') == 'gpu-probe'
    assert job['metadata'].get('namespace') == 'team-a'
    job['metadata'].setdefault('labels', {})['mlops.runner'] = args[0]
    for container in job['spec']['template']['spec']['containers']:
        env = container.setdefault('env', [])
        env[:] = [e for e in env if e.get('name') != 'PROBE_SLEEP']
        env.append({'name': 'PROBE_SLEEP', 'value': str(int(os.environ.get('RUNNER_STEP_TIMEOUT', '1800')) + 3600)})
    print(json.dumps(job))
elif command == 'wait-restart':
    import subprocess
    ns,pod=args; end=time.monotonic()+180
    while time.monotonic()<end:
        d=json.loads(subprocess.check_output(['kubectl','-n',ns,'get','pod',pod,'-o','json']))
        if any(c.get('restartCount',0)>=1 and c.get('ready') for c in d['status'].get('containerStatuses',[])): break
        time.sleep(2)
    else: raise SystemExit('Probe pod did not restart and become Ready')
elif command == 'wait-gpu-count':
    import subprocess
    node,minimum=args; end=time.monotonic()+180
    while time.monotonic()<end:
        d=json.loads(subprocess.check_output(['kubectl','get','node',node,'-o','json']))
        if int(d['status'].get('allocatable',{}).get('nvidia.com/gpu',0))>=int(minimum): break
        time.sleep(3)
    else: raise SystemExit('Time-sliced capacity did not appear')
elif command == 'gpu-sharing':
    rows=[]
    for line in Path(args[0]).read_text().splitlines():
        try: rows.append(json.loads(line))
        except ValueError: pass
    uuids=[g['uuid'] for r in rows for g in r.get('gpus',[])]
    assert len(uuids)>=4 and len(set(uuids))<len(uuids), 'Four workers did not demonstrate shared physical GPUs'
elif command == 'wait-port':
    port=int(args[0]); end=time.monotonic()+180
    while time.monotonic()<end:
        try:
            with socket.create_connection(('127.0.0.1',port),timeout=1): break
        except OSError: time.sleep(1)
    else: raise SystemExit('Port did not become available')
elif command == 'wait-kfp':
    import kfp
    text=Path(args[0]).read_text(); match=re.search(r'run id:\s*([a-fA-F0-9-]+)',text,re.I)
    assert match, 'Submit command did not provide an actual run ID'
    rid=match[1]; client=kfp.Client(host=args[1])
    result=client.wait_for_run_completion(rid,timeout=2400,sleep_duration=10)
    data=result.to_dict() if hasattr(result,'to_dict') else dict(result)
    state=str(data.get('state') or data.get('status') or data.get('run',{}).get('state','')).lower()
    assert state in ('succeeded','successful'), f'KFP run was not successful: {state}'
    p=Path(os.environ['OUT'])/'artifacts/kfp-completed-run.json'; p.write_text(json.dumps(data,default=str,indent=2))
    print('Completed KFP run',rid)
elif command == 'verify-orchestrator':
    d=json.loads(Path(args[0]).read_text())
    assert d['engine'] in ('kfp','airflow') and d['run_id'] and d['retry_observed']=='transform'
    ref=Path(d['retry_evidence_file']); assert ref.is_file() and ref.stat().st_size>0
    assert re.search(r'transform',ref.read_text(errors='replace'),re.I), 'No transform attempt evidence'
    from mlopslab.evidence import record
    record('C02.1','orchestrator',d,route='cluster' if d['engine']=='kfp' else 'cpu')
elif command == 'verify-camera-receipt':
    d=json.loads(Path(args[0]).read_text())
    assert d['publisher_back_at'] < d['camera2_recovered_at']
    assert d['camera1_continued'] is True and d['camera2_fps_after']>0
    assert Path(d['timestamped_frame_log']).is_file()
elif command == 'capture-adapter-digests':
    choices=[]
    for line in Path(args[0]).read_text().splitlines():
        try:
            d=json.loads(line)
            if set(['tone-formal','tone-arabic','tone-brief'])<=set(d): choices.append(d)
        except (ValueError,TypeError): pass
    assert choices and all(re.fullmatch(r'sha256:[a-f0-9]{64}',v) for v in choices[-1].values())
    p=Path(os.environ['OUT'])/'runtime-values.json'; data=json.loads(p.read_text()) if p.exists() else {}
    data['ADAPTER_DIGESTS']=json.dumps(choices[-1]); p.write_text(json.dumps(data)); p.chmod(0o600)
elif command == 'verify-agent':
    root=Path(args[0]); records={p.stem:json.loads(p.read_text())['data'] for p in root.glob('*.json') if p.stem in ('resume','permissions','task_gate')}
    assert records['resume']['duplicate_side_effects'] is False
    assert records['resume']['resumed'] is True
    assert records['permissions']['injection_blocked'] is True
    assert records['task_gate']['verdict']=='PASS'
elif command == 'verify-trace-receipt':
    d=json.loads(Path(args[0]).read_text())
    assert d['pii_trace_id'] and d['slow_trace_id'] and 100<=d['gateway_status']<600
    gateway=Path(os.environ['GATEWAY_LOG']).read_text(errors='replace')
    model=Path(os.environ['MODEL_LOG']).read_text(errors='replace')
    assert d['pii_trace_id'] in gateway and d['slow_trace_id'] in gateway and d['slow_trace_id'] in model
elif command == 'wait-alert':
    url,name,state,destination=args; end=time.monotonic()+1500
    while time.monotonic()<end:
        with urllib.request.urlopen(url+'/api/v2/alerts',timeout=10) as response: data=json.load(response)
        active=[a for a in data if a.get('labels',{}).get('alertname')==name and a.get('status',{}).get('state')=='active']
        if (state=='firing' and active) or (state=='cleared' and not active):
            Path(destination).write_text(json.dumps({'observed_at':time.time(),'state':state,'name':name,'alerts':data},indent=2)); break
        time.sleep(5)
    else: raise SystemExit('Expected alert state not observed: '+name+' '+state)
elif command == 'archive-canary':
    import shutil
    src=Path(os.environ['MLOPS_EVIDENCE_DIR'])/'C10.1/cpu/canary.json'
    d=json.loads(src.read_text())['data']; d['scenario']=args[0]
    root=Path(os.environ['OUT'])/'artifacts/cpu-canaries'; root.mkdir(exist_ok=True)
    (root/(args[0]+'.json')).write_text(json.dumps(d,indent=2))
elif command == 'verify-canaries':
    root=Path(os.environ['OUT'])/'artifacts/cpu-canaries'
    for name,want in [('none',False),('latency',True),('wrong',False),('wrong-golden',True)]:
        d=json.loads((root/(name+'.json')).read_text())
        assert d['aborted'] is want and d['stable_healthy_after'] is True, 'Unexpected canary outcome: '+name
elif command == 'verify-stream':
    d=json.loads(Path(args[0]).read_text())
    assert d['delivered']==d['enqueued'] and d['failed']==0 and d['outstanding']==0
    assert d['lost']==0 and d['duplicates_after_dedup']==0
    assert Path(d['producer_log']).is_file() and Path(d['consumer_log']).is_file()
elif command == 'set-max-loras':
    import yaml
    docs=list(yaml.safe_load_all(Path(args[0]).read_text()))
    for d in docs:
        if d and d.get('kind')=='Deployment':
            c=d['spec']['template']['spec']['containers'][0]
            c['args']=[x for x in c['args'] if not x.startswith('--max-loras=')]+['--max-loras='+args[1]]
    print(yaml.safe_dump_all(docs))
elif command == 'restore-quota':
    import subprocess
    d=json.loads(Path(args[0]).read_text()); d.pop('status',None)
    d['metadata']={k:v for k,v in d['metadata'].items() if k in ('name','namespace','labels','annotations')}
    subprocess.run(['kubectl','apply','-f','-'],input=json.dumps(d),text=True,check=True)
elif command == 'verify-gpu-ladder':
    d=json.loads(Path(args[0]).read_text()); lanes=d['lanes']
    assert any(l['ep']=='CUDA' and 'CUDAExecutionProvider' in l['active_providers'] for l in lanes), 'CUDA did not execute'
    assert any(l['ep']=='TensorRT' and 'TensorrtExecutionProvider' in l['active_providers'] for l in lanes), 'TensorRT did not execute'
elif command == 'verify-gpu-training':
    for filename in args:
        d=json.loads(Path(filename).read_text())
        assert str(d['device']).startswith('cuda') and d['world_size']>=2, 'GPU training fell back to CPU or one process'
elif command == 'verify-dsr':
    d=json.loads(Path(args[0]).read_text())['data']
    assert len(d['stores'])>=4 and all(v['rows']==0 for v in d['stores'].values())
elif command == 'record-demo':
    d=json.loads(Path(args[0]).read_text())
    from mlopslab.evidence import record
    required=['trace_id','model_version','prompt_version','corpus_snapshot','deck']
    assert all(isinstance(d.get(k),str) and d[k].strip() for k in required)
    assert d['trace_id'] in Path(d['request_log']).read_text(errors='replace')
    assert Path(d['demo_recording']).is_file() and Path(d['demo_recording']).stat().st_size>0
    record('capstone','demo',d)
elif command == 'cluster-soak':
    import subprocess
    url,selector=args; ns=os.environ['SOAK_NAMESPACE']; out=Path(os.environ['OUT'])/'artifacts'; event=out/'soak-event.json'
    def get_pods():
        return json.loads(subprocess.check_output(['kubectl','-n',ns,'get','pods','-l',selector,'-o','json']))['items']
    def ready(p):
        return not p['metadata'].get('deletionTimestamp') and any(c['type']=='Ready' and c['status']=='True' for c in p.get('status',{}).get('conditions',[]))
    initial=[p for p in get_pods() if ready(p)]
    assert len(initial)>=2, 'Soak disruption requires at least two ready replicas'
    start=time.monotonic()
    proc=subprocess.Popen([sys.executable,'capstone/tools/soak_report.py','--url',url,'--rps','50','--minutes','30','--disruption','replica-deleted','--event',str(event),'--record'])
    try:
        while time.monotonic()-start<900:
            assert proc.poll() is None, 'Soak process exited before disruption'
            time.sleep(1)
        old_uids={p['metadata']['uid'] for p in initial}; victim=initial[0]
        deleted_at=time.time()
        subprocess.run(['kubectl','-n',ns,'delete','pod',victim['metadata']['name'],'--wait=false'],check=True)
        observations=[]; replacement=None; end=time.monotonic()+600
        while time.monotonic()<end:
            pods=get_pods(); observations.append({'at':time.time(),'pods':[{'name':p['metadata']['name'],'uid':p['metadata']['uid'],'ready':ready(p)} for p in pods]})
            new=[p for p in pods if ready(p) and p['metadata']['uid'] not in old_uids]
            if new: replacement=new[0]; break
            time.sleep(2)
        assert replacement, 'No Ready replacement pod observed during soak'
        log=out/'soak-recovery-observations.json'; log.write_text(json.dumps(observations,indent=2))
        event.write_text(json.dumps({'deleted_at':deleted_at,'recovered_at':time.time(),'deleted_uid':victim['metadata']['uid'],
                                    'replacement_uid':replacement['metadata']['uid'],'evidence_ref':str(log)},indent=2))
        assert proc.wait(timeout=1000)==0, 'Soak acceptance failed'
    finally:
        if proc.poll() is None: proc.terminate(); proc.wait(timeout=10)
    d=json.loads((Path(os.environ['MLOPS_EVIDENCE_DIR'])/'capstone/soak.json').read_text())['data']
    assert d['resilience_passed'] is True
elif command == 'cluster-canary':
    import importlib.util, subprocess, yaml
    root=Path(os.environ['CODE']); lab=root/'labs/C10.1-canary-rollback'; ns='team-a-staging'; out=Path(os.environ['OUT'])/'artifacts'
    def call(*cmd,**kw): return subprocess.check_output(list(cmd),text=True,**kw)
    def kube(*cmd): return call('kubectl','-n',ns,*cmd)
    def obj(): return json.loads(kube('get','rollout','intent','-o','json'))
    def apply(text): subprocess.run(['kubectl','apply','-f','-'],input=text,text=True,check=True)
    image=args[0]
    arch=json.loads(call('kubectl','get','nodes','-o','json'))['items'][0]['status']['nodeInfo']['architecture']
    apply((lab/'rollouts/plugin-config.yaml').read_text().replace('linux-amd64','linux-'+arch))
    subprocess.run(['kubectl','-n','argo-rollouts','rollout','restart','deploy/argo-rollouts'],check=True)
    apply((lab/'rollouts/gateway.yaml').read_text()); apply((lab/'rollouts/podmonitor.yaml').read_text())
    spec=yaml.safe_load((lab/'rollouts/rollout.yaml').read_text().replace('COURSE_IMAGE_DIGEST',image))
    spec['spec']['replicas']=int(os.environ.get('REPLICAS','2'))
    sys.path.insert(0,str(lab/'tools')); import release
    server=spec['spec']['template']['spec']['containers'][0]
    spec['spec']['template']['metadata']['annotations'][release.TUPLE]=release.annotation(image,'1',server)
    apply(yaml.safe_dump(spec))
    for name in ['services-route.yaml','analysis-template.yaml']:
        apply((lab/'rollouts'/name).read_text().replace('COURSE_IMAGE_DIGEST',image))
    def until(want,seconds=1200):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            d=obj(); status=d.get('status',{}); phase=status.get('phase','')
            if phase==want: return d
            if want=='Healthy' and status.get('pauseConditions'):
                subprocess.run(['kubectl','argo','rollouts','promote','intent','-n',ns],check=True)
            if want=='Degraded' and (status.get('abort') or any(c.get('reason')=='RolloutAborted' for c in status.get('conditions',[]))): return d
            time.sleep(3)
        raise RuntimeError('Rollout did not reach '+want)
    until('Healthy')
    svc=json.loads(call('kubectl','-n','envoy-gateway-system','get','svc','-l','gateway.envoyproxy.io/owning-gateway-name=inference','-o','json'))['items'][0]['metadata']['name']
    with socket.socket() as s: s.bind(('127.0.0.1',8081))
    pf=subprocess.Popen(['kubectl','-n','envoy-gateway-system','port-forward','svc/'+svc,'8081:80'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    load=None
    try:
        end=time.monotonic()+120
        while time.monotonic()<end:
            try:
                with socket.create_connection(('127.0.0.1',8081),timeout=1): break
            except OSError: time.sleep(1)
        else: raise RuntimeError('Gateway forwarding did not start')
        load=subprocess.Popen(['k6','run','-e','URL=http://127.0.0.1:8081/v1/predict',str(lab/'k6/canary.js')])
        # All releases call the upstream governance gate before atomic patching.
        def ship(version,latency=0,fraction=0,wrong=0):
            subprocess.run([sys.executable,str(lab/'tools/release.py'),str(version),str(latency),str(fraction),str(wrong)],cwd=lab,
                           env={**os.environ,'DEMO_FAULTS':'1'},check=True)
        ship(2); until('Healthy')
        def measure_recovery():
            started=time.monotonic(); end=started+600
            while time.monotonic()<end:
                route=json.loads(kube('get','httproute','intent','-o','json'))
                weights={r['name']:r.get('weight',1) for rule in route['spec'].get('rules',[]) for r in rule.get('backendRefs',[])}
                status=obj().get('status',{})
                if weights.get('intent-stable')==100 and weights.get('intent-canary')==0 and status.get('readyReplicas',0)>=1:
                    return time.monotonic()-started
                time.sleep(2)
            raise RuntimeError('Stable traffic recovery was not observed')
        ship(1,200,.2,0); aborted=until('Degraded')
        rollback=measure_recovery()
        subprocess.run([sys.executable,str(lab/'tools/record_cluster.py'),'--rollback-seconds',str(rollback)],cwd=lab,check=True)
        (out/'cluster-aborted-rollout.json').write_text(json.dumps(aborted,indent=2))
        # Keep the failed AnalysisRuns and restore a healthy template as a new revision.
        ship(1); until('Healthy')
        ship(2,0,0,.3); until('Healthy')
        ship(1); until('Healthy')
        apply((lab/'rollouts/analysis-template-quality.yaml').read_text().replace('COURSE_IMAGE_DIGEST',image))
        subprocess.run(['kubectl','-n',ns,'patch','rollout','intent','--type=json','-p',json.dumps([{'op':'add','path':'/spec/strategy/canary/analysis/templates/-','value':{'templateName':'intent-canary-quality'}}])],check=True)
        ship(2,0,0,.3); until('Degraded')
        (out/'cluster-quality-rejection.json').write_text(json.dumps(obj(),indent=2))
        # Re-archive the current revision before restoring the good stable release.
        quality_rollback=measure_recovery()
        subprocess.run([sys.executable,str(lab/'tools/record_cluster.py'),'--rollback-seconds',str(quality_rollback)],cwd=lab,check=True)
        ship(1); until('Healthy')
    finally:
        if load and load.poll() is None: load.terminate(); load.wait(timeout=10)
        if pf.poll() is None: pf.terminate(); pf.wait(timeout=10)
else:
    raise SystemExit('Unknown helper: '+command)
''')

def main(argv=None):
    ap = argparse.ArgumentParser(description="Clone and execute the 23 Tahakom MLOps lab workflows, selecting available CPU/GPU and Kubernetes paths.")
    ap.add_argument('--lab', action='append', type=str.upper, choices=['ALL'] + [row[0] for row in LABS], help='Run one lab plus its setup/prerequisites; repeat to select several. Default: all.')
    ap.add_argument('--list-labs', action='store_true', help='List all lab IDs without probing or installing anything')
    ap.add_argument("--repo-url", default=DEFAULT_REPO)
    ap.add_argument("--ref", help="Branch/tag; omit for repository default")
    ap.add_argument("--work-dir", type=Path, default=Path("tahakom-lab-runs"))
    ap.add_argument("--config", type=Path, help="JSON environment inputs and optional site command overrides")
    ap.add_argument("--kube-context", help="Dedicated lab sandbox context; the original kubeconfig is never edited")
    ap.add_argument("--route", choices=["auto", "cpu", "gpu"], default="auto")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--setup-timeout", type=int, default=3600)
    ap.add_argument("--no-feast", action="store_true")
    ap.add_argument("--tests-only", action="store_true")
    ap.add_argument("--plan", action="store_true", help="Write the full step plan; no cloning, probing or commands")
    ap.add_argument("--preflight-only", action="store_true", help="Probe local hardware/tools and selected context; do not execute lab commands")
    ap.add_argument("--strict", action="store_true", help="Also return nonzero for every skipped route/optional step")
    ap.add_argument("--no-setup", action="store_true", help="Use the already prepared host; bypass tool installation and configuration wizard")
    ap.add_argument("--setup-plan", action="store_true", help="Print the installer plan without downloads, probes, prompts or changes")
    ap.add_argument("--setup-dir", type=Path, default=Path(".tahakom-runner"), help="Private persistent tool cache and setup reports")
    ap.add_argument("--non-interactive", action="store_true", help="Use saved configuration without prompting; missing inputs remain incomplete")
    ap.add_argument("--cluster", choices=["kind", "k3s", "existing", "none"], help="Local kind CPU lab, native K3s GPU cluster on a VM, existing context, or available local steps")
    ap.add_argument("--edit-config", action="store_true", help="Review configured inputs again in the wizard")
    args = ap.parse_args(argv)
    try:
        targets = normalized_labs(args.lab, [row[0] for row in LABS])
    except ValueError as exc:
        ap.error(str(exc))
    if args.list_labs:
        for lab, title, *_ in LABS:
            print(f'{lab:7} {title}')
        return 0
    args.scope_plan = scope_needs(select_workflow(dependency_graph(build_workflow()), targets))
    if args.setup_plan:
        from setup_labs import setup_plan
        print(json.dumps(setup_plan(args.scope_plan), indent=2))
        return 0
    if args.config is None and not args.plan and Path("lab_config.json").is_file():
        args.config = Path("lab_config.json")
    # Planning only builds stdlib data/reports and works on Ubuntu 22.04's
    # Python 3.10. It must not require interpreter installation or host probes.
    if os.name != "posix" or sys.version_info < ((3, 10) if args.plan else (3, 11)):
        ap.error("Use Python 3.11+ on Linux, macOS or Windows WSL2.")
    if args.timeout <= 0 or args.setup_timeout <= 0:
        ap.error("Timeouts must be positive")
    guided = not (args.no_setup or args.plan or args.preflight_only or args.tests_only)
    if args.config and not args.config.is_file() and not guided:
        ap.error("Configuration file does not exist")
    if guided:
        from setup_labs import Assistant, SetupError
        try:
            args.assistant = Assistant(args)
            args.assistant.initialize()
        except KeyboardInterrupt:
            return 130
        except (OSError, ValueError, SetupError) as exc:
            print(f"Setup could not finish: {exc}\nFix the reported issue and rerun the same command.", file=sys.stderr)
            return 1
    out = args.work_dir.expanduser().resolve() / datetime.now(timezone.utc).strftime("run-%Y%m%dT%H%M%S-%fZ")
    out.mkdir(parents=True)
    out.chmod(0o700)
    for name in ("logs", "junit", "evidence", "artifacts"):
        (out / name).mkdir()
    try:
        r = EndToEndRunner(args, out)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    code = 0
    try:
        if args.plan:
            r.meta["mode"] = "PLAN ONLY — no probes, setup or lab code executed"
            for spec in r.workflow:
                r.state(spec, "PLANNED", ["Plan only; no command executed"])
        else:
            if not guided:
                r.discover()
            if args.preflight_only:
                r.meta["mode"] = "PREFLIGHT ONLY — no lab code executed"
                for spec in r.workflow:
                    missing = r.prerequisites(spec)
                    if not r.selected(spec):
                        r.state(spec, "SKIPPED", ["Hardware/profile selects another route"])
                    else:
                        r.state(spec, "MISSING_PREREQUISITE" if missing else "READY", missing or ["Prerequisites detected; command has not executed"])
            else:
                ready = r.setup()
                # The isolated CPU environment is intentional. Real GPU workloads
                # use the course GPU container or the explicitly staged GPU tools.
                r.env.update(r.values)
                r.env.update({"OUT": str(out), "CODE": str(r.code), "MLOPS_PY": str(r.py), "MLOPS_EVIDENCE_DIR": str(out / "evidence")})
                if ready:
                    r.tests()
                if args.tests_only:
                    for spec in r.workflow:
                        r.state(spec, "SKIPPED", ["--tests-only requested; end-to-end workflow was not run"])
                else:
                    r.execute_workflow(ready)
                if not ready:
                    code = 1
                if args.route == "gpu" and not (r.capabilities.get("local_gpu", {}).get("ok") or r.capabilities.get("gpu_nodes")):
                    r.blocked("SETUP", "requested-GPU-route", "GPU route requested but no NVIDIA device or GPU Kubernetes node was detected")
                    if not code: code = 2
    except KeyboardInterrupt:
        code = 130
        r.interrupted = True
    except Exception as exc:
        import traceback
        r.steps.append({"lab": "CONTROLLER", "label": "unexpected-error", "status": "ERROR", "message": str(exc),
                        "tail": traceback.format_exc(), "log": "", "command": [], "seconds": 0})
        code = 1
    finally:
        if not args.plan and not args.preflight_only:
            r.cleanup_managed_processes()
            r.cleanup_containers()
        if not args.plan:
            for spec in r.workflow:
                if spec["id"] not in r.workflow_results:
                    r.state(spec, "BLOCKED", ["Execution did not reach this step (interruption or controller error)"])
        bad = {"FAILED", "ERROR", "TIMEOUT", "INTERRUPTED"}
        if not code and any(s["status"] in bad for s in r.steps + r.cases):
            code = 1
        if not code and not args.plan:
            incomplete = {"MISSING_PREREQUISITE", "BLOCKED", "READY", "PLANNED", "PENDING"}
            if any(s["status"] in incomplete for s in r.steps): code = 2
            elif any(c["status"] == "SKIPPED" for c in r.cases): code = 2
            elif not args.preflight_only and not args.tests_only and any(l["full_lab_status"] != "COMPLETED_SELECTED_ROUTE" for l in r.summaries() if l.get('selection_role', 'requested') == 'requested'): code = 2
            elif args.strict and any(s["status"] == "SKIPPED" for s in r.steps): code = 2
            elif args.tests_only: code = 2
        r.meta.update({"finished_utc": utc(), "exit_code": code, "interrupted": r.interrupted})
        r.write_report()
        print(f"Report: {out / 'report.html'}\nPlan:   {out / 'plan.json'}\nExit:   {code}")
    return code


if __name__ == "__main__":
    sys.exit(main())
