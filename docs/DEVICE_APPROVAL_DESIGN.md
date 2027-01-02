# 设备授权审批：P2 后端接入与隔离验证

状态：P0/P1 已完成；P2 已实现**只读设备查询及禁用写操作的接口契约**。批准、拒绝、撤销在隔离测试中已验证真实 CLI 行为，但尚未达到安全开放的条件。无生产部署、无上游补丁、无第二份授权表。P0 原始详细调查保留在 [217af7a@DEVICE_APPROVAL_DESIGN.md](https://github.com/chenzhe-dev/agent-access-manager-sha1/blob/217af7a7d3fc8c74ea2c27825a27b0d472c3b12d/docs/DEVICE_APPROVAL_DESIGN.md)。

## 1. 上游版本与证据边界

用户指定的上游为公开仓库 [Ike-li/codex-mobile](https://github.com/Ike-li/codex-mobile)，版本 0.1.0，目标 Commit a6a8c7fe61b016985848271ea0edb0fc83a80988。实际环境的只读调查由本地执行者完成，本项目不保存或发布生产配置、账号数字 ID、网络地址、进程信息、权限调查记录或原报告。

云端 GitHub API 对指定 ref tree 返回 422、contents 返回 404，无法直接取得完整 checkout。采用公开候选 [032e3420787c284ffe0fa187ff4f79bd28a261e5](https://github.com/Ike-li/codex-mobile/commit/032e3420787c284ffe0fa187ff4f79bd28a261e5) 加载与用户确认的目标版本一致的设备审批核心文件。公开候选文件的 SHA-256：

| 文件 | SHA-256 |
| --- | --- |
| scripts/device.js | e7c679cd6c962d31b9df9dc720c0e5ca667bd8c1e73a400c390cb16c9354f26a |
| src/auth/devices.js | 6f6b0b218fc61a7be6ad681c781930766a960c7924839ddfcb0cb730c95ae2fd |
| src/shared/data-dir.js | cf1571b7b3ed846f0afe238e219fd76e9d98a9de597c7726dea26c59f45c1d7f |

本轮是公开候选核心的实际隔离测试，不能称为完整目标 commit 或真实 NAS 的验收。采用隔离环境现有 Node v24.24.0，候选原 package-lock.json 执行 npm ci --ignore-scripts，仅安装测试依赖，无升级或锁文件修改。

## 2. 产品边界与源码事实

AAM 只图形化已有 Codex Mobile 设备管理功能。优先不改上游、不引入有聊天/文件权限的代理设备、不维护额外授权名单，不实现永久封禁、批量操作、通知中心、独立审计、上游存储重构。上游 [scripts/device.js:50–110](https://github.com/Ike-li/codex-mobile/blob/a6a8c7fe61b016985848271ea0edb0fc83a80988/scripts/device.js#L50-L110) 有 list、approve、deny（拒绝和撤销共用 deny）；[devices.js:163–259](https://github.com/Ike-li/codex-mobile/blob/a6a8c7fe61b016985848271ea0edb0fc83a80988/src/auth/devices.js#L163-L259) 为真实文件后端；信任表兼容旧字符串数组。CLI 文本可含完整标识，读取错误仍可能退出 0，不能原样透传。查询采用真实 getter，不调用 CLI 文本。

[server.js:949–1019](https://github.com/Ike-li/codex-mobile/blob/a6a8c7fe61b016985848271ea0edb0fc83a80988/server.js#L949-L1019) 原生函数处理状态、连接、会话和推送；[1053–1112](https://github.com/Ike-li/codex-mobile/blob/a6a8c7fe61b016985848271ea0edb0fc83a80988/server.js#L1053-L1112) watcher 根据 trust 集合差异对账。真实事件 user:approveDevice / user:denyDevice（3035–3075）、devices:list / devices:revoke（1867–1904）要求 deviceApproved=true，不是 fnOS 管理员专用接口。未发现专用管理 REST/IPC。保持原认证、TLS、来源校验，不使用 loopback 例外。

### P2 隔离观察（真实 CLI 与服务，不是 AAM mock）

| 行为 | 结果 |
| --- | --- |
| list | 读取实际两张表，含原始标识；不能用于前端输出 |
| approve | 真信任表更新，pending 移除，真实 watcher 在正常试验中解锁远程等待 socket，收到 approved |
| 重复 approve | 旧 secretHash 被重置为 null；底层不要求 pending |
| deny pending | 记录移除，但在线等待 socket 在 500ms 观察窗（大于 watcher 100ms debounce）仍连接且未收到 denied；源码控制流解释此缺口 |
| deny trusted | 真实记录删除、远程 socket 收到 denied 并断开，旧会话 cookie 重放被拒，其他等待设备保持连接 |
| 外部撤销本机 socket | 原上游集成测试确认保留 loopback 连接同时撤销其会话；不宣称全连接即时失效 |
| 跨进程竞争 | 确定性注入调度：进程 A 已读取旧信任快照、写临时文件前运行真实 CLI 批准 B；双方成功，但 A 覆盖 B 真实授权，B 的 pending 也消失 |
| pending 保存失败 | 对实际 CLI 注入 pending rename 失败，返回 0、trusted 已写入而 pending 未清除（partial） |

**决策：查询开放，所有三个修改能力关闭。** 单独给 AAM 请求加锁或写前/写后读回只能限制/检测部分情况，不能防止上游 agent、CLI 和其他进程同时写入；陈旧 deny 可能删除刚批准的设备；读回之后也可能被其他进程覆盖。即便用户接受 CLI 等价体验，也不能把已知会误改其他设备的操作开放到网页。本阶段不添加绕过开关。

## 3. P2 实际架构

```text
fnOS HTTPS 网关 → link.sock → server.py（原 package UID）
                              ├ 原地址/复制口令/修复（保持不变）
                              └ /api/device-approval/v1
                                  → /run/codex-mobile-link-device.sock
                                    → device-service.py（nas-codex）
                                      → 固定 Node argv, device-query.mjs
                                        → 实际 devices.js getPendingDevices/getTrustedDevices
                                        → 真实 Codex Mobile data/（只读）
```

- socket/systemd 模板：nas-codex 所有、codex-mobile-link 专用组、0660、Linux SO_PEERCRED 校验真实应用 UID（按账号名解析，不相信客户端身份头）。服务仅 AF_UNIX、NoNewPrivileges、PrivateTmp、ProtectSystem=strict、ProtectHome=read-only，无 ReadWritePaths，当前阶段不能写真实文件。服务和 bridge **必须** 安装在 root 所有且 app/nas-codex 不可替换的 /usr/local/libexec/agent-access-manager/ 及受控父目录；不复用 root repair 或 token 代码目录。
- 固定 executable、工作目录、环境 DATA_DIR；不接收客户端路径、shell、URL、第三方事件或原始设备标识；只调用 getter。Node 子进程超时 3s，应用连接读取超时 5s，helper 请求读取 2s，JSON line 请求最大 4096 bytes，响应最大 256 KiB。一次连接一次请求；当前串行 helper 沿用原服务风格，非总墙钟限时/容量治理，生产压力与恶意本地连接的可用性测试留后续。
- 版本防护：运行前校验实际设备模块、data-dir 和 file-security 三个源文件 SHA-256；路径不得为 symlink/解析不同。若版本改变或 NAS 路径解析出入，返回不可用，不自动兼容。该校验不是对受信服务账号本身被攻陷的防护。文件指纹不代表已加载进程版本。
- 真实列表：在 getter 前、后严格读取既有两个真实文件（必须存在、普通文件、当前 UID 所有、无组/其他权限、不跟随最终 symlink、每文件 <=1MiB、每表 <=256）；检查数组、ID 格式/重复、两表重叠、两次文件内容一致、getter 投影和真实快照一致。任何不符合返回 state_unavailable，不报空列表。在并发时只能提供观测快照，不宣称事务隔离；无法检测内容完全相同的 ABA。
- 展示字段：只输出 helper 进程临时 HMAC key 生成的 64 位十六进制 ref 和 snapshot revision；不持久存储 key，不创建授权数据库。helper 重启会变更 ref/revision，旧页面必须刷新。设备类型从 UA 粗略推断，缺失 unknown；省略完整 IP/UA（可能含设备凭据和不可信文本），不发送原始 deviceToken、secretHash、secret、cookie、CLI stdout。时间缺失 null，毫秒 UTC epoch。
- 真实运行态不通过表文件推断。列表 source=persisted，runtime=unconfirmed；本地 CLI 验证是隔离环境结论，不代表生产运行态。本阶段不执行任何修改，故 persistence/runtime=not_attempted，不虚构 partial 或 confirmed 的写操作结果。未来若开放修改，应有 outcome=success/partial/failed/unknown、persistence=confirmed/failed/unknown 及 runtime=confirmed/unconfirmed/partial/failed 分开呈现，仅在直接证据存在时标明 confirmed。

## 4. P3 预留 HTTP 接口（已实现、未部署）

外部前缀：`/app/codex-mobile-link/api/device-approval/v1`。同样支持网关剥除应用前缀的内部路径。所有请求复用 server.py 唯一管理员身份头检查，JSON、no-store、nosniff、CSP；未登录/非指定管理员 403。

| 请求 | 请求体 | 结果 |
| --- | --- | --- |
| GET /capabilities | 无 | ok, capabilities, runtime；helper/数据异常返回错误，不伪造可用能力 |
| GET /devices | 无 | 两个真实列表及 revision、observedAt、capabilities、source、runtime |
| POST /approve | ref, revision | 对真实 pending 与快照版本做校验；409 state_conflict 或 503 mutation_disabled |
| POST /deny | ref, revision | 同上，只在 pending 范围校验，绝不修改已获批设备 |
| POST /revoke | ref, revision | 只在 authorized 范围校验，409 或 503；无实际删除 |

GET /devices 成功示例（字段值均为示意，真实 ref/revision 为 64 字符小写十六进制）：

```json
{
  "ok": true,
  "revision": "<opaque revision>",
  "pending": [{"ref":"<opaque ref>","deviceType":"android","requestedAt":1700000000000,"approvedAt":null,"lastSeenAt":null}],
  "authorized": [],
  "source": "persisted",
  "runtime": "unconfirmed",
  "observedAt": 1700000000000,
  "capabilities": {"list":true,"approve":false,"deny":false,"revoke":false}
}
```

- 前端能力必须按响应逐项判断，禁止渲染可点击的写按钮；不可用时显示原因，列表加载失败不能清空为「暂无设备」。ref 不当作凭据，不直接展示完整 ref；可显示短引用，完整 ref 仅在 API 数据中。刷新时全量替换列表，成功空数组才表示观测为空。不要以 lastSeenAt 作为在线状态。
- POST 必须精确匹配 root 管理设置 AAM_DEVICE_ADMIN_ORIGIN（无尾斜杠的 HTTPS Origin；IPv6 包含方括号及实际端口），唯一 Origin、唯一 Sec-Fetch-Site=same-origin、唯一 X-AAM-Device-Action:1，唯一 Content-Type: application/json、唯一 Content-Length，拒绝 Transfer-Encoding，最多 1024 bytes。禁止 CORS；不信任请求 Host/转发头推断 Origin；缺设置或头即 403。当前写操作彻底禁用；启用前在真 fnOS 验证网关清洗身份头及会话/CSRF 防护，考虑绑定会话的随机 CSRF token。现有其他功能的请求校验未改。
- 请求体仅两个 64 字符 hex 字段，无未知字段、重复键或命令参数。错误 400 invalid_request、403 身份/CSRF、413 超限、415 类型、409 state_conflict、503 mutation_disabled/state_unavailable/upstream_version_mismatch/helper_unavailable、504 timeout。JSON 错误含 ok:false,error,outcome,persistence,runtime；不转发未知的 helper 内容或 raw stdout。重复修改请求仍返回不执行（不存在需重放的已提交操作），不建立操作日志数据库。
- 未来安全写接口应按真实目标代次校验，不能只靠文件内容 revision；新接口状态变化后旧页面刷新重读，超时查询真实状态，禁止自动重试。当前不会声称任何修改成功，P3 不应增加客户端直接 CLI 或 Socket.IO 调用。

## 5. 未来最小上游改动建议（未实施，需要批准）

目标仍为 CLI 等价图形化，无需新数据库、权限代理设备或全面存储重构。仅在用户认可时提出：
1. 上游在运行进程中提供专用本机窄接口，使用 SO_PEERCRED 且固定动作，调用已有批准/撤销函数；检查目标仍 pending 或 trusted，使用真实申请代次，拒绝 stale 操作。
2. 让所有写者（申请、已有事件、设备 secret、lastSeen、TTY、CLI、拟议 IPC）经过同一写入序列；可让 CLI 修改子命令复用内部 IPC，不能仅在网页 helper 上锁；避免外部 CLI 直接读改写竞争。
3. 让 pending 保存失败显式返回 partial 并可核对恢复，而非返回成功；写前可靠读状态、检查 schema，避免覆盖损坏表。双表跨崩溃一致性可先以最小可靠恢复机制评审，不默认做全存储迁移。
4. 区分 pending-only deny 和 authorized revoke；直接在运行进程通知/断开目标 socket，核验 session、push 及持久化效果。明确 loopback 例外和已启动任务不自动取消。
5. 上游及 AAM 独立补丁/测试先评审，不在 P2 实现；若不接受上游修改则批准/拒绝/撤销仍维持 disabled，保留现有 CLI 人工维护方式及其风险。

## 6. 测试结果与复现

AAM：python -m unittest discover -s tests -v 30/30 PASS（原 13 + 新 17）；python tools/check_source.py 8 个 Python 文件、嵌入 JS PASS；node --check adapters/fnos/device/device-query.mjs、node --check tests/upstream-device-cli.mjs PASS。单测 mock 确认身份、CSRF、固定 argv、超时、IPC 错误、注入、状态冲突/重复、对端 UID 与帧长度、脱敏；不把 mock 作为上游真实授权测试。

真实核心的隔离测试：准备**无配置、无 data 的单独测试 checkout**（绝不能指向生产 NAS；固定候选 commit 的原 lock 安装依赖，Node 24），运行：

```sh
AAM_TEST_UPSTREAM_ROOT=/absolute/path/to/isolated-checkout node --test tests/upstream-device-cli.mjs
```

测试脚本校验五个关键源文件 SHA，临时 data/work、测试专用 ID/secret、mock agent，直接启动实际 server.js 的本地回环随机端口；测试通过可信代理模拟远程认证，未使用真实 Codex CLI/模型或生产配置。5/5 PASS：
1. CLI list/approve/deny/revoke、重复批准重置 secretHash；
2. 真模块 query bridge 脱敏、损坏/缺失/重叠/超限数据拒绝；
3. 确定性跨进程写入丢失（故障复现实验 PASS，非安全行为 PASS）；
4. pending 原子替换失败时 CLI 却报告成功（故障复现 PASS）；
5. 真 CLI watcher 对在线批准、拒绝通知缺口、远程撤销与 session 重放的真实行为。

另对候选原有 test/integration/server-integration.test.mjs 运行选择性测试：denying a device revokes all auth sessions、atomically removing a trusted device externally、external trust removal preserves、pending 设备收不到任何广播。4/4 PASS，真实服务及 mock agent；未运行上游全部测试。CLI 试验未验收生产 push token 和物理设备，未完整实测并行 Node 旧版本、进程崩溃、NAS ACL/可信网关 CSRF、生产负载、真实浏览器。直接固定实际 commit 获取失败是明确边界；核心字节核对支持本次结果，但不代替生产验证。无 NAS 操作。

## 7. 后续部署说明（只供评审，P2 未执行）

在独立测试 NAS 中先验证 root 管理安装逻辑：创建 root:root 0755 的可信目录 /usr/local/libexec/agent-access-manager，检查整个父目录不可被 app/nas-codex 替换；以 root:root 0644 安装 device-service.py 和 device-query.mjs；安装 deploy/systemd/codex-mobile-link-device.{service,socket} 到受控 unit 目录，审核后才 daemon-reload/启用 socket，确认 owner/group/mode、SO_PEERCRED、ProtectHome=read-only 对实际路径生效。不要把 helper 放在可由应用账号修改的 appcenter/server 目录，不授予授权文件写权限。AAM 页面服务更新须另行批准；不要重启 Codex Mobile 或 Node。关闭/移除 helper 不删除 data/ 或配置。

P3 可实现只读设备区域、真实能力和故障/过期提示；在用户决定是否接受最小上游改动之前，不提供可用的修改按钮。只有重新隔离验收批准/拒绝/撤销的持久化、并发与运行态效果，才能开放这些能力。

## P2.1 固定版本最小补丁（历史阶段记录，由 P2.3 后续章节更新）

### 源码身份与交付

实际版本 0.1.0，commit `a6a8c7fe61b016985848271ea0edb0fc83a80988`。
用户提供的只读源码快照及清单经核验：全部 1,064 个文件的 Git blob 与模式一致，重建 Git tree
`2f4f13b9119a1cdfdbcd22d725f973cea67d74ae` 一致。非候选版本替代；没有提交源快照、
配置或运行数据。完整上游不并入 AAM；保留独立 MIT 补丁及许可证，应用、回退、测试见
[补丁说明](../patches/codex-mobile/README.md)。没有创建 fork 或向上游提交 PR。

源码依据：`src/auth/devices.js` 是真实文件存储，`server.js` 中
`approveDeviceAccess` / `revokeDeviceAccess` 决定运行态解锁、会话、推送和连接处理；
`scripts/device.js` 是原 CLI；新增 `src/auth/device-admin.js` 是候选本机通道。

### 候选实现

- 单进程同步校验和写入：Linux gateway 持有数据目录专属 flock；固定系统 Python
  使用继承的文件描述符获取 flock 和 SO_PEERCRED，非 shell、无用户拼接参数。另一个
  已打补丁 gateway 不能拿到同一 writer lock。原 CLI approve/deny 写操作改为先向
  gateway 查询 revision/ref，再调用同一管理通道；旧 CLI、手动改文件、不受控的
  旧进程不能受此锁约束，切换时必须排除这些写入方。CLI 离线写入不再支持，阻断
  静默直写的竞争。现有设备注册、secret 签发、lastSeen 及 native Socket.IO 仍在 gateway 内。
- 在管理通道模式，因旧 native 客户端审批请求没有申请代次，暂拒绝
  `user:approveDevice`、`user:denyDevice`、`devices:revoke` 和 TTY 快捷审批，
  要求使用本机管理通道/CLI。这是评审候选的兼容性限制，不等于实现了原移动审批 UI
  的无损回归。恢复原生审批必须增加代次或 revision 的查询与提交、更新对应客户端并测试。
- 申请代次随机、全量快照含写入 generation，以进程内随机 HMAC 密钥生成 revision
  和设备 ref。重启、任何表变动或 lastSeen/secret 写入使旧 revision 失效；严格区分
  pending-only approve/deny 与 trusted-only revoke。冲突后刷新，不自动重放。全局 revision
  保守，其他设备的写入也可能使请求失效。
- 原始存储先保存 pending 移除，再保存真实 trust；pending 写失败不授权，trust 写失败
  尝试恢复 pending，不报告成功。重复 approve 拒绝已有 trusted 凭据覆盖；secret
  持久化失败回滚内存。两个文件并不是一个事务：进程崩溃、恢复写失败仍可能丢失
  待批申请，需要重新申请及人工核对。没有第二份授权数据库。
- 复用 revokeDeviceAccess 的 denied 事件、会话撤销、推送删除与 socket.disconnect，
  检查在线连接、会话及推送数组；push 持久化失败不得报成功。不会主动终止 agent 任务。
  未验证最终事件送达、旧凭据及磁盘推送回归前，不能将本候选称为可靠的运行态接口。
- 运行中的 gateway 在 `CODEX_DEVICE_ADMIN=1` 时建立私有数据目录下的
  `device-admin.sock`；仅非 root Linux、目录 0700、socket 0600，同 service UID
  校验。保留原 AAM systemd socket/helper 的外层隔离，AAM 不直接访问此 socket。
  固定系统 Python 和 Node 私有 fd 访问需要在目标 Node/Linux 环境核验。
  当前不是安全部署脚本：代码及父目录需 root 管理不可替换，data 目录单独可写，
  锁文件不能被非受信任方删除/替换，旧版本及其他写入路径必须停止。管理接口
  bind 失败时正常 gateway 可继续运行但管理不可用；此启动策略需要评审。
  同服务账号是受信任边界，并不防御已控制该账号的攻击者。

### 专用协议（候选，不是已验收 API）

AF_UNIX stream，UTF-8 单行 JSON（4 KiB 请求、256 KiB 响应），每连接一个请求；
连接超时、并发数有上限。不接受命令、路径、URL、任意事件。普通列表返回
`ok, revision, pending, authorized, source, runtime, observedAt, capabilities`，
设备条目只有 `ref, deviceType, requestedAt, approvedAt, lastSeenAt`。
同 UID CLI 专用 `{"action":"list","cli":true}` 另外含真实设备标识，只供本机 CLI
匹配旧用户命令，绝不由 AAM 转发或返回网页。普通 `{"action":"list"}` 不含原始凭据。
写协议为 `{"action":"approve|deny|revoke","ref":"64位hex","revision":"64位hex"}`。
目标状态不存在或 revision 失效：`state_conflict`、未尝试；数据损坏/不可读：
`state_unavailable`，不是空表。候选成功结构 `ok:true,outcome:success,persistence:confirmed,runtime:confirmed`
仅在同步真实存储后验和运行态检查通过返回；异常保守为 `operation_failed,partial,unknown,unknown`，
不能解释为未执行或自动重试。掉线/超时必须刷新真实状态。尚需进一步细分已知持久化
成功但运行态未确认等结果，以及验证异步通知送达、异常后的防重放。

AAM 原 HTTP endpoint、管理员认证/CSRF 及缓存防护保持不变。helper 新增可选
`AAM_DEVICE_ADMIN_REVIEW_QUERY=1` 只读适配：检查 socket 类型、模式、owner 及对端 UID，
只发送 list，严格校验字段，不回传隐私字段，强制 capabilities 写操作全 false。
默认仍走 P2 原固定版本只读查询；补丁改变文件哈希，不能用 P2 查询脚本假装其
兼容新版本。无真实 IPC 验收前不修改 AAM server.py 的写开放门禁，不新增生产 unit。

### 实测与开放门禁

| 测试 | 实际结果 |
|---|---|
| 固定源码树、补丁 apply/check/reverse check | 通过 |
| 上游设备模块及 CLI 原单元测试 | 42/42 通过 |
| 上游原 server integration（默认未启用管理通道） | 106/106 通过 |
| AAM 原回归与新增 review query 脱敏/peer 拒绝测试（mock IPC） | 31/31 通过 |
| 新增真实存储测试（实际文件、跨进程 flock、重复批准、pending 写失败） | 1/1 通过；确认旧 secretHash 不覆盖、pending 保存失败不授权、第二个 writer 无法取得锁、缺表查询失败 |
| 新增真实 gateway + Unix Socket 管理测试 | 阻断：AF_UNIX bind/connect EPERM；真实 gateway 注册成功，但第一个管理查询未执行 |

云端限制独立复现：Python AF_UNIX socket 在临时目录及工作目录 bind 均返回 EPERM。
没有把 mock 当成真实接口验证。在线批准/拒绝通知、三种管理写操作、真实不同 UID、
旧设备凭据失效、并发 CLI/管理通道、多设备审批、持久化与运行态故障、
超时以及生产代码路径/systemd 约束仍需在非生产 Linux 环境复测。
**三个写操作 approve、deny、revoke 的安全开放条件均不满足，AAM 全部禁用。**
下一轮先补齐真实 Socket 测试（含两个非 root UID、旧凭据、推送落盘故障、
并行多设备及 daemon 异常），评审 native 管理兼容性和可信代码安装方案；
通过后再实现写结果映射/HTTP 开放门禁、真实 fnOS 管理身份和 CSRF 验收。
不得部署候选补丁或生产重启，不合并 main。

## P2.3 上游完善与 AAM 正式后端（待实际通道复验）

P2.2 经本地隔离环境阶段评审：基于 AAM `5b2a2bdc17764d179ede6b80da47d7a32512eb56`
及 P2.1 补丁，实际 Unix Socket、两层 UID、五项设备操作、在线通知、旧专属凭据/会话、
双设备并发、CLI 竞争、systemd 继承 Socket 等通过；原生写入口和 TTY 停用、推送
落盘故障残留、双文件崩溃/恢复失败为遗留问题。以上为本地报告的历史结果，
不是 P2.3 新补丁的实测结论。未将本地报告中的环境细节、配置或数据提交。

### 变更设计

固定上游仍为 0.1.0 / `a6a8c7fe61b016985848271ea0edb0fc83a80988`，
已验证源 tree 不变；用替换补丁而非整个上游源码维护。
管理协议升级为 `aam-device-admin/2`，保留原 global revision。
`src/auth/device-admin.js` 的固定操作协议独立于 Unix transport，由管理 Socket
和已有原生 Web Socket.IO 共用，最终校验在真实单 writer 进程内完成。
原生 pending 列表/已授权列表携带 revision 和 opaque ref，修改请求必须使用该
快照；服务端拒绝无 revision/ref 的旧客户端。Web 页面传回对应行的 ref/revision
并反馈失败；默认（未启用管理模式）兼容原 CLI 之外的上游原生事件。
TTY 管理模式仍禁用：回车、deny 无法绑定用户看到的申请代次；最小后续方案是
显式展示目标及 revision 并输入确认，不弱化检查。CLI 写仍依赖运行中管理接口。

推送绑定真实 trusted 授权代次（新批准使用随机生成值），不依赖独立授权库。
旧授权记录保持可读，旧订阅仅匹配旧授权；新授权绝不复用旧代次的订阅。
管理模式中推送仅限真实 trusted 设备（默认模式原有 loopback 使用进程代次）。
撤销后先移除内存订阅并校验当前授权，持久化失败保留 dirty，2 秒周期、启动以及
列表/投递时对账；启动时通过实际信任记录和授权代次筛除残留，读表异常时暂停
投递和清理，避免覆盖未知文件；再次批准也不能复活旧代次订阅。
DNS 等待后开始 HTTPS 前再次检查当前授权与订阅实例，已发出/已在途消息不可召回。
结果分开描述真实授权持久化、runtime（连接/会话服务端检查）、push 清理，部分
成功时不回滚授权、不自动重试。全局 push 清理状态可通过查询观察。
两份授权文件仍非事务：pending 删除优先，失败不授权；trust 失败后尝试恢复
pending 并重新读取真实状态。进程崩溃和恢复失败可丢失待批申请，但不补写或恢复
旧授权；用户须正常重新申请。未覆盖断电、文件系统损坏或管理员离线手改文件的所有情形。

AAM `adapters/fnos/device/device-service.py` 集中固定版本、双模式、协议、脱敏及
实际调用；原版 P2 固定文件哈希查询保留；patched 模式验证新补丁代码哈希、协议、
私有目录和 socket 权限及真实对端 UID，失败无降级。管理写编排先获取真实状态、
校验 target/revision，再转发一次；最终上游原子检查并操作。HTTP gateway
只处理通用 DTO、原管理员认证、Origin/CSRF、参数校验、超时、结果映射和 no-store。
部分结果保留维度；通信丢失/无效响应在请求送出后保守为 unknown，不自动重试。
完整前端契约见 [DEVICE_APPROVAL_API.md](DEVICE_APPROVAL_API.md)。

默认 legacy / 写 flag 0；隔离测试显式 patched 模式，helper 和 HTTP gateway
同时设置 AAM_DEVICE_ADMIN_TEST_WRITES=1 才可能转发。生产写开放未获授权，
正式验收及实际可信 code path/权限核验前不得配置此测试 flag。
本阶段没有安装 unit、修改生产 NAS、升级依赖或开发最终 AAM 页面。

### P2.3 实测结果及下一步

| 检查 | 本轮实际测试 |
|---|---|
| 固定 tree、替换补丁正向 check/apply、反向 check/apply | 通过；helper 新文件哈希与目标补丁一致 |
| 上游完整 `npm test` | 1401/1401 通过（含原 1400 项及新增 DNS 后撤销防投递测试，无失败/跳过） |
| AAM `python -m unittest discover -s tests` | 35/35 通过（原 31 + 新 4，mock IPC 验证门禁、版本不匹配、partial/unknown、脱敏及不重试） |
| AAM `python tools/check_source.py` | 通过，含新增集成 JS 语法检查 |
| 原固定未打补丁上游 `upstream-device-cli.mjs` 的 real query bridge 测试 | 1/1 通过（真实文件及原查询适配，未执行历史漏洞演示） |
| `upstream-device-recovery.mjs` | 3/3 通过：真实文件进程 SIGKILL、信任写及 pending 恢复双失败、真实 native Socket.IO 审批/revoke、旧专属凭据和会话失效、推送保存失败/重试及重启新代次剔除旧记录 |
| `upstream-device-admin.mjs` | 1/2；实际存储及 writer lock 通过，真实 IPC 用例在首次管理查询时 AF_UNIX EPERM 阻断（失败，未跳过，也未标记通过） |

云端真实 native gateway 测试在 loopback TCP / Socket.IO 完成，不是 AF_UNIX 管理接口
连通验证；真实推送网络投递未测试（用真实文件和 DNS/HTTPS 夹具验证发送前的阻断）。
P2.2 附加断言（设备专属凭据、旧 cookie、双设备并发、实际 adapter gate、推送故障等）
已整理进正式测试；不同 UID 及 socket activation 需本地重测。未执行原生浏览器
点按/E2E、TTY PTY 的本轮复验、真实 fnOS 端到端 HTTP 写操作。

本地 Codex 在非生产隔离环境需：
1. 核验新补丁 SHA256、固定 tree、实际运行 Node/Python、文件所有权、root 管理代码
   路径；执行说明内两个正式脚本及全量回归。
2. 真实 AF_UNIX 连通、两层 UID（不同真实账号）、socket activation、CLI/管理
   并发、真实 helper 的五项操作和双层 gate 默认/显式切换；验证异常与超时不重试。
3. 实际 fnOS 网关登录、身份头清洗、Origin/CSRF、HTTP 请求及返回结果（包含 partial/unknown）；
   仅在隔离实例使用测试 flag，检查无 root 审批、无公网端口或真实凭据泄漏。
4. 原生浏览器点按/缓存旧客户端、TTY 提示、推送故障/重启恢复及授权重新申请，
   实际服务账号权限与应用/回退过程；未发出的推送不能送往旧授权，已在途消息无法召回。

**批准、拒绝、撤销的生产门禁仍关闭。** 后端候选已具备完整转发和结果处理，
但 P2.3 实际 Unix Socket 以及正式 fnOS 部署条件尚未通过；不得在 P3 或生产部署
前将其宣传为已安全开放。等待技术评审及本地复测指令。

## P3：设备授权管理界面

开发基线为 ad063ad0a0e866a8e2f66e3e36248e7b288cb4c7，
P2.3 脱敏验收摘要见 [报告](reports/P2_3_LOCAL_ACCEPTANCE_REPORT.md)。
本阶段新增现有复制地址/口令页面中的独立设备管理区，复用原设计语言。
静态模块由管理员校验后的 AAM HTTP 路由固定白名单提供。

- `device-ui/api.mjs`：同源固定合同、能力交集、字段白名单、超时、结果映射。
- `device-ui/model.mjs`：快照及串行状态、预提交 GET、冲突、确认、后续 GET；无重试写。
- `device-ui/view.mjs`：列表、统计、只读及错误/结果；使用 textContent。
- `device-ui/controller.mjs`：事件、确认对话框及可见性/定时刷新。
- 上游补丁仅改等待页提示及其固定文件哈希；不恢复受管理模式 TTY 快捷审批。
- 不更改后端真实授权机制、双层门禁、原生 Web 或 CLI 业务逻辑。

### 可重复测试

在 AAM 根目录运行：
```sh
python -m unittest discover -s tests
python tools/check_source.py
node --test tests/device-ui.test.mjs
AAM_TEST_UPSTREAM_ROOT=/path/to/patched-source node --test tests/device-ui-upstream.test.mjs
AAM_TEST_UPSTREAM_ROOT=/path/to/patched-source node --test tests/upstream-device-admin.mjs tests/upstream-device-recovery.mjs
AAM_TEST_UPSTREAM_ROOT=/path/to/patched-source AAM_UI_SCREENSHOT_DIR=/tmp/aam-ui-demo node tests/device-ui-browser.mjs
```

浏览器测试使用固定合成 HTTP 响应和实际页面/模块，不代表真实授权或 fnOS 网关验收。
须安装与上游 Playwright 匹配的 Chromium；亦可通过 AAM_BROWSER_EXECUTABLE
指定已有兼容浏览器。截图只含合成数据。上游需另运行 npm test。

### P4 本地验收清单（尚未批准生产开放）

- 真实 fnOS 网关管理员身份头清洗、重新注入、会话过期、非管理员及伪造身份隔离。
- 真实 HTTPS iframe Origin、跨站请求、CSRF、Cookie/会话行为。
- 真实 Unix Socket、两层门禁四种组合、旧版只读，核验固定补丁版本及可信安装路径。
- 实际界面桌面/窄窗口、列表、三个写操作、重复点击、冲突、partial/unknown、
  超时、服务异常恢复及原有地址/口令/健康检查/证书修复。
- 原生 Web 审批、CLI 写通道、TTY 禁用及等待提示；旧 PWA Service Worker
  缓存自然更新时序（不关闭 SW 验收），旧页面不应绕过 revision。
- 上游故障恢复、权限/会话及推送订阅撤销验证，安装回退及写门禁默认关闭。
- 生产开启必须单独批准；P3 不部署、不合并 main。

### P3 云端测试记录

- AAM Python 单元测试 36/36、前端 API/状态单元测试 9/9、固定上游等待页
  断言 1/1、源码检查通过；上游完整 npm test 1401/1401。
- 固定树补丁应用与反向回退通过。真实上游恢复/原生接口 3/3 通过，
  管理接口 1/2；另一项 AF_UNIX bind/connect EPERM，需本地复测。
- 浏览器脚本未执行到页面断言：Chromium 可执行文件不可用；远端浏览器
  不能连接隔离环境的 loopback。未取得真实截图，也未验证窗口布局。
  P4 需运行浏览器脚本生成合成数据截图，再在真实 fnOS 中复验。
- P3 当前为开发交接候选，未完成全部验收项；默认双写门禁关闭。

### P3 浏览器补充复测入口

新增独立 GitHub Actions 浏览器任务 `device-ui-browser`，使用与固定上游一致的
Playwright 1.61.1，在 runner 临时目录安装测试依赖及 Chromium，不升级项目或 NAS 依赖。
执行同一合成 HTTP fixture，归档 1024px、360px 的截图（仅合成设备数据）。
本地云端再次启动浏览器失败，官方浏览器下载也返回 HTTP 403。
CI 必须以实际运行结果及截图产物为准；未取得产物前不视为截图交付完成，
即使通过也不代表 P4 真实 fnOS/网关或授权链路验收。

### P3 补充浏览器验证结果（2026-12-24）

- 测试提交：`947f9d351f83e23d5758ba95ba734891a315fd04`。
- [GitHub Actions #11](https://github.com/chenzhe-dev/agent-access-manager-sha1/actions/runs/51529421985)：
  offline-checks 与 device-ui-browser 均成功。
- 浏览器任务实际执行日志：list, actions, modes, feedback, recovery, 1024/360px layout passed。
- [桌面截图（1024×819）](reports/p3-screenshots/devices-1024.png)；
  [窄窗口截图（360×889）](reports/p3-screenshots/devices-360.png)。
  两张截图均为真实 Chromium 渲染、合成 HTTP 数据，已核验并归档。
- CI 原始产物 ZIP SHA-256：`5f2ebb29c727ed13346650d58a6dbcd353d9517bece8abbbd5212d00cea46773`。
- 此结果补齐 P3 浏览器/布局测试与截图交付，不替代真实 AF_UNIX、fnOS 网关、
  HTTPS iframe Origin、PWA 缓存自然更新或生产验收；生产写门禁保持关闭。

## P4.2 installation delivery

P4.1 real fnOS gateway/core device checks passed on the preceding base. P4.2 adds a reproducible staging/FPK pipeline, executable callbacks, root-managed helper path preflight and source-only patch preparation. No auth schema or upstream patch change. The packaged launcher forces write gate 0. Local installation, signed FPK and full upgrade/rollback remain pending; see [P4.2 checklist](P4_2_ACCEPTANCE.md).


## V1.1 指令 23

保持唯一上游授权数据和原双层写门禁。受管补丁 v3 对同一待审批 ID 的重连
保留原申请代次，客户端通过现有会话端点重新获取有效设备会话；首次批准后
仅允许首次签发专属凭据，避免自动覆盖已签发凭据。备注为 AAM 独立展示数据，
与授权代次绑定且不影响任何上游认证判断。调查依据、限制及用户验收见
[DEVICE_IDENTITY.md](DEVICE_IDENTITY.md)，接口见 [DEVICE_APPROVAL_API.md](DEVICE_APPROVAL_API.md)。
