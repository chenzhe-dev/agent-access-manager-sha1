# AgentAccessManager P4.2 本地验收报告（脱敏归档）

历史验收原始基线；非 P4.2.1 复验。已移除实际连接方法、临时路径及运行进程标识。

## 1. 结论与验收基线

**P4.2 未通过正式 FPK 安装验收，P4.3 正式部署门禁保持关闭。** 当前提交的正式打包器会在 fnpack 生成 FPK 后因缺少 `NOTICE` 而失败，且未提供可安全安装于同一生产 NAS 的隔离应用标识及运行路径参数。后端实际隔离测试及提取载荷回调测试通过，但应用中心生命周期和真实网关界面尚未完成本版本验收。

| 事项 | 实际值 |
|---|---|
| 仓库 | https://github.com/chenzhe-dev/agent-access-manager-sha1.git |
| 分支 | `feature/device-approval` |
| P4.1 已验收 | `7baf6591aa239bbf7fe39aba2150ad0b5f351193` |
| P4.2 实际验收及云端交付 | `50a4095e4bb8a0239dc8edc8576efc9103c561de` |
| 原始上游 | `a6a8c7fe61b016985848271ea0edb0fc83a80988` |
| 上游 Git Tree | `2f4f13b9119a1cdfdbcd22d725f973cea67d74ae` |
| 上游源码快照 SHA-256 | `19d0360e4e2284778088d1c15f3ceb1af998b6830f09c3e904c3f589376f22a6` |
| P4.2 补丁 SHA-256 | `63f806a2e071494db6dc5bfa471a72f9f05e67325afeaae154dbec0bdef9eb52` |

核对云端开发交付报告（38 个变更文件，CI #13）及本地清洁 Git checkout，将精确提交的 Git bundle 传至 NAS 并复核 HEAD。阅读 AGENTS.md、路线图、设备审批设计/API、安装升级及回退说明、上游补丁说明和 P4.1 报告。未改动业务源码或仓库分支。

## 2. 实机环境与构建工具

- 通过经批准的隔离会话完成测试。使用 NAS 实机 Linux、独立 `/tmp/[isolated-test-directory]` 目录及临时账号权限上下文。上游使用 nobody UID 65534，AAM 链路使用现有包 UID 的独立进程，所有授权记录、口令、Socket 均为测试数据。
- Python 3.11.2、Node.js 24.24.0、systemd 252、fnpack 1.3.3。npm ci 在隔离上游目录以非 root 身份成功运行。
- fnpack `/usr/local/bin/fnpack` 解析至 `/usr/trim/bin/fnpack`，属于 NAS 厂商系统包 trim，安装文件通过 dpkg 本地 MD5 清单校验。实测 SHA-256 `1464d6aa9b995ebecb263c5ec60f0f4a7cbf45e0ce887836755fd65abd647d1e`；未取得独立厂商发布的 SHA-256。
- 原始源码使用 P2.1 Git archive 及原始 Tree 重新校验，临时 Git 重建提交仅用于树级验证。`prepare_upstream.py --allow-verified-tree` 两次通过，包含补丁正反应用检查及重复准备一致性，原始源码目录保持清洁。

## 3. 正式构建、产物和复现证据

### 3.1 构建测试结果

| 项目 | 结果 |
|---|---|
| 原始 Git HEAD / 补丁 SHA / Tree | 通过 |
| 正式 stage-only 两次构建 | 通过，逐文件内容一致 |
| manifest、应用显示名称、版本 | 静态确认 `codex-mobile-link`、`复制 Codex 登录地址`、`0.1.0`、x86 |
| 图标 | 根 ICON.PNG、ICON_256.PNG 和 UI 图标齐全；应用中心显示未验证 |
| 九项 cmd 回调执行位 | Git 100755、构建载荷 0755，全部通过 |
| 应用权限声明 | `run-as: package`、`allUsers:false`，网关 `/app/codex-mobile-link`、相对 Socket `link.sock` |
| 正式 unsigned-test 完整构建 | **失败，fnpack 成功打包后完整性检查报 KeyError: NOTICE** |
| 签名 | 未配置开发者证书及 Key，正式签名/签名安装限制未验证 |
| 归档重复生成 | 两次均缺根 NOTICE，哈希不同；staging 可复现，FPK 字节级复现未达成 |

复现命令在精确干净 checkout 和 NAS 自带 fnpack 下执行：

```sh
python3 tools/build_fpk.py --stage-only --output /tmp/unique-stage
python3 tools/build_fpk.py --unsigned-test --fnpack-sha256 1464d6aa9b995ebecb263c5ec60f0f4a7cbf45e0ce887836755fd65abd647d1e --output /tmp/unique-fpk
```

实际输出及 traceback 在 `P4_2_DIAGNOSTICS/formal-build-failure.log`。`tools/build_fpk.py` 51–53 行将 LICENSE/NOTICE 放置在根目录，97 行尝试读取 FPK 根归档的 NOTICE；fnpack 实际仅纳入根 LICENSE，导致失败。正式命令在复制出候选包之前退出。为了保留证据，在两份未经修改的正式 stage-only 输出上分别执行厂商 `fnpack build --nosign`，用原构建器的 `verify_fpk` 再验证，两次均复现。同样未修改原始 FPK 的任何内容。第二包 SHA-256 为 `081d4d01fd7f734cbcd9a7e65474cad568d605f89425585db92c63e47146576f`（23876 字节）。

### 3.2 已保留诊断产物

- 文件 `P4_2_DIAGNOSTICS/codex-mobile-link-0.1.0-50a4095e4bb8-UNSIGNED-FAILED-VALIDATION.fpk`，23872 字节。
- 实机生成及本地下载后计算的 SHA-256 一致：`2a63cf5b25516ba0fdee5e0a1ed4e06c3f6ae71ee561df4022eb7bc5c02c2c3f`。
- 配套 `SHA256SUMS`、`staging-build-info.json` 与 `formal-build-failure.log`。
- **用途仅限构建缺陷诊断。** 当前没有通过完整性验证的正式发布候选 FPK。

## 4. 安装生命周期验收

### 4.1 隔离安装阻断

`tools/build_fpk.py` 15、40–47、102–111 行固定生产包 ID、桌面入口名、gatewayPrefix 和权限，仅有版本覆盖参数。`adapters/fnos/server/launch.py` 使用固定设置路径，HTTP、device-service 及正式 systemd 配置仍绑定生产 helper 路径和账号。安装说明明确禁止在生产 NAS 安装同名包。当前无正式隔离构建参数，因此未对应用中心提交同名 FPK，也没有手工修改包标识。此前 P4.1 临时 scaffold 安装通过的经验不能作为本提交正式安装的证明。

### 4.2 实际原始载荷测试（补充，不含应用中心）

直接提取未改动的诊断 FPK 载荷和回调至独立目录，用瞬态 systemd 非 root 进程执行原版脚本，启用 NoNewPrivileges、ProtectSystem=strict、ProtectHome、RestrictAddressFamilies=AF_UNIX，并屏蔽生产 Socket 和上游家目录。结果：

| 场景 | 结果 |
|---|---|
| install_init / install_callback 前置检查、载荷核验 | 通过 |
| 启动、status、停止、重复启动 PID 保持 | 通过 |
| 0600 Socket、本地缺管理员头 403、带测试管理员头 200 | 通过（直接 Socket，身份头来自夹具） |
| 环境注入测试写开关 1 | 原版 launch 强制实际子进程状态 0，通过 |
| kill -KILL 后重新启动 | 通过，显式 start 清理陈旧 Socket，获得新 PID |
| Socket 路径被普通文件占用 | 安全拒绝且保留文件，通过 |
| 载荷缺失 | install_callback 拒绝，通过 |
| 包 var 不可写 | start 拒绝且无 Socket 残留，通过 |
| 真实应用中心全新安装、图标版本显示、管理员会话、依赖缺失显示 | 未验证，正式 FPK 及隔离参数阻断 |
| 应用中心启停/升级/卸载、systemd 正式外部 helper 安装 | 未验证 |
| 上游补丁实际应用与回退能力 | 在临时源码树通过；正式安装脚本、错误版本及部署中途失败恢复未完成 |
| 正式原位升级、授权及配置迁移、写门禁保留 | 未验证 |
| 安装/升级中途失败、依赖版本不匹配、正式服务崩溃恢复 | 未验证；上述原始回调故障用例只覆盖局部 |
| FPK 实际版本回退、备份恢复、卸载及用户数据保留 | 未验证 |

## 5. 正式测试及实际后端功能回归

| 测试 | NAS 实测 |
|---|---|
| tests/upstream-device-admin.mjs | 2/2 |
| tests/upstream-device-recovery.mjs | 3/3 |
| 上游 npm test | 1401/1401 |
| AAM unittest | 45/45 |
| UI model | 9/9 |
| UI upstream | 1/1 |
| tools/check_source.py | 13 个 Python / JS 检查通过 |

当前提交在 NAS 上复用了隔离端到端调用链，使用真实 HTTP over AF_UNIX、实际 helper 瞬态服务、实际 Codex Mobile 实例以及独立授权/推送数据。测试夹具仅将路径重定向到隔离数据及 helper，HTTP 身份头由夹具提供，不涉及生产服务或 fnOS 注册网关。

| 设备操作或异常 | 结果 |
|---|---|
| 查询待批与已授权 | 实际测试 4 待批、1 已授权，读取一致 |
| 批准、拒绝、撤销 | 各自真实返回 HTTP 200 success，检查授权记录和列表变化 |
| 重复批准/陈旧 revision | 409 failed/state_conflict，状态不重复修改 |
| 缺 revision / ref | 400 failed/invalid_request |
| 推送持久化故障、自动清理 | revoke 返回 503 partial，持久化/runtime confirmed、push pending；解除故障后实际旧订阅清理 |
| pending 持久化失败 | approve 503 partial、persistence unknown，测试授权状态未被破坏 |
| 暂停 helper | HTTP 504 unknown/timeout，隔离授权数据未新增 |
| helper 处理中退出 | HTTP 503 unknown/helper_unavailable，数据保持一致 |
| 未修改上游只读模式 | 真实 legacy 列表可查询，写返回 503 mutation_disabled |
| CLI/原生 Web/会话与授权代次清理 | 现行上游正式测试和恢复套件通过；实际浏览器点按及连接重建本轮未独立复验 |
| IPv6 展示及复制、口令显示复制、HTTPS/WSS | 本次正式 FPK UI 未安装，实际交互未验证 |
| 隔离 nginx 容器重载、完整证书修复及失败回滚 | 未验证 |

## 6. 安全验收与真实网关边界

- 内层状态目录 0700、Socket 0600，实际同 UID 连接成功。不同 UID 在文件权限层被拒绝，测试临时放宽该独立 Socket 权限后，内层 SO_PEERCRED 仍拒绝。权限随后恢复。
- 外层 helper Socket 0660，独立 `daemon` UID 被拒绝，在放宽该隔离 Socket 权限的测试中仍被 peer UID 检查拒绝，随后恢复权限。
- 双层写门禁实测组合 HTTP/helper 0/0、1/0、0/1 的 approve/deny/revoke 全部 HTTP 503 not_executed/mutation_disabled，无授权状态变化。仅隔离 1/1 组合允许满足安全条件的操作。
- HTTP 层测试头缺失、错误 Origin、跨站 Sec-Fetch-Site、非管理员、错误动作头均拒绝 403，不支持的 Content-Type 拒绝 415。此项验证应用 HTTP 层，真实网关清洗/重注入、重复头、真实 HTTPS iframe 的身份保证需在正式隔离包上复验。
- 原始提取载荷确认默认普通包身份及只读门禁；正式 helper 安装后的 root 所有者/父目录不可替换性、配置权限、systemd 单元完整性仍需实机安装后核查。当前没有生产写门禁开启权限。

## 7. 界面截图与 P4.1 遗留检查

本次因正式隔离 FPK 未获安装，未生成冒充实际应用中心或本版本管理界面的截图。P4.1 实际网关截图及历史测试证据仍在 `P4_1_LOCAL_ACCEPTANCE_REPORT.md`、`p41-real-gateway-1024.png`、`p41-real-gateway-360.png`。本版本的真实 iframe/移动 PWA 项目仍待复验。

| 遗留项目 | 状态 |
|---|---|
| 真实 iframe unknown/timeout 文案 | 未验证；本版本实际后端 504/503 unknown 结果已验证 |
| 网络异常禁止自动重试 | 后端独立故障测试无重复状态修改；真实浏览器请求计数未复验 |
| 登录会话失效 | P4.1 补充复验确认暴露的单一测试会话已被实际网关服务端拒绝，页面和管理路由返回 invalid token，以新会话阳性对照通过。未重置密码或注销无关会话。P4.2 未注册测试应用，新的失效场景未复验 |
| 移动 PWA 离线、重启、缓存更新 | 未验证 |
| IPv6 发现及完整证书修复链路 | 未验证 |
| 设备信息可识别性 | UI model 与 upstream 测试通过；真实设备身份辨识与显示未复验 |
| 身份凭据过滤 | 复用本地 SSH 输出 redaction（Cookie、Set-Cookie、Authorization、设备秘密、密码字段）；未创建本轮浏览器登录，未进行浏览器异常场景复验 |
| 此前 Cookie 暴露服务端失效证据 | P4.1 报告已记录原始会话及账号范围、服务端拒绝、阳性对照、合成脱敏测试和清理；本报告不复制凭据 |

## 8. 缺陷与云端修复复验清单

阻断项 A：`tools/build_fpk.py` 正式构建器稳定复现 NOTICE 丢失和 KeyError。应让 LICENSE/NOTICE 等许可证及原始版权声明进入 fnpack 实际保留的归档路径，更新 staging 指纹与正式 verifier，归档缺项返回明确错误，增加真实 fnpack 1.3.3 的完整构建回归。保留许可文件，不绕过完整性检查。另确认签名后归档的合法验证方式和可复现内容标准。

阻断项 B：增加正式、可审计的隔离构建/安装参数，覆盖应用 ID、桌面入口、gatewayPrefix、Socket、服务单元名称、包账号、受信任代码根、配置与数据根及 helper 路径，同时确保隔离参数禁止指向生产资源且默认只读。生产值继续严格校验。参考 `tools/build_fpk.py` 15、40–47、102–111 行，`adapters/fnos/server/launch.py`，`adapters/fnos/server/server.py`，`adapters/fnos/device/device-service.py` 及正式 systemd 配置和安装说明。修复后交付精确 Commit、构建命令和隔离参数，并在 CI 覆盖正式构建 + 隔离身份。

待办 C：确定开发者签名证书配置流程、授权和验签来源，真实 NAS 上验证签名/未签名安装政策。本次证书未配置。

## 9. 清理与生产状态

- 原始诊断产物及校验资料已下载到本地。NAS 隔离路径、两个 `/run` 测试路径已删除，临时 systemd unit 列表无 `aam-p42-*` 残留，测试目录无对应工作目录进程。没有注册临时 fnOS 应用、创建测试浏览器账号或部署生产 systemd unit。
- 验收前后 `codex-mobile.service` 为 active，进程标识及启动时间一致（具体值脱敏）；生产 `codex-mobile-link` 为 running，旧 P4.1 测试 app 为 noinstall。
- 所有写操作仅在隔离授权及推送文件内完成。未执行生产配置、权限、凭据、授权记录变更或生产重启，未安装生产同名包。为保护隐私未读取或比较真实授权文件内容，故生产证据为操作隔离及服务状态复核。

## 10. P4.3 正式部署建议及操作方案

**暂不批准进入 P4.3。** 云端修复两个阻断项后，按新固定提交重新运行正式 FPK 构建并验签，随后在真实网关完成独立安装、启停、故障恢复、原位升级、补丁回退和卸载，再完成第 5–7 节未验证的功能与安全项目，保留真实截图、产物及 SHA-256。完成 P4.2 评审并得到用户单独批准后，P4.3 才可制定生产备份（现有包、配置、上游源码、授权数据及 unit）、验证回退、维护窗口和部署后的只读健康检查方案。生产写开关继续关闭，等待独立授权。

本次到此停止，等待产品及技术评审。
