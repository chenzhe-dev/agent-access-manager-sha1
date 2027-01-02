# 架构与信任边界

## 当前实现

```text
飞牛管理员 HTTPS 桌面
  └─ 应用网关 /app/codex-mobile-link
      └─ link.sock → server.py（应用账号）
          ├─ host_network.py → 本机接口只读采集
          ├─ network_monitor.py → 进程内 IPv6 候选变化监测
          ├─ agent_network.py → TCP / TLS / HTTPS / WebSocket 诊断（复用 linkprobe CA）
          ├─ /run/codex-mobile-link-device.sock
          │   └─ device-service.py（nas-codex）→ 固定版本 Codex Mobile 设备管理适配
          │       ├─ legacy：只读查询
          │       └─ patched：受限 Unix Socket → Codex Mobile 实际设备管理接口
          ├─ /run/codex-mobile-link-token.sock
          │   └─ token-server.py（nas-codex）→ 当前 AUTH_TOKEN
          └─ /run/codex-mobile-link-repair.sock（可选）
              └─ repair.py（root）→ 证书、来源白名单及服务重载
```

`index.html` 只包含交互页面。`server.py` 在每次请求中要求唯一的 `X-Trim-Userid` 和 `X-Trim-Isadmin: true`，用户 ID 默认 1000，可通过环境配置调整。口令 POST 与修复 POST 额外要求动作请求头，并拒绝标记为跨站的请求。

这些 HTTP 身份头只有在受控的 Unix socket 和可信飞牛网关后才有意义。不能把这些服务改为对公网监听的 HTTP 服务，也不能接受由普通客户端任意设置的身份头。

口令读取服务使用独立进程和 socket 权限，不需要给应用进程读取整个 Codex 用户目录的权限。它只返回当前配置中的 `AUTH_TOKEN`，不打印口令。响应设置 `Cache-Control: no-store`，口令复制仅在用户点击后请求。

设备管理 API 通过可信 fnOS 网关复用管理员身份；写入由 HTTP 服务与设备 helper 独立验证 root 管理的运行期授权，并核对可信 HTTPS Origin、上游版本及状态 revision。Codex Mobile 是唯一认证与授权后端，AAM 不直接写授权文件或建立影子名单。安装默认只读；正式开启、关闭及重启后的重新核验见 [生产设备审批](PRODUCTION_DEVICE_APPROVAL.md)，接口及部分失败处理见 [设备审批 API](DEVICE_APPROVAL_API.md)。

可选修复服务以 root 运行，socket 仅允许应用用户连接。连接仅作为触发信号，不接收用户提供的路径、命令或证书内容。修复操作包含 45 秒节流、候选证书验证、原子替换及失败回滚；它仍会重载 nginx 或重启 Codex Mobile，应在了解现有部署后启用。

### V1.1 管理界面（指令 21）

- `index.html` 为五个管理模块的页面结构，`dashboard-ui/navigation.mjs` 切换模块并在总览/网络管理复用同一地址卡片；不重复请求或创建隐藏地址副本。
- `dashboard-ui/api.mjs` 通过同源网络诊断 API 和既有 `/current`、`/copy-token`、`/repair`；`access-model.mjs` 独立管理检查、显示与隐藏状态，`controller.mjs` 负责绑定界面与剪贴板。初次加载只做脱敏连接诊断，不显示地址；每次查看重新 GET，失败清除地址；离开总览/网络管理自动隐藏。
- 网络/证书页共用连接诊断（网络页逐阶段显示），不推断进程、单独证书有效期或设备在线状态。修复由管理员在证书页确认后调用现有接口并有限轮询，初次检查不自动发起修复。设置页仅展示现有集成和真实设备管理能力。
- `device-ui/` 仍使用原有设备 API、revision 与双层门禁；模型仅排序返回的快照，待审批按 requestedAt，已授权按有效 lastSeenAt（否则 approvedAt）降序，无有效时间末尾，同时间按引用升序。后端和上游数据不变。
- 新静态资源沿用管理员校验、no-store、固定路由白名单；生产和隔离构建均包含这些资源，隔离构建替换 API 前缀。不引入新依赖。

### V1.1 生产授权恢复（指令 22，用户待验收）

生产部署附带独立 root worker 与 systemd timer（隔离构建不附带）。root 持久意愿只记录管理员批准的同一安装、版本、代码/上游/配置/信任指纹；每次恢复重新发现实际 HTTP listener 和 helper MainPID、降权只读查询上游、核验 TLS，生成当前 boot/UID/PID/start time 的许可。共同排他锁串行化启用、关闭与恢复，关闭先删意愿，版本/安装代次失配阻断旧意愿。普通应用不创建 root 文件或运行 root 工具；两层继续逐次独立校验，不改变上游设备认证协议。见 [生产设备审批](PRODUCTION_DEVICE_APPROVAL.md)。

### V1.1 网络管理（指令 24，用户待验收）

宿主适配采集指定接口地址及内核状态；独立进程内监测模块仅比较有效候选集合，不把查询失败当作删除。Agent 连接适配仅检查当前候选与配置端口，验证 TLS 和 WebSocket 握手，不接受任意 URL、不验证公网外部可达性。HTTP/API 与网络前端模块默认返回脱敏快照；完整地址仅管理员显式查询时返回。没有新特权、存储、依赖或自动修复，设备适配协议 v3 不变。接口、时序、限制及人工验收见 [网络管理](NETWORK_MANAGEMENT.md)。

### V1.1 证书管理与应用内提醒（指令 25，用户待验收）

通用 `certificate_info.py` 解析单张公开 X.509 及验证链，`public_ca.py` 仅提供固定 root 管理、指纹审核的公开根 CA，`certificate_service.py` 协调受配置约束的实际服务 TLS 观察与后台缓存；不调用 root repair 执行导入，不写信任设置。前端 `certificate-ui/` 按需显示证书、导入预览、下载和汇总异常。总览只消费脱敏公开状态；客户端信任和实际外网可达性仍未知。详见 [证书管理](CERTIFICATE_MANAGEMENT.md)。

## 当前限制

- 桌面入口及接口仍使用 `codex-mobile-link`，保留现有 fnOS 应用注册兼容性。
- 地址发现只针对指定网卡的公网 IPv6，不负责 DDNS、穿透或公网防火墙配置。
- 健康检查使用 Codex Mobile 的 Socket.IO 路径，不适用于任意大模型服务。
- `AUTH_TOKEN` 是共享访问口令，口令复制不等于设备已批准。
- 设备审批仅支持固定版本 Codex Mobile 适配；当前没有宿主通知中心集成或通用服务注册表。
- device/token/repair 的 systemd 模板针对现有服务账号和路径，尚未自动绑定飞牛包安装、卸载生命周期。

## 源码目录与本地检查

- `adapters/fnos/`：应用 manifest、正式图标、生命周期脚本、权限及资源声明、桌面入口、应用后端、设备 helper 与可选证书修复。
- `deploy/`：非秘密部署参数示例及 systemd 本机服务模板。
- `tools/`：源码构建、补丁准备与部署核验工具。
- `docs/`：安装、部署、安全、维护与路线图。
- `tests/`：隔离功能及权限检查。

当前适配器依赖 fnOS 应用网关、Python 3.9+、Linux Unix Socket 及独立部署的 Codex Mobile；可选修复依赖 OpenSSL、systemd、Docker nginx 和管理员自有签发材料。具体依赖、固定上游版本、构建指纹及安装/回退步骤见 [安装指南](INSTALLATION.md)和[部署说明](DEPLOYMENT.md)。源码构建不依赖开发者私有环境；公开预编译 FPK 与自主构建沿用同一业务源码及构建逻辑，公开分发须满足平台政策。v1.1.0 正式源码发行提供源码、部署附件及完整性校验文件；真实升级和新增功能待验收。

开发检查按 [贡献指南](../CONTRIBUTING.md)和 [AGENTS.md](../AGENTS.md) 执行：Python 标准库单元测试可通过 `python -m unittest discover -s tests -v` 执行；已安装 Node.js 时可使用 `python tools/check_source.py` 检查源码。测试不得访问真实 NAS、调用模型 API 或使用真实凭据。纯文档变更不需要运行功能测试。

## 后续适配边界（规划）

1. 宿主适配器：身份验证、桌面入口、通知、服务启停、凭据存储。
2. 服务适配器：连接信息、健康检查、凭据读取、设备申请与授权撤销。
3. 公共管理界面：按适配器能力显示可用操作，不要求所有服务都有设备审批。

这些边界是设计方向，尚未形成稳定 API。


### V1.1 device identity and metadata (instruction 23)

The pinned upstream remains the only authentication/authorization backend.
The Codex Mobile adapter v3 projects coarse browser type and a private
grant-bound note key; AAM HTTP validates the projection, strips the stable
key from all browser responses and coordinates metadata updates. The isolated
`device_notes.py` module owns package-local display metadata only, using
fnOS persistent `TRIM_PKGVAR`; it does not import, read or modify the upstream
auth store. The UI uses only current ref/revision for requests, the same
administrator/CSRF checks and dual write gates. No hardware fingerprinting
or cross-origin identity linking. See [identity investigation](DEVICE_IDENTITY.md).
