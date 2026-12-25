# Agent Access Manager

面向 AI 助手的访问管理工具。当前提供 **飞牛 fnOS + Codex Mobile** 适配：在飞牛桌面应用中获取登录地址、打开聊天页面、复制当前访问口令。

项目希望通过独立适配器逐步支持其他操作系统和 AI 服务；**目前没有实现跨平台通用服务或多模型切换**。

## 当前功能

- 检测指定网卡上的公网 IPv6，过滤临时、失效和未就绪地址。
- 验证 HTTPS 证书和 Codex Mobile 的 Socket.IO WebSocket 握手。
- 复制登录地址、打开 Codex Chat。
- 点击后读取并复制当前 `AUTH_TOKEN`；口令不嵌入 HTML，不写入仓库。
- 通过飞牛应用网关校验指定管理员身份。
- 可选的本机修复服务：同步 IPv6 证书 SAN 与来源白名单；检查失败时回滚证书及配置。
- 保留原应用 `codex-mobile-link` 的注册、图标和启停脚本。

## 当前状态

| 适配 / 功能 | 状态 |
| --- | --- |
| fnOS 桌面应用、地址及口令复制 | 已在原部署中运行 |
| 本机 IPv6 证书与来源白名单修复 | 已实现，依赖现有 TLS、Docker nginx 和 Codex Mobile 部署 |
| 从本仓库重新安装到全新 fnOS | 需按部署说明配置；尚未完成全新环境端到端验证 |
| 设备申请审批、授权撤销 | P4.1 隔离实机通过；生产默认只读 |
| 飞牛系统通知中心提醒 | 尚未接通 |
| 其他操作系统、其他 AI 服务 | 规划中 |

本仓库是当前部署的源码整理版，不包含 Codex Mobile 本体、模型服务、运行凭据、私有 CA 或可直接安装的 FPK 发布包。

## 发布与安装交付（V1.0 及后续版本）

**V1.0 及后续版本长期保留两种安装交付方式，两者均为正式支持的交付路径：**

1. 从 GitHub Releases 下载对应版本的预编译 FPK，校验 SHA-256 后在飞牛应用中心手动导入安装。
2. 从 GitHub 获取对应版本的完整源码（干净 Git checkout 或完整源码发行归档），按公开构建说明独立生成 FPK，校验完整性后在飞牛应用中心手动导入安装。

源码构建须提供明确的环境要求、依赖清单、构建命令和必要的固定版本与补丁指纹；完整构建不依赖开发者个人电脑、私有文件、私有服务、专属账号或未公开脚本。Release 候选包与自主构建包使用同一套业务源码和构建逻辑，生产包及隔离测试包共用构建入口，通过明确的构建参数区分，保留一致的安全约束。所有必要源码、补丁和构建脚本纳入版本管理并遵守依赖许可证。

两种交付路径均须通过独立构建、完整性校验、实际手动安装及功能与安全配置一致性验收，详细门禁见 [P4.2 本地验收清单](docs/P4_2_ACCEPTANCE.md)。仅预编译 FPK 安装成功不能作为全部交付验收依据。当前对完整源码归档的构建支持及上述实机验收仍待 P4.2.1 实现和验证，本节为长期交付规范而非已完成能力声明。

- 发布时提供 FPK、SHA-256 校验文件（`SHA256SUMS`）、对应源码版本及构建方法，明确依赖、上游补丁兼容版本和构建指纹；安装前核验安装包完整性。
- 支持手动安装、升级、卸载和回退，保留用户原有配置及授权数据；安装、升级和回退均不得默认开启生产设备审批写门禁。
- V1.0 不计划上架飞牛官方应用商店，不开发商店上架、审核或在线发布流程，不增加自动在线升级机制。
- 不将取得飞牛官方开发者证书作为独立交付目标。必要的签名和验签要求以实际目标 fnOS 版本支持的手动安装政策及实机验收结果为准，不绕过 fnOS 自身安装安全机制；未满足要求的候选包不得作为正式可安装包发布。

P4.2.1 仍须修复并复验 NOTICE 丢失、manifest 指纹不一致及隔离构建缺失问题，保持可复现的源码构建与安装包交付能力。上述为正式交付要求，并不表示相关修复、手动安装验收或 GitHub Release 已完成；如既有安装文档仍将官方商店上架或取得官方开发者证书列为前置目标，以本节更新后的 V1.0 发布要求为准，具体签名交付流程在 P4.2.1 继续完善。

## 目录

```text
adapters/fnos/
  manifest, ICON*.PNG    飞牛应用元数据及图标
  cmd/                  飞牛应用生命周期脚本
  config/               应用权限及资源声明
  ui/                   飞牛桌面入口
  server/               地址检测、管理页面及口令读取服务
  repair/               可选的证书与来源白名单修复
deploy/
  settings.env.example  部署参数示例，不包含秘密
  systemd/              本机口令及修复服务模板
docs/                   部署、架构和后续规划
tests/                  隔离的功能与权限检查
```

## 使用与部署

当前适配器依赖 fnOS 应用网关、Python 3.9+、Linux Unix socket 和已部署的 Codex Mobile。可选修复功能还依赖 OpenSSL、systemd、Docker nginx 及管理员自有的签发材料。

请先阅读 [P4.2 安装指南](docs/INSTALLATION.md)、[部署说明](docs/DEPLOYMENT.md)、[升级与回退](docs/UPGRADE_ROLLBACK.md)、[故障排查](docs/TROUBLESHOOTING.md) 和 [本地验收清单](docs/P4_2_ACCEPTANCE.md)，按实际环境填写 `deploy/settings.env.example`。这里不是独立的 Codex 服务安装器，也不会申请或提供模型账号。

部署完成后，以指定飞牛管理员登录 HTTPS 桌面，打开 **复制 Codex 登录地址**：

1. 等待地址及 WebSocket 检查完成。
2. 点击「复制地址」或「打开 Codex Chat」。
3. 需要登录时点击「复制口令」。

Web Clipboard API 受浏览器、HTTPS 和 iframe 权限影响，页面提供兼容复制尝试；浏览器拒绝时会显示失败提示。

## 本地验证

只需要 Python 标准库，无需访问 NAS、调用模型或消耗 API 配额：

```sh
python -m unittest discover -s tests -v
```

如果已安装 Node.js，可以额外检查页面脚本：

```sh
python tools/check_source.py
```

## 扩展方向

后续计划将宿主平台能力与 AI 服务能力分开：平台适配器负责身份、应用入口和通知；服务适配器负责连接地址、凭据读取及设备授权。当前代码仍针对 fnOS 与 Codex Mobile，详细边界见 [架构说明](docs/ARCHITECTURE.md) 和 [路线图](docs/ROADMAP.md)。

## 凭据与授权

不要提交真实口令、Token、`.env`、`codex.config.json`、`auth.json`、设备信任记录、私钥、证书或运行日志。`.gitignore` 是辅助措施，提交前仍需检查文件及 Git 历史。发现问题请参考 [SECURITY.md](SECURITY.md)。

本项目不包含上游 Codex Mobile 的源代码；该服务需独立安装并遵循其 MIT 许可证。若后续纳入第三方代码，须保留其适用的版权与许可声明。

## 作者与许可证

Created and maintained by [chenzhe-dev](https://github.com/chenzhe-dev).

Copyright 2026 chenzhe-dev

Licensed under the Apache License, Version 2.0. 详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
