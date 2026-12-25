# Agent Access Manager

![Agent Access Manager](adapters/fnos/ICON_256.PNG)

Agent Access Manager（AAM）是面向 Linux/NAS 平台的独立开源 Agent 访问管理工具。V1.0 的首个适配平台为 **飞牛 fnOS + Codex Mobile**，支持获取登录地址、打开聊天页面、复制当前访问口令及设备授权管理。

项目希望通过独立适配器逐步支持其他操作系统和 AI 服务；**目前没有实现跨平台通用服务或多模型切换**。

## 当前功能

- 检测指定网卡上的公网 IPv6，过滤临时、失效和未就绪地址。
- 验证 HTTPS 证书和 Codex Mobile 的 Socket.IO WebSocket 握手。
- 复制登录地址、打开 Codex Chat。
- 点击后读取并复制当前 `AUTH_TOKEN`；口令不嵌入 HTML，不写入仓库。
- 通过飞牛应用网关校验指定管理员身份。
- 可选的本机修复服务：同步 IPv6 证书 SAN 与来源白名单；检查失败时回滚证书及配置。
- 管理设备申请、批准、拒绝和撤销授权，通过 root 管理的双层运行期许可控制生产写入。
- 支持无域名公网 IPv6 HTTPS 访问及在用户管理的终端和应用范围配置私有 CA 信任。
- 统一使用 Agent Access Manager 的应用名称及红黑图标，保留内部标识 `codex-mobile-link` 和原有安装兼容性。

## 当前状态

| 适配 / 功能 | 状态 |
| --- | --- |
| fnOS 桌面应用、地址及口令复制 | 已在原部署中运行 |
| 本机 IPv6 证书与来源白名单修复 | 已实现，依赖现有 TLS、Docker nginx 和 Codex Mobile 部署 |
| 从源码构建 FPK、手动安装、卸载、升级及回退 | 已完成本地候选包构建及部署流程验证 |
| 设备申请审批、授权撤销 | 已实现并部署生产许可机制；安装默认只读，启用须经管理员明确授权 |
| 飞牛系统通知中心提醒 | 尚未接通 |
| 其他操作系统、其他 AI 服务 | 规划中 |

本仓库包含 AAM 全部源码、构建脚本与部署附件。Codex Mobile 本体、模型服务、运行凭据及用户私有 CA 需由用户独立配置。

## 发布与安装交付（V1.0 及后续版本）

**V1.0 及后续版本长期保留两种安装交付方式，两者均为正式支持的交付路径：**

1. 从 GitHub Releases 下载对应版本的预编译 FPK，校验 SHA-256 后在飞牛应用中心手动导入安装。
2. 从 GitHub 获取对应版本的完整源码（干净 Git checkout 或完整源码发行归档），按公开构建说明独立生成 FPK，校验完整性后在飞牛应用中心手动导入安装。

源码构建须提供明确的环境要求、依赖清单、构建命令和必要的固定版本与补丁指纹；完整构建不依赖开发者个人电脑、私有文件、私有服务、专属账号或未公开脚本。Release 候选包与自主构建包使用同一套业务源码和构建逻辑，生产包及隔离测试包共用构建入口，通过明确的构建参数区分，保留一致的安全约束。所有必要源码、补丁和构建脚本纳入版本管理并遵守依赖许可证。

两种交付路径使用同一版本的业务源码及构建逻辑，支持完整 Git 源码归档构建。正式安装包须满足厂商支持的分发及手动安装条件。V1.0.2 发布完整源码和源码构建指南；若当前 FPK 仅允许本地调试，则由用户在自己管理的设备上构建和使用，Release 不上传该 FPK。历史包装验收门禁见 [P4.2 本地验收清单](docs/P4_2_ACCEPTANCE.md)。

- 发布时提供源码归档、SHA-256 校验文件、对应源码版本及构建方法；具备公开分发条件时同时提供 FPK 及对应部署附件。安装前核验安装包完整性。
- 支持手动安装、升级、卸载和回退，保留用户原有配置及授权数据；安装、升级和回退均不得默认开启生产设备审批写门禁。
- V1.0 不计划上架飞牛官方应用商店，不开发商店上架、审核或在线发布流程，不增加自动在线升级机制。
- V1.0 不申请飞牛官方开发者证书。源码发布独立于 FPK 签名及公开分发条件。安装包遵循实际目标 fnOS 支持的手动安装及验签政策。

详细构建、签名与安装步骤见 [安装指南](docs/INSTALLATION.md)。版本变化见 [CHANGELOG](CHANGELOG.md)。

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

请先阅读 [安装指南](docs/INSTALLATION.md)、[部署说明](docs/DEPLOYMENT.md)、[私有 CA 与 IPv6 HTTPS](docs/PRIVATE_CA_IPV6.md)、[生产设备审批启用指南](docs/PRODUCTION_DEVICE_APPROVAL.md)、[升级与回退](docs/UPGRADE_ROLLBACK.md) 和 [故障排查](docs/TROUBLESHOOTING.md)，按实际环境填写 `deploy/settings.env.example`。用户需独立部署 Codex Mobile 并配置相应凭据。

部署完成后，以指定飞牛管理员登录 HTTPS 桌面，打开 **Agent Access Manager**。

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
