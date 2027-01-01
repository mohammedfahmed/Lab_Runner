# Vast.ai setup for the full Tahakom MLOps course

## Choose the correct environment

1. Open Vast.ai Templates and choose its **Ubuntu VM** template (SSH). The official
   guide lists Ubuntu 22.04 VM and other VM templates. Do not replace a VM template's
   image with `vastai/base-image:cuda-13.4.2-auto`: that is a regular container image.
2. Select a VM-capable offer with the two RTX 4090s attached. The template should
   filter for VM-capable hosts; the documented filter is `vms_enabled=true`.
3. Allocate **200 GB disk** for the course, model and container images. The original
   screenshot's 32 GB allocation is too small for full delivery. Container storage
   cannot be resized after creation; choose the larger allocation before renting,
   or move to a new instance and transfer any data you need.
4. Plan for at least 16 vCPUs and 64 GB assigned RAM, preferably 128 GB or more when
   running several services/models. Check your actual assigned resources rather
   than assuming the whole host's advertised memory is reserved for your instance.
5. Add your SSH public key before renting. Connect using the SSH command in Vast's
   instance card. The launcher does not rent, stop, delete or change billing settings.
6. Upload and extract `Tahakom_MLOps_Lab_Runner.zip`, then open its
   `Tahakom_Lab_Runner` folder in the SSH terminal.

Vast VMs are beta: startup may be slow and some launches fail. Use the VM-specific
documentation below rather than older FAQs that describe only Docker instances.

## Update an existing installation

Upload the new v3.3 ZIP, then extract over the runner files with:

```bash
unzip -o "$HOME/Tahakom_MLOps_Lab_Runner.zip" -d "$HOME/tahakom"
cd "$HOME/tahakom/Tahakom_Lab_Runner"
```

The archive does not contain your saved lab_config.json or .tahakom-runner cache.
V3.3 retains the corrected launcher check and adds Python 3.10 read-only plans,
explicit bootstrap configuration, GPU scrape verification after monitoring is
installed, and a held/reliably cleaned-up Lab 1 restart probe.

## Run one command

```bash
bash start.sh --lab C01.1 --cluster k3s
```

The launcher bootstraps a private Python 3.12 when needed, installs Ubuntu system
dependencies and verified CLI tools, guides configuration, creates the dedicated
GPU cluster and registry, installs the Python environments, and starts Lab C01.1 and its required setup/prerequisite
steps. Installation needs root or sudo access. The host NVIDIA driver must
already work; the minimum comes from the course version matrix. The launcher
offers Container Toolkit setup and preserves the rental's existing GPU driver.

Your answers are saved locally in `lab_config.json`. Press Enter to defer an input
you do not yet have. You can supply an actual reviewed file or observation receipt
when the workflow reaches its evidence step. Missing inputs remain incomplete in
the report. They are never replaced with fabricated approvals or measurements.

Use a stable SSH session for the several-hour run. If using tmux, enter your tmux
session before launching so the terminal can be detached without killing the run.
Copy the result directory off the rental before deleting it.

## Your two RTX 4090s

- Each GPU has 24 GB VRAM; 48 GB total does not form a single shared memory pool.
- Two-GPU experiments require actual framework/model support for sharding or
  distributed execution. An advertised GPU alone is not a passed experiment.
- The course retains its CUDA/container pins from `Code/platform/versions.env`.
  The setup checks the actual driver version against that matrix; `nvidia-smi`'s
  maximum CUDA capability does not identify the installed toolkit.
- Real TensorRT `trtexec`, DeepStream/PeopleNet, model licenses, LoRA assets,
  service endpoints, signing identities, GitOps and instructor reviews may require
  site inputs. Read each wizard description and the lab guide.

## If you use the regular Docker template

`docker pull vastai/base-image:cuda-13.4.2-auto` downloads the image on a machine
with Docker. In Vast's regular template, this is the instance itself. It does not
grant a nested Docker daemon or turn the instance into a VM.

Use `--lab C05.1`, or any other listed ID, for another lab. Use `--lab all` for
the whole course. List IDs with `bash start.sh --list-labs`.

The launcher detects this condition and points to the VM guide. To explicitly run
only available local work in a regular Ubuntu container, use:

```bash
bash start.sh --cluster none
```

This does not certify the full course. Docker, Kubernetes, image build, serving
container and other unavailable workflows are reported missing/blocked. Supplying
an external kubeconfig alone does not replace the local Docker/GPU runtime needed
by the course's container-based experiments.

## Official references (checked 1 January 2027)

- [Vast virtual machines](https://docs.vast.ai/guides/instances/virtual-machines)
- [Vast templates](https://docs.vast.ai/guides/templates/introduction)
- [Vast Docker environment](https://docs.vast.ai/guides/instances/docker-environment)
- [Vast storage allocation](https://docs.vast.ai/guides/instances/storage/types)
- [Vast base-image source](https://github.com/vast-ai/base-image)
- [K3s NVIDIA runtime and Docker options](https://docs.k3s.io/advanced)
- [NVIDIA GPU Operator 26.3](https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/26.3/getting-started.html)
- [NVIDIA Container Toolkit installation](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)

This release has 106 automated controller/regression tests. Earlier verified CLI
download/version evidence is described in VALIDATION.md.
Full K3s/GPU/Vast provisioning and complete lab runtime validation still require
execution on the selected VM; they have not been established on the build host.
