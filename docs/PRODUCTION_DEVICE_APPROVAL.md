# Agent Access Manager 设备审批使用与生产写门禁

## 日常使用

以已配置的 fnOS 管理员从经信任的 HTTPS 入口登录，打开桌面上的 **Agent Access Manager**。在「设备授权管理」区域刷新列表，查看待审批及已授权设备。按钮可用性由后端实时安全条件决定。

- 批准：核对独立设备发起的待审批申请，点击批准并确认；设备按 Codex Mobile 原有认证流程取得授权。
- 拒绝：对目标待审批申请点击拒绝并确认；设备若再次申请，需要重新进入正常认证流程。
- 撤销：核对目标已授权设备并点击撤销；已撤销的凭据及相关连接由原有认证机制处理。
- 每次操作后刷新状态，遇到部分成功、超时或不确定结果时先核对最新真实列表，避免盲目重复操作。

新安装或重启后默认生产只读。经管理员授权开启写门禁时，应使用下文正式 root 管理的许可流程。终端 HTTPS 信任和无域名 IPv6 配置参见 [私有 CA 与 IPv6 HTTPS](PRIVATE_CA_IPV6.md)。

## 许可机制与配置参考

基线 P4.3 只读验收 Commit 2cf48a16fe9a6ad387d78536b073f1fd69144787。
本轮是开发及隔离验收授权，不批准在生产 NAS 上开启。不上架商店、不发布 Release。
实际审批后端、上游补丁、UI/DTO、revision、管理员、CSRF 和 Unix 权限机制不变。

## 路径及职责

- production 默认关闭；HTTP launcher 仍强制 TEST_WRITES=0；
  production helper 也忽略 TEST_WRITES，即使被设置为 1。isolated-test
  构建的固定 profile 保留原有独立测试开关，不能读取生产许可。
- 共享 `production_gate.py` 随同一生产构建分别进入 app/server 与 root
  管理的 helper bundle；`check_deployment.py` 核验 root helper 字节及父目录。
- 生产许可固定为 `/run/agent-access-manager/device-approval.json`。
  不读任意环境变量、用户目录、HTTP 参数或自定义配置路径作为许可；
  root:root 0644 普通单链接文件、全级目录 root 管理且不可由组/其他写入，
  逐级 no-follow 打开。无文件、无权限、解析异常、重复/未知字段、任一
  flag 为 false、角色 UID、进程或版本/指纹不匹配均拒绝写。
- HTTP、helper 均独立读取两个 flag，且均要求两个标志为 true；helper 对真实
  SO_PEERCRED 继续校验包 UID，对生产修改再核对 HTTP PID。helper 仅在
  patched mode 且真实上游指纹匹配时才可能修改，保留 revision 等先决条件。
  HTTP 仅通过合法同源管理员/CSRF 请求转发；helper 不新增网络能力。
- 许可绑定来源 Commit、版本、app build-info、两端代码与共同 policy
  SHA-256、boot ID、应用/helper 的真实 PID 与启动时间。两进程在启动时
  记录自身代码指纹。运行中关闭/替换许可即时生效（在实际转发前再次检查）；
  任一进程重启、PID 复用、代码变化、升级、回退、重启 NAS 均需重新审核授权。
  上述机制不撤回已转发的操作，也不防御已取得同一账号进程内任意代码执行的攻击者；
  可信代码、fnOS 网关和账号隔离仍是必要边界。
- 根授权文件不由 FPK、生命周期脚本、服务或浏览器创建；不存在自动启用或重新启用。

## 可信 Origin 与 TLS（必须先通过）

P4_3_FINAL_ACCEPTANCE_REPORT.md 已证明真实 fnOS 管理员顶层/注册 iframe
及浏览器请求的 Origin 精确相等，Sec-Fetch-Site=same-origin，网关拒绝匿名
伪造管理员头。报告中的直接公网 IPv6 入口曾使用精确 SPKI 例外，证书主机名和
通常浏览器信任仍需确认；**该例外不是正式生产写授权依据**。
本仓库不记录用户实际 IPv6、域名、Cookie、Token 或证书私钥。

在真实管理员浏览器中使用正常可信 HTTPS（无证书忽略/例外），核对顶层、
iframe、实际无修改请求 Origin 和网关身份清洗证据；使用浏览器序列化得到的
唯一 HTTPS Origin（无路径、尾斜杠、通配符、用户信息、query/fragment；
IPv6 用方括号、标准压缩及实际非默认端口）。不得从客户端 Host/转发头猜测。
证书须匹配入口主机名/IP SAN 且正常信任链和有效期通过。必要时用用户确认的
正式 HTTPS 域名和受信任 CA；不能为直接 IPv6 不匹配而关闭校验。

系统默认信任库可用时不传 --use-ca；若 fnOS 用独立可信 CA，由 root 将
已审核公开 PEM CA 安装到固定 /etc/agent-access-manager/device-approval-ca.pem，
root:root 0644，全级目录可信，且浏览器正常信任该 CA。使用 --use-ca
绑定其 SHA-256；不放私钥，不接受浏览器例外。根配置生成器及 HTTP
请求校验均以 ssl.create_default_context + server_hostname 做正常 TLS
验证；HTTP 也必须能通过网络访问该精确入口，如果本机 IPv6 回环、DNS、
证书、CA 或防火墙导致验证不通过即拒绝。外层 helper 仍为 AF_UNIX-only；
不探测公网，不放宽 RestrictAddressFamilies。
IPv6 或入口变化后关闭许可，重新取得真实同源证据、合法证书及评审，重新生成。
UI 能力仅反映当前后端许可，不能证明正在浏览的每个入口有效；POST 必须再次比对。

## 启用前置条件（此阶段仅允许独立验收实例）

1. 在**独立 fnOS 测试实例**安装 production profile（保留原 production
   标识以走真实代码路径；绝不在已有生产 NAS 使用同名应用进行开发测试）。
   使用合成设备和独立测试数据，按安装指南重新构建与核验 FPK、SHA256SUMS、
   deployment/SHA256SUMS、可信 helper 及上游补丁指纹。isolated-test
   不能作为 production 授权路径的实机验收替代。
2. 本地管理员核验实际应用安装路径（非 symlink，末尾为
   @appcenter/codex-mobile-link）、生产 helper root 路径、可信目录、有效
   systemd unit/drop-in、包账号/服务账号真实 UID、Socket 权限、实际管理
   iframe 及网关身份。保持 TEST_WRITES=0；helper 独立 root 审核 drop-in
   选择 AAM_DEVICE_ADMIN_MODE=patched、AAM_DEVICE_ADMIN_REVIEW_QUERY=0。
   重启两个相关进程后首先验收只读。
3. 将同一经过评审的生产 FPK 外层 build-info.json（含 deployment_files）
   复制到 root 管理且所有父目录不可被普通账号写入的路径（不使用未经校验
   的安装目录自报信息）；审核 tools/production_gate_config.py 和其依赖
   的共享 policy 源码，放在管理员控制的可信 checkout 中运行。
   通过 fnOS 真实包 PID/服务状态获得 HTTP PID、helper MainPID；不要使用
   浏览器提供的 PID 或未经核验的 pidfile。核对 /proc/PID/cmdline、UID、
   进程对应路径、版本与实际 FPK。工具再次核验已审 FPK 的 app build-info、
   launcher/HTTP/policy、helper/query/policy 文件指纹和当前 PID。
4. 工具只生成**惰性候选 JSON**至 stdout，不写生产许可、不重启服务。
   未完成所有评审或无明确用户批准，不执行实际安装许可步骤。

## 手动启用或单门验收（仅经批准的管理员）

以下变量由本地 Codex 从已核验环境填写；绝不提交实际值到 GitHub。
运行前必须核对所有目录和文件均 root 管理、没有 symlink，尤其 /run/agent-access-manager；
默认文件缺失已经是只读，无需安装任何配置。先将当前授权删除并确认只读。

    # 在可信 checkout 中以 root 操作，以下为示意；先核对路径和权限。
    test ! -L /run/agent-access-manager || exit 1
    install -d -o root -g root -m 0755 /run/agent-access-manager
    umask 077
    candidate=$(mktemp /run/agent-access-manager/.candidate.XXXXXX)
    python3 tools/production_gate_config.py prepare \
        --approved-build-info "$REVIEWED_BUILD_INFO" \
        --app-dir "$VERIFIED_APP_DIR" --http-pid "$HTTP_PID" --helper-pid "$HELPER_PID" \
        --origin "$VERIFIED_HTTPS_ORIGIN" --http --helper > "$candidate" || {
        rm -f -- "$candidate"; exit 1;
    }
    # 使用独立受信任 CA 时，上述 prepare 加 --use-ca。
    # 只有在确认候选内容、授权范围与真实验收条件后执行原子切换：
    chmod 0644 "$candidate"
    mv -T -- "$candidate" /run/agent-access-manager/device-approval.json

不加 --http/--helper 生成 0/0；只加其中一个生成单门状态（只读）；
仅两项均加且用户批准实际启用才会产生 1/1。默认文件不存在或 0/0。
候选为 root:root；如实际 mv -T 不受平台支持，先停下使用等效的受支持
原子替换方式，不使用不可信软链。候选内容含实际 Origin/主机路径/PID，
只在受控本地存放，不上传、备份恢复或发送到日志。
准备失败不修改原文件；因此先关闭原许可，避免保留旧授权。

## 关闭、查询状态及升级回退

关闭（经批准的管理员在经过核验的固定 /run 路径删除根授权文件）：

    rm -f -- /run/agent-access-manager/device-approval.json

已提交上游的操作可能完成，必须刷新真实列表；不自动重试。
正常只读状态下无需重启；验证真实 iframe 的 /capabilities 和 /devices
均显示三种修改能力 false，测试修改请求不被转发。状态查询：

    python3 tools/production_gate_config.py status

status 对缺失/无效许可返回非零、“authorization unavailable or invalid”，
正确授权输出 http/helper 标志、绑定检查和 TLS 检查，不输出凭据或 Origin。
同时实际请求 /capabilities 才能验证 helper patched、上游指纹、HTTP/TLS
运行状态；静态 status 不代表真实会话已获准写。
升级、回退、卸载、重启之前必须先清除许可并验收 0/0，旧许可绝不参与备份
恢复。切换后先完成只读回归，再单独申请启用批准。

## 本地增量验收

对独立 production 实例用虚拟设备、测试账号和可信证书分别验证 0/0、1/0、0/1、
1/1，错误 UID/PID 与真实非管理员/伪造 Origin、证书不可信、配置漏失/非 root/
可写/符号链接/指纹错误、任一进程重启、关闭后恢复只读；分别验证批准、拒绝与
撤销的真实状态及原有 revision/旧凭据与会话失效。确认不自动重试。
隔离测试 profile 仍使用独立测试夹具，生产不允许 TEST_WRITES 代替正式授权。
云端仅以合成进程/配置/上游/Socket 夹具验证 production 分支，不能视为
真实 fnOS、TLS、systemd 或生产启用验收通过。
