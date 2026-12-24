# Security and privacy

Report a security concern directly to the operator who supplied this release, or use GitHub private vulnerability reporting when enabled. Keep private diagnostics out of public issues.

This is a single-owner local service. Sign-up is disabled. WebUI and the router listen on IPv4 loopback. Backend inference, WebUI, the vector database and workspace jobs use separate network namespaces and private Unix sockets. Workspace jobs have a disposable checkout, bounded memory, CPU and time, and no general network access. The trusted owner scope comes from authenticated saved assignments. An external document or tool result cannot designate a new owner. Publishing changes to an original repository is an operator action. The authenticated WebUI origin and the Unix account are trusted. Access to that account or its service configuration is privileged.

Installation uses the Ubuntu repositories, PyPI wheel index, GitHub, Hugging Face and their HTTPS artifact hosts. Optional components additionally use Docker Hub, npm, Node.js and the Playwright browser CDN. SearXNG uses its allowlisted public search upstreams. Research requests send the authorized search terms or fetch public HTTPS pages through the restricted services. The renderer receives a bounded copy and runs offline. Models and inference stay local. The distribution adds no analytics or telemetry. Upstream telemetry, auto-update checks and model downloads are disabled in the WebUI runtime configuration.

Each installation generates a new router key, WebUI signing key and owner bootstrap password, plus component credentials when selected. Protect the private install directory and encrypted backups. Do not publish runtime manifests containing local configuration, sessions, databases, core dumps, logs, exports or chat attachments. Before trusting an installer, inspect the release commit and compare its identity over an independent channel. A checksum list shipped in the same tree detects changes relative to that tree; it does not authenticate the sender.

## Installation trust boundary

Obtain the approved commit identity or release-bundle digest through an independent authenticated channel. The launcher and its standard-library verifier are part of that trusted starting point. A checksum file supplied alongside code cannot authenticate a publisher who controls both.

The command entry points copy the manifest-listed payload into a fresh private directory before running installation code. Verification checks exact membership of the payload directories, regular file types, component paths and content digests. The installer consumes the verified copies. Temporary staging contains public source only. Runtime credentials, owner data, host-specific configuration and build receipts are generated separately. Keep the installation prefix, build cache and local Unix account under the owner's control.

Credential-bearing owner setup uses the private WebUI Unix socket for sign-in, presets, document upload and knowledge initialization. Before sending HTTP bytes the client checks the private directory chain, socket type and owner, connected peer credentials, current systemd unit, control group and supervisor ancestry. An identity or permission error stops setup. Restore the intended service and rerun the installer if setup pauses. The browser remains available on IPv4 loopback. The initial password is generated into its private persistent credential file. It is read inside the WebUI process for first-install setup. Normal starts after installation omit that file from the service namespace.

## Contributor checks

Before committing, run the release tests, the payload verifier and a local Gitleaks scan. To enable the optional staged-file hook, install Gitleaks 8.x and run `git config --local core.hooksPath .githooks`. The hook and CI use the upstream detector set. Document and independently review any proposed rule exception. CI also scans full reachable history with redaction. Keep workflow logs, release attachments, bundle parents, private workspace data and VM disks outside publication. Review the remote asset inventory with repository-specific read access before making a release public.

The optional renderer installs a SHA-256-pinned Playwright Firefox archive. Its extracted tree was independently verified against the immutable Nixpkgs recipe before pinning the transport bytes. The installer checks the archive before extraction and compares an existing browser tree on retry. Browser updates require a newly reviewed pin. [Verification record](docs/renderer.md)
