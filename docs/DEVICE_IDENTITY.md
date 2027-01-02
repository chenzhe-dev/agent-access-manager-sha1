# V1.1 指令 23 — 设备身份与备注

状态：代码级开发；真实 NAS、浏览器/PWA 及管理 Unix Socket 待用户验收。
基线 Codex Mobile 0.1.0：`a6a8c7fe61b016985848271ea0edb0fc83a80988`，
Git tree `2f4f13b9119a1cdfdbcd22d725f973cea67d74ae`。本轮复用此前经过
校验的完整源码树，由 `tools/prepare_upstream.py --allow-verified-tree` 从 Git
archive 重建并验证补丁适用、反向还原、重复应用的内容一致性；本地重建
commit 并非原 SHA，不宣称直接 clone 到该 SHA。补丁是针对固定原始树
的完整替换，版本与 SHA-256 见 [补丁说明](../patches/codex-mobile/README.md)。

## 1. 源码调查结论

| 上游源码位置 | 已确认机制及影响 |
| --- | --- |
| `public/js/app.js` Device token 初始化；`public/js/util/client-encoding.js`、`random-id.js` | `localStorage.codex_device_token` 不存在才生成 dev_ + 加密随机 UUID/128 位随机数。不是物理设备编号。 |
| `public/js/app.js` bootstrapAuth / establishAuthSession | `codex_device_secret` 同样存于 localStorage；存储正常时，不因页面重载生成新 ID。收到新专属凭据才更新。 |
| `server.js` /auth/session；`src/auth/devices.js` issueDeviceSecret / verifyDeviceSecret | 共享口令为注册凭据；已授权记录可签发随机 32 字节专属 secret，只持久化 SHA-256。专属 secret 换会话不轮换；显式共享口令登录可能重新签发（原语义），撤销删除真实授权记录，旧 secret 失效。 |
| `server.js` issueAuthSession / readAuthSession / sessionCookie；`src/ops/codex-schema.js` CODEX_SESSION_TTL_MS | Cookie HttpOnly、SameSite=Strict、安全连接加 Secure；内存会话默认 TTL 7 天，可配置，重启清空。会话过期不等于设备授权过期。 |
| `src/auth/devices.js` loadTrustedDevices / touchDevice | 设备授权记录和 secretHash 持久化；lastSeenAt 是记录时间，未发现自动按闲置时间撤销设备的逻辑。重启仍可通过有效 secret 建立新会话。 |
| `public/js/sw.js`、`public/manifest.webmanifest` | 固定树的 SW 为 push/通知跳转，不缓存应用资源、不保存设备身份；设备身份未使用 IndexedDB。Cookie 是登录会话而非设备 ID。不同浏览器/PWA 容器的实际存储共享行为需要实机核验。 |
| `server.js` Socket.IO middleware；`src/auth/devices.js` addPendingDevice（旧补丁） | 真实身份按 token 判定。同一个等待审批的 token 重连也重新写入 pending、重置 ts/申请代次，并再次通知；并非多个物理设备或多个授权记录。 |
| `public/js/app.js` connect_error / handleDeviceStatus | 正常服务重启时，已打开客户端 unauthorized 直接提示输入口令，未走已有 secret 续会话。初次注册时 pending 拿不到 secret，批准通知仅解锁 UI；首次刷新前没有补签，导致下一次重启可能仍需要口令。 |

同一 Origin（协议、主机、端口都相同）、同一浏览器 profile、有效
localStorage 与上游数据不变时，物理位置/IP 变化不会自行更换 token。
从 IPv4 地址切换到 IPv6 地址、IPv6 地址变化、不同端口、HTTP/HTTPS、
隐私窗口或独立存储容器等会形成不同来源或存储分区；清理站点数据、
浏览器自动清理、PWA 重装亦可能造成凭据丢失。新的随机 token 属于
独立申请，不能用 UA/IP/系统名推定为同一实体。浏览器跨 Origin 的
真实存储行为、长时间未使用后的清理、用户实际发生重复审批的触发因
仍需用户比对访问入口与客户端存储状态；不宣称全部重复根因已确认。
未发现既有 AAM 管理补丁改变 token 生成/存储算法或强制设备过期。
真实设备凭据不采集、不截图、不提交。

## 2. 定向修复

- 受管 single-writer 模式已存在同 token 的 pending 时保留原记录、
  申请时间和代次。不授予权限、不吞掉真实新 token；拒绝或撤销后的
  再申请产生新代次。不基于 UA/IP 合并。
- 客户端 `public/js/util/device-session.js` 使用原 /auth/session。
  Socket.IO unauthorized 时尝试一次现有设备 secret 续会话，失败
  回到正常注册口令流程；不生成新 token、不自动批准。不重复循环，
  仅正常连接后重新允许一次后续恢复。
- 首次绑定时，显式输入的共享注册口令只在客户端内存最多保留 5 分钟，
  不持久化、不发给 AAM；拒绝/过期清除。收到真实 approved 后通过
  既有注册端点尝试首次签发专属凭据，`x-device-enrollment-initial: 1`
  强制 firstOnly，已有 secretHash 不覆盖。已有可验证专属凭据优先；
  非明确 401 的失败不使用共享口令作为自动回退。已撤销不会获取 secret。
  等待超过 5 分钟、存储失败、网络丢失等仍需手动输入正常口令，
  并非授权丢失。没有新认证入口、没有降低服务器验证或自动审批。
- 浏览器类型来自保存的 UA，按常见特征识别 Edge、Chrome、Safari、
  Firefox、Opera、Samsung Internet；不明确显示未知（含明显 WebView）。
  UA 可伪装、信息为登记时快照，不作安全判断，不推断硬件或在线状态。

## 3. 备注及数据边界

授权代次已经存在于受管真实授权记录（随机 128 bit）。协议 v3 只在
可信本机通道返回域分离 SHA-256（token + 授权代次）的内部 key。
历史授权没有代次时，仅在存在有效 approvedAt 和 secretHash 的情况
使用 token + 时间 + hash 的域分离摘要；缺少可靠字段则不可编辑。
历史无代次记录显式轮换专属凭据可能失去备注关联，宁可保留孤立的
旧备注也不误关联。新受管授权不受 secret 轮换/lastSeen 更新影响。
不同代次不复用，包括撤销后同 token 重新申请。内部 key 不返回
浏览器；ref 仍为每进程随机 HMAC、revision 仍是全局快照校验。

AAM 的 `server/device_notes.py` 独立管理 `TRIM_PKGVAR/device-notes.json`，
所有者 0600、原子替换及 fsync、拒绝非正规文件/链接/非本人或宽权限文件、
拒绝损坏数据而不覆盖。只记录内部摘要与备注；不参与上游读写，撤销
后孤立记录不显示，不自动删除历史授权或恢复认证。文件限制 4096 条、
1 MiB；如达到上限需管理员另行审核清理元数据。目录须由 fnOS 提供，
归应用账号所有且不可被组/其他用户写；真实目录条件待验收。
备注编辑保守地要求当前真实 live 且双层写门禁打开、精确 HTTPS Origin、
管理员/CSRF、最新 ref/revision；并发撤销与备注写的数据只可能落入旧代次
无害孤立记录，不能改变授权。页面以 textContent 转义展示。
详见 [API](DEVICE_APPROVAL_API.md)。

## 4. 增量验证与本地验收

代码级测试与实际环境验收分开：

| 增量检查 | 结果 |
| --- | --- |
| AAM device approval / notes / production gate / fnOS gateway / packaging | 22 + 7 + 21 + 15 + 15 = 80 通过 |
| AAM device/dashboard UI Node tests | 15 + 7 = 22 通过 |
| 固定原版只读查询 bridge | 1 通过 |
| 固定补丁 identity / 原生等待页 | 4 + 1 = 5 通过 |
| 上游 devices.test.mjs | 37 通过 |
| upstream-device-admin.mjs | 1 通过；1 受阻（Unix Socket EPERM） |
| prepare_upstream、Python/JS syntax、构建 staging、文档链接 | 通过（不是真实 FPK 安装） |

合计 146 项通过，1 项因云端环境受阻。未执行真实 NAS、浏览器和设备专项测试，
未构建或发布生产 FPK。固定树测试包含
真实 loopback HTTP/Socket.IO、临时真实授权文件及独立子进程校验证件，
不使用真实设备。管理 AF_UNIX 在云端 EPERM；不能将其他测试替代
真实管理 Socket 及完整在线审批复验。

用户人工验收（确认候选源码和补丁 SHA，先隔离/备份，不开启未经批准的生产写权限）：

1. 同一 HTTPS 地址及同一浏览器正常注册并批准测试设备，查看系统及
   浏览器标签。离开再进入、关闭再打开页面、正常重启上游/NAS。
   预期同一授权记录、无新 pending；具有有效 secret 时无需重新注册。
   初次在线批准后 5 分钟内验证关闭页面重开；超时或凭据丢失按正常口令流程。
2. 使用另一个浏览器、隐私窗口或不同 HTTPS Origin（例如 IPv6/端口
   变化）访问。预期产生不同 pending，需明确批准；不自动合并。
   长时间未使用/PWA 冷启动仍须结合站点存储是否保留判断。
3. 在双门禁已按文档授权的隔离环境编辑备注、清除、恢复备注并重启
   AAM/上游。预期备注持久、不影响排序和授权。输入超长/控制字符应
   拒绝；输入普通 HTML 形状文本仅作为文本展示。旧版/只读模式不得编辑。
4. 撤销该测试客户端，检查旧会话失效；同入口重新申请，预期需正常
   审批、旧备注不自动附加。验证其他设备不受影响，拒绝及撤销正常。
5. 复验 v3 管理 Socket UID、原生 Web/CLI、revision 冲突和两个生产
   门禁、TLS/Origin；确认未授权或旧补丁版本拒绝写入。不符合预期
   时保持只读、停止写操作，记录脱敏复现步骤及 Commit，按批准方案
   退回旧源码/包，绝不恢复旧授权记录或旧运行许可。
