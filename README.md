# Tahakom MLOps end-to-end lab runner — v3.3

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

## Review fixes in v3.3

- `--plan` works on Python 3.10 without interpreter installation, host probes or
  configuration prompts. It writes the requested plan/reports only.
- Python 3.11/3.12 still executes directly; Ubuntu 22.04's Python 3.10 enters the
  private Python 3.12 bootstrap for actual lab execution. Bootstrap honors
  `--config` and bounds its uv commands with `--setup-timeout`.
- C01.1 omits monitoring. When a GPU lab later needs it, setup enables exporter
  monitoring after its CRD exists, creates a skipped canonical ServiceMonitor if
  necessary, and verifies an UP Prometheus target plus finite GPU-utilization
  samples. Existing monitors are retained; verify-only mode makes no repairs.
  The measured scrape check is saved in `artifacts/dcgm-scrape.json`.
- Lab 1 extends its runner-owned probe's lifetime beyond the exercise timeout.
  An exit trap removes only Jobs labelled for the current run, including after
  denial-check errors, so slow pulls/checks cannot expire the restart probe.

The system Python and upstream course source files are retained. The updated
PDF guide is included inside the ZIP alongside this README.

To upgrade an existing extracted copy, upload the updated ZIP, then run:

```bash
unzip -o "$HOME/Tahakom_MLOps_Lab_Runner.zip" -d "$HOME/tahakom"
cd "$HOME/tahakom/Tahakom_Lab_Runner"
bash start.sh --lab C01.1 --cluster k3s
```

The ZIP contains no lab_config.json or .tahakom-runner directory, so extraction
updates runner files without replacing saved configuration or setup cache.

## Run one lab with setup and prerequisites

```bash
# List all 23 valid IDs without installation or probes.
bash start.sh --list-labs

# Lab 1: install what it needs, configure its sandbox, then run its exercises.
bash start.sh --lab C01.1 --cluster k3s

# Any other lab; reuse saved setup answers and the dedicated VM cluster as needed.
bash start.sh --lab C05.1
bash start.sh --lab X1

# Select several labs in a single run.
bash start.sh --lab C01.1 --lab C01.2 --cluster k3s

# Inspect the exact lab/dependency plan without running anything.
bash start.sh --lab C05.1 --plan

# Correct previously saved answers.
bash start.sh --lab C01.1 --cluster k3s --edit-config

# Explicit all-lab run (omitting --lab also selects all).
bash start.sh --lab all --cluster k3s
```

Python 3.11/3.12 users can use `python3 run_labs.py` with the same flags. The shell
launcher bootstraps a private Python when needed, including on Ubuntu 22.04.

A selected lab runs all of its route-appropriate exercises and final evidence
check. The planner also includes transitive prerequisite *steps*: for example,
C05.1 needs C03.1 training/HPO/export to create its model. It does not run every
exercise or assessment of that prerequisite lab. Dependencies are labelled
`prerequisite` in plan/report JSON; their lab rows say `PREREQUISITE_ONLY`, never
claiming complete delivery of that other lab. Failed or missing prerequisite
steps block their consumers. CPU/GPU runtime alternatives need one successful
selected implementation.

Host CLI installs, platform checks, Feast setup, configuration prompts and CPU
regression nodes are scoped to the requested labs and their prerequisites. A
mixed CPU test file can supply selected test nodes without running its other
labs. Empty coverage is not claimed as a test pass. A new timestamped course
checkout is created on each run; setup cache/answers and the dedicated cluster
are reused. This is not mid-experiment resumption.

The corrected native GPU setup probe uses a complete course image tag such as
`nvidia/cuda:12.8.1-cudnn-runtime-ubuntu24.04`. The course stays v6.4; the runner is
v3.3. Real GPU/SDK assets, reviewed decisions and site service inputs still need
the actual values described by the wizard and course lab guide.

## One command

Extract the ZIP, open Ubuntu 22.04+ (including Ubuntu in Windows WSL2, or an Ubuntu Vast VM), and change
into `Tahakom_Lab_Runner`. Run:

```bash
bash start.sh
```

The launcher uses installed Python 3.11/3.12 directly. If the installed Python is
outside that range, it bootstraps a private Python 3.12 before launching the
controller. This includes Ubuntu 22.04's default Python 3.10.

Enter your Ubuntu sudo password when the package manager needs it. The command:

1. Installs Ubuntu build/system prerequisites, Git, Bash, jq, kcat and gettext.
2. Uses an existing working Docker installation, or installs Docker Engine,
   buildx and Compose from Docker's Ubuntu repository. It starts the native
   service when appropriate and applies Docker group access in the same invocation.
3. Clones the course `Code/` and root files, reads its version matrix, and installs
   kind, kubectl, Helm 3, mikefarah yq, Terraform, Trivy, cosign, crane, Kyverno CLI,
   chart-testing, Argo CD CLI, the Argo Rollouts kubectl plugin, k6 and act.
4. Offers a local K3s GPU cluster on a VM, a dedicated local kind scheduling sandbox,
   an existing dedicated lab context, or available local-only execution. The local sandbox configures the course registry
   and simulated GPU capacity for scheduling lessons. It has no real CUDA devices.
5. Guides you through missing environment inputs, explains which lab needs each,
   and saves answers in `lab_config.json` with mode 0600. Existing values and
   site overrides are preserved. You can defer inputs you do not have yet.
6. Installs the CPU, Feast and selected GPU Python environments using the course
   requirements; executes the complete CPU test suite; then runs all 114 workflow
   steps across the 20 labs and 3 extensions, including platform bootstrap.
7. Prompts again at the point of use for missing experiment/review files when
   their preceding executable steps have succeeded, and writes the lab reports.

`bash start.sh` and `python3 run_labs.py` enter the same workflow. The Python
controller and setup module themselves use only the standard library. Automatic
host installation targets Ubuntu 22.04+ on amd64/arm64; a prepared Linux/macOS
host can use `--no-setup`. On Windows, run in Ubuntu/WSL2, not PowerShell or CMD.
WSL2 itself must already be installed. Docker Desktop's Ubuntu integration can
supply Docker instead of installing a native engine.

## Running on Vast.ai

For the full course, select a **VM template** with SSH access. A regular Vast Docker
instance, including `vastai/base-image:cuda-13.4.2-auto`, does not supply the nested
Docker/Kubernetes host environment. The launcher detects container indicators and
stops with the VM selection guide before attempting to install a Docker daemon.
You can explicitly choose `--cluster none` for partial local execution; that leaves
Docker and cluster workflows incomplete.

Use the included `VAST_AI_SETUP.md` for the step-by-step rental and launch guide.
A recommended full-delivery allocation is two RTX 4090s, 16+ vCPUs, 64–128+ GB RAM,
and **200 GB disk**. These are planning recommendations, not proof that every model
or workload fits. In your screenshot 48 GB is the combined capacity of two GPUs;
a single GPU has 24 GB. Models that exceed one GPU need supported sharding or
smaller/quantized variants. The reported driver CUDA capability is not the installed
toolkit version.

On a fresh dedicated VM, extract the ZIP and run:

```bash
bash start.sh --cluster k3s
```

This installs a pinned K3s release in the course's Kubernetes minor, creates a
GPU server and a CPU worker inside the VM with a private kubeconfig and local registry, then installs
the course platform. The native GPU server is joined by a CPU worker container so GPU taints do not block ordinary CPU pods. The host NVIDIA runtime is used; the GPU Operator is configured
to keep the existing driver and host toolkit. After platform installation, the
runner probes again for advertised GPUs. Actual GPU workflow execution remains the
proof that CUDA is usable. The X1 mirror exercise provisions a separate small kind
sandbox, preserving the primary GPU context.

K3s provisioning writes a dedicated `tahakom-k3s` systemd service and retains its
cluster data and registry volume for inspection. It refuses to overwrite an existing
unrecognized K3s installation; use `--cluster existing` for that case. The provisioning
path is covered by controller tests and static checks; this package has not been
certified by running the complete stack on your rented Vast machine.

## What the wizard needs from you

A complete delivery still requires real GPU hardware and compatible host drivers
for GPU routes, staged vendor SDK/model/video assets, reachable services, and
actual instructor reviews and observation receipts. The setup does not replace
host GPU drivers or invent these inputs. With a local GPU it offers NVIDIA
Container Toolkit installation (which restarts Docker) and asks for a staged
TensorRT `trtexec` executable when missing. DeepStream/PeopleNet assets and a
prepared DeepStream container/pod remain site inputs.

For real LLM work, choose an existing OpenAI-compatible endpoint or supply the
absolute path to an existing GGUF model. For GGUF, the setup builds a CPU
`llama-server`; model downloads and their licenses remain your choice. The
controller can start a local real-model server for workflows that use LLM_URL.
The CPU prefix-cache comparison specifically needs a GGUF model and llama-server.
Supplying a remote LLM endpoint alone does not satisfy that separate experiment.

The course platform installs the pinned controllers and shared services. A
site-specific Kafka advertised listener, the capstone endpoint/deployment,
GitOps checkout, signing identity and reviewed evidence still need your actual
values. Read the per-input descriptions rather than entering example values.
Authentication uses normal Git, Docker and kubeconfig credentials; passwords are
not requested or embedded by the wizard.

Missing inputs appear as `MISSING_PREREQUISITE`, and dependent steps as `BLOCKED`.
Independent work continues. A successful setup or CPU test run does not certify
that all labs passed. The final report retains every unfinished step.

## Saved setup and repeat runs

The private `.tahakom-runner/` directory holds the verified tool cache, installation
receipts, a private kubeconfig, `setup.log`, `setup-inputs.md` and setup readiness
reports (`setup-report.json` / `setup-report.md`). CLI binaries are installed here
rather than replacing system-wide executables. Ubuntu packages and Docker are
system packages. Downloaded release binaries are checked against publisher
SHA256 before installation; cached binaries are checked again before reuse.
Component CLIs use the course version matrix where it specifies them. Other
bootstrap pins are explicit in `setup_labs.py` and the installed versions are
recorded. Publisher download/API failures are reported rather than bypassing
certificate or checksum verification.

Run the same command again after fixing an input. It reuses verified CLI downloads
and saved answers, keeps the lab cluster for inspection, and creates a fresh course
checkout and lab run. This is **setup reuse, not a mid-experiment resume**.

```bash
# Review existing answers rather than keeping them automatically.
python3 run_labs.py --edit-config

# Use your dedicated lab GPU cluster.
python3 run_labs.py --cluster existing --kube-context YOUR_LAB_CONTEXT

# CPU route on the managed local kind cluster.
python3 run_labs.py --cluster kind --route cpu

# Unattended run with already supplied configuration; nothing is fabricated.
python3 run_labs.py --non-interactive --cluster kind --config lab_config.json

# Use a prepared host without installer/wizard (the v2 execution behavior).
python3 run_labs.py --no-setup --config lab_config.json --kube-context YOUR_LAB_CONTEXT

# Print installer scope without probing, installing or changing anything.
python3 run_labs.py --setup-plan

# Inspect exact lab steps without cloning, probing or executing lab commands.
python3 run_labs.py --plan

# Readiness checks only; this does not install tools or execute the labs.
python3 run_labs.py --preflight-only --config lab_config.json --kube-context YOUR_LAB_CONTEXT
```

An unattended first run needs `--cluster` to select a sandbox; otherwise it uses
local-only execution and leaves cluster steps incomplete. An existing unrecognized
kind cluster named `mlops` requires interactive selection before it is dedicated
to the course. Provision once interactively before unattended reuse.

**Use a dedicated lab Kubernetes context.** Workflows modify the course namespaces
(`team-a`, `team-b`, `team-a-staging`, etc.), controllers, quotas and serving releases,
run failure drills, and can push a revert in the configured dedicated GitOps repo.
The original kubeconfig/current context is preserved using private copies. Keep
result folders private because they contain lab credentials and logs.

Allow roughly 100 GB free disk for a full course delivery (more for extra models),
at least the course's Docker CPU/RAM allocation for kind, and several hours. The
capstone's real acceptance soak remains 30 minutes at 50 requests/second with an
observed replica deletion and a distinct Ready replacement.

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

The wizard saves your configuration. Preflight can independently list missing tools and values per step.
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
