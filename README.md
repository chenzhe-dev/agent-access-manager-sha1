<p align="center">
  <img src="adapters/fnos/ICON_256.PNG" alt="Agent Access Manager logo" width="120">
</p>

<h1 align="center">Agent Access Manager</h1>

<p align="center"><strong>Open-source access management for self-hosted AI agents.</strong></p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="https://github.com/chenzhe-dev/agent-access-manager-sha1/releases/latest"><img src="https://img.shields.io/github/v/release/chenzhe-dev/agent-access-manager-sha1?label=release" alt="GitHub Release"></a>
  <a href="https://github.com/chenzhe-dev/agent-access-manager-sha1/stargazers"><img src="https://img.shields.io/github/stars/chenzhe-dev/agent-access-manager-sha1?label=stars" alt="GitHub Stars"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0 License"></a>
</p>

## Overview

Agent Access Manager (AAM) is an open-source access and device authorization management tool designed for self-hosted AI agents on NAS and Linux.

The first supported integration is fnOS + Codex Mobile.

AAM simplifies remote access, connection diagnostics, login credential management and device authorization through a web-based management interface.

## Dashboard

*Real v1.0.2 capture; V1.1 layout has changed.*

![Agent Access Manager dashboard in the fnOS application window, with private connection details redacted](docs/images/dashboard.webp)

## Key Features

- **Graphical device approval, denial and revocation:** manage authorization requests in the AAM interface.
- **Pending and authorized devices:** inspect real device lists; Codex Mobile remains the source of truth.
- **Public IPv6 discovery:** identify and copy ready, non-temporary addresses on the configured interface; open Codex Chat.
- **Login token management:** read and copy the current Codex Mobile access token on demand, without embedding it in the page.
- **HTTPS and WebSocket diagnostics:** check certificate trust and Socket.IO connection readiness.
- **Basic certificate diagnostics and repair:** optionally repair certificate SANs and origin allowlists in a configured deployment, with verification and rollback.
- **Private CA and domain-free IPv6:** use IP SAN certificates and administrator-managed trust without requiring a domain name.
- **Administrator access control and dual-layer write protection:** device mutations are disabled by default and require explicit, validated production authorization.
- **Source-based FPK builds and manual installation:** build from complete source, verify integrity, and install on supported fnOS systems.

### V1.1 — released features

V1.1.0 adds modular management, on-demand address display, device sorting, persistent administrator approval with safe restart recovery, improved client identity stability, browser identification and device notes, network diagnostics and IPv6 change monitoring, actual service certificate inspection, SAN/validity/chain diagnostics, reviewed public-root CA downloads (CER/PEM), public-certificate import preview, and unified in-app alerts. Certificate preview/download never installs trust or changes service certificates. See [network management](docs/NETWORK_MANAGEMENT.md) and [certificate management](docs/CERTIFICATE_MANAGEMENT.md). This is a formal source release; fnOS upgrade and new feature acceptance remain pending. Automatic CA issuance/renewal, an independent Agent server, and mobile apps remain planned.

## Screenshots

### Pending devices

Review new device requests and approve or deny access.

![Pending device request with approval and denial controls](docs/images/pending-devices.webp)

### Authorized devices

Review authorized devices and revoke access when needed.

![Authorized Windows and iOS devices with revocation controls](docs/images/authorized-devices.webp)

All screenshots are real v1.0.2 product captures with sensitive details redacted; the V1.1 layout differs and new captures await deployment. See the [screenshot checklist](docs/images/README.md).

## Supported Platforms

| Platform / Integration | Status |
| --- | --- |
| fnOS + Codex Mobile (x86) | Supported |
| Debian / Ubuntu | Planned |
| Other NAS platforms | Planned |
| Other AI agent services | Planned |
| Independent web and mobile clients | Planned |

## Getting Started

**[Latest Release](https://github.com/chenzhe-dev/agent-access-manager-sha1/releases/latest)** · **[Installation & Build Guide](docs/INSTALLATION.md)**

The current release is **v1.1.0**, a source release providing a complete source archive, deployment bundle and `SHA256SUMS`. No public prebuilt FPK is available in this release.

1. Download the source archive and deployment bundle for the same version. Verify the published SHA-256 checksums.
2. Install and configure Codex Mobile separately, including its HTTPS endpoint and access credentials. See the [deployment guide](docs/DEPLOYMENT.md).
3. Follow the [build guide](docs/INSTALLATION.md) to build an FPK using Linux, Python 3.9+, and the verified official fnpack tool; manually install it in the fnOS App Center according to the platform's supported policy. Unsigned diagnostic FPKs are for local use under the platform's policy, not public distribution.
4. Configure the matching helpers and trusted HTTPS, including [private CA trust for domain-free IPv6](docs/PRIVATE_CA_IPV6.md) where needed. Production device approval requires explicit administrator authorization and [both write gates](docs/PRODUCTION_DEVICE_APPROVAL.md); it remains read-only by default.
5. Open Agent Access Manager from the trusted fnOS administrator desktop, wait for the connection check, then copy the address or token and manage devices as authorized. Clipboard access depends on browser, HTTPS and iframe permissions.

For existing installations see the [v1.1.0 upgrade handoff](docs/V1_1_0_UPGRADE.md). No official fnOS app-store listing is required. There is no automatic online updater. Manual upgrade, uninstall and rollback must preserve existing configuration and authorization data; they must not enable production device writes by default. See [upgrade and rollback](docs/UPGRADE_ROLLBACK.md).

## Architecture

```text
fnOS / Host Platform Adapter (trusted HTTPS gateway)
                    |
             AAM Web Interface
                    |
        Access Management API (app user)
                    |
      +-------------+-------------------+
      |                                 |
 Device / Token Helpers            Connection probe
 (restricted Unix sockets)         (HTTPS / WebSocket)
      |                                 |
 Agent Service Adapter                  |
 (pinned Codex Mobile integration)      |
      |                                 |
      +----------> Codex Mobile <-------+
                   (authorization backend)
```

The diagram describes the current fnOS + Codex Mobile integration; the adapter is implemented within the existing integration and is not an independent agent server. The app runs as the application account behind the trusted fnOS gateway. The local device and token helpers use restricted Unix sockets and separate credentials/authorization access. Device writes require independent HTTP and helper gate checks; the token helper reads the configured token, and an optional separately controlled root repair helper handles certificate repair. Codex Mobile is the actual authentication and device authorization backend. No new public management port is introduced.

The internal app ID `codex-mobile-link` is preserved for compatibility. See [architecture and trust boundaries](docs/ARCHITECTURE.md) and the [device approval API](docs/DEVICE_APPROVAL_API.md).

## Documentation

| Guide | Purpose |
| --- | --- |
| [Installation and Source Build](docs/INSTALLATION.md) | FPK build, prerequisites, integrity and manual installation |
| [Deployment Guide](docs/DEPLOYMENT.md) | fnOS and external service configuration |
| [Certificate Management (V1.1)](docs/CERTIFICATE_MANAGEMENT.md) | Read-only inspection, public CA download and alerts |
| [Private CA and IPv6 HTTPS](docs/PRIVATE_CA_IPV6.md) | IP SAN certificates and scoped trust |
| [Production Device Approval](docs/PRODUCTION_DEVICE_APPROVAL.md) | Helpers, runtime authorization and safe device operations |
| [Upgrade and Rollback](docs/UPGRADE_ROLLBACK.md) | Version compatibility, upgrade and recovery |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Diagnose setup and runtime problems |
| [Architecture](docs/ARCHITECTURE.md) | Components and trust boundaries |
| [Roadmap](docs/ROADMAP.md) | Long-term product direction |
| [Changelog](CHANGELOG.md) | Release history |
| [Security](SECURITY.md) | Security requirements and vulnerability reporting |

Detailed implementation notes: [device approval design](docs/DEVICE_APPROVAL_DESIGN.md), [API contract](docs/DEVICE_APPROVAL_API.md), [upstream patch](patches/codex-mobile/README.md), [packaging acceptance](docs/P4_2_ACCEPTANCE.md), and [isolated deployment](docs/P4_2_ISOLATED.md).

## Roadmap

| Version | Direction | Status |
| --- | --- | --- |
| V1.0 | Codex Mobile access management | Released (v1.0.2) |
| V1.1 | Network, certificate diagnostics and access usability | Released (v1.1.0; target acceptance pending) |
| V1.2 | Certificate lifecycle and service management | Planned |
| V1.3 | Unified AI agent access management | Planned |
| V2.0 | Independent agent platform and mobile clients | Planned |
| V2.x | NAS-native AI development workstation | Planned |
| V3.0 | AI-assisted development and deployment workflows | Planned |

Later versions are plans, not implemented capabilities or delivery commitments. V1.0 scope remains frozen. See the [full roadmap](docs/ROADMAP.md).

## Contributing

Bug reports, feature requests, real deployment experiences, pull requests, platform adapters and documentation improvements are welcome.

- Open an [issue](https://github.com/chenzhe-dev/agent-access-manager-sha1/issues) or submit a pull request.
- Read the [contribution guide](CONTRIBUTING.md) and [project development rules](AGENTS.md); follow module boundaries and security requirements.
- Use scoped code checks as appropriate (see the contribution guide); never test against production without explicit authorization. Do not include real tokens, device identifiers, private keys, certificates or deployment settings in public reports.
- For vulnerabilities, follow [SECURITY.md](SECURITY.md).

## License

Created and maintained by [chenzhe-dev](https://github.com/chenzhe-dev).

Copyright 2026 chenzhe-dev.

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Codex Mobile is installed separately under its MIT license; applicable third-party copyright and license notices are retained, including those for the [upstream patch](patches/codex-mobile/README.md).
