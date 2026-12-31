# Tahakom MLOps end-to-end results

End-to-end execution plan for all 20 required labs and 3 extensions. Completion requires successful selected steps and evidence checks; unavailable steps remain visible.

Commit: clone not completed
Profile: auto; Kubernetes context: None

| Lab | Result | Completion |
|---|---|---|
| C01.1 GPU container isolation | BLOCKED | INCOMPLETE |
| C01.2 GPU platform evidence | BLOCKED | INCOMPLETE |
| C02.1 Reproducible pipeline | BLOCKED | INCOMPLETE |
| C02.2 Data quarantine | BLOCKED | INCOMPLETE |
| C03.1 Training, HPO and recovery | BLOCKED | INCOMPLETE |
| C03.2 Candidate evaluation | BLOCKED | INCOMPLETE |
| C04.1 Gated registry release | BLOCKED | INCOMPLETE |
| C04.2 Infrastructure delivery | BLOCKED | INCOMPLETE |
| C05.1 Serving platforms | BLOCKED | INCOMPLETE |
| C05.2 Secure serving | BLOCKED | INCOMPLETE |
| C06.1 Optimization gates | BLOCKED | INCOMPLETE |
| C06.2 Multi-camera capacity | BLOCKED | INCOMPLETE |
| C07.1 Distributed LLM serving | BLOCKED | INCOMPLETE |
| C07.2 Agent operations | BLOCKED | INCOMPLETE |
| C08.1 Tiers and caching | BLOCKED | INCOMPLETE |
| C08.2 Autoscaling and recovery | BLOCKED | INCOMPLETE |
| C09.1 Telemetry, drift and evaluation | BLOCKED | INCOMPLETE |
| C09.2 Incident response | BLOCKED | INCOMPLETE |
| C10.1 Canary rollback | BLOCKED | INCOMPLETE |
| C10.2 Capstone demonstration | BLOCKED | INCOMPLETE |
| X1 Air-gapped delivery | BLOCKED | INCOMPLETE |
| X2 Arabic LLM | BLOCKED | INCOMPLETE |
| X3 PDPL engineering controls | BLOCKED | INCOMPLETE |

## Step results

### SETUP / clone: FAILED


Exit: 128; seconds: 4.48.

[Full log](logs/001-clone.log)

```text
{"command": ["git", "clone", "--depth", "1", "--filter=blob:none", "--sparse", "--", "https://github.com/KAUST-Academy/2026_Tahakom_MLOps.git", "/workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository"], "cwd": "/workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z", "expected_exit_codes": [0]}
Cloning into '/workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository'...
fatal: unable to access 'https://github.com/KAUST-Academy/2026_Tahakom_MLOps.git/': SSL certificate problem: self-signed certificate in certificate chain
```

### PLATFORM / PLATFORM.ray-dependencies: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### PLATFORM / PLATFORM.local-gpu-image: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### PLATFORM / PLATFORM.local-gpu-python-tools: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### PLATFORM / PLATFORM.bootstrap: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Executable missing: helm
Exit: n/a; seconds: 0.

### PLATFORM / PLATFORM.course-image: BLOCKED

Repository/dependency setup did not complete; Docker daemon unavailable or inaccessible; Executable missing: docker; Configure at least one of: COURSE_IMAGE,REGISTRY
Exit: n/a; seconds: 0.

### PLATFORM / PLATFORM.gpu-image: SKIPPED

Alternative route: gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C01.1 / C01.1.cpu-container-runtime: BLOCKED

Repository/dependency setup did not complete; Docker daemon unavailable or inaccessible; Executable missing: docker
Exit: n/a; seconds: 0.

### C01.1 / C01.1.gpu-container-runtime: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C01.1 / C01.1.publish-probe: BLOCKED

Repository/dependency setup did not complete; Docker daemon unavailable or inaccessible; Executable missing: docker; Configuration value missing: REGISTRY
Exit: n/a; seconds: 0.

### C01.1 / C01.1.placement-denials-restart: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Executable missing: yq; Configuration value missing: PROBE_IMAGE
Exit: n/a; seconds: 0.

### C01.1 / C01.1.gpu-time-slicing: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C01.2 / C01.2.recorded-utilization-showback: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C01.2 / C01.2.live-utilization-showback: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C01.2 / C01.2.io-and-stall-budget: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C01.2 / C01.2.node-remediation: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Configuration value missing: REMEDIATION_NODE
Exit: n/a; seconds: 0.

### C02.1 / C02.1.pipeline-retry-cache-repeat: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C02.1 / C02.1.orchestrator: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Configuration value missing: COURSE_IMAGE
Exit: n/a; seconds: 0.

### C02.1 / C02.1.orchestrator-retry-evidence: BLOCKED

Repository/dependency setup did not complete; Set ORCHESTRATOR_RECEIPT to an existing input/evidence file
Exit: n/a; seconds: 0.

### C02.1 / C02.1.local-stream-crash-replay: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C02.1 / C02.1.kafka-stream-crash-replay: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Configuration value missing: KAFKA_BOOTSTRAP
Exit: n/a; seconds: 0.

### C02.1 / C02.1.feast-feature-parity: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/.venv-feast/bin/python
Exit: n/a; seconds: 0.

### C02.2 / C02.2.quarantine-version-restore: BLOCKED

Repository/dependency setup did not complete; Executable missing: dvc
Exit: n/a; seconds: 0.

### C02.2 / C02.2.review-quarantine: BLOCKED

Repository/dependency setup did not complete; Configuration value missing: APPROVER; Set QUARANTINE_REVIEW_FILE to an existing input/evidence file
Exit: n/a; seconds: 0.

### C03.1 / C03.1.distributed-training-and-recovery: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C03.1 / C03.1.parallel-hpo-confirm-export: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C03.1 / C03.1.gpu-ddp-fsdp-recovery: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C03.2 / C03.2.evaluate-quality-calibration-active-learning: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C03.2 / C03.2.real-llm-judge: BLOCKED

Repository/dependency setup did not complete; Endpoint missing: LLM_URL; Configuration value missing: LLM_MODEL
Exit: n/a; seconds: 0.

### C03.2 / C03.2.review-model-card: BLOCKED

Repository/dependency setup did not complete; Set MODEL_CARD_FILE to an existing input/evidence file; Configuration value missing: APPROVER
Exit: n/a; seconds: 0.

### C04.1 / C04.1.candidate-and-gates: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C04.1 / C04.1.execute-ci: BLOCKED

Repository/dependency setup did not complete; Docker daemon unavailable or inaccessible; Executable missing: docker; Executable missing: act
Exit: n/a; seconds: 0.

### C04.1 / C04.1.approved-register: BLOCKED

Repository/dependency setup did not complete; Configuration value missing: APPROVER
Exit: n/a; seconds: 0.

### C04.2 / C04.2.terraform-and-security-plan: BLOCKED

Repository/dependency setup did not complete; Executable missing: terraform; Executable missing: trivy
Exit: n/a; seconds: 0.

### C04.2 / C04.2.policy-chart-tests: BLOCKED

Repository/dependency setup did not complete; Executable missing: kyverno; Executable missing: helm
Exit: n/a; seconds: 0.

### C04.2 / C04.2.admission-denials: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl
Exit: n/a; seconds: 0.

### C04.2 / C04.2.supply-chain-verification: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Executable missing: cosign; Executable missing: trivy; Configuration value missing: SIGNED_IMAGE; Configuration value missing: UNSIGNED_IMAGE; Configuration value missing: CERTIFICATE_IDENTITY; Set SBOM_FILE to an existing input/evidence file; Set SIGNATURE_POLICY_FILE to an existing input/evidence file
Exit: n/a; seconds: 0.

### C04.2 / C04.2.cluster-registry-seed-and-staging: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Executable missing: helm; Executable missing: ct; Configuration value missing: COURSE_IMAGE; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C04.2 / C04.2.gitops-self-heal-rollback: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Executable missing: argocd; Set ARGO_PROJECT_FILE to an existing input/evidence file; Set ARGO_APPLICATION_FILE to an existing input/evidence file; Configuration value missing: TEAM_GIT_DIR
Exit: n/a; seconds: 0.

### C05.1 / C05.1.build-model-repository: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C05.1 / C05.1.ray-reference-batch-async-comparison: BLOCKED

Repository/dependency setup did not complete; Executable missing: serve; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C05.1 / C05.1.triton-cpu-benchmark: BLOCKED

Repository/dependency setup did not complete; Docker daemon unavailable or inaccessible; Executable missing: docker
Exit: n/a; seconds: 0.

### C05.1 / C05.1.triton-gpu-benchmark: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C05.1 / C05.1.kserve-benchmark: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Configuration value missing: COURSE_IMAGE
Exit: n/a; seconds: 0.

### C05.2 / C05.2.batching-and-secure-gateway: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C05.2 / C05.2.envoy-network-bypass-denial: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Configuration value missing: COURSE_IMAGE
Exit: n/a; seconds: 0.

### C05.2 / C05.2.triton-priority-policies: BLOCKED

Repository/dependency setup did not complete; Docker daemon unavailable or inaccessible; Executable missing: docker
Exit: n/a; seconds: 0.

### C05.2 / C05.2.gpu-model-analyzer: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C06.1 / C06.1.cpu-quantization-gates: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C06.1 / C06.1.gpu-tensorrt-quantization: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C06.1 / C06.1.accepted-artifact-serving-sweep: BLOCKED

Repository/dependency setup did not complete; Docker daemon unavailable or inaccessible; Executable missing: docker
Exit: n/a; seconds: 0.

### C06.2 / C06.2.cpu-capacity-and-privacy: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C06.2 / C06.2.gpu-deepstream-capacity: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C06.2 / C06.2.gpu-camera-events-and-reconnect: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C06.2 / C06.2.gpu-reconnection-evidence: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C07.1 / C07.1.placement-plan: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C07.1 / C07.1.stage-cluster-model-adapters: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C07.1 / C07.1.cluster-prefix-cache-on-off: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C07.1 / C07.1.cpu-prefix-cache-on-off: BLOCKED

Repository/dependency setup did not complete; Executable missing: llama-server; Set GGUF_MODEL to an existing input/evidence file; Configuration value missing: LLM_ENGINE_DESCRIPTION
Exit: n/a; seconds: 0.

### C07.1 / C07.1.lora-comparison: BLOCKED

Repository/dependency setup did not complete; Endpoint missing: LORA4_URL; Endpoint missing: LORA1_URL; Configuration value missing: ADAPTER_DIGESTS
Exit: n/a; seconds: 0.

### C07.1 / C07.1.cluster-lora-comparison: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C07.1 / C07.1.multi-gpu-tp2-dp2: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C07.2 / C07.2.agent-recovery-permissions-tasks: BLOCKED

Repository/dependency setup did not complete; Endpoint missing: LLM_URL; Configuration value missing: LLM_MODEL; Configuration value missing: APPROVER
Exit: n/a; seconds: 0.

### C08.1 / C08.1.tiers-cache-version-failure-edge: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C08.2 / C08.2.autoscale-simulation: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C08.2 / C08.2.keda-load-metric-failure-recovery: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Configuration value missing: COURSE_IMAGE
Exit: n/a; seconds: 0.

### C09.1 / C09.1.telemetry-drift-production-judge: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx; Configuration value missing: ONCALL; Set SLI_DIAGNOSIS_FILE to an existing input/evidence file; Endpoint missing: LLM_URL; Configuration value missing: LLM_MODEL
Exit: n/a; seconds: 0.

### C09.1 / C09.1.trace-correlation-pii-scan: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C09.2 / C09.2.burn-rate-predictions: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C09.2 / C09.2.live-alert-incident-recovery: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Executable missing: helm; Configuration value missing: COURSE_IMAGE; Configuration value missing: INCIDENT_ALERT_NAME
Exit: n/a; seconds: 0.

### C09.2 / C09.2.review-postmortem: BLOCKED

Repository/dependency setup did not complete; Set POSTMORTEM_FILE to an existing input/evidence file; Configuration value missing: APPROVER
Exit: n/a; seconds: 0.

### C10.1 / C10.1.cpu-canary-scenarios: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C10.1 / C10.1.cluster-canary-rollback-quality: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Executable missing: k6; Executable missing: helm; Configuration value missing: COURSE_IMAGE; Configuration value missing: APPROVER; Set GATEWAY_LOG to an existing input/evidence file; Set MODEL_LOG to an existing input/evidence file
Exit: n/a; seconds: 0.

### C10.1 / C10.1.governance-before-release: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Configuration value missing: APPROVER; Set GATEWAY_LOG to an existing input/evidence file; Set MODEL_LOG to an existing input/evidence file; Set MODEL_CARD_FILE to an existing input/evidence file
Exit: n/a; seconds: 0.

### C10.2 / C10.2.capstone-feature-pipeline-training: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/.venv-feast/bin/python
Exit: n/a; seconds: 0.

### C10.2 / C10.2.grounded-assistant-rag-gate: BLOCKED

Repository/dependency setup did not complete; Endpoint missing: LLM_URL; Configuration value missing: LLM_MODEL
Exit: n/a; seconds: 0.

### C10.2 / C10.2.kafka-capstone-replay-consume: BLOCKED

Repository/dependency setup did not complete; Configuration value missing: KAFKA_BOOTSTRAP; Configuration value missing: MODEL_URL
Exit: n/a; seconds: 0.

### C10.2 / C10.2.kafka-delivery-verification: BLOCKED

Repository/dependency setup did not complete; Set CAPSTONE_STREAM_RECEIPT to an existing input/evidence file
Exit: n/a; seconds: 0.

### C10.2 / C10.2.thirty-minute-soak-with-disruption: BLOCKED

Repository/dependency setup did not complete; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Configuration value missing: SOAK_URL; Configuration value missing: SOAK_POD_SELECTOR; Configuration value missing: SOAK_NAMESPACE; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx
Exit: n/a; seconds: 0.

### C10.2 / C10.2.governance-index-demo: BLOCKED

Repository/dependency setup did not complete; Set MODEL_CARD_FILE to an existing input/evidence file; Set DEMO_RECEIPT to an existing input/evidence file
Exit: n/a; seconds: 0.

### X1 / X1.bundle-verify-tamper-mirror: BLOCKED

Repository/dependency setup did not complete; Executable missing: crane; Configuration value missing: REGISTRY
Exit: n/a; seconds: 0.

### X1 / X1.disconnected-cluster-pull: BLOCKED

Repository/dependency setup did not complete; Docker daemon unavailable or inaccessible; Executable missing: docker; Set --kube-context (or kube_context in the config) to select the dedicated lab sandbox.; Executable missing: kubectl; Executable missing: kind; Configuration value missing: KIND_CLUSTER
Exit: n/a; seconds: 0.

### X2 / X2.arabic-tokenizer-retrieval: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### X2 / X2.arabic-real-model-response-gate: BLOCKED

Repository/dependency setup did not complete; Endpoint missing: LLM_URL; Configuration value missing: LLM_MODEL
Exit: n/a; seconds: 0.

### X2 / X2.allam-gpu-staging-tokenizers: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### X3 / X3.pdpl-config-and-real-log-scan: BLOCKED

Repository/dependency setup did not complete; Set GATEWAY_LOG to an existing input/evidence file; Set MODEL_LOG to an existing input/evidence file
Exit: n/a; seconds: 0.

### X3 / X3.four-store-access-erase-verify: BLOCKED

Repository/dependency setup did not complete; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/artifacts/candidates/baseline/model.onnx; Configuration value missing: APPROVER; Set DSR_MODEL_DECISION_FILE to an existing input/evidence file; File missing: /workspace/scratch/4dd2e10207c2/deliverables/Tahakom_Lab_Runner/validation-v2/live/run-20261231T211659-402338Z/repository/Code/.venv-feast/bin/python
Exit: n/a; seconds: 0.

### X3 / X3.breach-clock-exercise: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C03.1 / C03.1.local-gpu-distributed-comparison: SKIPPED

Alternative route: local-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C06.1 / C06.1.cluster-tensorrt-lane: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C06.2 / C06.2.cluster-deepstream-capacity: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C07.1 / C07.1.restore-sandbox-quota: SKIPPED

Alternative route: cluster-gpu not selected by hardware/profile
Exit: n/a; seconds: 0.

### C01.1 / C01.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C01.2 / C01.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C02.1 / C02.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C02.2 / C02.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C03.1 / C03.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C03.2 / C03.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C04.1 / C04.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C04.2 / C04.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C05.1 / C05.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C05.2 / C05.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C06.1 / C06.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C06.2 / C06.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C07.1 / C07.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C07.2 / C07.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C08.1 / C08.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C08.2 / C08.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C09.1 / C09.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C09.2 / C09.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C10.1 / C10.1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### C10.2 / C10.2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### X1 / X1.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### X2 / X2.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

### X3 / X3.evidence-check: BLOCKED

Repository/dependency setup did not complete
Exit: n/a; seconds: 0.

## CPU test results
