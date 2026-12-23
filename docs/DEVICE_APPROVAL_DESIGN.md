# 设备授权审批：阶段 1 技术调查与设计

日期：2026-12-23（北京时间）  
AAM 基线：`main@1f184a6c1d604bff21bd5606b454f8ca0e2ffea3`  
任务分支：`feature/device-approval`  
状态：设计评审稿；无功能实现、无 NAS 操作、无生产授权变更。

## 1. 结论与证据等级

- **AAM 已证实**：仓库只负责 fnOS 宿主管理、地址探测、共享口令读取和可选修复。不存在设备状态管理后端。已有管理员网关和独立 Unix socket 边界可以复用。
- **上游候选已证实（固定源码）**：最吻合的是 [Ike-li/codex-mobile](https://github.com/Ike-li/codex-mobile)，查阅提交 [032e3420787c284ffe0fa187ff4f79bd28a261e5](https://github.com/Ike-li/codex-mobile/commit/032e3420787c284ffe0fa187ff4f79bd28a261e5)（2026-10-16 UTC，package.json 声明 0.1.0，MIT）。其配置名、共享 AUTH_TOKEN、CODEX_ALLOWED_ORIGINS、Socket.IO 握手及许可证均与 AAM 文档匹配。GitHub 代码搜索两个配置键同时出现的结果也指向该仓库。这是强候选，不是已部署版本的证明；包版本 0.1.0 不能唯一标识 commit。
- **NAS 待确认**：AAM 未记录上游 URL/ref、安装包哈希、实际 ExecStart、状态目录或本地补丁；本阶段没有 NAS 访问，因此不能断言生产环境使用该 commit、其设备专属凭证/撤销/监视器功能。确认生产身份与源码后重新比对以下结论，禁止按候选实现直接上线。
- **建议**：以实际 Codex Mobile 服务进程的真实授权表和授权函数为唯一事实源。优先提议上游添加窄权限本地管理 IPC；若实际版本已有满足并发、身份和失效验证的专用接口，则复用。不能以共享口令换得一个普通聊天设备后将其特权代理视为 fnOS 管理员，也不能使用 loopback 特例规避审批。CLI 可以辅助隔离验证，但不是可靠的完整程序化管理接口。
- **阶段边界**：AAM 本地框架、接口契约和测试设计可先审阅；五项真实管理能力均须通过版本/功能验证门槛，再开放。未验证时明确显示「设备审批不可用」，不能呈现空列表冒充查询成功。

## 2. AAM 当前实现

以下路径均为上述 AAM 固定提交，可从 [源码树](https://github.com/chenzhe-dev/agent-access-manager-sha1/tree/1f184a6c1d604bff21bd5606b454f8ca0e2ffea3) 查阅。

| 证据 | 已有功能 / 复用边界 |
| --- | --- |
| README.md、docs/ARCHITECTURE.md、docs/ROADMAP.md、docs/DEPLOYMENT.md | fnOS + Codex Mobile；明确审批是规划，非完整上游安装器；原部署验证过网关、口令和地址，未完成全新环境验证。 |
| adapters/fnos/ui/config、config/privilege、cmd/main | 保留 codex-mobile-link 应用标识、HTTPS iframe、gatewayPrefix、link.sock、allUsers=false、auth=1、run-as=package。生命周期由 package UID 启停；不提升为 root。 |
| adapters/fnos/server/server.py:37–58 | 每 GET/POST 校验唯一 X-Trim-Userid（AAM_ADMIN_UID 默认 1000）及 X-Trim-Isadmin=true；POST 额外检查动作头及 Sec-Fetch-Site。新管理路由必须复用身份校验并增强 CSRF，旧动作头不直接作为新接口唯一 CSRF 防线。 |
| server.py:59–88、90–122 | token 调用固定路径、超时、有界读取；repair 仅连接触发；响应 no-store、nosniff、CSP；UnixStreamServer、umask 0177（预期 0600）；须在真机验证实际 ACL/网关可达性。当前单线程不可长时间阻塞或无限轮询。 |
| adapters/fnos/server/index.html、linkprobe.py:34–51 | 现有地址卡、复制口令、刷新；探测只验证 TLS 和 WebSocket 101/Accept，不是 Socket.IO 应用层认证，更非设备管理 API。TLS 默认上下文使用配置 CA。 |
| token-server.py、deploy/systemd/codex-mobile-link-token.* | nas-codex 用户读取配置的 AUTH_TOKEN；socket owner nas-codex、group codex-mobile-link、0660；NoNewPrivileges、PrivateTmp、ProtectSystem=strict、ProtectHome=read-only。复用隔离模式，不扩展该口令 helper 权限或用共享口令作审批能力。 |
| repair/repair.py、deploy/systemd/codex-mobile-link-repair.* | root 修复进程只收触发信号，0600 socket，证书验证、配置原子替换/回滚、节流；会重启网关。禁止借 repair 执行审批、改授权文件或因审批失败自动重启。 |
| CONTRIBUTING.md、SECURITY.md、tests/test_fnos.py、tools/check_source.py、.github/workflows/check.yml | 明确隔离测试、无 NAS/模型调用、凭据不上库、保留现有包兼容。当前测试覆盖身份头、跨站复制、口令、地址和来源列表。 |

补充：README/部署文档提到 manifest，但当前树中未列出该文件；属独立打包事项，不在本分支修复。现有修复假定 CODEX_ALLOWED_ORIGINS 字符串，候选上游 schema 将其定义为 list、解析器从环境读取逗号分隔值；这也说明必须核对实际版本及配置加载规则，而不是直接迁移。

## 3. 候选上游：真实认证与设备生命周期

以下源码链接全部固定到候选 commit；只描述该版本，不代表生产配置。源码优于 README 或注释；设备审批不是 Codex CLI 的命令执行审批，也不是 OpenAI 官方移动端配对协议。

### 3.1 设备身份、注册和待审批

1. [public/js/app.js:148–154](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/public/js/app.js#L148-L154) 从 localStorage 取 codex_device_token；新浏览器生成并保存。 [client-encoding.js:11–22](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/public/js/util/client-encoding.js#L11-L22) 生成 dev_ 加随机 ID；[random-id.js:10–20](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/public/js/util/random-id.js#L10-L20) 优先 Web Crypto UUID，否则 16 随机字节。标识是浏览器存储范围的随机标识，不是物理设备证明；不同浏览器、清除站点数据、不同 IPv6 URL/Origin 可能产生不同身份。IP/UA 不可信且不适合单独识别设备。
2. [server.js:765–812](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L765-L812) POST /auth/session 接收设备标识和注册口令或设备专属 secret；验证失败返回 401/429，标识校验失败 400。成功 201 并签发 HttpOnly、SameSite=Strict cookie（安全传输 Secure）；[565–597](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L565-L597) 会话存在内存 Map，关联设备标识和到期时间。此步非批准。已信任设备使用注册口令时可能重新签发随机 32 字节专属 secret，信任表仅保存 SHA-256 哈希，比较使用 timingSafeEqual（[devices.js:136–161](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/auth/devices.js#L136-L161)）；尚未获信任时返回不了 secret。[app.js:1665–1707](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/public/js/app.js#L1665-L1707) 保存服务端签发的 secret，Socket 握手携带设备标识。
3. [server.js:1145–1229](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L1145-L1229) 校验 Socket 会话与设备标识绑定，远程只在信任表中才 deviceApproved=true，否则进入 pending；无空间返回 pairing_capacity，重复标识不计新设备数量。已有本机访问分支（地址和 Host 均 loopback），不得用作为 AAM 授权捷径。[server-security.js:21–43,99–127](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/auth/server-security.js#L21-L43) 定义本机判据及监听约束；[99–127](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/auth/server-security.js#L99-L127) 检查传输及 Origin；保留证书和来源验证。
4. [devices.js:189–216](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/auth/devices.js#L189-L216) 同标识申请替换旧记录、刷新 ts、保存 IP/UA，按时间倒序；没有在该逻辑中看到 TTL 自动过期或永久拒绝名单。[codex-schema.js:67–82](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/ops/codex-schema.js#L67-L82) 默认会话有效期 7 天，待批容量 32，可配置。Socket 上 [1785–1814](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L1785-L1814) 推送 pending 状态而非 init；[1537–1554](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L1537-L1554) 拦截未经批准的普通业务事件，存在有限遥测/探活例外，不等同于完全禁止连接。

### 3.2 批准、拒绝与撤销

- [devices.js:218–243](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/auth/devices.js#L218-L243)：批准加载信任表、写入标识和申请元数据、批准/活跃时间，成功后从 pending 移除。底层函数本身不要求设备仍在 pending；重复 approve 会替换原记录（可能丢失 secretHash）。因此管理接口必须事务内验证状态，不能直接将任意 ID 传到底层函数。
- [server.js:920–978](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L920-L978)：真实批准服务函数 approveDeviceAccess 持久化成功才解锁该设备现有 socket，推送 approved 和 init，并记审计。已离线设备下次正常认证生效。
- [devices.js:245–259](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/auth/devices.js#L245-L259)：denyDevice 同时从信任表和待批记录移除；没有永久黑名单。业务上要区分「拒绝待批」与「撤销已批准」，禁止状态变化后旧的拒绝请求意外撤销已批准设备。
- [server.js:980–1019](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L980-L1019)：revokeDeviceAccess 执行 denyDevice（若请求持久撤销）、将相应 socket 标记未授权、删除设备关联会话、移除推送订阅、发送 denied 并断开，记录 audit。信任表失败仍断开/删会话，返回 false 和 partial，不能把它报为成功；推送持久化失败仅记录错误（[163–169](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L163-L169)），也需额外验证。
- 旧设备 secret 在信任记录被移除后失效；若设备仍持有共享注册口令，可重新申请，不等于永久封禁。其他设备不应被影响。撤销不保证终止已执行的 Codex 工作、抹除历史内容或撤回已发送数据；会话 TTL 的清理只删 Map（server.js:126–134），业务事件主要检查 deviceApproved，不能宣称它自动断开到期 WebSocket；这需上游评审及隔离验证。

### 3.3 持久化及外部变更风险

- [src/shared/data-dir.js:15–34](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/shared/data-dir.js#L15-L34)：CODEX_DATA_DIR，未设置默认项目根 data/；实际服务读取的 env、工作目录、配置加载顺序必须确认。
- [devices.js:10–121](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/auth/devices.js#L10-L121)：trusted-devices.json（对象数组，兼容历史字符串数组）和 pending-devices.json；以文件 stat 签名缓存。信任表加载异常 fail-closed，阻止后续覆写；但非数组可被当成空列表，pending 读失败也当空，pending 保存结果在批准/拒绝中未检查。这不是可靠管理事务。 [file-security.js:103–123](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/files/file-security.js#L103-L123) 使用 0600 临时文件、fsync、rename；固定 .tmp、多个进程读改写整表、两个独立文件使原子 rename 不等于跨进程互斥/双表事务。禁止 AAM 自己覆写 JSON。
- [server.js:1037–1112](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L1037-L1112)：监视 DATA_DIR 中的 trusted-devices.json 变更，100ms debounce，比较信任快照并解锁新信任/撤销旧信任 socket（外部撤销保留本机 socket）。监视器可能失效，单改 pending 不足以触发目标设备断开，pending-only deny 无信任快照差异；CLI 返回成功不证明运行态已经失效。
- [server.js:828–843](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L828-L843) DELETE /auth/session 只撤销请求关联的一次会话及 socket，不是管理员设备撤销接口。
- [src/ops/audit-log.js:5–32](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/src/ops/audit-log.js#L5-L32) 有 JSONL 轮转基础，服务端批准/撤销函数已调用安全审计。AAM 还需关联真实 fnOS 操作者和请求 ID，不能记录原始标识/凭据；现有上游 CLI 和握手日志输出完整 deviceToken，应视为敏感，禁止转发/收集原始 stdout 日志。

## 4. 可用接口核验与决策

| 候选真实入口 | 源码及实际权限 | 评估 |
| --- | --- | --- |
| CLI list / approve / deny | [scripts/device.js:14–22,50–110](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/scripts/device.js#L14-L22)；list 调 getPendingDevices 并读信任文件，approve/deny 调底层文件函数；服务器账号及正确 CODEX_DATA_DIR；无单独 revoke，deny 兼有删除信任效果。 | 存在、可作隔离环境人工验证；输出面向人类且含完整标识，读取错误可能仍退出成功；approve 不做 pending 验证，argv 可能暴露标识，外部写可能冲突且依赖 watcher。不可直接作为生产 Web 管理后端。 |
| TTY | [server.js:1122–1139](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L1122-L1139)，仅 isTTY，回车批准最新，deny 拒绝最新。 | 非精确目标，非可靠 IPC；systemd 未必有 TTY。不注入 stdin。 |
| 待批列表 | [server.js:1021–1035,1785–1803](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L1021-L1035)，已批准 socket 接收 agent:event，type=pending_devices，payload.devices 含 deviceId/ip/userAgent/ts；初次连接也发送。 | 真实事件，不是独立 GET；不要将事件中完整 ID 暴露给 fnOS 浏览器。 |
| Socket.IO 批准/拒绝 | [server.js:3035–3075](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L3035-L3075)，user:approveDevice / user:denyDevice，payload.deviceId，ack 成功 ok:true，失败 ok:false/error；approve 校验 pending；deny 未区分待批和已批准。 | 真实且在运行进程中生效；由 on() 的 deviceApproved 门槛控制，不验证 fnOS 管理身份；非窄权限管理员通道。 |
| Socket.IO 已授权列表/撤销 | [server.js:1867–1904](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L1867-L1904)，devices:list({}, ack) 返回 devices；devices:revoke({deviceRef}, ack) 按 16 字符前缀唯一匹配，否则拒绝；同样要求 deviceApproved。 | 真实；列表含 IP、UA、批准/活跃时间、推送状态、current；不保证引用无碰撞，需保留服务端匹配及失败处理。 |
| HTTP | [server.js:752–850](https://github.com/Ike-li/codex-mobile/blob/032e3420787c284ffe0fa187ff4f79bd28a261e5/server.js#L752-L850) health、metrics、auth/session、auth/enrollment/rotate、push；检查 server.js 的 app.get/post/delete 等注册，未发现设备管理 REST。 | 不调用猜测的 /devices、/approve 等上游地址；旋转共享口令不是撤销单设备。 |

这些入口均是真实候选源码依据，但**没有在 NAS 或隔离运行实例执行**。Socket.IO 本身拥有聊天/文件等其他能力，若通过专用已授权设备转发也扩大了攻击面。尤其不能自动创建受信设备、篡改转发头触发本机路径、复用用户浏览器 secret 或暴露管理事件到公共入口。推荐上游专用 Unix socket 调用真实状态管理函数，并修正持久化/状态先决条件。不选择用 AAM 的自有名单作为认证来源。

## 5. 推荐架构（拟议，尚无这些接口）

```text
fnOS 管理员 HTTPS 桌面 / 原 iframe
  └─ 可信应用网关（剥离用户可控身份头，注入可信 UID/管理员标记）
     └─ link.sock → server.py（package UID）
        ├─ 现有地址/口令/修复功能（保持独立）
        └─ device adapter（仅固定操作）
           └─ 专属 AF_UNIX 管理 socket（仅经验证的 package UID）
              └─ Codex Mobile 运行进程内管理 handler
                 └─ 同一状态事务 / approveDeviceAccess / revokeDeviceAccess
                    ├─ 真正信任表及待批表
                    ├─ Socket gate、认证会话、推送
                    └─ 脱敏审计
```

首选在 Codex Mobile 进程内对现有管理函数提供受限 IPC；应用账号无需读上游状态目录或凭据。若需独立 helper 做 JSON 协议/版本适配，可用非 root 专用服务账号，socket 激活风格参考 token helper，但只能访问专属 IPC，不能直接读取整个 NAS Codex 用户目录、接收 shell 命令、URL、路径或任意 Socket.IO 事件；不以 token helper 或 repair 服务代替。上游缺少 IPC 时，必须提交独立上游改动方案（许可、固定版本、升级和回滚策略），不纳入本阶段。

Unix socket 示例路径 /run/agent-access-manager/device-admin.sock（拟议，不是现有路径）。父目录可信所有者、不可由 app 写；socket 0660（服务 UID + 专门组，仅必要 app 账号），服务检查 Linux SO_PEERCRED 对端实际 UID，而非由客户端声明。真实 UID、组、gateway ACL、socket activation fd 行为需要验证。辅助服务最小化文件系统权限、NoNewPrivileges、PrivateTmp、ProtectSystem=strict；上游运行进程只获自身状态/audit 目录所需写权限，不给 CA/模型认证文件额外权限。配置 root 所有不可被 app 修改；禁止浏览器直连或代理到公网。协议握手声明版本、实例 ID、上游 commit、逐项 capability 与健康状态；版本不匹配 fail closed，不自动探测猜测接口。

## 6. AAM 后端接口契约（新设计，不是上游现存 REST）

统一前缀 /app/codex-mobile-link/api/device-approval/v1；按网关实际前缀转发规则仅支持精确匹配的等价内部路径。所有接口需 fnOS 指定管理员，JSON UTF-8，no-store、nosniff、CSP，错误不返回路径/堆栈/凭据。GET 无业务修改副作用。

| 方法与路径（相对前缀） | 请求 | 正常响应 |
| --- | --- | --- |
| GET /capabilities | 无 | protocolVersion、upstreamVersion/commit、instanceId、available、capabilities、reasonCode；短时缓存只在服务进程内，失效不可当作可用。 |
| GET /devices | 可选 state=pending 或 authorized；有界分页 cursor/limit | snapshotRevision、observedAt、pending[]/authorized[]、nextCursor；仅返回真实状态。 |
| POST /requests/{ref}/approve | expectedRevision, requestId | actionId、outcome、state=authorized、revision、effect；待批必须存在且版本一致。 |
| POST /requests/{ref}/deny | expectedRevision, requestId | 同上，state=absent；待批必须存在。 |
| POST /devices/{ref}/revoke | expectedRevision, requestId | 同上，state=absent；只针对已授权。 |
| GET /operations/{requestId} | 无 | 已知请求结果（按操作者绑定）；未知返回明确 unknown，不假设失败或成功。 |

- DTO：ref 为服务端生成、不可逆且不暴露原始 ID 的不透明引用（持久随机 ID 或由上游保存密钥的 HMAC；长度和字符集固定，冲突拒绝）；显示短指纹、安全截断 UA、可选脱敏 IP、申请时间、批准时间、最近活跃（缺失 null，不伪造）、在线状态仅在服务进程有直接证据时返回。ref 不是认证凭证，禁止把 deviceToken、secretHash、secret、cookie、AUTH_TOKEN 发送到管理页。上游原始 ID 不进 URL、审计或 argv；所有 metadata 不可信。
- expectedRevision 为服务端生成的记录版本（含状态、请求代次、实例 epoch）；全局 snapshotRevision 便于刷新，不替代目标版本。请求 JSON <= 4 KiB；响应有界（建议单页 <=50 条、总 <=128 KiB，最终按实际限额定）；严格类型、拒绝未知字段、重复 JSON 键、重复身份/动作头、非法编码、过长字符串、非 JSON 请求及不支持的方法。
- 请求 ID 用随机 UUID，作用域为 instance/管理员 UID/动作/目标/代次；相同 ID+相同请求返回既存结果，ID 复用不同内容 409。建议持久保留至少 24h，具体期限制定；重启后不可假装重放安全。内部 IPC 固定枚举 list/approve/deny/revoke/getOperation/capabilities，固定长度帧及超时，不允许透传任意路径或 event。IPC 调用携带已验证 actor UID、requestId，helper 不信任来自非授权 Unix peer 的头。
- 状态码：200 明确成功/重复结果；202 仅表示真实持久操作已登记、可查询，不用于不确定结果；400 参数错误；401/403 由网关/后端拒绝未认证/非指定管理员/CSRF；404 目标从未存在或未知操作；409 记录版本不符/状态冲突/引用冲突；413/415 体积/类型；429 限流；503 不支持、版本不符、状态读取失败、持久化或运行态验证失败；504 超时（未知结果）。统一 errorCode、requestId、retryable、outcome=failed/partial/unknown。成功不得只依据 CLI exit=0、Socket ACK 或文件存在。
- CSRF：沿用唯一可信身份头校验，POST 专用 X-AAM-Device-Action:1 + Content-Type:application/json，绑定 fnOS 登录会话和短期随机 CSRF token（从管理员同源页面获取，服务端存储哈希、TTL、登录状态绑定；若网关不提供可靠会话标识则先设计可信会话绑定再启用）。Origin 必须唯一且精确匹配 root 配置的 HTTPS 网关 origin（含端口），若提供 Sec-Fetch-Site 必须 same-origin；缺 Origin 拒绝修改、禁止 wildcard CORS，不依据用户可控 Host/X-Forwarded-Host 推断允许来源。验证真实 iframe 请求头；不通过放宽校验解决兼容问题。GET 私有 no-store；禁止 iframe 跨站嵌入，XSS 通过 textContent/DOM 构造，禁止不可信 HTML；后续把新增 JS 移至受限脚本源或 nonce CSP。
- 率限制按 actor 和全局（初值建议修改 10/min、读取 30/min，可据压测调整）；固定连接读写超时（建议 2s connect、5s op）及并发上限；业务不阻塞现有复制口令功能，若改为有界线程池需重新测试 Unix socket 生命周期。

## 7. 状态机、并发和失败恢复

上游真实状态只有 pending、trusted 或不存在；denied/revoked 是事件，不是候选上游持久状态。前端显示分开，不创建影子信任表。

| 初态 | 事件/条件（事务内校验） | 目标 / 运行效果 |
| --- | --- | --- |
| absent | 正常上游认证、未信任且有容量 | pending；业务事件仍被拒绝 |
| pending | 同标识再次申请 | pending（新代次/时间）；旧页面审批 409 |
| pending | 批准且版本匹配 | authorized；真信任表写成功，移除 pending，解锁对应连接 |
| pending | 拒绝且版本匹配 | absent + denied 审计；清待批、会话并断开 |
| authorized | 撤销且版本匹配 | absent + revoked 审计；删真实信任、secret 失效、会话失效、相应连接断开、推送清理 |
| absent | 被拒/撤后再次按正常认证发起 | pending；绝不自动恢复授权 |
| 任意 | 无法可靠查询/写入/验证 | unknown/partial（操作结果，不是设备业务状态）；重新同步 |

暂不做永久封禁、自动批准、过期自动批准、批量修改。拟议过期策略须用户确认；离线 pending 暂保留并显示申请时间。设备重连/重复申请或其他客户端的并发动作必须重新确认。

**唯一写入者**：运行进程在同一设备状态存储事务中串行化所有修改（包括 Socket、TTY、新 IPC、申请、secret 签发和 lastSeen）。外部 CLI 修改必须纳入同一锁/IPC 或禁用直接写入并文档化；仅给 AAM 加锁无法防其他进程。优先上游将双表改为同一事务存储或具备事务 journal 的单写者方案，原系统状态迁移须保留旧字符串记录、secretHash、元数据与权限；不可用新空表替换。现有 pending 保存失败、读错非数组、固定 .tmp 和跨进程覆盖问题须补强并测试。审计 intent/结果记录与操作 ID 应持久化；故障时读取真实授权表和操作状态恢复，绝不按旧快照自动批准。

**完成门槛**：批准只有在 trust 已提交、pending 不再存在、运行进程已应用后才成功；离线设备可标记「授权已保存，待连接」。拒绝/撤销要求真实状态和相关 session/socket/push 失效可核验；失败后保持 fail closed 并报告是否持久、连接/会话/推送分别完成，记录 partial。若已断线但持久化失败，禁止误称永久撤销；修复/重试时必须重读最新状态并由管理员决定，不恢复已经撤销的信任。ACK 丢失/超时：查询同 requestId；无法确认显示未知，刷新状态并由用户确认是否重试，禁止盲重试破坏性动作。单设备请求不应重启服务或影响其他设备。已执行模型任务处理另议。

## 8. 页面设计

原页面保留地址、登录和复制口令。新增「设备授权」区域：
- 顶部能力状态与最后一次成功同步时间；服务不支持、掉线或超时，显示明确原因、操作禁用、旧数据标过期（初始加载失败不是零设备）。
- 「待审批」按真实申请时间倒序，短指纹、UA/设备类型（推断需标注）、脱敏 IP、申请时间；批准/拒绝独立按钮，确认弹窗展示目标指纹、申请代次。提示仅批准本人确认的设备，不把 IP/UA 当身份证明。
- 「已授权」显示批准/最近活跃日期、指纹；撤销二次确认，说明将断开该设备和使其会话失效，但可再申请且不代表停止此前的 Codex 任务。无在线数据时显示未知，非活跃不等于已撤销。
- 初始加载及手动刷新；若能力支持可进行 10–15 秒可见页面轮询（隐藏暂停、失败退避、请求不重叠）；不依赖公网 Socket.IO 订阅。单行执行中禁用、并发冲突重新加载，不做乐观状态更新。确认结果后刷新两个表；若结果未知显示「状态待确认」。拒/撤历史来自脱敏审计，非实时授权名单；系统通知另阶段。

## 9. 审计、测试和验收

审计记录 UTC 时间、管理员 UID（来自可信网关）、实例、操作 ID、动作、脱敏 ref、请求代次、前后状态、结果、错误分类、运行态失效各项效果；拒绝的权限检查也应计数/安全记录（限流防刷）。不能记录原始 token/deviceToken/secretHash/secret/cookie、授权文件、完整 UA 或原始 CLI stdout。审计由真实服务端生成，权限 0600 / 目录 0700，轮转与保留期限可配置（建议 90 天并限制大小）；审计不可用时修改 fail closed，崩溃恢复意图/结果和持久状态的核对；管理员不能经页面删除日志，不声称普通文件审计不可篡改。

| 层级 | 必测 |
| --- | --- |
| AAM 单元（无 NAS） | 现有 13 项全部回归；管理员/普通用户/无身份/伪造/重复头、CSRF token 错/过期/跨会话、Origin 错/缺失/重复、跨站 preflight/POST、GET 无副作用；路径/参数/未知字段/重复 JSON/体积、XSS 注入 UA、响应脱敏、分页/错误码、超时/限流/能力版本不符。 |
| IPC 与权限（隔离 Unix socket） | 非授权 UID 拒绝、权限与父目录、固定操作集、断线/畸形帧/过大响应/错误码、helper 不可读认证或私钥、服务关闭页面仍可复制地址；无 root、无命令注入。 |
| 上游隔离实例（临时 data、测试凭据、mock agent） | 验证真实注册/重复申请/容量/无效认证，pending 不可调用业务事件，批准后相应活跃连接解锁及重连；拒绝后会话/cookie 失效、再申请；撤销后旧 secret/旧 session/socket 不可执行、推送清理、其他设备保留。拒绝/撤销前后验证真实上游而非 AAM 数据。明确检查本机访问例外及过期 socket 行为；若存在不能满足的安全语义，禁止发布该能力。 |
| 并发/故障/恢复 | 两管理员同时批准/拒绝、已批准后 stale deny、不同 ID 同时申请/approve/secret/lastSeen、外部 CLI/socket、短 ref 冲突、非法/损坏 JSON、磁盘满、权限错、partial pending/trusted/push、断开或丢 ACK、进程崩溃及重启、重复 requestId、审计故障。旧格式迁移及恢复后会话安全。 |
| fnOS 验收（后续获准测试环境） | 真网关验证身份头由可信主体覆写、非管理员和普通本地账号不能连 socket、跨站与同源 iframe 实测、HTTPS/证书仍有效；两台全新测试客户端演练五操作、重启持久、撤销后的现有 WebSocket 与旧 cookie/secret、不中断无关设备和地址/口令功能。不得使用生产数据或未经安排的维护操作。 |

基线验证（本阶段）：直接 git clone 遇到 TLS 证书链错误，未关闭校验；经 GitHub 授权接口按固定 main SHA 下载所有非图片 blob（含测试及检查工具），逐文件 git hash-object 与 GitHub tree blob SHA 比对一致。图片未下载，不影响这两项源码检查。

- python -m unittest discover -s tests -v：13/13 PASS（GatewayTests 8、TokenTests 4、RepairConfigurationTests 1）。
- python tools/check_source.py：6 个 Python 文件编译 PASS；嵌入 JavaScript 的 Node 语法检查 PASS。
- 候选上游为静态源码调查，未安装依赖/启动上游/运行其测试；以上测试不代表设备功能或 NAS 端到端通过。

## 10. 能力分级及阶段计划

| 功能 | 当前阶段可确认 | 实施门槛 |
| --- | --- | --- |
| 查询待批、已授权 | 候选 CLI、事件/真实文件支持；AAM 可设计列表与能力框架 | 确认生产版本；优先只读受限 IPC，读取错误可区分空列表；不把凭据传给 UI |
| 批准 | 候选运行态函数及 Socket 事件存在 | 上游局部 IPC、真实 pending 先决条件、可靠事务及运行态确认 |
| 拒绝 | 候选统一 deny/revoke 存在 | 独立语义、pending-only 运行态失效、重复/并发一致性；不使用 CLI 直接改文件 |
| 撤销 | 候选运行态函数删除可信记录、会话及 socket | 原子状态与 session/socket/push 失效验证，故障结果可核实；本机例外不能误报 |
| 安全管理页与审计 | AAM 身份/页面/socket 边界可直接复用，新增契约与测试框架不依赖虚构名单 | 真网关身份头、同源 CSRF、UID/ACL、上游能力握手；所有操作后端 fail closed |

P0（本阶段）：固定基线，调查、出本文、现有测试；文档分支提交，不合并、不部署。
P1（需确认）：本地 Codex 在 NAS 只读核验实际仓库/提交、配置来源及运行路径；隔离复现对应版本，记录功能、限制与版本差别。若实际版本不同，先更新本文。
P2：经用户同意确定是否采用上游专用 IPC/补丁；独立实现真实状态事务、版本协商、最小权限、运行态撤销、审计及上游测试；不得使用生产服务试错。若现成专用接口通过全部门槛，可省去补丁。
P3：AAM 适配器、API、管理页与单测，未通过验证的能力明确禁用；模拟接口只在测试 fixture，不能成为运行模式。
P4：隔离集成测试、真实 fnOS 测试环境验收、打包与迁移/回退方案；发布及生产部署需单独批准。

### 需要用户确认/本地 Codex 提供的非秘密信息

1. 是否确实部署 Ike-li/codex-mobile？在 NAS 服务工作树只读核查：上游 URL（如内含凭据先脱敏）、git rev-parse HEAD、git describe --tags --always、package.json 的 name/version、是否有本地改动（仅文件名/摘要，不贴 diff 中运行秘密）。如非 git 安装提供来源版本和构建标识/镜像 digest。
2. 本地查明 systemd 实际服务账号、WorkingDirectory、启动文件、状态目录、运行进程版本、Node 版本、数据文件是否存在与 owner/mode（不输出内容）、代理类型、是否使用远程 HTTPS 及原始网关。避免完整 systemctl cat、进程环境和命令行转贴可能含秘密；只输出筛选后的安全元数据。确认实际 fnOS 应用 UID/组、网关身份头清洗和 socket ACL；不要改文件、重启或运行审批 CLI。
3. 是否接受需要上游补丁/维护固定版本（推荐进程内 UDS 管理通道）？若不接受，先只评估只读能力和候选现有接口的安全缺口，不实现未经验证的批准/拒绝/撤销。
4. 拒绝/撤销后允许再次申请（推荐与当前候选保持一致）、离线 pending 保留时长/清理策略、审计保留期限、是否需要管理员二次验证或更严格身份配置；首版仅指定管理员，不扩大为全部 fnOS 管理员。
5. 提供独立测试实例或维护窗口计划，允许后续使用测试设备进行真实会话失效验证；未批准前不触碰正在运行的 NAS。是否要求撤销同时终止已经启动的 Codex 任务须单独定需求，默认不终止。

验收定义：只有真实认证状态发生变化并经以上测试证明，才将五项能力标记为完成。当前交付不等于功能已实现。
