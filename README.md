# Tahakom MLOps end-to-end lab runner — v2.0

The standalone `run_labs.py` now contains **114 explicit workflow steps covering
all 20 required labs and 3 extensions**, alongside the complete repository CPU
test suite. It runs real lab commands, checks prerequisites and dependencies,
selects CPU/GPU paths, applies the Kubernetes lab resources in a selected sandbox,
and reports errors and unfinished work at step level.

It does not mark a lab complete because a smoke test passed. A lab is
`COMPLETED_SELECTED_ROUTE` only when every required step selected for that route,
including its final evidence check, has passed. Unrun routes remain visible.
Reviewer decisions, approved assets and some site-specific observation receipts
are inputs; absent inputs produce `MISSING_PREREQUISITE`, not fabricated evidence.
This runner does not replace instructor assessment.

## Start

Use Python 3.11+ (3.12 recommended), Git and Bash on Linux, macOS or Ubuntu in
Windows WSL2. For the complete GPU stack, use the course's Linux GPU workstation
or sandbox. The controller itself uses only the Python standard library.

```bash
# See every step without cloning, probing services or executing lab commands.
python3 run_labs.py --plan

# Inventory tools, hardware, inputs and a selected cluster; no lab code executes.
python3 run_labs.py --preflight-only --config lab_config.json --kube-context YOUR_LAB_CONTEXT

# Execute all selected lab workflows, including available GPU and Kubernetes paths.
python3 run_labs.py --config lab_config.json --kube-context YOUR_LAB_CONTEXT

# Execute without a Kubernetes context; cluster steps will be reported as missing.
python3 run_labs.py --config lab_config.json
```

Copy `lab_config.example.json` to `lab_config.json` and set the values you have.
Empty values are treated as missing. Values may also be exported in the shell.
The script uses your normal Git credentials; no GitHub CLI or token is needed to
clone a public repository. It leaves TLS certificate verification enabled.

**Select a dedicated lab Kubernetes context.** The workflows modify the course's
fixed namespaces (`team-a`, `team-b`, `team-a-staging`, etc.), quotas, controllers,
GitOps applications and serving releases, and run controlled failure drills.
Do not select a production cluster. The runner copies the chosen kubeconfig to a
private per-run file so namespace/context changes do not edit your original file.
The private copy still contains credentials: keep the result folder private.

The runner clones into a fresh timestamped run folder, installs the course CPU
dependencies in `Code/.venv`, installs Feast separately, and creates the extra GPU
environment/container when a local NVIDIA device is detected. It does not install
system tools or create paid cloud infrastructure. If `INSTALL_PLATFORM` is `1`,
it runs the repository platform bootstrap on the selected existing cluster;
otherwise, it verifies the existing platform. The CPU kind route needs the
repository's fake-GPU capacity setup for its placement exercises.

GPU lab images, models and mirrors can use substantial space. Follow the course
hardware sizing and allow roughly 100 GB free disk for a full delivery, more for
additional models. A complete run can take several hours. The capstone acceptance
soak remains **30 minutes at 50 requests/second** with an observed replica deletion
and a distinct Ready replacement; it is not shortened for convenience.

## Lab coverage

| Lab | Workflow |
|---|---|
| C01.1 | CPU/GPU container build and probe; compatibility rejection; registry push; Kueue placement, denials, restart; GPU sharing |
| C01.2 | Recorded or live DCGM utilization/showback; I/O benchmark; stall budgets; sandbox node remediation |
| C02.1 | Local retries/cache/repeatability; KFP execution; local and Kafka crash/replay; Feast parity and stale-store rejection |
| C02.2 | Quarantine/repair; DVC v1/v2 push/restore; reviewed quarantine decisions |
| C03.1 | DDP/FSDP CPU comparison; real checkpoint kill/restart; parallel HPO and confirmation/export; local and cluster GPU paths |
| C03.2 | Candidate/slice/calibration evaluation; quality gate; active learning; heuristic and real LLM judge; reviewed model card |
| C04.1 | Candidate gates; red/green CI with act; approved registry registration; site override can use a team GitHub workflow |
| C04.2 | Terraform solution validation/offline plan; Trivy; Kyverno; Helm schema; admission and signature denials; seeded cluster registry; GitOps self-heal and rollback |
| C05.1 | Full Ray/reference comparison, batch/async contracts, CPU and GPU Triton sweeps, in-cluster KServe sweep |
| C05.2 | Batching, JWT security matrix, overload; Envoy bypass denial; Triton queue priority; GPU Model Analyzer |
| C06.1 | CPU INT8 recipes and gates; accepted-artifact serving sweep; local and cluster TensorRT/CUDA lanes |
| C06.2 | CPU capacity/privacy worksheets or real DeepStream runs; Kafka metadata checks; camera drop/reconnect and observed recovery evidence |
| C07.1 | Placement; real llama.cpp or cluster vLLM cache on/off; LoRA comparison; TP2/DP2; quota restoration |
| C07.2 | Real-model CRM/tool-gateway agent; crash/resume/idempotency; configured reviewer approval; prompt-injection/cap controls; task gate |
| C08.1 | Actual tiers, cache load/version change, stopped predictor, edge spool/replay and verified/tampered model updates |
| C08.2 | Autoscaling simulation plus live KEDA load, replica trace, metric failure and recovery |
| C09.1 | Prometheus/Grafana resources, SLIs, control/shift drift, real production judge, traced PII requests and log correlation |
| C09.2 | Burn-rate predictions, actual alert firing/clearing, incident injection/removal, measured timeline and reviewed postmortem |
| C10.1 | Four local canary scenarios and actual cluster releases, abort/recovery, scoped AnalysisRuns, golden-set rejection and governance |
| C10.2 | Feature/pipeline/train/evaluate, real assistant/RAG gate, Kafka replay/consume, 30-minute disrupted soak, governance/index/demo |
| X1 | Real registry/bundle, verify/tamper/restore/mirror and kind disconnected pull |
| X2 | Tokenizer/retrieval robustness, real-model Arabic response gate, ALLaM GPU staging/tokenizers |
| X3 | Config/log privacy checks; four-store access/erasure verification; model decision and synthetic breach-clock drill |

Every `Code/tests/test_*.py` file also executes independently with `-m "not gpu"`,
including slow CPU tests. GPU workloads execute through the actual workflow paths.
Tests, recorded traces, simulations and real hardware measurements remain distinct.
The script verifies CUDA/TensorRT provider execution instead of accepting a skipped
provider as GPU success. Kubernetes GPU advertisements alone are reported as
candidates; physical execution is established by the actual workloads, not by
advertised resources (which can be simulated on kind).

## Configuration

Start with preflight. Its report lists the exact missing tools and values per step.
Common inputs are:

- `REGISTRY`, or existing `COURSE_IMAGE` / `COURSE_GPU_IMAGE` digest references.
- `LLM_URL` (OpenAI-compatible base ending in `/v1`) and `LLM_MODEL`; alternatively,
  set `GGUF_MODEL` to an existing file and install `llama-server`. The controller
  can start a real local server on an unused port. A model reporting `id=mock`
  cannot satisfy a real-model step.
- `VLLM_IMAGE` as the reviewed digest, `DAY7_NODE` when more than one node is eligible,
  and a truthful `LLM_ENGINE_DESCRIPTION` for benchmark evidence.
- Docker, kubectl, Helm, jq, mikefarah yq, Terraform, Trivy, Kyverno, cosign, crane,
  chart-testing (`ct`), Argo CD CLI, the Argo Rollouts kubectl plugin, k6 and act
  for the workflows that use them. The repository version matrix remains the
  source for compatible versions. Missing executables are reported, not installed
  system-wide. GPU TensorRT CLI/runtime tools must be staged as specified by the lab.
- `KAFKA_BOOTSTRAP`, `KAFKA_HOST`, `MODEL_URL`, `SOAK_URL`, `SOAK_NAMESPACE` and
  `SOAK_POD_SELECTOR` must reach the actual lab services from the execution host.
- `APPROVER` is the actual configured reviewer. Reviewed document files include
  `MODEL_CARD_FILE`, `QUARANTINE_REVIEW_FILE`, `POSTMORTEM_FILE`,
  `SLI_DIAGNOSIS_FILE` and `DSR_MODEL_DECISION_FILE`. The controller refuses empty
  documents and unresolved placeholders where it validates reviewed documents.
- Supply-chain verification needs signed/unsigned image refs, the signing identity,
  a real SBOM and the team-specific signature policy. GitOps needs the team Argo
  project/application manifests and a **dedicated lab** `TEAM_GIT_DIR`; the rollback
  exercise creates a revert commit and pushes it in that configured team repository.
- Real video/TensorRT environments can be supplied as `DEEPSTREAM_CONTAINER`,
  `DEEPSTREAM_POD` and `TENSORRT_POD`. They must contain the staged PeopleNet/model
  assets, course source, compatible tools and the paths/mounts used by the lab.
  The runner does not label fixture camera data as measured video throughput.

Some observations are environment-specific and have no complete machine-readable
upstream recorder. Their **separate evidence steps** accept the following JSON
receipts and check their referenced files. They are not manufactured by this runner:

| Input | Required receipt fields |
|---|---|
| `ORCHESTRATOR_RECEIPT` | `engine` (`kfp`/`airflow`), `run_id`, `retry_observed` (`transform`), `retry_evidence_file` pointing to actual attempt logs |
| `CAMERA_RECOVERY_RECEIPT` | `publisher_back_at`, `camera2_recovered_at` (numeric timestamps), `camera1_continued` (`true`), `camera2_fps_after` (>0), `timestamped_frame_log` |
| `CAPSTONE_STREAM_RECEIPT` | `enqueued`, `delivered`, `failed`, `outstanding`, `lost`, `duplicates_after_dedup`, `producer_log`, `consumer_log` |
| `DEMO_RECEIPT` | `trace_id`, `model_version`, `prompt_version`, `corpus_snapshot`, `deck`, `request_log` containing the actual trace ID, `demo_recording` pointing to a nonempty recorded demo |

Receipt validation checks structure, referenced files and acceptance values; it
does not authenticate the author or establish provenance independently. Use the
actual current experiment and reviewed evidence. Do not populate receipts with
invented measurements. Missing receipts leave the evidence step unfinished while
independent executable steps continue.

The default KFP workflow can be replaced with Airflow, or a deployment command with
your site's equivalent, through an explicit configuration override:

```json
{
  "values": {},
  "overrides": {
    "C02.1.orchestrator": {
      "requires": ["cap:docker", "tool:docker"],
      "shell": "bash /absolute/path/to/your_airflow_run_and_verify.sh"
    }
  }
}
```

The override is executed as supplied code and its use is recorded in the report.
Only existing step IDs are accepted. `CODE`, `OUT`, `RUN_ID`, `MLOPS_PY`,
`MLOPS_EVIDENCE_DIR` and the supplied values are available in the command environment.
An adapter should produce any required observation receipts before its separate
evidence step runs. A successful exit must mean the actual experiment passed.
Use `--plan` / `plan.json` to inspect exact step IDs and commands.

## Results and behavior

Every run creates a fresh timestamped directory below `tahakom-lab-runs/`.
The sparse clone checks out `Code/` and root files, avoiding large slide PDFs.
The report records the exact cloned SHA. Use `--ref` for a verified branch/tag.

| Output | Content |
|---|---|
| `report.html` | Browser report with all labs, capabilities, prerequisite reasons and log links |
| `report.md`, `report.json` | Readable and complete machine-readable results |
| `labs.csv`, `steps.csv` | Excel-ready lab and step results |
| `junit.xml`, `junit/` | Workflow statuses plus complete per-file CPU test results |
| `plan.json`, `commands/` | Exact declared plan and executed shell recipes |
| `logs/`, `artifacts/`, `evidence/` | Command output, actual measurements/observations and upstream evidence |
| `repository/Code/` | Isolated checkout, environments and generated lab outputs |

Statuses are `PASSED`, `FAILED`, `TIMEOUT`, `ERROR`, `MISSING_PREREQUISITE`,
`BLOCKED` (dependency/setup failure), and `SKIPPED` (an unselected route or requested
tests-only mode). Plan/preflight additionally use `PLANNED` and `READY`; these never
mean a command executed. Setup failure still produces one result for every step.
Independent steps continue after errors. Full lab completion is never inferred from
CPU regression test success. Shared CPU tests may appear in more than one lab's
coverage list; global test totals count each execution once.

Ordinary commands default to a 30-minute timeout; longer installation/benchmark
steps have explicit limits. The process group and descendants of a timed-out command
are stopped. Owned labeled Docker containers and managed local LLM processes are
cleaned up; shell recipes clean up their own forwards/services. Cluster lab resources
are retained for inspection. A controlled failure can leave cluster resources needing
recovery if the host is abruptly terminated; inspect the report and sandbox before reuse.

```bash
python3 run_labs.py --route cpu --config lab_config.json
python3 run_labs.py --route gpu --config lab_config.json --kube-context YOUR_GPU_SANDBOX
python3 run_labs.py --timeout 3600 --setup-timeout 7200 --config lab_config.json
python3 run_labs.py --tests-only
```

Exit codes: `0` means every required selected workflow/evidence check and CPU test
passed; `1` means an execution/setup failure; `2` means missing, blocked, skipped-test
or otherwise incomplete required work; `130` means Ctrl+C. Plan mode returns `0`.
Preflight does not execute the workflows and therefore returns `2` for outstanding
work. `--strict` also makes unselected/optional route skips nonzero. `--no-feast`
leaves the affected steps explicitly incomplete. `--tests-only` returns `2` because
the end-to-end workflows were not executed.

## Validation of this update

```bash
python3 -m unittest discover -v -p 'test_*.py'
```

See `VALIDATION.md` for the controller tests, static recipe checks and actual
environment limitations. GPU/Kubernetes execution is **not certified by the
controller tests**. Re-run this package on your prepared lab sandbox to obtain the
actual course results.
