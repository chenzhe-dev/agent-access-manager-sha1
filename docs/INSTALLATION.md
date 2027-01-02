# Agent Access Manager 安装与源码构建指南

Agent Access Manager（AAM）V1.1.0 使用 fnOS 应用中心安装 FPK。应用安装、外部依赖和 helper 配置、设备审批写授权分别由管理员管理。

## 1. 获取安装包或从源码构建

V1.1.0 Release 提供完整 Git 源码归档、production deployment 附件及 SHA256SUMS；不提供公开预编译 FPK。已有安装参考 [升级交接](V1_1_0_UPGRADE.md)。证书诊断需要 NAS 的 /usr/bin/openssl 和 CPython 证书解码器，见 [证书管理](CERTIFICATE_MANAGEMENT.md)。

符合平台公开分发条件的预编译安装包可从对应 GitHub Release 获取，并附带 `SHA256SUMS`、`build-info.json`、同版本 `deployment` 附件。下载后先校验 FPK 和 deployment 文件，再通过 fnOS 应用中心手动安装。本次不申请飞牛开发者证书；完整源码和构建指南独立发布，未签名本地调试包由用户在自己管理的设备上构建使用。

两种交付渠道共用 `tools/build_fpk.py`：GitHub Releases 下载已验收 FPK，
或从同版本源码自行构建。要求 Linux、Git（检出/生成源码归档）、Python 3.9+、
官方 fnpack 1.3.3（P4.2 实测）。先核验厂商工具来源、版本及 SHA-256；
不得使用未知二进制或仅用其自报哈希证明来源。Node 24、systemd 仅为外部服务依赖。
无 fnpack 时只能构建 staging，不能宣称有真实 FPK。

    # 生产身份：仅构建 staging，或生成仅限本地调试的未签名包
    python tools/build_fpk.py --profile production --version 1.1.0 --stage-only --output /tmp/aam-prod-stage
    python tools/build_fpk.py --profile production --version 1.1.0 --unsigned-test --fnpack-sha256 "$VERIFIED_FNPACK_SHA256" --output /tmp/aam-prod-diagnostic
    (cd /tmp/aam-prod-diagnostic && sha256sum -c SHA256SUMS)
    (cd /tmp/aam-prod-diagnostic/deployment && sha256sum -c SHA256SUMS)

    # 独立测试身份：唯一固定隔离配置
    python tools/build_fpk.py --profile isolated-test --stage-only --output /tmp/aam-iso-stage
    python tools/build_fpk.py --profile isolated-test --unsigned-test --fnpack-sha256 "$VERIFIED_FNPACK_SHA256" --output /tmp/aam-iso-fpk
    (cd /tmp/aam-iso-fpk && sha256sum -c SHA256SUMS)
    (cd /tmp/aam-iso-fpk/deployment && sha256sum -c SHA256SUMS)

从干净 Git checkout 可直接执行；完整源码发行归档使用带 Git commit PAX
comment 的 tar 或 tar.gz，允许单层顶级目录。发行方应随源码归档提供独立
SHA-256 文件。可从对应评审提交生成：

    git archive --format=tar.gz --output=/tmp/aam-source.tar.gz HEAD
    sha256sum /tmp/aam-source.tar.gz
    # 独立解压完整归档，进入解压根目录（不需要 .git）
    python tools/build_fpk.py --source-archive /tmp/aam-source.tar.gz --source-archive-sha256 "$VERIFIED_SOURCE_SHA256" --profile production --version 1.1.0 --unsigned-test --fnpack-sha256 "$VERIFIED_FNPACK_SHA256" --output /tmp/aam-source-fpk

归档必须携带可核验的源码 Commit 元数据，工具与归档中构建脚本字节一致。
不接受没有 commit 元数据的 ZIP/普通压缩包，不猜测版本；SHA-256 来自经独立
核验的发布记录，而非信任未经验证的下载。output 必须不存在；stage-only 中
的 deployment 是独立 helper 交付目录，不是 FPK 内部载荷，不手工直接对输出打包。
实际 FPK 构建在临时、白名单 staging 中调用 fnpack；所有 cmd 回调统一 0755。
根 LICENSE、内层 app/LICENSE 和 app/NOTICE 均按源文件哈希及模式验证。
真实 fnpack 1.3.3 会重排 manifest 并生成 app.tgz MD5 checksum；严格比较全部
字段（只允许格式空白和该校验字段变化），最终 build-info 记录原始及实际
manifest SHA-256、app.tgz SHA-256、fnpack SHA-256、源码与补丁指纹。
内容级复现以同版本输入、业务文件、权限、元数据及安全配置一致为准；
压缩时间戳或签名可能导致 FPK 字节差异，逐包校验 SHA-256，不承诺字节级复现。

本版本默认包版本为 1.1.0，只声明 x86，ARM 未验证。
生产标识仍为 codex-mobile-link，不改变既有生产配置和权限主体。
隔离标识及独立 helper 开始安装前，先按 [隔离构建与部署约束](P4_2_ISOLATED.md)
完成路径、账号、数据和 unit 验证；不得把生产标识包安装至同名生产实例。

### 签名与手动交付

V1.0 不上架官方应用商店，不以取得开发者证书为单独目标。实际目标 fnOS
版本的手动安装/验签政策决定可交付形式。P4.1 只证明本地调试 unsigned
包曾被接受；P4.2 fnpack --nosign 明确提示仅本地调试、不得分发。
`--unsigned-test` 产物名称含 UNSIGNED-TEST，仅供受控本地调试，
**不得作为 GitHub Releases 正式发行包**。诊断失败包不得安装或发布。

若目标政策要求或支持正式签名，管理员应采用厂商支持的证书申请/导入及
验签流程（具体命令须在目标系统按当期官方说明复核），在受控构建环境
按最小权限保存私钥、禁止写入 Git、FPK、日志、命令参数或源归档；构建器仅
调用已核验 fnpack，不取得或保存证书/私钥。生产签名候选命令：

    python tools/build_fpk.py --profile production --version 1.1.0 --signed --fnpack-sha256 "$VERIFIED_FNPACK_SHA256" --output /tmp/aam-signed-candidate

该命令请求 fnpack 签名，不保证验签成功。未知签名归档成员将被拒绝，
须依据真实受支持格式评审后再适配，不降低完整性校验。真实签名及无签名
正式手动安装政策由目标 fnOS 决定；不具备公开分发条件的 FPK 仅限符合厂商要求的本地使用。GitHub 源码发布与 FPK 公开分发独立。生产部署及开启写门禁须由设备管理员授权。

## 2. 手动安装及生命周期

使用满足目标平台签名及手动安装要求的正式 FPK，在应用中心手动导入安装。测试包仅用于独立或明确批准的本地实例。核对安装版本与 checksum。先预配非秘密
settings 文件，再启动。无 CA 时页面仍可启动，地址检查失败关闭，不降低 TLS 校验。
检查所有 cmd 回调实际 0755；启动返回成功且真正管理员页面可访问；缺少身份头
的 Socket 请求返回 403；停止后 PID 不运行、Socket 消失；重复启停；
启动失败（缺文件/权限/非法配置）不得留下可用假状态。
升级和卸载由 fnOS 负责包事务；回调只检查/停止本包及更新/清除本包安装代次，不修改外部服务或真实授权数据。
不以回调 exit 0 代替应用中心真实状态。失败先检查 status、PID、Socket、
应用中心事务；只清理确认属于本包的残留，不盲删活跃 Socket。
回调不会自动安装或卸载 root helper。

## 3. 配置外部依赖与 helper（独立管理员步骤）

以下固定路径表为 production 配置说明；隔离包不得照用生产路径，须使用独立生成的 deployment 目录及 [隔离约束](P4_2_ISOLATED.md)。

独立安装并配置固定版本 Codex Mobile，确认 Node.js、HTTPS、WebSocket、
账户与数据所有者。使用 [兼容性与升级回退](UPGRADE_ROLLBACK.md)。
不自动升级 Node.js、安装其他依赖或更改授权记录。

仅管理员在批准的维护窗口执行安装。先把同一构建中已审核的 deployment 文件
复制到管理员控制且全级父目录不可由应用/服务账号写入的 staging。
用 namei -l 逐层核对路径；目录 root:root 0755、普通代码和 unit root:root 0644，
配置 root:root 0644（只含非秘密）。不把 root helper 放在应用可替换目录。
已存在的文件先备份到 root 0700 私有目录，记录哈希与权限，不覆盖未审查配置。

| 源 | 目标 |
|---|---|
| adapters/fnos/device/device-service.py、device-query.mjs | /usr/local/libexec/agent-access-manager/ |
| adapters/fnos/server/production_gate.py（同一构建的 deployment/helpers/production_gate.py） | /usr/local/libexec/agent-access-manager/ |
| V1.1 指令 22 production deployment/helpers/production_gate_config.py | /usr/local/libexec/agent-access-manager/ |
| V1.1 指令 22 production deployment/systemd/codex-mobile-link-authorization.service、.timer | /etc/systemd/system/ |
| adapters/fnos/server/token-server.py | /usr/local/libexec/agent-access-manager/ |
| deploy/systemd/codex-mobile-link-device.*、codex-mobile-link-token.* | /etc/systemd/system/ |
| deploy/settings.env.example（人工填写） | /etc/agent-access-manager/settings.env |
| 可选 adapters/fnos/repair/repair.py、adapters/fnos/server/linkprobe.py | /usr/local/libexec/codex-mobile-link/ |
| 可选 deploy/systemd/codex-mobile-link-repair.* | /etc/systemd/system/ |

使用 install -o root -g root -m 0644 SOURCE TARGET 安装审核文件，事先创建并
核验安全目录。不要将整个可写 Git 工作区供 root 执行。包账号/组 codex-mobile-link
与服务账号 nas-codex 必须是不同非 root UID。token 和 device Socket 均 0660，
验证对端真实包 UID；helper 由 nas-codex 运行。修复 Socket 0600 仅包账户，
触发固定 root 证书修复，不参与设备审批，默认不启用修复。

    python tools/check_deployment.py
    systemd-analyze verify /etc/systemd/system/codex-mobile-link-{token,device}.{service,socket}
    # 审核有效 unit/drop-in、确认两个写门禁均为 0 后
    systemctl daemon-reload
    systemctl enable --now codex-mobile-link-token.socket codex-mobile-link-device.socket

仅检查过滤后的属性（User、Group、FragmentPath、DropInPaths、ActiveState、
SubState、ExecMainStatus）；不要打印完整 Environment、请求头或配置。
helper 异常退出由 systemd 恢复，不自动重发修改请求。root 修复需额外隔离验收。
若目标路径或账号不同，停下评审，不通过放宽权限解决。

## 4. 设备审批启用边界

FPK launcher 不执行 settings shell 代码，根路径须可信；仍强制
TEST_WRITES=0。production 构建在 HTTP 和 helper 均不使用 TEST_WRITES
作为写授权；默认 root 持久授权与运行许可文件均缺失，保持 0/0 只读。V1.1 恢复 timer 须由管理员独立安装和启动，仅恢复已审同一安装的有效持久授权；启动 timer 不等于授权。旧版 v1.0.2 不具备自动恢复。
helper 默认 legacy、TEST_WRITES=0。固定补丁后的服务可选择 patched mode
进行只读查询（审核 root unit/drop-in，授权文件缺失）；独立隔离功能验收
使用 isolated-test 业务夹具，保持既有隔离开关，不接触生产。
旧版继续走 legacy 查询；指纹不符明确不可用。安装、升级及回退不得开启写。

生产写授权的正式配置、TLS/Origin 证据要求、启用、关闭、重新核验与状态查询见
[生产设备审批启用指南](PRODUCTION_DEVICE_APPROVAL.md)。
源码发行不代表已批准生产启用。按 [V1.1.0 中文升级交接](V1_1_0_UPGRADE.md) 在用户明确授权的目标原应用完成只读和运行安全检查，敏感写操作另行批准。默认不额外创建隔离应用。

### 正式源码归档与 deployment 附件的复现（维护者）

从干净的同版本 Git checkout（正式标签）执行：

```sh
python3 tools/build_release.py --version 1.1.0 --output /tmp/aam-v1.1.0-release
(cd /tmp/aam-v1.1.0-release && sha256sum -c SHA256SUMS)
```

该工具以 git archive 保留 Commit，分别从 checkout、解压归档构建 production / isolated-test staging 并比较每个文件和权限，生成 production deployment（含 helper、root 核验 worker/timer、非秘密配置、许可证、版本和内外层 SHA-256）；不生成或安装 FPK，不修改 NAS、不签名、不发布。压缩工具版本可能改变归档字节，内容和提交需一致。
