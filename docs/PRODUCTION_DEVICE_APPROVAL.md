# Agent Access Manager 设备审批使用与生产写门禁

## 日常使用

以已配置的 fnOS 管理员从经信任的 HTTPS 入口登录，打开桌面上的 **Agent Access Manager**。在「设备授权管理」区域刷新列表，查看待审批及已授权设备。按钮可用性由后端实时安全条件决定。

- 批准：核对独立设备发起的待审批申请，点击批准并确认；设备按 Codex Mobile 原有认证流程取得授权。
- 拒绝：对目标待审批申请点击拒绝并确认；设备若再次申请，需要重新进入正常认证流程。
- 撤销：核对目标已授权设备并点击撤销；已撤销的凭据及相关连接由原有认证机制处理。
- 每次操作后刷新状态，遇到部分成功、超时或不确定结果时先核对最新真实列表，避免盲目重复操作。

新安装始终默认只读。V1.1 指令 22 增加管理员明确批准后的同一安装恢复机制；v1.1.0 正式源码发行包含该能力，v1.0.2 不具备此能力。先按 [新版本升级交接](V1_1_0_UPGRADE.md) 完成用户授权的目标原应用只读及安全验收，再由用户独立批准生产启用。

## 两类授权与信任边界

| 对象 | 固定位置 | 作用 |
| --- | --- | --- |
| 持久授权意愿 | `/etc/agent-access-manager/device-approval-intent.json` | root 明确批准的安装、版本、配置与完整性指纹；不含运行期 PID，也不是写许可 |
| 当前运行许可 | `/run/agent-access-manager/device-approval.json` | schema v2，每次绑定当前两进程 UID、PID、start time、boot ID、持久意愿 SHA-256 |
| 核验状态 | `/run/agent-access-manager/device-approval-status.json` | 脱敏状态、boot ID、单调时间、意愿指纹，仅用于显示 |
| 串行锁 | `/etc/agent-access-manager/device-approval.lock` | root 0600，启用、关闭、自动及手动核验共用排他锁 |
| 安装代次 | 应用安装目录 `.authorization-generation` | 安装/升级回调生成随机代次；升级/卸载前删除，不是授权凭据 |

配置及状态是 root:root 0644 普通单链接文件，父目录均 root 管理且组/其他不可写；通过逐级 no-follow 安全读取。授权意愿包含经审核的同一 production 构建外层 build-info、固定上游 Commit 与补丁指纹、实际安装路径/目录 inode/代次、HTTP/helper/policy 代码 SHA-256、settings.env、两角色 UID 和实际 AAM_ 环境指纹、唯一可信 Origin 和 CA 指纹。不得存入私钥、Token、设备记录、运行许可备份。普通应用账号不能修改根配置，也不能运行 root 管理命令。

HTTP/helper 各自验证当前许可、意愿匹配、代码指纹、UID/PID/启动时间、安装代次及配置。每个角色检查自身已加载代码和环境；helper 保留 SO_PEERCRED、HTTP PID、真实上游文件指纹、固定协议、revision 检查；HTTP 保留管理员身份、CSRF、精确 Origin、正常 TLS 及转发前再校验。仅两个 gate 均为 true 才可写。仍由 Codex Mobile 唯一决定设备认证状态；不重试任何设备修改。旧 v1 运行期 JSON 不直接迁移。

## 可信 Origin 与 TLS（必须先通过）

在真实管理员浏览器中使用正常可信 HTTPS（无证书忽略/例外），核对顶层、iframe、实际无修改请求 Origin 和网关身份清洗证据；使用浏览器序列化的唯一 HTTPS Origin（无路径、尾斜杠、通配符、用户信息、query/fragment；IPv6 用方括号及标准压缩）。证书须匹配入口主机名/IP SAN、信任链、有效期。不能从客户端 Host/转发头猜测，不因 IPv6 变化放宽 Origin 或 TLS。

默认绑定 Python/OpenSSL 编译时系统 CA **bundle** 的实际 SHA-256，只以该已审核 bundle 进行正常链和主机名校验（不使用进程级 SSL_CERT_FILE/SSL_CERT_DIR 覆盖或懒加载的 CA 目录）。若 bundle 不可用或不含合法 CA，管理员可将已审核公开 PEM CA 安装在 `/etc/agent-access-manager/device-approval-ca.pem`，root:root 0644，传 `--use-ca`。浏览器也必须正常信任。不得使用私钥、证书例外或关闭验证。CA 内容变化需重新授权。根核验及 HTTP 均通过正常 SSL 上下文向该精确入口验证，helper 仍只使用 AF_UNIX。

## 安装及开启核验服务（仅经独立验收授权）

1. 在用户批准的目标 fnOS 原应用升级安装 v1.1.0 production profile，按[安装指南](INSTALLATION.md)核对同一 FPK 与 deployment 的 SHA-256、实际安装路径、账号、Socket、上游补丁及 root 管理的 settings.env。保持 TEST_WRITES=0；仅管理员在受控 helper drop-in 选择 AAM_DEVICE_ADMIN_MODE=patched、AAM_DEVICE_ADMIN_REVIEW_QUERY=0。旧版继续只读。
2. 从同一审核过的 production deployment 以 root 安装 `helpers/production_gate_config.py`、`helpers/production_gate.py` 及匹配的 helper 文件到 `/usr/local/libexec/agent-access-manager/`，安装 `systemd/codex-mobile-link-authorization.service` 和 `.timer` 到 `/etc/systemd/system/`。全级目录 root 管理；严禁从包账号或普通用户可替换目录执行 root Python。isolated-test 构建不包含 root 恢复工具和 timer。
3. 通过 root 审核并启用 timer（不等于设备审批启用；缺少持久意愿仍只读）：

   ```sh
   systemd-analyze verify /etc/systemd/system/codex-mobile-link-authorization.{service,timer}
   systemctl daemon-reload
   systemctl enable --now codex-mobile-link-authorization.timer
   ```

4. 确认真实服务启动、安装代次存在、实际 iframe 管理身份及可信 TLS；确保未存在旧许可和持久授权。本指南不独立授权部署或开启生产写门禁；未经用户批准不得执行。

## 管理命令

以下均由经过授权的本地 root 管理员执行；所用变量由管理员核对后填入，不提交实际 Origin、路径或配置。FPK 与外层 build-info 必须来自同一已审核构建；文件及其父目录 root 管理、不可被普通用户写入。**enable 是明确授权操作，不是安装步骤。**

```sh
# 启用：只有管理员在完成上述核验后明确执行；如使用独立 CA 加 --use-ca
/usr/bin/python3 -E -s /usr/local/libexec/agent-access-manager/production_gate_config.py enable \
    --approved-build-info "$REVIEWED_BUILD_INFO" \
    --app-dir "$VERIFIED_APP_DIR" --origin "$VERIFIED_HTTPS_ORIGIN"

# 查询当前许可及 helper 的实际能力（不输出路径、Origin 或凭据）
/usr/bin/python3 -E -s /usr/local/libexec/agent-access-manager/production_gate_config.py status

# 重新核验：只恢复已有、有效且未阻断的意愿，不产生新授权
/usr/bin/python3 -E -s /usr/local/libexec/agent-access-manager/production_gate_config.py recover

# 关闭：先删除持久意愿，再删除运行许可；重启不会自动恢复
/usr/bin/python3 -E -s /usr/local/libexec/agent-access-manager/production_gate_config.py disable
```

四个命令共用 root 排他锁与原子写入；enable 失败不会保留此前可写状态，disable 返回后恢复只读（已经转发的操作可能完成，须核对真实列表）。不要只删除 /run 许可：存在有效持久意愿时 timer 会重新核验。旧版 prepare/手动安装 v1 JSON 的流程不用于此版本。关闭或失败不得以 TEST_WRITES 替代。status 能验证运行许可、TLS 与 helper 实际能力；UI /capabilities 进一步以 HTTP 当前进程真实检查结果展示状态，POST 仍逐次独立验证。

## 重启恢复及异常状态

定时器在启动后约 15 秒运行，随后每次核验结束约 15 秒再次运行（实际延迟由服务启动及核验决定）。核验只在明确意愿存在时尝试生成许可；借助 HTTP Unix listener 的实际 SO_PEERCRED 和匿名 403 readiness 探测确定 HTTP PID，使用固定 systemd helper MainPID（socket activation 尚未启动时仅发出应用 UID 下的只读 list probe），校验命令、UID、进程启动时间、已审构建及字节、代次/配置、CA、TLS。上游兼容性与 readiness 通过降权到已有应用账号的只读 helper 查询验证，root 不执行用户上游代码、不接收设备修改命令。两次重新核对当前进程/配置，原子生成新的 boot/PID 绑定许可，验证 helper 能力；不是复制旧许可。应用或 helper 未就绪时保持只读，后续核验可自动恢复；版本、指纹、安装代次或受控配置失配会持久阻断旧意愿，须重新显式授权。其他失败（TLS 不通、服务未就绪、上游不兼容、权限异常）保持只读，不降低任何校验。

UI 只显示粗粒度状态：设备审批已启用、未启用、正在核验、授权条件异常当前只读、需要管理员重新授权。能力仍以实时 API 双门实际结果为准。核验进程中断、状态过期或缺失不能显示启用；不新增公网管理接口。管理员可查本机工具的 status 或 systemd 单元退出状态，不打印完整配置或设备数据。

## 升级、回退及卸载

在任何包升级、回退、卸载、外部 helper/上游更新之前，管理员必须执行 disable 并确认两种授权文件均已删除、三种写能力 false；停止并禁用恢复 timer，再按[升级回退指南](UPGRADE_ROLLBACK.md)操作。不要将运行许可或持久意愿纳入备份恢复；不同安装/版本不会自动继承。安装/升级回调重建代次，升级/卸载前删除代次，旧运行许可立即失效。正常同一安装重启不修改代次。旧版不认识 v2 许可。重新安装/升级/回退后先核对只读，只有独立审批才可启用新意愿。回调不执行 root 操作，也不删除真实 Codex Mobile 授权数据。

## 本地增量验收（用户待验收）

- 默认未授权，timer 启动后仍只读；确认 root 文件所有权/目录无可写别名，旧 v1 JSON 不生效。
- 在用户单独批准的已审核 production 应用授权一次，验证实际 iframe 三种能力，使用合成设备操作；分别正常重启 HTTP、helper、NAS（待服务就绪后等待 timer 或执行 recover），核对新 PID/boot 绑定、原意愿保留、真实授权记录未被重复修改。
- 在核验运行中执行 disable，返回后只读；再重启两服务/系统，确认无自动恢复。
- 模拟代码/版本/代次/settings/CA 失配、TLS 不可信、上游不兼容、异常 UID、服务启动顺序；确认只读，持久阻断的意愿即使恢复原内容亦不能自动启用。
- 停止 timer 或模拟失败，检查 UI 真实状态；管理员非同源/CSRF/revision/旧凭据拒绝路径仍正常。异常时禁用，记录脱敏信息并按审核方案回退。

云端测试仅代码级夹具；真实 fnOS/systemd、TLS、浏览器及设备测试尚未验收。系统服务启用或正式生产写入必须另行批准。
