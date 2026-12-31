# Validation — runner v2.0

Reviewed on 31 December 2026 against repository identifier
`5f09b7f0bab44a9d4f12bcf98abb1e9b8b152b1d`:
https://github.com/KAUST-Academy/2026_Tahakom_MLOps

The repository was inspected through the connected GitHub tools. Its lab READMEs,
test suite, workflow, requirements, manifests and relevant command implementations
were used to build the versioned execution plan. Source files are not modified in
the GitHub repository by this delivery.

## Checks performed

- **23 controller tests passed**, covering timeout/descendant cleanup, independent
  continuation after failure, dependency blocking, missing inputs, all 23 labs,
  final evidence-gate coverage, topological ordering, route selection, rejection of
  CPU fallback as GPU success, mock-endpoint rejection, configuration constraints,
  exact negative-test outcomes, JUnit aggregation, safe HTML output and plan mode.
- Every one of the **114 shell recipes** passed `bash -n`.
- The standalone controller, tests and embedded Python helper source compiled.
- Inspected native Python command interfaces were compared with the lab recipes.
  This is static validation, not proof that every runtime integration succeeds.
- An actual **preflight-only run** completed with exit code 2, listing missing
  tools/services/input files and unselected hardware routes. It included all
  23 labs and all 114 planned steps.
- An actual full invocation attempted Git clone. It failed with the environment's
  `SSL certificate problem: self-signed certificate in certificate chain` and
  returned exit code 1. It still produced all report formats and accounted for
  every step (dependent steps blocked; hardware alternatives skipped).

Actual preflight and setup-failure reports are included under `validation-v2/`.
They intentionally show incomplete labs; none is presented as a successful delivery.

## What has not been established here

The course dependency installation and complete course workloads could not run
because cloning failed. No real CUDA, TensorRT, DeepStream, vLLM, Kubernetes,
registry, CI, alert, canary or capstone soak execution was validated on this host.
The controller tests use synthetic commands and input files and do not certify
those external systems. Run the package on the configured lab sandbox to obtain
the actual results and investigate errors recorded by that execution.

Some site-specific observations and reviewer decisions remain explicit configured
inputs. Missing or invalid inputs prevent completion; their values are not invented.
Receipt validation is structural and semantic, not independent authentication.

The full run mutates its selected dedicated lab sandbox as described in README.md.
Cluster resources are retained for review, and abrupt host termination can require
manual sandbox recovery. Git certificate verification remains enabled.
