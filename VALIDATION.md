# Validation — runner v3.3

Checked 1 January 2027. Course repository: v6.4, unchanged by this package.
https://github.com/KAUST-Academy/2026_Tahakom_MLOps

## Addressed review findings

1. Python 3.10 --plan: controller planning accepts Python 3.10 and the launcher
   retains its no-install path. Plans write reports without setup or host probes.
2. Bootstrap configuration: --config and --setup-timeout are parsed before
   constructing the assistant; all original arguments survive interpreter exec.
   An unrelated malformed default no longer blocks a valid selected config.
3. Monitoring transition: C01.1 does not install monitoring. GPU Operator's
   ServiceMonitor option follows CRD availability. Later monitoring labs repair a
   skipped canonical exporter monitor, retain existing monitor configuration,
   and require an UP Prometheus target and finite DCGM_FI_DEV_GPU_UTIL samples.
   INSTALL_PLATFORM=0 runs verification without repairs.
4. Lab 1 restart lifetime: the runner renders a held probe whose lifetime exceeds
   the exercise timeout by an hour. It labels that Job with the current run ID
   and cleans up that run's Jobs on normal completion and failure.

## Executed checks

- 106 automated tests passed, with no skips on the build host. These include the
  previous 91 tests and 15 new review regression checks.
- Python 3.10 plan and execution gates are tested by substituting version_info in
  the real controller. The source is also parsed using Python 3.10 grammar.
  A native Python 3.10 executable is not installed on this build host.
- Real Python 3.12 direct execution and real Python 3.13 -> bootstrap -> Python
  3.12 handoff are exercised; uv installation/download is stubbed in the latter.
- The actual placement/denial/restart shell recipe and helper run against a
  synthetic kubectl backend whose clock advances 500 seconds in denial checks.
  Restart succeeds and cleanup runs. A separate denial failure preserves the
  failure status and still deletes the owned Job.
- Monitoring regression checks simulate CRD absence followed by availability,
  missing and existing monitors, unknown ports, target discovery retries, missing/
  DOWN targets and empty/nonfinite GPU samples. These are synthetic cluster/API
  responses, not measurements from a rented VM.
- All 23 CLI lab plans, all 114 workflow recipe shell syntax checks, platform
  adapters, module compilation and launcher syntax checks pass.
- The eight-page PDF is rendered/reviewed. All 23 commands, 24 clickable links
  (14 distinct targets), versions, margins and shell snippets are checked.
- CUDA runtime/devel and PyTorch image tags plus public documentation links
  resolve. Registry/URL evidence is retained from the immediately preceding
  v3.2 final review, with its actual HTTP results; it is not a GPU runtime test.

Evidence is in validation-v3.3/. Earlier publisher CLI download smoke checks are
not claimed as newly executed v3.3 checks. No models, tokens, kubeconfigs or user
lab_config.json are included in the archive. The PDF is embedded in the ZIP.

## Runtime limits

Fresh Ubuntu provisioning, systemd, native K3s with the Docker CPU worker, GPU
Operator, ServiceMonitor reconciliation and Prometheus scraping still require
real integration acceptance on the target Vast.ai VM. This host is not the two
RTX 4090 rental. CUDA workloads, TensorRT, DeepStream, multi-GPU experiments,
GitOps/signing and live reliability exercises have not been run end to end here.

The new monitoring and restart flows have executable regression coverage using
synthetic tools/APIs. Those tests do not certify GPU/platform integration or
course completion. Actual models, licenses, reviewed decisions, services and
observation receipts remain real inputs. Missing/blocked/failed/skipped work is
explicit in the reports. --cluster none remains a partial route.
