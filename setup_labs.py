"""Interactive host provisioning for Tahakom Lab Runner 3.3 (stdlib only).

Automatic host provisioning targets Ubuntu 22.04+ / WSL2 / Vast Ubuntu VMs.
Downloads use HTTPS and publisher SHA256 checks before executable installation.
No cluster, model, reviewer decision or measurement is invented.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from lab_selection import scope_needs, TENANCY
from cluster_support import cpu_agent_command
from gpu_monitoring import CHECK_SHELL as GPU_MONITORING_CHECK

VERSION = "3.3"
K3S_VERSION = "v1.34.1+k3s1"  # same Kubernetes minor as the course matrix
VAST_GUIDE = "https://docs.vast.ai/guides/instances/virtual-machines"


def host_environment():
    """Read platform indicators without touching credentials or cloud APIs."""
    def read(path):
        try:
            return Path(path).read_text(errors="replace")
        except OSError:
            return ""
    container = Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()
    container |= bool(re.search(r"docker|kubepods|containerd|lxc", read("/proc/1/cgroup")))
    vast = bool(os.environ.get("VAST_CONTAINERLABEL") or os.environ.get("VAST_TCP_PORT_22") or
                (os.environ.get("CONTAINER_ID") and os.environ.get("PUBLIC_IPADDR")))
    return {"container": container, "vast_indicators": vast, "pid1": read("/proc/1/comm").strip(),
            "systemd": Path("/run/systemd/system").is_dir(), "disk_free_gib": round(shutil.disk_usage(Path.cwd()).free / 2**30, 1)}


K3S_GPU_BOOTSTRAP = r'''
if [[ "${INSTALL_PLATFORM:-0}" == 1 ]]; then
  # K3s detects the preinstalled NVIDIA runtime; never replace the rental's driver.
  FILTER=()
  [[ -z "${RUNNER_PLATFORM_COMPONENTS:-}" ]] || FILTER=(--only "$RUNNER_PLATFORM_COMPONENTS")
  bash platform/bootstrap.sh --cpu "${FILTER[@]}"
  helm repo add nvidia https://helm.ngc.nvidia.com/nvidia
  GPU_SERVICE_MONITOR=false
  if kubectl get crd servicemonitors.monitoring.coreos.com >/dev/null 2>&1; then GPU_SERVICE_MONITOR=true; fi
  helm upgrade --install gpu-operator nvidia/gpu-operator --version "$GPU_OPERATOR" \
    -n gpu-operator --create-namespace -f platform/helm-values/gpu-operator.yaml \
    --set driver.enabled=false --set toolkit.enabled=false \
    --set dcgmExporter.serviceMonitor.enabled="$GPU_SERVICE_MONITOR" --wait --timeout 15m
  for i in $(seq 1 120); do
    COUNT=$(kubectl get nodes -o json | python -c 'import json,sys; print(sum(int(n.get("status",{}).get("allocatable",{}).get("nvidia.com/gpu","0")) for n in json.load(sys.stdin)["items"]))')
    [[ "$COUNT" -ge 1 ]] && break
    sleep 5
  done
  [[ "$COUNT" -ge 1 ]] || { echo 'GPU device plugin did not advertise physical GPUs'; exit 1; }
fi
export CLUSTER_HAS_GPU=1
if [[ -n "${RUNNER_PLATFORM_COMPONENTS:-}" ]]; then
  python "$RUNNER_VERIFY_PLATFORM" --components "$RUNNER_PLATFORM_COMPONENTS" --gpu
else
  bash platform/verify-platform.sh
fi
''' + GPU_MONITORING_CHECK
# Versions not supplied by Code/platform/versions.env are explicit bootstrap pins.
# Release asset metadata supplies SHA256. Never silently execute an unverified file.
TOOLS = {
    "kind": ("kubernetes-sigs/kind", "v0.30.0", "kind-{os}-{arch}"),
    "yq": ("mikefarah/yq", "v4.48.1", "yq_{os}_{arch}"),
    "trivy": ("aquasecurity/trivy", "v0.77.0", "trivy_{bare}_{title}-{trivy_arch}.tar.gz"),
    "cosign": ("sigstore/cosign", "v2.6.1", "cosign-{os}-{arch}"),
    "crane": ("google/go-containerregistry", "v0.20.6", "go-containerregistry_{title}_{crane_arch}.tar.gz"),
    "kyverno": ("kyverno/kyverno", "v1.18.0", "kyverno-cli_{version}_{os}_{crane_arch}.tar.gz"),
    "ct": ("helm/chart-testing", "v3.14.0", "chart-testing_{bare}_{os}_{arch}.tar.gz"),
    "argocd": ("argoproj/argo-cd", "v3.5.0", "argocd-{os}-{arch}"),
    "kubectl-argo-rollouts": ("argoproj/argo-rollouts", "v1.9.0", "kubectl-argo-rollouts-{os}-{arch}"),
    "k6": ("grafana/k6", "v1.3.0", "k6-{version}-{os}-{arch}.tar.gz"),
    "act": ("nektos/act", "v0.2.82", "act_{title}_{act_arch}.tar.gz"),
}
MATRIX_KEYS = {"kyverno": "KYVERNO", "argocd": "ARGOCD", "kubectl-argo-rollouts": "ARGO_ROLLOUTS"}
BASE_PACKAGES = ["git", "bash", "curl", "ca-certificates", "gnupg", "jq", "gettext-base",
                 "kcat", "build-essential", "cmake", "ninja-build", "pkg-config", "unzip",
                 "python3-venv", "python3-dev", "libgomp1", "libgl1", "libglib2.0-0", "openssl"]
HELP = {
    "APPROVER": "Name or identity of the actual reviewer for promotion and agent approval.",
    "ONCALL": "Actual incident responder name or identity.",
    "REGISTRY": "Writable container registry, e.g. localhost:5001 for the managed kind sandbox. Log in with docker login beforehand for private registries.",
    "LLM_URL": "Reachable OpenAI-compatible base URL ending in /v1. Must serve a real model, not mock.",
    "LLM_MODEL": "Exact model ID served at LLM_URL.",
    "LLM_ENGINE_DESCRIPTION": "Truthful engine/model/hardware description for the benchmark report.",
    "GGUF_MODEL": "Absolute path to an existing, licensed GGUF model. A CPU llama-server can be built automatically.",
    "KAFKA_BOOTSTRAP": "Kafka bootstrap address reachable from THIS host, e.g. localhost:9092; includes advertised listener routing.",
    "KAFKA_HOST": "Kafka hostname only (no port); this lab appends :9092. Must resolve from this host and the DeepStream container.",
    "MODEL_URL": "Reachable lab model serving URL. Deployment-specific; use the lab guide.",
    "SOAK_URL": "Reachable capstone endpoint for the real 30-minute, 50 requests/second disrupted soak.",
    "SOAK_NAMESPACE": "Dedicated capstone namespace containing the predictor to disrupt.",
    "SOAK_POD_SELECTOR": "Label selector for the capstone predictor pods to disrupt.",
    "TEAM_GIT_DIR": "Absolute path to the DEDICATED lab GitOps checkout; the rollback exercise commits and pushes a revert.",
    "VLLM_IMAGE": "Reviewed vLLM image pinned by @sha256 digest, matching course GPU versions.",
    "COURSE_IMAGE": "Optional existing course image digest. Leave empty to build and push using REGISTRY.",
    "COURSE_GPU_IMAGE": "Optional existing course GPU image digest. Leave empty to build and push using REGISTRY.",
    "GPU_PYTHON": "Optional compatible GPU Python interpreter. The local GPU workflow creates one automatically.",
    "DEEPSTREAM_POD": "Pod name in team-a for the prepared DeepStream environment, including staged camera/model assets.",
    "DEEPSTREAM_CONTAINER": "Existing prepared DeepStream Docker container (alternative to DEEPSTREAM_POD).",
    "TENSORRT_POD": "Prepared TensorRT Kubernetes pod used by the course GPU lane.",
    "CERTIFICATE_IDENTITY": "Actual cosign signing certificate identity for the signed image.",
    "REMEDIATION_NODE": "Dedicated sandbox node on which the controlled node-failure drill is allowed.",
    "INSTALL_PLATFORM": "1 installs the pinned course add-ons; 0 verifies an already prepared platform.",
}


class SetupError(RuntimeError):
    pass


def private_json(path, data):
    """Atomic write, no partial config on Ctrl+C, private mode before any bytes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise SetupError("Refusing to replace a symlink: " + str(path))
    fd, tmp = tempfile.mkstemp(prefix="." + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def matrix_values(path):
    result = {}
    if Path(path).is_file():
        for line in Path(path).read_text().splitlines():
            match = re.fullmatch(r"([A-Z_]+)=([^\s#]+)\s*(?:#.*)?", line.strip())
            if match:
                result[match[1]] = match[2]
    return result


def fetch(url):
    if not url.startswith("https://"):
        raise SetupError("Downloads require HTTPS: " + url)
    req = urllib.request.Request(url, headers={"User-Agent": "Tahakom-Lab-Runner/3.3"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as response:
                if not response.geturl().startswith("https://"):
                    raise SetupError("Insecure download redirect")
                return response.read()
        except OSError:
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


def verified_payload(payload, digest):
    digest = digest.removeprefix("sha256:")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
        raise SetupError("Publisher SHA256 checksum is unavailable; file was not installed.")
    if hashlib.sha256(payload).hexdigest().lower() != digest.lower():
        raise SetupError("SHA256 mismatch; file was not installed.")
    return payload


def archive_file(payload, binary, kind):
    """Read only named regular files; never extract archive paths or symlinks."""
    if kind == "raw":
        return payload
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            matches = [n for n in archive.namelist() if Path(n).name == binary and not n.endswith("/")]
            if len(matches) != 1:
                raise SetupError("Expected one binary named " + binary)
            return archive.read(matches[0])
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        matches = [m for m in archive.getmembers() if m.isfile() and Path(m.name).name == binary]
        if len(matches) != 1:
            raise SetupError("Expected one regular binary named " + binary)
        return archive.extractfile(matches[0]).read()


def required_inputs(workflow):
    """All external inputs, including alternatives, with step IDs for guidance."""
    result = {}
    for step in workflow:
        for requirement in step.get("requires", []):
            kind, _, value = requirement.partition(":")
            if kind not in {"value", "value-file", "any-value", "endpoint"}:
                continue
            for name in value.split(","):
                item = result.setdefault(name, {"steps": [], "file": False, "alternatives": []})
                item["steps"].append(step["id"])
                item["file"] |= kind == "value-file"
                if kind == "any-value":
                    item["alternatives"].append(value.split(","))
    return result


class Assistant:
    def __init__(self, args):
        self.args = args
        self.state = args.setup_dir.expanduser().resolve()
        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.state.chmod(0o700)
        self.bin = self.state / "bin"
        self.bin.mkdir(exist_ok=True)
        os.environ["PATH"] = str(self.bin) + os.pathsep + os.environ.get("PATH", "")
        # Reuse an explicitly supplied organizational CA bundle across Git/pip/curl.
        # This keeps TLS verification enabled behind a trusted corporate proxy.
        ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
        if ca and Path(ca).is_file():
            for key in ("GIT_SSL_CAINFO", "PIP_CERT", "CURL_CA_BUNDLE"):
                os.environ.setdefault(key, ca)
        self.config_path = (args.config or Path("lab_config.json")).expanduser().resolve()
        self.config = json.loads(self.config_path.read_text()) if self.config_path.exists() else {"values": {}, "overrides": {}}
        if not isinstance(self.config, dict) or not isinstance(self.config.get("values", {}), dict):
            raise SetupError("Configuration must contain an object named values.")
        self.config.setdefault("values", {})
        self.interactive = not args.non_interactive and sys.stdin.isatty()
        self.errors = []
        self.installations = []
        self.prompted_during_run = set()
        self.system = platform.system().lower()
        self.arch = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())
        self.ubuntu = self.system == "linux" and platform.freedesktop_os_release().get("ID") == "ubuntu"
        self.log_path = self.state / "setup.log"

    def save(self):
        private_json(self.config_path, self.config)
        self.args.config = self.config_path

    def ask(self, title, default="", choices=None):
        if not self.interactive:
            return default
        while True:
            try:
                value = input(f"{title}" + (f" [{default}]" if default else "") + ": ").strip()
            except EOFError as exc:
                raise SetupError("Input closed. Configuration was saved; rerun the same command.") from exc
            value = value or default
            if not choices or value in choices:
                return value
            print("Choose " + ", ".join(choices))

    def command(self, argv, *, cwd=None, check=True, capture=False, timeout=None):
        """Keep sudo input attached to terminal. Downloaded tools never run as root."""
        print("Setup: " + shlex.join(list(map(str, argv))), flush=True)
        try:
            p = subprocess.run(list(map(str, argv)), cwd=cwd, text=True,
                               stdout=subprocess.PIPE if capture else None,
                               stderr=subprocess.PIPE if capture else None,
                               timeout=timeout or self.args.setup_timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            if check:
                raise SetupError(str(exc)) from exc
            return None
        with self.log_path.open("a") as log:
            log.write(shlex.join(list(map(str, argv))) + f" -> {p.returncode}\n")
        if check and p.returncode:
            raise SetupError("Command failed (" + str(p.returncode) + "): " + shlex.join(list(map(str, argv))))
        return p

    def sudo(self, argv, **kwargs):
        if os.geteuid() == 0:
            return self.command(argv, **kwargs)
        if not shutil.which("sudo"):
            raise SetupError("sudo is required to install Ubuntu system packages.")
        return self.command(["sudo", *argv], **kwargs)

    def initialize(self):
        print(f"Tahakom Lab Runner {VERSION} — install, configure, execute selected labs")
        print("Host provisioning: Ubuntu 22.04+ / Ubuntu in WSL2 / Vast VM; hardware and approved assets remain real inputs.")
        print("State: " + str(self.state) + "\nConfiguration: " + str(self.config_path))
        if not self.arch:
            raise SetupError("Automatic installation supports amd64 and arm64 hosts.")
        if not self.ubuntu:
            raise SetupError("Automatic host installation requires Ubuntu 22.04+ (including WSL2/Vast VM). On a prepared Linux/macOS host use --no-setup.")
        version = platform.freedesktop_os_release().get("VERSION_ID", "0")
        if tuple(map(int, version.split(".")[:2])) < (22, 4):
            raise SetupError("Use Ubuntu 22.04+; bash start.sh bootstraps Python 3.12 on older Python installations.")
        self.host = host_environment()
        private_json(self.state / "host-check.json", self.host)
        needs = getattr(self.args, 'scope_plan', {'docker': True, 'cluster': True})
        if self.host["container"] and not self.host["systemd"] and needs['cluster']:
            message = "This shell is inside a container. The full course requires Docker and Kubernetes inside a full VM. On Vast use a VM template: " + VAST_GUIDE
            print(message)
            if self.args.cluster not in {"none", "existing"}:
                selected = self.ask("1=stop and move to a VM, 2=continue available local labs only", "1", ["1", "2"])
                if selected == "1":
                    raise SetupError(message + "; use --cluster none only for explicitly partial local execution.")
                self.args.cluster = "none"
        if self.host["disk_free_gib"] < 100:
            print(f"Only {self.host['disk_free_gib']} GiB free in the working filesystem. Full-course planning needs at least 100 GB; 200 GB is recommended for a Vast VM. Check the actual rental quota too.")
            if self.args.cluster == "k3s" and self.host["disk_free_gib"] < 90:
                raise SetupError("The full GPU-cluster profile needs a larger disk before provisioning. On Vast create a VM with approximately 200 GB allocated.")
        # Apt skips installed packages; no dist-upgrade, driver replacement, or system pip.
        self.sudo(["apt-get", "update"])
        packages = list(BASE_PACKAGES)
        if tuple(map(int, version.split(".")[:2])) < (24, 4):
            packages[packages.index("kcat")] = "kafkacat"
        self.sudo(["apt-get", "install", "-y", "--no-upgrade", *packages])
        if (needs['docker'] or needs['cluster']) and not (self.host["container"] and not self.host["systemd"]):
            self.ensure_docker()
        self.save()

    def ensure_docker(self):
        if not shutil.which("docker"):
            codename = platform.freedesktop_os_release().get("VERSION_CODENAME", "")
            if not re.fullmatch("[a-z]+", codename):
                raise SetupError("Cannot identify the Ubuntu release for the Docker repository.")
            key = self.state / "docker.asc"
            key.write_bytes(fetch("https://download.docker.com/linux/ubuntu/gpg"))
            self.sudo(["install", "-m", "0755", "-d", "/etc/apt/keyrings"])
            self.sudo(["install", "-m", "0644", key, "/etc/apt/keyrings/docker.asc"])
            source = self.state / "docker.sources"
            source.write_text(f"Types: deb\nURIs: https://download.docker.com/linux/ubuntu\nSuites: {codename}\nComponents: stable\nArchitectures: {self.arch}\nSigned-By: /etc/apt/keyrings/docker.asc\n")
            self.sudo(["install", "-m", "0644", source, "/etc/apt/sources.list.d/docker.sources"])
            self.sudo(["apt-get", "update"])
            self.sudo(["apt-get", "install", "-y", "docker-ce", "docker-ce-cli", "containerd.io", "docker-buildx-plugin", "docker-compose-plugin"])
        result = self.command(["docker", "info"], capture=True, check=False, timeout=30)
        if result and result.returncode == 0:
            return
        # Prefer Docker Desktop integration when it exists. A native engine can be started in Ubuntu/WSL with systemd.
        if Path("/run/systemd/system").is_dir():
            self.sudo(["systemctl", "start", "docker"], check=False)
        else:
            self.sudo(["service", "docker", "start"], check=False)
        result = self.command(["docker", "info"], capture=True, check=False, timeout=30)
        if result and result.returncode == 0:
            return
        if os.geteuid() != 0 and Path("/var/run/docker.sock").exists() and not os.environ.get("TAHAKOM_DOCKER_GROUP_REEXEC"):
            username = __import__("pwd").getpwuid(os.getuid()).pw_name
            print("Enabling this user's Docker group access and continuing in the same command.")
            self.sudo(["usermod", "-aG", "docker", username])
            self.save()
            os.environ["TAHAKOM_DOCKER_GROUP_REEXEC"] = "1"
            # sg applies group membership without a logout; preserve all caller flags.
            command = shlex.join([sys.executable, str(Path(sys.argv[0]).resolve()), *sys.argv[1:]])
            os.execvpe("sg", ["sg", "docker", "-c", command], os.environ)
        raise SetupError("Docker is not usable. In WSL, enable Docker Desktop's Ubuntu integration, or start the native Docker service, then rerun this command. Existing installations were retained.")

    def release(self, repo, version):
        return json.loads(fetch(f"https://api.github.com/repos/{repo}/releases/tags/{version}"))

    def github_install(self, tool, repo, version, pattern):
        title = "Linux" if self.system == "linux" else "Darwin"
        fmt = dict(os=self.system, arch=self.arch, title=title, version=version, bare=version.lstrip("v"),
                   trivy_arch="64bit" if self.arch == "amd64" else "ARM64",
                   crane_arch="x86_64" if self.arch == "amd64" else "arm64",
                   act_arch="x86_64" if self.arch == "amd64" else "arm64")
        name = pattern.format(**fmt)
        release = self.release(repo, version)
        matches = [a for a in release.get("assets", []) if a["name"] == name]
        if len(matches) != 1:
            raise SetupError(f"No unique {name} asset in {repo} {version}. See setup-inputs.md.")
        asset = matches[0]
        digest = asset.get("digest") or ""
        payload = verified_payload(fetch(asset["browser_download_url"]), digest)
        archive_kind = "tar" if name.endswith(".tar.gz") else "zip" if name.endswith(".zip") else "raw"
        binary = "kyverno" if tool == "kyverno" else tool
        self.put_binary(tool, archive_file(payload, binary, archive_kind), version, asset["browser_download_url"], digest)
        if tool == "ct":
            # ct's schemas and lint configuration live next to the executable.
            for resource in ("chart_schema.yaml", "lintconf.yaml"):
                (self.bin / resource).write_bytes(archive_file(payload, resource, archive_kind))
            os.environ["CT_CHART_YAML_SCHEMA"] = str(self.bin / "chart_schema.yaml")
            os.environ["CT_LINT_CONF"] = str(self.bin / "lintconf.yaml")

    def put_binary(self, tool, payload, version, url, digest):
        path = self.bin / tool
        fd, temp = tempfile.mkstemp(dir=self.bin, prefix="." + tool)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
            os.chmod(temp, 0o755)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        self.installations.append({"tool": tool, "version": version, "url": url, "publisher_sha256": digest,
                                   "binary_sha256": hashlib.sha256(payload).hexdigest()})

    def cached(self, tool, version):
        receipt = self.state / "installed-tools.json"
        entries = json.loads(receipt.read_text()) if receipt.exists() else []
        for entry in entries:
            path = self.bin / tool
            if entry["tool"] == tool and entry["version"] == version and path.is_file():
                if hashlib.sha256(path.read_bytes()).hexdigest() == entry["binary_sha256"]:
                    if tool == "ct" and not all((self.bin / n).is_file() for n in ("chart_schema.yaml", "lintconf.yaml")):
                        return False
                    self.installations.append(entry)
                    return True
        return False

    def save_tools_receipt(self):
        path = self.state / "installed-tools.json"
        previous = json.loads(path.read_text()) if path.exists() else []
        merged = {entry["tool"]: entry for entry in previous}
        merged.update({entry["tool"]: entry for entry in self.installations})
        private_json(path, list(merged.values()))

    def install_tools(self, matrix):
        jobs = []
        for tool, (repo, version, pattern) in TOOLS.items():
            version = matrix.get(MATRIX_KEYS.get(tool), version)
            jobs.append((tool, version, lambda t=tool, r=repo, v=version, p=pattern: self.github_install(t, r, v, p)))
        kubernetes = matrix.get("KIND_NODE_IMAGE", "kindest/node:v1.34.0").split(":")[-1]
        if not re.fullmatch(r"v\d+\.\d+\.\d+", kubernetes):
            raise SetupError("KIND_NODE_IMAGE must supply a fixed Kubernetes patch version.")
        helm = "v3.19.0"  # retain Helm 3 CLI semantics used by this course
        terraform = matrix.get("TERRAFORM", "1.13.0")
        jobs += [("kubectl", kubernetes, lambda: self.direct_install("kubectl", kubernetes,
                   f"https://dl.k8s.io/release/{kubernetes}/bin/{self.system}/{self.arch}/kubectl", ".sha256", "raw")),
                 ("helm", helm, lambda: self.direct_install("helm", helm,
                   f"https://get.helm.sh/helm-{helm}-{self.system}-{self.arch}.tar.gz", ".sha256sum", "tar")),
                 ("terraform", terraform, lambda: self.terraform_install(terraform))]
        for tool, version, install in jobs:
            requested = getattr(self.args, 'scope_plan', None)
            if requested is not None:
                needed = set(requested['tools'])
                if requested['cluster']:
                    needed.update({'kubectl','helm','yq','kind'})
                if tool not in needed:
                    continue
            try:
                if not self.cached(tool, version):
                    print(f"Installing {tool} {version} into {self.bin}", flush=True)
                    install()
                else:
                    print(f"Reusing verified {tool} {version}", flush=True)
            except (OSError, ValueError, SetupError, tarfile.TarError, zipfile.BadZipFile) as exc:
                self.errors.append({"tool": tool, "reason": str(exc)})
                print(f"Could not install {tool}: {exc}", flush=True)
        self.save_tools_receipt()
        # Set these on cached runs too; ct does not otherwise find package schemas.
        os.environ["CT_CHART_YAML_SCHEMA"] = str(self.bin / "chart_schema.yaml")
        os.environ["CT_LINT_CONF"] = str(self.bin / "lintconf.yaml")

    def direct_install(self, tool, version, url, checksum_suffix, kind):
        checksum_text = fetch(url + checksum_suffix).decode()
        digest = checksum_text.split()[0]
        payload = verified_payload(fetch(url), digest)
        self.put_binary(tool, archive_file(payload, tool, kind), version, url, digest)

    def terraform_install(self, version):
        root = f"https://releases.hashicorp.com/terraform/{version}/"
        name = f"terraform_{version}_{self.system}_{self.arch}.zip"
        sums = fetch(root + f"terraform_{version}_SHA256SUMS").decode().splitlines()
        matches = [line.split()[0] for line in sums if line.split()[-1].lstrip("*") == name]
        if len(matches) != 1:
            raise SetupError("Terraform checksum not found")
        payload = verified_payload(fetch(root + name), matches[0])
        self.put_binary("terraform", archive_file(payload, "terraform", "zip"), version, root + name, matches[0])

    def managed_cluster(self, runner):
        self.config.setdefault("setup", {})
        choice = self.args.cluster or ("existing" if runner.args.kube_context else self.config["setup"].get("cluster_mode"))
        if not choice and (runner.args.kube_context or self.config.get("kube_context")):
            choice = "existing"
        if not choice:
            print("\nCluster: 1 = local kind scheduling lab; 2 = existing dedicated lab context; 3 = local steps only; 4 = local K3s GPU cluster (VM)")
            default = "4" if self.interactive and runner.args.route != "cpu" and shutil.which("nvidia-smi") and host_environment()["systemd"] else "1" if self.interactive else "3"
            choice = self.ask("Cluster choice", default, ["1", "2", "3", "4"])
            choice = {"1": "kind", "2": "existing", "3": "none", "4": "k3s"}[choice]
        self.config["setup"]["cluster_mode"] = choice
        values = self.config["values"]
        if choice == "k3s":
            self.k3s_cluster(runner)
            return
        if choice == "none":
            runner.args.kube_context = None
            self.config["kube_context"] = ""
            self.save()
            return
        kubeconfig = self.state / "kubeconfig.private"
        if choice == "kind":
            # Stable, isolated configuration. Do not change the user's current context.
            os.environ["KUBECONFIG"] = str(kubeconfig)
            runner.env["KUBECONFIG"] = str(kubeconfig)
            p = self.command(["kind", "get", "clusters"], capture=True)
            clusters = p.stdout.splitlines()
            marker = self.state / "managed-kind.json"
            if "mlops" in clusters and not marker.exists():
                reuse = self.ask("An existing kind cluster named mlops was found. Dedicate it to the course labs? y/n", "n", ["y", "n"])
                if reuse != "y":
                    raise SetupError("Existing mlops cluster retained. Select a dedicated sandbox with --cluster existing --kube-context CONTEXT.")
            if "mlops" not in clusters:
                self.command(["kind", "create", "cluster", "--name", "mlops", "--config",
                              runner.code / "platform/kind/cluster.yaml", "--kubeconfig", kubeconfig, "--wait", "180s"], cwd=runner.code)
            else:
                self.command(["kind", "export", "kubeconfig", "--name", "mlops", "--kubeconfig", kubeconfig])
            kubeconfig.chmod(0o600)
            private_json(marker, {"name": "mlops", "context": "kind-mlops"})
            self.command(["kubectl", "config", "use-context", "kind-mlops"])
            self.command(["bash", "platform/kind/local-registry.sh", "mlops"], cwd=runner.code)
            self.command(["bash", "platform/kind/fake-gpus.sh"], cwd=runner.code)
            values.setdefault("REGISTRY", "localhost:5001")
            if not values["REGISTRY"]:
                values["REGISTRY"] = "localhost:5001"
            values["KIND_CLUSTER"] = "mlops"
            context = "kind-mlops"
            values["INSTALL_PLATFORM"] = "1"
            print("kind uses simulated GPU capacity for scheduling exercises; this is not CUDA hardware.")
        else:
            p = self.command(["kubectl", "config", "get-contexts", "-o", "name"], capture=True)
            contexts = p.stdout.splitlines()
            print("Available contexts: " + ", ".join(contexts))
            context = runner.args.kube_context or self.config.get("kube_context")
            if not context:
                context = self.ask("Dedicated LAB context (never production)")
            if not context or context not in contexts:
                raise SetupError("Select a real dedicated context with --kube-context or in lab_config.json.")
            # Pass context to discovery, which copies credentials privately before mutation.
            values["INSTALL_PLATFORM"] = self.ask("Install pinned course platform add-ons? 1=install, 0=verify", str(values.get("INSTALL_PLATFORM", "1")), ["0", "1"])
        runner.args.kube_context = context
        self.config["kube_context"] = context
        self.save()

    def k3s_cluster(self, runner):
        host = host_environment()
        if host["container"] or not host["systemd"]:
            raise SetupError("The K3s GPU profile needs a full Ubuntu VM with systemd. " + VAST_GUIDE)
        if not shutil.which("nvidia-smi") or not shutil.which("nvidia-container-runtime"):
            raise SetupError("K3s GPU setup needs a working NVIDIA driver and NVIDIA Container Toolkit. Supply the existing rental driver and enable toolkit installation in the setup prompts.")
        matrix = matrix_values(runner.code / "platform/versions.env")
        if not K3S_VERSION.startswith("v" + matrix.get("KUBERNETES", "1.34") + "."):
            raise SetupError("K3s pin and course Kubernetes minor differ; use an existing compatible cluster.")
        marker = self.state / "managed-k3s.json"
        service = Path("/etc/systemd/system/tahakom-k3s.service")
        registries = Path("/etc/rancher/k3s/registries.yaml")
        if (service.exists() or registries.exists() or Path("/etc/systemd/system/k3s.service").exists() or Path("/etc/rancher/k3s/k3s.yaml").exists()) and not marker.exists():
            raise SetupError("An existing K3s installation was found. Select it using --cluster existing; it was not modified.")
        if not self.cached("k3s", K3S_VERSION):
            self.github_install("k3s", "k3s-io/k3s", K3S_VERSION, "k3s" if self.arch == "amd64" else "k3s-arm64")
            self.save_tools_receipt()
        binary = "/usr/local/bin/tahakom-k3s"
        self.sudo(["install", "-m", "0755", self.bin / "k3s", binary])
        source_config = self.state / "k3s-source.private.yaml"
        # K3s auto-detects the host nvidia-container-runtime and renders containerd configuration.
        # --default-runtime avoids changing every course Pod manifest to add a runtimeClass.
        unit = self.state / "tahakom-k3s.service"
        command = [binary, "server", "--disable", "traefik", "--disable", "servicelb",
                   '--tls-san', 'tahakom-server.internal',
                   "--default-runtime", "nvidia", "--node-name", "tahakom-gpu", "--node-label", "course.mlops/pool=gpu",
                   "--write-kubeconfig", str(source_config), "--write-kubeconfig-mode", "600"]
        unit.write_text("[Unit]\nDescription=Tahakom dedicated K3s GPU lab\nAfter=network-online.target\nWants=network-online.target\n[Service]\nType=notify\nRestart=on-failure\nRestartSec=5s\nDelegate=yes\nKillMode=process\nLimitNOFILE=1048576\nTasksMax=infinity\nExecStart=" + shlex.join(command) + "\n[Install]\nWantedBy=multi-user.target\n")
        self.sudo(["modprobe", "overlay"])
        self.sudo(["modprobe", "br_netfilter"])
        self.sudo(["sysctl", "-w", "net.ipv4.ip_forward=1"])
        self.sudo(["sysctl", "-w", "net.bridge.bridge-nf-call-iptables=1"])
        self.command(["docker", "run", "--rm", "--gpus", "all", "--entrypoint", "nvidia-smi", cuda_probe_image(matrix)])
        registry = self.command(["docker", "inspect", "kind-registry"], capture=True, check=False)
        if registry and registry.returncode == 0:
            container = json.loads(registry.stdout)[0]
            if container.get("Config", {}).get("Labels", {}).get("tahakom.setup") != "k3s":
                raise SetupError("Existing kind-registry container was retained. Configure an external registry or select the existing sandbox.")
            self.command(["docker", "start", "kind-registry"])
        else:
            self.command(["docker", "run", "-d", "--name", "kind-registry", "--label", "tahakom.setup=k3s", "--restart", "unless-stopped",
                          "-p", "127.0.0.1:5001:5000", "-v", "tahakom-registry-data:/var/lib/registry", "registry:2"])
        registry_config = self.state / "registries.yaml"
        registry_config.write_text('mirrors:\n  "localhost:5001":\n    endpoint:\n      - "http://127.0.0.1:5001"\n')
        private_json(marker, {"version": K3S_VERSION, "service": str(service)})
        self.sudo(["install", "-d", "-m", "0755", "/etc/rancher/k3s"])
        self.sudo(["install", "-m", "0600", registry_config, registries])
        changed = service.exists() and service.read_text() != unit.read_text()
        self.sudo(["install", "-m", "0644", unit, service])
        # Record ownership before starting so a failed first start can be retried.
        private_json(marker, {"version": K3S_VERSION, "service": str(service)})
        self.sudo(["systemctl", "daemon-reload"])
        self.sudo(["systemctl", "enable", "--now", "tahakom-k3s"])
        if changed:
            self.sudo(['systemctl','restart','tahakom-k3s'])
        end = time.monotonic() + 180
        while not source_config.exists() and time.monotonic() < end:
            time.sleep(2)
        if not source_config.exists():
            raise SetupError("K3s did not write its kubeconfig. Inspect: sudo journalctl -u tahakom-k3s")
        private_config = self.state / "kubeconfig.private"
        self.sudo(["install", "-m", "0600", "-o", str(os.getuid()), "-g", str(os.getgid()), source_config, private_config])
        os.environ["KUBECONFIG"] = str(private_config)
        runner.env["KUBECONFIG"] = str(private_config)
        self.command(["kubectl", "wait", "--for=condition=Ready", "node/tahakom-gpu", "--timeout=180s"])
        self.command(["kubectl", "config", "rename-context", "default", "tahakom-k3s"], check=False)
        self.k3s_cpu_worker()
        self.command(['kubectl','taint','node/tahakom-gpu','nvidia.com/gpu=present:NoSchedule','--overwrite'])
        values = self.config["values"]
        values["INSTALL_PLATFORM"] = "1"
        if not values.get("REGISTRY"):
            values["REGISTRY"] = "localhost:5001"
        values.setdefault("REMEDIATION_NODE", "tahakom-gpu")
        if not values.get("REMEDIATION_NODE"):
            values["REMEDIATION_NODE"] = "tahakom-gpu"
        print("GPU cluster and localhost:5001 registry are ready for platform installation.")
        runner.args.kube_context = "tahakom-k3s"
        self.config["kube_context"] = "tahakom-k3s"
        if "PLATFORM.bootstrap" not in self.config.get("overrides", {}):
            step = next(s for s in runner.workflow if s["id"] == "PLATFORM.bootstrap")
            step["shell"], step["site_override"] = K3S_GPU_BOOTSTRAP + '\n' + TENANCY, True
        if "X1.disconnected-cluster-pull" not in self.config.get("overrides", {}):
            step = next((s for s in runner.workflow if s["id"] == "X1.disconnected-cluster-pull"), None)
            if step is None:
                self.save()
                return
            values["KIND_CLUSTER"] = "tahakom-airgap"
            step["shell"] = '''
export KUBECONFIG="$OUT/airgap-kubeconfig.private"
if kind get clusters | grep -qx "$KIND_CLUSTER"; then
  kind export kubeconfig --name "$KIND_CLUSTER" --kubeconfig "$KUBECONFIG"
else
  kind create cluster --name "$KIND_CLUSTER" --image "$KIND_NODE_IMAGE" --kubeconfig "$KUBECONFIG" --wait 180s
fi
chmod 600 "$KUBECONFIG"
bash platform/kind/local-registry.sh "$KIND_CLUSTER"
''' + step["shell"]
            step["site_override"] = True
        self.save()

    def k3s_cpu_worker(self):
        network=self.command(['docker','network','inspect','tahakom-k3s-cpu'],capture=True,check=False)
        if not network or network.returncode:
            self.command(['docker','network','create','--label','tahakom.setup=k3s','tahakom-k3s-cpu'])
            network=self.command(['docker','network','inspect','tahakom-k3s-cpu'],capture=True)
        net=json.loads(network.stdout)[0]
        if net.get('Labels',{}).get('tahakom.setup')!='k3s':
            raise SetupError('Existing tahakom-k3s-cpu network was not created by this lab setup')
        gateway=net['IPAM']['Config'][0]['Gateway']
        self.command(['docker','network','connect','tahakom-k3s-cpu','kind-registry'],check=False)
        token=self.state/'k3s-agent-token.private'
        self.sudo(['install','-m','0600','-o',str(os.getuid()),'-g',str(os.getgid()),'/var/lib/rancher/k3s/server/agent-token',token])
        (self.state/'cpu-registries.yaml').write_text('mirrors:\n  "localhost:5001":\n    endpoint:\n      - "http://kind-registry:5000"\n')
        old=self.command(['docker','inspect','tahakom-k3s-cpu'],capture=True,check=False)
        if old and old.returncode==0:
            if json.loads(old.stdout)[0].get('Config',{}).get('Labels',{}).get('tahakom.setup')!='k3s':
                raise SetupError('Existing tahakom-k3s-cpu container was retained; it is not owned by the lab setup')
            self.command(['docker','start','tahakom-k3s-cpu'])
        else:
            self.command(cpu_agent_command(self.state,gateway,K3S_VERSION))
        end=time.monotonic()+180
        while time.monotonic()<end:
            p=self.command(['kubectl','get','node/tahakom-cpu'],capture=True,check=False,timeout=15)
            if p and p.returncode==0:
                break
            time.sleep(3)
        self.command(['kubectl','wait','--for=condition=Ready','node/tahakom-cpu','--timeout=180s'])

    def input_help(self, name, item):
        if name in HELP:
            return HELP[name]
        if name.endswith("_RECEIPT"):
            return "Existing JSON receipt from the actual experiment; required fields are in README.md. Never invent observations."
        if item["file"] or name.endswith("_FILE") or name.endswith("_LOG"):
            return "Existing file from the actual experiment or reviewer; provide an absolute path. See the named lab guide for its required content."
        if name.endswith("IMAGE"):
            return "Compatible staged container image reference for the named lab; prefer a reviewed digest."
        return "Environment-specific input for: " + ", ".join(item["steps"])

    def configuration_guide(self, runner):
        inputs = required_inputs(runner.workflow)
        # These inputs are emitted by upstream executable steps, not supplied by the user.
        generated = {"PROBE_IMAGE", "LOCAL_GPU_IMAGE", "GPU_PYTHON", "ADAPTER_DIGESTS"}
        guide = ["# Setup inputs", "", "Blank inputs remain missing. Provide actual assets/evidence and rerun the same command.", ""]
        values = self.config["values"]
        for name in inputs:
            if not values.get(name) and os.environ.get(name):
                values[name] = os.environ[name]
        print("\nConfiguration: press Enter to defer an unavailable input; your answers are saved after each prompt.")
        print("Use absolute file paths. Existing values are preserved. Use --edit-config to review them.")
        if ("LLM_URL" in inputs or "GGUF_MODEL" in inputs) and not (values.get("LLM_URL") or values.get("GGUF_MODEL") or os.environ.get("LLM_URL") or os.environ.get("GGUF_MODEL")):
            route = self.ask("Real LLM: 1=existing endpoint, 2=local GGUF file, 3=defer", "1", ["1", "2", "3"])
            if route == "2":
                model = self.ask("Absolute path to existing GGUF model")
                if model:
                    path = Path(model).expanduser().resolve()
                    if not path.is_file():
                        print("Model file does not exist; leaving this input missing.")
                    else:
                        values["GGUF_MODEL"] = str(path)
                        self.save()
        for name, item in inputs.items():
            guide += ["## " + name, self.input_help(name, item), "Steps: " + ", ".join(item["steps"]), ""]
            if name in generated or name == "GGUF_MODEL":
                continue
            # A supplied GGUF provides the LLM server dynamically during the workflows.
            if name in {"LLM_URL", "LLM_MODEL"} and values.get("GGUF_MODEL"):
                continue
            if name in {"COURSE_IMAGE", "COURSE_GPU_IMAGE"} and values.get("REGISTRY") and not self.args.edit_config:
                continue
            existing = values.get(name) or os.environ.get(name, "")
            if existing and not self.args.edit_config:
                # Explicit environment values must survive Runner's deliberate environment reset.
                values[name] = str(existing)
                continue
            if item["alternatives"] and not self.args.edit_config:
                if all(any(values.get(v) or os.environ.get(v) for v in group) for group in item["alternatives"]):
                    # A key can be used by other steps individually; check those first.
                    direct = any(req in {"value:"+name, "value-file:"+name, "endpoint:"+name}
                                 for step in runner.workflow for req in step.get("requires", []))
                    if not direct:
                        continue
            print(f"\n{name} — {self.input_help(name, item)}")
            print("Used by " + ", ".join(item["steps"]))
            answer = self.ask(name + " (type - to clear)", str(existing))
            if answer == "-":
                values.pop(name, None)
            elif answer:
                if item["file"]:
                    path = Path(answer).expanduser().resolve()
                    if not path.is_file():
                        print("File does not exist; saved for later and it will be reported missing.")
                    answer = str(path)
                values[name] = answer
            self.save()
        (self.state / "setup-inputs.md").write_text("\n".join(guide))
        self.save()

    def ensure_llama(self):
        if not self.config["values"].get("GGUF_MODEL") or shutil.which("llama-server"):
            return
        print("Building CPU llama-server for your existing GGUF model.")
        release = json.loads(fetch("https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"))
        tag = release["tag_name"]
        source = self.state / ("llama-" + re.sub(r"[^A-Za-z0-9_.-]", "_", tag))
        if not source.exists():
            self.command(["git", "clone", "--depth", "1", "--branch", tag, "--", "https://github.com/ggml-org/llama.cpp.git", source])
        self.command(["cmake", "-S", source, "-B", source / "build", "-DBUILD_SHARED_LIBS=OFF", "-DLLAMA_CURL=OFF", "-DGGML_CUDA=OFF", "-DCMAKE_BUILD_TYPE=Release"])
        self.command(["cmake", "--build", source / "build", "--target", "llama-server", "-j", str(min(os.cpu_count() or 2, 8))])
        shutil.copy2(source / "build/bin/llama-server", self.bin / "llama-server")

    def prepare(self, runner):
        matrix = matrix_values(runner.code / "platform/versions.env")
        needs = scope_needs(runner.workflow)
        self.args.scope_plan = needs
        self.install_tools(matrix)
        runner.env.update({k: os.environ[k] for k in ("PATH", "CT_CHART_YAML_SCHEMA", "CT_LINT_CONF")})
        if needs['docker'] or needs['cluster']:
            self.gpu_guidance(runner, matrix)
        try:
            if needs['cluster']:
                self.managed_cluster(runner)
        except (OSError, SetupError) as exc:
            self.errors.append({"tool": "sandbox", "reason": str(exc)})
            print("Sandbox setup needs attention: " + str(exc))
            # Never switch to the user's current context after a failed managed creation.
            runner.args.kube_context = None
            self.config["kube_context"] = ""
            runner.config["kube_context"] = ""
        self.configuration_guide(runner)
        try:
            self.ensure_llama()
        except (OSError, SetupError) as exc:
            self.errors.append({"tool": "llama-server", "reason": str(exc)})
        runner.config = self.config
        runner.values = {k: str(v) for k, v in self.config["values"].items() if v is not None}
        runner.env.update(runner.values)
        runner.env["PATH"] = os.environ["PATH"]
        runner.discover()
        self.readiness(runner)
        runner.meta["setup"] = {"version": VERSION, "configuration": str(self.config_path),
                                "state": str(self.state), "installation_errors": self.errors,
                                "tools": self.installations}

    def gpu_guidance(self, runner, matrix):
        if runner.args.route == "cpu" or not shutil.which("nvidia-smi"):
            return
        probe = self.command(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"], capture=True, check=False, timeout=20)
        if not probe or probe.returncode:
            return
        print("\nDetected NVIDIA device(s):\n" + probe.stdout)
        print("Course minimum driver: " + matrix.get("MIN_DRIVER", "see version matrix"))
        drivers = [row.rsplit(",", 1)[-1].strip() for row in probe.stdout.splitlines() if "," in row]
        minimum = tuple(int(n) for n in matrix.get("MIN_DRIVER", "0").split("."))
        for driver in drivers:
            if re.fullmatch(r"\d+(?:\.\d+)+", driver) and tuple(map(int, driver.split("."))) < minimum:
                self.errors.append({"tool": "NVIDIA driver", "reason": "Detected " + driver + "; course minimum is " + matrix["MIN_DRIVER"]})
        print("The course builds the CUDA container and GPU Python environment automatically. Native driver replacement and licensed video/model assets require your prepared hardware environment.")
        p = self.command(["docker", "info", "--format", "{{json .Runtimes}}"], capture=True, check=False)
        docker_os = self.command(["docker", "info", "--format", "{{.OperatingSystem}}"], capture=True, check=False)
        desktop = "microsoft" in platform.release().lower() and docker_os and "desktop" in (docker_os.stdout or "").lower()
        if p and ("nvidia" not in p.stdout.lower() or not shutil.which("nvidia-container-runtime")) and not desktop and not host_environment()["container"]:
            answer = self.ask("Install NVIDIA Container Toolkit and restart Docker for GPU containers? y/n", "y" if self.interactive else "n", ["y", "n"])
            if answer == "y":
                try:
                    self.install_nvidia_toolkit()
                except (OSError, SetupError) as exc:
                    self.errors.append({"tool": "nvidia-container-toolkit", "reason": str(exc)})
            else:
                self.errors.append({"tool": "nvidia-container-toolkit", "reason": "Docker GPU runtime needs setup; see https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html"})
        needs_trt = 'trtexec' in scope_needs(runner.workflow)['tools']
        if needs_trt and not shutil.which("trtexec"):
            print("TensorRT's native trtexec CLI is distributed with NVIDIA's SDK. Supply a compatible staged SDK binary; Python wheels alone do not supply this CLI.")
            path = self.config.get("setup", {}).get("trtexec_path") or self.ask("Absolute path to compatible trtexec (Enter to defer)")
            if path:
                path = Path(path).expanduser().resolve()
                if path.is_file() and os.access(path, os.X_OK):
                    target = self.bin / "trtexec"
                    if target.is_symlink() or target.exists():
                        target.unlink()
                    target.symlink_to(path)
                    self.config.setdefault("setup", {})["trtexec_path"] = str(path)
                    self.save()
                else:
                    self.errors.append({"tool": "trtexec", "reason": "Staged path is not an executable file"})

    def install_nvidia_toolkit(self):
        key = self.state / "nvidia-key"
        key.write_bytes(fetch("https://nvidia.github.io/libnvidia-container/gpgkey"))
        self.sudo(["gpg", "--batch", "--yes", "--dearmor", "-o", "/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg", key])
        text = fetch("https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list").decode()
        text = text.replace("deb https://", "deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://")
        source = self.state / "nvidia-container-toolkit.list"
        source.write_text(text)
        self.sudo(["install", "-m", "0644", source, "/etc/apt/sources.list.d/nvidia-container-toolkit.list"])
        self.sudo(["apt-get", "update"])
        self.sudo(["apt-get", "install", "-y", "nvidia-container-toolkit"])
        self.sudo(["nvidia-ctk", "runtime", "configure", "--runtime=docker"])
        self.sudo(["systemctl", "restart", "docker"])

    def readiness(self, runner):
        missing = []
        # Exclude generated artifacts and outputs until their producing steps execute.
        for spec in runner.workflow:
            if runner.selected(spec):
                requirements = [r for r in runner.prerequisites(spec) if not r.startswith("File missing:")]
                if requirements:
                    missing.append({"step": spec["id"], "missing": requirements})
        data = {"install_errors": self.errors, "outstanding_prerequisites": missing,
                "note": "Prerequisite checks are not lab completion. Generated assets are checked again during execution."}
        private_json(self.state / "setup-report.json", data)
        text = ["# Setup readiness", "", data["note"], ""]
        for error in self.errors:
            text += [f"- Installation: {error['tool']}: {error['reason']}"]
        for row in missing:
            text += ["- " + row["step"] + ": " + "; ".join(row["missing"])]
        (self.state / "setup-report.md").write_text("\n".join(text) + "\n")
        print(f"\nSetup report: {self.state / 'setup-report.md'}")
        print(f"Starting requested labs {', '.join(getattr(runner, 'target_labs', ['all']))}; {len(missing)} scoped steps currently need external inputs/tools.")
        print("Independent executable work continues; missing requirements never count as a pass.\n")

    def resolve_step_inputs(self, runner, spec, missing):
        """Give newly available experiment evidence a chance at the point of use."""
        if not self.interactive:
            return
        inputs = required_inputs([spec])
        for name, item in inputs.items():
            if name in self.prompted_during_run:
                continue
            # Files can become available only after the actual experiment/review.
            if not item["file"] or Path(runner.env.get(name, "/__missing__")).is_file():
                continue
            self.prompted_during_run.add(name)
            print(f"\n{spec['id']} needs {name}. Actual outputs are under {runner.out}.")
            print(self.input_help(name, item))
            answer = self.ask("Existing file path now (Enter to leave incomplete)")
            if answer:
                path = Path(answer).expanduser().resolve()
                self.config["values"][name] = str(path)
                runner.values[name] = str(path)
                runner.env[name] = str(path)
                self.save()


def cuda_probe_image(matrix):
    version = matrix.get('CUDA', '12.8.1')
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise SetupError('CUDA must be a semantic version from the course version matrix')
    return 'nvidia/cuda:' + version + '-cudnn-runtime-ubuntu24.04'


def setup_plan(scope=None):
    return {"version": VERSION, 'selected_scope': scope, "host": "Ubuntu 22.04+ / WSL2 / Vast VM (amd64 or arm64)",
            "system_packages": BASE_PACKAGES,
            "tools": {name: {"publisher": v[0], "default_version": v[1], "asset": v[2]} for name, v in TOOLS.items() if scope is None or name in scope['tools'] or scope['cluster'] and name in {'kind','yq'}},
            "other_tools": ["Docker Engine + buildx + compose", "kubectl (course Kubernetes version)",
                            "Helm 3.19.0", "Terraform (course version)", "K3s " + K3S_VERSION + " (GPU VM profile)",
                            "uv 0.9.6 + private Python 3.12 (when needed)", "llama-server (if GGUF supplied)"],
            "stages": ["install host prerequisites", "clone course Code", "read course version matrix", "install verified CLI tools",
                       "create/select dedicated lab cluster", "guide and save configuration", "install CPU/Feast environments",
                       "run scoped CPU regression nodes (complete CPU suite in all-lab mode)", "bootstrap required platform components and run selected steps (all 114 in all-lab mode)", "write scoped reports"],
            "external_inputs": ["GPU hardware/drivers and vendor model/video assets", "service endpoints and credentials",
                                "reviewer identities, reviewed files and actual observation receipts"]}
