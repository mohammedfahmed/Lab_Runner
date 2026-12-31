# Validation — runner v3.0

Checked 1 January 2027 against:
https://github.com/KAUST-Academy/2026_Tahakom_MLOps

Observed HEAD: `5f09b7f0bab44a9d4f12bcf98abb1e9b8b152b1d`.
The standalone runner version is 3.0; the course repository remains v6.4. No
upstream repository source files or course slide/lab PDFs were changed.

## Executed checks

- **56 tests passed**: the original 23 controller/workflow tests and 33 additional
  installer/configuration/runtime-discovery tests. They use private temporary
  files and synthetic commands, not the full course workloads.
- All **114 original workflow recipes** pass Bash syntax checks. The K3s GPU
  platform adapter and launcher also pass Bash syntax checks. The controller,
  setup module, Python bootstrap and tests compile.
- The plan retains all **20 required labs and 3 extensions**, dependency ordering
  and final evidence gates. Plan/setup-plan modes perform no probes or installs.
- **16 real publisher downloads were checksum-verified and executed for version
  checks**, all returning 0: kind, yq, Trivy, cosign, crane, Kyverno, chart-testing,
  Argo CD, Argo Rollouts kubectl plugin, k6, act, kubectl, Helm, Terraform, K3s and
  uv. This ran on Linux amd64. Arm64 asset naming was checked against publisher
  metadata; Arm64 binaries were not executed.
- Git connectivity succeeded with TLS verification enabled. This build host
  supplies a trusted proxy CA through SSL_CERT_FILE; the runner shares an explicit
  trust bundle with Git and pip when those tools have no setting of their own.
  Certificate verification remains enabled.

Evidence is in `validation-v3/controller-tests.log`, `download-smoke.json`,
`git-connectivity.json`, `setup-plan.json`, the course version snapshot and the
read-only plan reports. The original workflow builder is unchanged from v2.0;
VM-specific platform/X1 adapters are injected at setup and recorded in the plan.

## Added test coverage

Atomic 0600 config writes and preservation after write failure; symlink rejection;
preservation of config/overrides; safe version parsing; HTTPS and SHA256 checks;
retention of the old binary after a bad download; archive reading without path
extraction; cache tamper detection and receipt retention; independent tool
installation after a failure; course version precedence; complete input inventory;
wizard persistence; inherited endpoints; noninteractive missing inputs; closed
input recovery; point-of-use evidence prompts; explicit cluster/context selection;
retention of unrecognized kind clusters; read-only CLI modes; default guided
entry; prepare-to-execute flow; large Kubernetes JSON; exclusion of simulated GPU
advertisements; container checks before system changes; partial container mode
without nested Docker installation; K3s container rejection; GPU VM selection;
K3s bootstrap syntax/driver preservation; and explicit CA configuration reuse.

## What remains unvalidated

This build host is not the user's Vast VM and does not supply the target two-GPU
Docker/Kubernetes environment. The following were **not executed end to end**:

- Apt/Docker/systemd provisioning on a fresh Ubuntu 22.04 or 24.04 VM.
- Managed Python download on Ubuntu 22.04 (uv itself was downloaded and run).
- Native K3s installation, GPU Operator, registry integration, CUDA execution,
  and the X1 secondary kind sandbox on Vast.
- Complete course dependency installation and all 114 lab commands.
- TensorRT, DeepStream/PeopleNet, multi-GPU serving/training, live alert/canary
  experiments and the disrupted 30-minute capstone soak.

A regular Vast base-image container cannot supply the full nested Docker/Kubernetes
host environment. Full setup stops and points to the VM guide. `--cluster none`
is explicitly partial and cannot count as full completion.

Real GPU execution, platform integration and full lab acceptance must be established
on the prepared rented VM using actual models, services, credentials, assets,
reviewer decisions and observation receipts. Structural receipt checks do not
authenticate authors or independently establish provenance. Unavailable steps
remain missing, blocked, failed or skipped in the reports.
