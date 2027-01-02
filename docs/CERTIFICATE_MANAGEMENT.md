# V1.1 证书管理及统一异常提醒（指令 25）

本节描述开发分支的代码能力，正式发布、实际 fnOS、浏览器信任、外网及生产写入仍待用户验收；不变更 v1.0.2 Release 或管理协议 v3。

## 配置与依赖

沿用 Python 3.9+（CPython）及 Linux 自带的 OpenSSL CLI（固定 /usr/bin/openssl；需要 x509 -ext、verify -trusted、s_client -noservername 等选项）。无新增 Python/npm 依赖。证书结构使用 CPython OpenSSL-backed 解码器 `ssl._ssl._test_decode_cert`，仅在私有临时目录解析规范化后的单张公开证书；若未来 CPython 不提供此解码器，证书信息保持未知，不通过猜测文本恢复。实际 NAS 的 OpenSSL/CPython 兼容性待部署核验。

管理员在既有 root 管理的 settings.env 中按实际情况配置：

| 配置 | 说明 |
| --- | --- |
| AAM_FNOS_HTTPS_ORIGIN | 飞牛管理 HTTPS 的精确入口，例如 `https://nas.example.invalid` 或带端口的 IPv6 HTTPS Origin。默认未配置；仅管理员根据真实入口设置，不能来自 Host、Origin、Referer 等请求头。默认 443 不显式写端口；域名才发送 SNI。 |
| AAM_INTERFACE / AAM_PORT | 复用网络管理指定接口及 Codex Mobile HTTPS 端口，检查最多前三个非临时且有效公网 IPv6 候选；没有候选时显示未知。 |
| AAM_CA_FILE | Agent 现有应用范围的公开 CA 证书（DER）。证书诊断通过受信任路径读取单张公开证书作为显式验证锚；缺失或不符合 root 管理的路径权限时信任链未知，不回退为全局信任。既有健康检查的信任配置不变。 |
| AAM_PUBLIC_CA_SHA256 | 允许下载的公开根 CA 的 DER SHA-256（64 位小写十六进制），未配置时不可下载；该配置只用于下载校验，不加入 TLS 信任。 |

飞牛目标可能不同于当前浏览器访问入口，页面比较配置入口与实际 iframe Origin 并提示差异，不根据未经信任的请求头猜测目标。隔离构建拒绝配置生产式飞牛目标，并使用独立 CA 路径。

### 公开根 CA 下载配置（管理员人工操作）

1. 在已审核的签发记录中确认根 CA 公共证书、有效期及独立可信渠道的 SHA-256 指纹。**不要提供根 CA 私钥或服务器私钥。**
2. 确认可用的单张 X.509 DER/PEM 根证书，使用下列示例（文件名替换为实际已审核公开材料）核验。PEM 输入省略 `-inform DER`：

   ```sh
   openssl x509 -inform DER -in reviewed-root.cer -noout -subject -issuer -dates -fingerprint -sha256
   openssl x509 -inform DER -in reviewed-root.cer -outform DER | sha256sum
   ```

   核对 CA:TRUE、证书签发用途、自签名及指纹。确认结果与独立记录一致。
3. 经管理员明确批准后将该公开证书放入固定路径 `/etc/agent-access-manager/public-root-ca.cer`；root:root、0644，所有父目录 root 管理且不可由普通账号写入，不允许符号链接或多硬链接。配置实际核验得到的 `AAM_PUBLIC_CA_SHA256`。隔离包使用 `/etc/aam-isolated-test/public-root-ca.cer`，不得使用生产 CA 路径。配置变更可能影响既有生产许可核验，按批准的方式重启应用后重新检查。
4. 页面展示当前已审核证书的主体、期限及指纹；CER 为 DER，PEM 为同一证书的标准文本编码。下载时重新读取、验证 CA 类型、自签名、有效期及固定指纹。文件缺失、指纹不一致、叶证书、私钥或非根 CA 均拒绝下载。
5. 公开根 CA 只在管理员通过页面明确请求时下载，不以此自动获得信任。此功能不读取系统信任库中的所有证书，也不导出任何私钥。

## 检查模型

- `certificate_info.py`：单张公开 X.509 的严格 PEM/DER 规范化、解析、用途、有效期、SAN、根证明与链验证；拒绝除一张公开证书以外的输入和附加数据。仅 SAN 匹配（IP 规范化、DNS 精确或单标签通配符），不使用 CN 回退。有效期状态与链验证结果独立。
- `public_ca.py`：固定受信任公开 CA 路径及指纹门禁；无信任写入。
- `certificate_service.py`：从宿主/Agent 的受控配置选择目标，进程内一个轻量后台线程，约 5 分钟检查一次；手动检查有节流及请求合并，不增加新服务/root 权限。每个 TLS 观察调用有 4 秒时限，所有 OpenSSL 调用限制输出，固定参数、无 shell。Agent 检查使用当前网络快照，不进行扫描，也不接收用户任意目标。
- 实际服务证书：使用 OpenSSL s_client 的诊断握手，IP 不发送 SNI，DNS 使用配置主机名发送 SNI；OpenSSL 仍执行验证，诊断模式可返回验证错误时的公开链以供检查。**不发送 HTTP、口令、设备凭据或任何应用数据，绝不使用这种观察连接作为可信业务连接。** 对同一观察链执行独立的 `openssl verify -purpose sslserver`（Agent 采用配置的独立锚，飞牛采用 NAS OpenSSL 系统信任），并单独比较 SAN；不会关闭既有 HTTPS/TLS 验证。链验证通过不代表握手全部成功、当前地址匹配或终端信任。浏览器/终端信任状态始终未知，需用户实际确认。
- `certificate-ui/`：同源调用、仅证书页主动读取详情、临时导入预览、下载、统一提醒。摘要仅含固定状态及时间，不含实际 IP、SAN、主体或指纹；详情包含当前访问地址及证书公开数据，不嵌入初始 HTML、不保存在浏览器持久存储。
- 证书文件导入为一次性、最大 64 KiB 的公开证书解析。允许 CER/DER/PEM（单证书），拒绝私钥、PKCS#12、证书包、非法格式、重复块与尾随数据；文件名不发送给服务，临时文件仅在公共证书解析中使用并清理，不写正式配置。比对当前已观察到的服务指纹和 SAN；不等于证书签发链、私钥匹配或可部署已确认。

## 接口

基址 `/app/codex-mobile-link/api/certificates/v1`（隔离构建替换应用前缀）。全部要求可信 fnOS 网关管理员身份，no-store。除 status 外须 `X-AAM-Certificate-Action: 1`，拒绝非同源 Fetch-Site 或重复请求头，不开放 CORS。

| 方法 / 路径 | 行为 |
| --- | --- |
| GET /status | 脱敏摘要：checking、report（checkedAt/networkCheckedAt/services[{service,codes}]/publicRoot；无报告为 null） |
| GET /details | 当前快照：checking、report（两类服务 targets、公开证书元数据、来源、SAN 匹配、链状态、检查时间、客户端信任 unknown；公开根 CA 状态） |
| POST /check | 请求后台重新检查，202 表示请求已接受（可能与运行中检查合并），不代表检查已完成 |
| POST /inspect | application/octet-stream，唯一 Content-Length，1–65536 bytes；返回 certificate、relations、source=import_preview、trustChanged=false；无任何持久配置写入 |
| GET /root.cer | 经重新核验的公开根 CA DER，application/pkix-cert |
| GET /root.pem | 同一证书的 PEM，application/x-pem-file |

无权限 403，非法或截断文件 400，媒体类型 415，文件太大 413，CA 不可用 404。详情中的服务证书来源明确为 service_presented，根证书来源为固定公开配置文件，导入来源为 import_preview。链状态 verified/failed/unknown，validity valid/expired/not_yet_valid，布尔 SAN 匹配或 null，均不冒充终端真实信任。

## 统一异常提醒

总览将网络状态、IPv6 变化时间、已有连接诊断、证书摘要和设备授权真实状态转换为稳定的来源/原因 ID。异常相同则不重复渲染；新快照确认恢复后移除。候选变化后旧连接/Agent 证书结果视为需重新确认，提示前往对应页面；不误判已通过。到期 30 天为提醒、7 天及过期为异常；SAN 不匹配和链失败为异常；未配置默认只读不当作授权失败。未知结果明确提示未确认，所有通知仅在应用内，不推送外部或 fnOS 通知中心。没有证书自动签发、续期或 Origin 变更。

## 正式配置、客户端信任及回退

已有证书预览后，如需替换服务叶证书请使用 [私有 CA 与 IPv6 HTTPS](PRIVATE_CA_IPV6.md) 的官方 fnOS 证书入口及 [部署指南](DEPLOYMENT.md) 的受控 Codex Mobile 部署机制。先关闭生产审批、备份和验证回退能力；现有修复按钮仍要求显式确认，可能更新 Codex Mobile 证书及 Origin、重载或重启服务。若代码、证书、CA、Origin 或其他授权条件变化，继续遵循 [生产设备审批](PRODUCTION_DEVICE_APPROVAL.md) 安全要求，不自动扩大信任或继承不匹配的旧许可。

导入前核对公开根 CA 指纹，终端安装方式随系统版本变化：

- Windows：证书管理器 → 当前用户 → 受信任的根证书颁发机构，导入 CER。
- iOS：安装管理员提供的证书描述文件，在设置 → 通用 → 关于本机 → 证书信任设置中核对并启用。
- Android：安全 → 加密与凭据 → 安装 CA 证书；不同 ROM 菜单不同，有些应用不信任用户 CA。
- macOS：钥匙串访问，导入至适用钥匙串并按管理员策略配置信任。
- Linux：按发行版的受信任 CA 目录与更新工具导入 PEM（Ubuntu/Debian 常用 .crt 扩展名与 update-ca-certificates）。浏览器可能使用独立证书库。

只信任已经核验的 CA，记录指纹、安装位置与删除方式。出错时先停止使用不可信入口，核对真实证书和链，必要时经官方机制切回已知安全证书；绝不跳过浏览器警告。

## 用户人工验收（正式发布后）

| 操作 | 预期及失败处理 |
| --- | --- |
| 管理员打开证书管理，点击检查证书 | 实际目标、主体、指纹、有效期、SAN、链、时间分开展示；未配置入口显示未配置；若未知检查配置、权限及 OpenSSL 兼容性 |
| 核对飞牛入口与当前 Origin、Codex Mobile IPv6 无 SNI 的证书 | 和实际浏览器证书/已审核签发记录比较；外部网络与客户端信任另行确认 |
| 下载公开根 CA 两种格式，使用 OpenSSL 转换为 DER 比较 SHA-256 | 必须一致并匹配独立审核指纹，不应包含私钥；配置不匹配则拒绝 |
| 导入一张测试公开证书、错误文件；清除预览 | 正常显示元数据及比对，错误文件拒绝，预览清除，信任和配置保持不变；不要上传实际私钥 |
| 观察已存在的证书/网络/审批异常及恢复 | 总览对应模块、合理级别、无重复；恢复后消除；不为测试制造生产故障 |
| 检查非管理员、设备写门禁及现有连接诊断 | 不可获取证书 API 或下载；无授权仍只读；不因已导入预览或下载 CA 自动取得写权限 |
