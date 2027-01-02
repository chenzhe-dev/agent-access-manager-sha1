<p align="center">
  <img src="adapters/fnos/ICON_256.PNG" alt="Agent Access Manager logo" width="120">
</p>

<h1 align="center">Agent Access Manager</h1>

<p align="center"><strong>面向自托管 AI Agent 的开源安全访问管理工具。</strong></p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  <a href="https://github.com/chenzhe-dev/agent-access-manager-sha1/releases/latest"><img src="https://img.shields.io/github/v/release/chenzhe-dev/agent-access-manager-sha1?label=release" alt="GitHub Release"></a>
  <a href="https://github.com/chenzhe-dev/agent-access-manager-sha1/stargazers"><img src="https://img.shields.io/github/stars/chenzhe-dev/agent-access-manager-sha1?label=stars" alt="GitHub Stars"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0 License"></a>
</p>

## 项目介绍

Agent Access Manager（AAM）是面向 NAS 和 Linux 平台的独立开源 AI Agent 安全访问管理工具。

项目当前支持飞牛 fnOS 与 Codex Mobile，提供图形化设备授权审批、IPv6 远程访问、登录口令管理、HTTPS 与 WebSocket 连接诊断等功能。

后续将逐步扩展网络与证书管理、多 Agent 服务适配、自主 Agent 服务端、移动客户端及 NAS 原生 AI 开发环境。

## 管理界面

*v1.0.2 真实截图，V1.1 界面已调整。*

![飞牛应用窗口中的 Agent Access Manager 管理界面，连接信息已脱敏](docs/images/dashboard.webp)

## 核心功能

- **图形化设备审批、拒绝及撤销：** 在 AAM 界面管理设备授权申请。
- **待审批及已授权设备：** 查询真实设备列表，Codex Mobile 仍是唯一授权数据来源。
- **公网 IPv6 发现：** 检测并复制指定网卡已就绪的非临时地址，打开 Codex Chat。
- **登录口令管理：** 按需读取并复制当前 Codex Mobile 访问口令，不在页面中嵌入口令。
- **HTTPS 与 WebSocket 诊断：** 检查证书信任及 Socket.IO 连接就绪情况。
- **基础证书诊断与修复：** 在已配置环境中可选修复证书 SAN 和来源白名单，验证失败时回退。
- **私有 CA 与无域名 IPv6：** 使用 IP SAN 证书和管理员管理的信任配置，无需域名。
- **管理员访问控制与双层写保护：** 设备写操作默认关闭，须经明确授权及安全验证后开启。
- **源码自主构建 FPK 及手动安装：** 从完整源码构建、校验完整性，并在支持的 fnOS 系统安装。

### V1.1 正式源码发行功能

V1.1.0 新增模块化管理、地址按需查看及设备排序、持久化管理员授权及重启安全恢复、客户端身份稳定性优化、浏览器识别及设备备注、网络及连接诊断、IPv6 变化监测、实际服务证书检查、SAN/有效期/信任链诊断、审核后的公开根 CA CER/PEM 下载、已有公开证书临时导入预览及统一应用内异常提醒。预览和下载不安装信任或修改服务证书。详见[网络管理](docs/NETWORK_MANAGEMENT.md)及[证书管理](docs/CERTIFICATE_MANAGEMENT.md)。本次为正式源码发行；fnOS 升级及新增功能实际验收仍待用户完成。自动 CA 签发/续期、自主 Agent 服务端及手机 APP 仍为后续规划。

## 功能截图

以下真实截图来自 v1.0.2，已脱敏；V1.1 界面存在差异，待用户部署后更新。

### 待审批设备

查看新设备申请并批准或拒绝访问。

![待审批设备申请及批准、拒绝按钮](docs/images/pending-devices.webp)

### 已授权设备

查看已授权设备，必要时撤销访问权限。

![已授权 Windows 和 iOS 设备及撤销按钮](docs/images/authorized-devices.webp)

以上均为真实产品截图，敏感信息已脱敏。详见[截图清单](docs/images/README.md)。

## 支持平台

| 平台 / 集成 | 状态 |
| --- | --- |
| 飞牛 fnOS + Codex Mobile（x86） | 已支持 |
| Debian / Ubuntu | 规划中 |
| 其他 NAS 平台 | 规划中 |
| 其他 AI Agent 服务 | 规划中 |
| 独立 Web 与移动客户端 | 规划中 |

## 快速开始

已有安装用户请参阅 [v1.1.0 中文升级及部署交接](docs/V1_1_0_UPGRADE.md)。

**[最新发布](https://github.com/chenzhe-dev/agent-access-manager-sha1/releases/latest)** · **[安装与构建指南](docs/INSTALLATION.md)**

当前发布版本为 **v1.1.0**，提供完整源码归档、部署附件及 `SHA256SUMS` 校验文件，本 Release 暂无公开预编译 FPK。

1. 下载同一版本源码归档及部署附件，校验发布的 SHA-256。
2. 独立安装和配置 Codex Mobile，包括 HTTPS 入口及访问凭据。详见[部署说明](docs/DEPLOYMENT.md)。
3. 按[构建指南](docs/INSTALLATION.md)，使用 Linux、Python 3.9+ 及已核验的官方 fnpack 工具构建 FPK，在飞牛应用中心依平台支持政策手动安装。未签名诊断 FPK 仅按平台政策供本地使用，不公开分发。
4. 配置同版本 helper 和可信 HTTPS；需要无域名 IPv6 时参考[私有 CA 信任配置](docs/PRIVATE_CA_IPV6.md)。正式设备审批须经管理员明确授权并满足[双层写门禁](docs/PRODUCTION_DEVICE_APPROVAL.md)，默认保持只读。
5. 在可信 HTTPS 飞牛管理员桌面打开 Agent Access Manager，等待连接检查后复制地址或口令，并按授权管理设备。剪贴板功能受浏览器、HTTPS 和 iframe 权限影响。

无需上架飞牛官方应用商店。V1.0 不提供自动在线升级；手动升级、卸载与回退须保留原配置和授权数据，不得默认开启生产设备写操作。参见[升级与回退](docs/UPGRADE_ROLLBACK.md)。

## 系统架构

```text
飞牛 fnOS / 宿主平台适配（可信 HTTPS 网关）
                    |
               AAM Web 界面
                    |
           访问管理 API（应用账号）
                    |
      +-------------+-------------------+
      |                                 |
 设备 / 口令 Helper                 连接检查
（受限 Unix Socket）               （HTTPS / WebSocket）
      |                                 |
 Agent 服务适配                         |
（固定 Codex Mobile 集成）              |
      |                                 |
      +----------> Codex Mobile <-------+
                   （实际授权后端）
```

示意图描述当前 fnOS + Codex Mobile 集成；适配能力位于既有集成中，不是独立 Agent 服务端。应用以应用账号运行，通过可信飞牛网关访问。本机设备和口令 helper 使用受限 Unix Socket，隔离凭据与授权访问。设备写操作由 HTTP 和 helper 分别校验门禁；口令 helper 读取已配置口令，可选且独立受控的 root 修复 helper 负责证书修复。Codex Mobile 是实际认证及设备授权后端，未新增公网管理端口。

内部应用标识 `codex-mobile-link` 保持兼容。详见[架构与信任边界](docs/ARCHITECTURE.md)及[设备审批 API](docs/DEVICE_APPROVAL_API.md)。

## 文档导航

| 文档 | 内容 |
| --- | --- |
| [安装与源码构建](docs/INSTALLATION.md) | FPK 构建、依赖、完整性及手动安装 |
| [部署说明](docs/DEPLOYMENT.md) | 飞牛与外部服务配置 |
| [证书管理（V1.1）](docs/CERTIFICATE_MANAGEMENT.md) | 只读检查、公开 CA 下载及异常提醒 |
| [私有 CA 与 IPv6 HTTPS](docs/PRIVATE_CA_IPV6.md) | IP SAN 证书与限定范围信任 |
| [生产设备审批](docs/PRODUCTION_DEVICE_APPROVAL.md) | Helper、运行期授权与安全设备操作 |
| [升级与回退](docs/UPGRADE_ROLLBACK.md) | 版本兼容、升级及恢复 |
| [故障排查](docs/TROUBLESHOOTING.md) | 配置及运行问题诊断 |
| [系统架构](docs/ARCHITECTURE.md) | 组件与信任边界 |
| [路线图](docs/ROADMAP.md) | 长期产品方向 |
| [版本记录](CHANGELOG.md) | 发行历史 |
| [安全说明](SECURITY.md) | 安全要求及漏洞报告 |

详细技术资料：[设备审批设计](docs/DEVICE_APPROVAL_DESIGN.md)、[API 合同](docs/DEVICE_APPROVAL_API.md)、[上游补丁](patches/codex-mobile/README.md)、[打包验收](docs/P4_2_ACCEPTANCE.md)、[隔离部署](docs/P4_2_ISOLATED.md)。

## 版本路线图

| 版本 | 规划方向 | 状态 |
| --- | --- | --- |
| V1.0 | Codex Mobile 安全访问管理 | 已发布（v1.0.2） |
| V1.1 | 网络、证书诊断及访问易用性 | 已发布（v1.1.0，实机待验收） |
| V1.2 | 证书生命周期与服务管理 | 规划中 |
| V1.3 | 统一 AI Agent 安全访问管理 | 规划中 |
| V2.0 | 自主 Agent 平台及移动客户端 | 规划中 |
| V2.x | NAS 原生 AI 开发工作站 | 规划中 |
| V3.0 | AI 协同研发与部署工作流 | 规划中 |

后续版本仅为规划，不代表目前已实现或承诺交付。V1.0 范围保持冻结。详见[完整路线图](docs/ROADMAP.md)。

## 参与贡献

欢迎报告缺陷、提出功能需求、分享实际部署经验、提交 Pull Request、帮助完善平台适配和文档。

- 提交 [Issue](https://github.com/chenzhe-dev/agent-access-manager-sha1/issues) 或 Pull Request。
- 阅读[贡献指南](CONTRIBUTING.md)与[项目开发规范](AGENTS.md)，遵守模块边界及安全要求。
- 按需执行受影响范围代码检查（见贡献指南），未经明确批准不在生产环境测试。公开报告不得包含真实口令、设备标识、私钥、证书或部署配置。
- 漏洞报告请遵循[安全说明](SECURITY.md)。

## 作者与许可证

Created and maintained by [chenzhe-dev](https://github.com/chenzhe-dev).

Copyright 2026 chenzhe-dev.

本项目采用 Apache License, Version 2.0，详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。

Codex Mobile 独立安装，遵循其 MIT 许可证；保留适用的第三方版权及许可声明，包括[上游补丁](patches/codex-mobile/README.md)涉及的声明。
