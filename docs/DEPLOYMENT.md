# fnOS 部署说明

## 范围

本仓库包含 Agent Access Manager（AAM）应用及其本机辅助服务。应用通过 FPK 安装，外部 helper 按同版本 deployment 附件配置。Codex Mobile 及用户的 NAS 配置需要独立管理。

原部署中已验证地址检测、WebSocket 就绪检查、管理员访问控制和口令读取。源码整理后增加了环境配置入口，尚未在全新 fnOS 上完成安装验证。

## 前置条件

- fnOS 的应用网关支持当前 `gatewayPrefix`、`gatewaySocket` 和身份头约定。
- Python 3.9+、`ip` 命令、Unix socket、systemd；生产服务通常使用 fnOS 自带 Python。
- 独立安装并运行的 Codex Mobile，其配置包含非空字符串 `AUTH_TOKEN`。
- Codex Mobile 的 HTTPS/Socket.IO 入口已部署。不要为检查成功而关闭证书验证。
- 原模板约定应用账号及同名组为 `codex-mobile-link`，Codex 服务账号为 `nas-codex`。如果不同，必须同时修改服务模板、路径与 socket 权限。

## 文件布局

| 源文件 | 原部署目标 |
| --- | --- |
| `adapters/fnos/manifest`、图标、`cmd/` | 飞牛包的元数据与生命周期目录 |
| `adapters/fnos/config/`、`ui/`、`server/` | `/vol1/@appcenter/codex-mobile-link/` 对应子目录 |
| `deploy/systemd/codex-mobile-link-token.*` | `/etc/systemd/system/` |
| `adapters/fnos/repair/repair.py` | `/usr/local/libexec/codex-mobile-link/repair.py`（可选） |
| `adapters/fnos/server/linkprobe.py` | 修复目录也需要一份，以便同目录导入（可选） |
| `deploy/systemd/codex-mobile-link-repair.*` | `/etc/systemd/system/`（可选） |

`manifest` 使用产品名称 Agent Access Manager，保留应用标识 `codex-mobile-link`。桌面入口和网关继续使用既有内部标识及路径。FPK checksum 由 fnOS 打包工具生成。构建、签名及安装见 [安装指南](INSTALLATION.md)。

`cmd/main` 使用飞牛提供的 `TRIM_APPDEST` 与 `TRIM_PKGVAR`，以应用用户启动页面服务并维护 `link.pid`。不要把该页面服务改为 root 运行。

## 环境配置

fnOS 管理入口需要配置可正常验证的 HTTPS，尤其是公网 IPv6 直接访问时的 IP SAN、默认服务证书以及应用范围 CA。参见 [私有 CA 与 IPv6 HTTPS](PRIVATE_CA_IPV6.md)。

将 `deploy/settings.env.example` 复制为 `/etc/agent-access-manager/settings.env`，逐项调整。文件只放非秘密的部署参数，建议 root 所有、0644；目录和文件不得允许应用用户写入，因为 shell 和 root 辅助服务都会读取它。

| 参数 | 作用 |
| --- | --- |
| `AAM_ADMIN_UID` | 允许使用管理页的飞牛管理员 UID，默认 1000；还需 `X-Trim-Isadmin: true` |
| `AAM_INTERFACE` | 公网 IPv6 所在网卡，默认 `eno1-ovs` |
| `AAM_PORT` | Codex Mobile HTTPS 端口，默认 3443 |
| `AAM_CA_FILE` | 地址检查信任的 DER 格式 CA 证书；必须存在且应用用户可读 |
| `AAM_CODEX_CONFIG` | Codex Mobile 配置路径，仅需让 token 服务账号读取 |
| `AAM_IPV4` | 修复时保留在证书中的实际 IPv4；示例值必须替换 |
| `AAM_TLS_DIR` | 当前服务证书 `cert.pem`、私钥 `key.pem` 所在目录 |
| `AAM_ISSUER_DIR` | 签发用 `original-cert.pem`、`original-key.pem` 所在目录 |
| `AAM_GATEWAY_SERVICE` | 来源白名单更新后重启的服务 |
| `AAM_NGINX_CONTAINER` | 需要重载的 Docker nginx 容器 |
| `AAM_NGINX_CONFIG` | 容器内 nginx 配置路径 |

V1.1 证书管理另有可选 `AAM_FNOS_HTTPS_ORIGIN` 和 `AAM_PUBLIC_CA_SHA256`，配置、信任边界与用户验收参见 [证书管理](CERTIFICATE_MANAGEMENT.md)；未配置时不会猜测目标或开启下载。

没有 `AAM_CA_FILE` 时，地址检查默认读取 `server/codex-ca.cer`。证书不随仓库分发。DER CA 证书用于健康检查，PEM CA 及私钥只由 root 修复服务读取；**不应给网页应用读取 CA 私钥的权限**。

## 口令服务

审核并安装模板后，以 root 启用 socket：

```sh
systemctl daemon-reload
systemctl enable --now codex-mobile-link-token.socket
```

服务由 socket 激活，主应用调用 `/run/codex-mobile-link-token.sock`。P4.2 token helper 必须先安装至 /usr/local/libexec/agent-access-manager/token-server.py（不再执行应用目录中的可替换文件）。模板以 `nas-codex` 运行，以 `codex-mobile-link` 组和 0660 保护 socket。不需要安装已淘汰的独立口令应用。

## 可选修复服务

只有在实际环境具备本地 CA、现有叶证书和私钥、Docker nginx 及来源白名单配置时才启用。先审核修复脚本和所有路径，并备份相关配置。`AAM_CODEX_CONFIG` 中需要字符串字段 `CODEX_ALLOWED_ORIGINS`。

```sh
systemctl daemon-reload
systemctl enable --now codex-mobile-link-repair.socket
```

未部署修复服务时，地址及口令功能仍可在 HTTPS 已就绪的情况下工作。V1.1 管理界面初始进行脱敏连接诊断；地址默认隐藏，点击“查看地址”重新查询。连接尚未就绪时在证书管理中按需确认修复；若修复服务未部署或未接受请求，则保持地址隐藏并提示失败。

## 验证

1. 通过飞牛应用中心确认主应用运行，而不是只检查 socket 文件存在。
2. 使用指定管理员打开 HTTPS 桌面，再打开应用。
3. 确认地址与当前公网 IPv6 一致，且能够打开聊天页面。
4. 点击复制口令，验证其与配置一致；不要打印或截图口令。
5. 非管理员及缺少可信身份头的请求应被拒绝。
6. 若启用修复，在维护窗口检查更新及回滚，不要在活跃会话中随意重启模型网关。

本地 `tests/` 使用模拟配置和模拟健康检查，不等同于上述生产验证。

## 停用与移除

先通过飞牛停止主应用。卸载前另行停止并禁用手工安装的辅助 socket 和服务，再移除对应 unit、修复脚本及环境配置，执行 `systemctl daemon-reload`。当前包的卸载回调不会自动移除这些 root 服务。不要删除 Codex Mobile 本身的配置、凭据、会话或 TLS 材料，除非确实要卸载该服务。

P4.2 补充：[安装与安全配置](INSTALLATION.md) · [升级及回退](UPGRADE_ROLLBACK.md) · [故障排查](TROUBLESHOOTING.md) · [本地验收](P4_2_ACCEPTANCE.md)。禁止生产写门禁默认启用。

## V1.1.0 正式源码发行

已有生产应用按 [中文升级交接](V1_1_0_UPGRADE.md) 核对实际版本、v3 上游、helper、root worker/timer 和证书配置。源码发行不等于已部署；写门禁默认关闭。
