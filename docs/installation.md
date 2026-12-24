# Installation and compatibility

| Environment | Status |
|---|---|
| Ubuntu 26.04.1 LTS amd64, systemd user session, CPU | Clean Ubuntu KVM guest validation. The baseline guest used 8 vCPUs and 16 GiB RAM. |
| Ubuntu 26.04 amd64, NVIDIA CUDA | Optional build path. The private predecessor ran hybrid inference on an RTX 3060 12 GB. Independent GPU installation and placement validation of this release are pending. |
| Other Ubuntu releases, other distributions, ARM, macOS, Windows/WSL, AMD GPU and multi-GPU | Outside the tested alpha matrix. The installer rejects unsupported OS/architecture combinations. |

Use a native Linux filesystem with owner permissions and short Unix socket paths. Use a normal account with an active `systemctl --user`, signed Ubuntu package sources, TLS trust, Bubblewrap user namespaces and cgroup resource controllers. For rootless Podman the account needs subordinate UID/GID ranges and a working rootless storage backend. Keep Ubuntu's standard AppArmor confinement. Run the following before installing:

```sh
uname -m
systemctl --user show-environment >/dev/null
df -h "$HOME"
./install-dependencies --dry-run
./configure --dry-run --email owner@example.test
```

A first `./install-dependencies --check` may return status 1 for missing packages or an absent private build. Run the installer to install missing named packages with APT, acquire verified CPython 3.12.12 and the locked wheel set, and compile llama.cpp at the pinned commit. Run the check again. Build artifacts are local to the target CPU. The build and wheel cache is under `${XDG_CACHE_HOME:-$HOME/.cache}/leviathan-ai/v1`. First installation requires internet access.

The default generation settings use up to four available CPU threads. A small model can establish functionality well below the memory required for a 30B model. The minimal small-model installation passed in a 12 GiB guest and the full optional configuration passed in a 16 GiB guest. Plan at least 12 GiB free disk for a small installation with build cache, and 20 GiB for a full optional-tool installation as a planning allowance. Add selected model bytes, project data, logs and backup space. See the [clean VM measurements](validation.md). Large MoE configurations need approximately 18.6 GB just for weights. KV cache, compute buffers, operating system memory and concurrent applications are additional. Exact RAM needs depend on context and placement. The original hybrid configuration used 128 GB system RAM. Swap is unsuitable as a capacity plan.

## Select features and models

Use the same component list with dependency installation and configuration. Core and workspace provide the smallest interactive development installation. Research requires Podman; Library uses a private PostgreSQL cluster and a local embedding model. Render selects research. Analysis selects workspace. For the CPU configuration exercised on the security candidate:

```sh
parts=core,workspace,library
./install-dependencies --components "$parts"
./configure --email owner@example.test --components "$parts" --models small --context 4096
./install --dry-run
./install
./verify
```

If you omit `--email`, configuration prompts for the owner’s sign-in email. Installation creates the initial administrator and stores the generated password in the owner-only file `config/owner-initial-password` under the prefix. Read it privately, sign in at `http://127.0.0.1:3000` with the configured email and change the password through WebUI. A restored installation uses the saved account and its current password.

The default prefix is `~/leviathan-ai`. Supply `--prefix "$HOME/ai"` during configuration if necessary. Configuration is recorded under `${XDG_CONFIG_HOME:-$HOME/.config}/leviathan-ai/`. Choose the prefix, components and model set before installation. Use a designated account or fresh guest for a different configuration. The installer rejects foreign destinations and service-name collisions.

| Selection | Artifact | Installation |
|---|---|---|
| small | Qwen2.5-0.5B-Instruct Q4_K_M, 397,808,192 bytes | Default CPU smoke and conversation model. Provides cpu and daily aliases at different context ceilings. |
| moe | Qwen3-30B-A3B Q4_K_M, 18,556,685,824 bytes | General-purpose model, unleashed and unleashed-fast aliases. |
| coder-moe | Qwen3-Coder-30B-A3B-Instruct Q4_K_M, 18,556,689,568 bytes | Developer profile. Native tool generation still requires operator verification. |
| q4, q8 | Qwen3-8B Q4_0 / Q8_0, 4,614,305,120 / 8,709,518,688 bytes | Original locally produced quantizations. Register exact matching bytes. q4 supplies cpu, daily, extended and turbo. q8 supplies precision. |
| minilm | all-MiniLM-L6-v2 F16 | Selected automatically with Library, separate CPU embedding process. |

For a plain-language comparison see [choosing a model](model-selection.md) and [choosing an assistant](profiles-and-assistants.md). Use `--models moe,coder-moe` to select both general and coding models. The first selected profile is the boot default for the new installation. Use `--register coder-moe=/absolute/path/to/verified.gguf` to reference existing compatible weights read-only. Registration checks the pinned size and hash. The installer checks GGUF magic and the backend rechecks the selected weight on load. A registered file must stay at the configured path. The manifest lists model providers, immutable revisions and license information. The q4 and small selections both serve the CPU role; choose one. Selecting only small does not download the large models.

## Hardware planning

These are starting configurations. Only the CPU rows have independent portable-install measurements. Check Linux `MemAvailable`, free disk and, for CUDA, **free** VRAM before installation and model loading.

| Mode | Recommended starting point | Settings and limits |
|---|---|---|
| CPU-only, small generator | 6 vCPUs and 12 GiB RAM for Core + Workspace; 8 vCPUs and 16 GiB RAM for Library or more components | Select `small`, use the default thread count and 4,096 configured tokens. The small `cpu` profile caps context at 2,048. Start with 12 GiB free disk; allow 20 GiB for optional tools and cache. Allow extra space for user data. |
| NVIDIA, predominantly GPU-resident | Experimental planning target: one CUDA-capable GPU with 24 GiB VRAM or more and 32 GiB system RAM or more for **one** 18.6 GB MoE model at short context | Select `cuda` and `moe` or `coder-moe`. Start at 4,096 tokens. `--gpu-layers 99 --cpu-moe 0` requests maximal layer offload. Actual residency and fit must be measured on the target. Allow at least 1,024 MiB free VRAM after load, plus room for desktop use. |
| Hybrid CPU/GPU | The predecessor used a 12 GB RTX 3060, 16 physical CPU cores and 128 GB RAM. This is a reference configuration. The portable hybrid path awaits physical acceptance. | Select `cuda` and a MoE model. A starting configuration for Developer is `--gpu-layers 99 --cpu-moe 30 --context 4096 --reserve 1024`. CPU experts consume host RAM and memory bandwidth. The original template requires at least 11,264 MiB **free** VRAM at startup with this reserve. |

For either 30B selection, add its exact weight size from the table above to the base installation allowance. For example, budget at least 40 GiB free disk for a full optional installation and one large model, then add backups and project growth. The application checks available RAM against the selected weight size and context-dependent headroom. Batch size, KV cache, display use and other processes affect actual fit. A card passing the initial admission check can still fail to load the selected configuration.

A hybrid example for a new, independent installation:

```bash
parts=core,workspace,cuda
./install-dependencies --components "$parts"
./configure --components "$parts" --models coder-moe --threads 8 \
  --context 4096 --gpu-layers 99 --cpu-moe 30 --reserve 1024
./install
./verify
```

To add public research select `research`. For bounded JavaScript rendering, explicitly include `render`. It pulls in Research and Workspace. Render downloads only the hash-pinned Firefox archive for browser execution. Analysis adds the REA and decompiler toolchain. Choose all desired components during initial configuration. [Browser provenance and independent verification](renderer.md)

## GPU prerequisites

Provide a supported NVIDIA driver, NVML and a compatible CUDA compiler and host toolchain through the target system's normal administration process. Verify with `nvidia-smi`, `nvcc --version` and `cmake --version`. The installer performs no driver, kernel, power-limit or clock changes. Use the cuda component with both commands and choose a CUDA-capable profile, for example `--models moe,coder-moe`. The native CUDA build targets the GPU visible at configure time. Hardware combinations other than the original production machine require independent live evaluation.

Use `--threads N`, `--context N`, `--gpu-layers N`, `--cpu-moe N` and `--reserve N` during configuration. The VRAM reserve is in MiB, with a minimum of 1,024. Original conservative profile admission budgets are retained. Custom placements, larger contexts and other cards have no portable throughput or fit guarantee. The GPU worker stops when the measured free reserve is breached. On CPU-only installations no NVML initialization or CUDA device is needed for inference.

## Manual prerequisites and service startup

Check `apt-cache policy bubblewrap podman` and `podman info --format '{{.Host.Security.Rootless}}'` on the target. If these fail, repair the supported Ubuntu installation or rootless Podman setup before proceeding. A missing package or unresolved manual prerequisite fails installation explicitly. For CUDA use your administrator's compatible, signed driver installation. The optional analysis toolchain installs JDK 25 and obtains Ghidra, REA and Node from their pinned upstreams. No proprietary decompiler or Android SDK license is silently accepted.

To start before desktop login, enable the existing user manager's linger setting on the target:

```sh
sudo loginctl enable-linger "$(id -un)"
loginctl show-user "$(id -un)" -p Linger
```

This administrative step is optional for login-session operation. Disk encryption must be unlocked and the home directory available before services can start. GNOME, a graphical keyring and a display are unnecessary for ordinary trusted tasks. Desktop approval operations with no eligible interactive approver remain denied or paused. No remote-access service is enabled by the installer.
