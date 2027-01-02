# V1.1 网络管理（指令 24）

本阶段为现有 fnOS + Codex Mobile 增量开发，非正式版本发布。
真实 fnOS、外网及设备操作待用户验收；不改变设备管理协议 v3。

## 模块与数据归属

- 宿主适配 `adapters/fnos/server/host_network.py`：以应用账号执行固定的 Linux `/usr/bin/ip -j addr show`，2 秒超时；列出接口和状态，仅采集 `AAM_INTERFACE` 指定网卡的地址。没有 shell、网络扫描、root 权限或配置写入。
- `network_monitor.py`：应用进程中的单一轻量后台线程，约 60 秒采集一次，串行更新内存快照；首次有效观察建立基线，之后比较候选集合。记录变化种类、增减数量、时间、最近有效观察及查询恢复时间。重复观察不产生新事件；不发宿主通知，也不把 IP 或错误原文写入日志。进程重启重新建立基线，不声称能够识别停机期间变化。
- `agent_network.py`：独立 Codex Mobile 连接适配模块，目标为当前有效候选 IPv6 和实际 `AAM_PORT`（默认 3443），沿用既有 CA 信任配置；不接受用户指定的网络目标。与设备授权模块无依赖。
- `server.py`：复用可信 fnOS 网关管理员校验、固定 API 路由、no-store 响应；协调采集和诊断，无新增特权服务。
- `network-ui/{api,model,view}.mjs`：契约校验、快照与按需显示状态、状态展示；仅网络页面可见时每 30 秒读取缓存状态。显式查看地址和连接诊断重新采集，不进行周期性主动连接探测。总览初次健康检查使用脱敏诊断；原地址、口令、修复操作保留。

### 地址语义

IPv4 区分私有、公网及其他；IPv6 区分全局单播、唯一本地、链路本地等。根据内核地址 flags/lifetime 判断临时、弃用、tentative、DAD 失败和失效；未知信息不伪装成可用。公网候选须为有效、preferred、非临时的全局单播地址（2000::/3 且 Python IP 分类为 global），接口处于管理启用且 operstate 为 UP 或 UNKNOWN 的状态。UNKNOWN 的内核链路状态仍按实际标签展示。临时地址仅展示，不作为长期访问目标。无有效候选的成功查询可以确认失效；接口缺失、停止、查询失败或不完整结果不能作为有效空集合，保留原基线，恢复后再比较。

候选并不代表外网可达。配置目标的方案、端口和来源默认展示；实际完整地址仅主动查看时返回，不写入初始 HTML 或默认 API。当前远程访问 URL 只有真实连接诊断就绪才显示；查询失败清空旧 URL。网络详情在隐藏、离开页面、观察更新或查询失败时清空。

## API（同源 GET）

基址 `/app/codex-mobile-link/api/network/v1`（隔离包使用隔离前缀）；要求同一可信网关的单一管理员身份头。非管理员 403；所有响应 no-store。只读，无配置写入。

| 路径 | 含义 |
| --- | --- |
| `/status` | 最近监测结果，不返回完整 IP；首次访问尚无快照时采集 |
| `/addresses` | 主动查询最新地址，要求 `X-AAM-Network-View: 1`；拒绝非同源 Fetch-Site；地址可见 |
| `/diagnostic` | 最新采集和有界连接检查；只返回脱敏结构化结果 |

监测响应字段：`interface`、`interfaces[{name,state,administrativeUp}]`、`state`、`reason`、`checkedAt`、`lastValidAt`、`recoveredAt`、`candidateCount`、`intervalSeconds`、`lastChange`（null 或 kind/at/added/removed）、`revealed`、`addresses[{family,prefixLength,type,status,temporary,deprecated,candidate}]`（仅 addresses 路径另有 address）、`service{service,scheme,port,target}`。时间为 Unix 毫秒；未知数量和时间为 null，不以 0 或空列表冒充有效观测。类型及状态枚举见 host_network.py。变化种类 added、removed、changed、lost、restored。查询失败 state=unknown / reason=query_failed；暂时不可用单独标注。

诊断响应字段：`scope=nas_local`、`checkedAt`、`service`、`address`、`stages{tcp,tls,https,websocket}`（每阶段 status/reason）、`ready`、`repairable`、`attempted`、`candidateCount`、`certificateFailures`、`unreadyTargets`。状态 normal、abnormal、unknown、not_configured；checking 是前端请求期间状态。错误只返回固定原因码。HTTP 200 表示诊断报告可用，不代表连接正常。未执行的后续阶段为 unknown；无有效端口为 not_configured。

诊断总网络 I/O 预算 7 秒、单次 I/O 最多 2 秒、最多 3 个稳定候选，遇到完整成功即停止；展示同一最佳目标的各阶段，而不是拼接不同目标的成功结果。TLS 必须检查 CA 与地址匹配；HTTPS 指已收到可解析的 HTTP 响应（不代表应用响应成功）；WebSocket 指实际校验 101、Upgrade、Connection 与 Sec-WebSocket-Accept，不代表 Socket.IO 认证、在线设备或外网可访问。失败或无法确认的阶段提供处理建议；检测到其他已尝试候选证书失败也提示检查。尚未尝试的其他候选不得推定正常。

原 `/current` 保留 200 + url 和 503 + error/repairable 兼容字段，并增加 diagnostic 结构。仅查看地址时前端调用该接口；旧口令/修复接口和设备权限不变。

## 安全及衔接

地址变化、连接或证书异常仅产生当前状态及最近变化提示；状态重复不产生新的变化事件。网络状态与诊断时间不一致时提示重新检查。不会自动变更网络、路由、防火墙、证书、Origin、授权或写门禁。既有显式确认的证书修复仍使用原接口及权限。V1.1.0 的 [证书管理及统一异常提醒](CERTIFICATE_MANAGEMENT.md) 复用上述状态和诊断契约。

## 用户人工验收（待正式部署后执行）

| 操作 | 预期结果 / 异常处理 |
| --- | --- |
| 用管理员打开总览和网络管理，不点击查看 | URL 和完整 IP 不显示；检查接口状态、候选数量、端口与时间；未知状态不是正常 |
| 查看地址详情、隐藏、再查看，切走并重新加载 | 每次查看实际新数据；隐藏/离开/重新加载清空；若查询失败显示无法确认、不使用旧地址 |
| 查看远程访问 URL、复制、打开；复制口令 | 仅连接就绪显示 URL，既有操作可用；失败查看诊断及证书页，不关闭 TLS |
| 点击检查连接 | 显示各阶段、NAS 本机范围和时间；证书不匹配时提示证书管理；网络恢复后重新检查 |
| 在正常的受控网卡变化之后观察约 60 秒再刷新监测（不要为测试破坏生产网络） | 变化只记录一次；多地址分开统计；查询失败不报地址删除，恢复后再比对 |
| 使用非管理员或失效登录会话访问网络页 | 不应取得地址或诊断数据；重新登录，不绕过网关 |
| 正常使用设备授权和证书管理 | 既有双门禁、revision、证书显式确认保持有效；不自动改变授权或证书 |

实机、IPv6 外部可达性、实际 iproute2 输出、CA/TLS、真实网关及前序 AF_UNIX 场景仍待用户验收；不要用模拟测试宣称已通过。失败可恢复到上一版本，遵循 [部署与回退说明](DEPLOYMENT.md)，保留配置及授权数据。
