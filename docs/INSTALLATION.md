# P4.2 FPK 安装候选（仅隔离验收）

本阶段没有批准生产安装或写门禁开放。应用中心安装、外部依赖配置、
设备管理能力启用是三个独立步骤。必须先在独立 fnOS 测试环境验收；
使用正式标识的包不能与生产同名应用在同一实例并存。

## 1. 构建

从 GitHub 检出评审提交，确保工作树干净。依赖 Linux、Git、Python 3.9+、
官方 fnpack 1.3.3（与 P4.1 实测一致）。官方文档入口
https://developer.fnnas.com/ （本轮直接页面未能读取；结构参考其公开开发者
仓库 https://github.com/FNOSP/fnos-developer-skill 与 P4.1 实测）。
先验证官方二进制来源、版本及 SHA-256；记录该值，不使用未知工具。

    python tools/build_fpk.py --stage-only --output /tmp/aam-stage
    # 仅隔离测试：VERIFIED_FNPACK_SHA256 为已独立核验的工具哈希
    python tools/build_fpk.py --unsigned-test --fnpack-sha256 "$VERIFIED_FNPACK_SHA256" --output /tmp/aam-fpk
    (cd /tmp/aam-fpk && sha256sum -c SHA256SUMS)

构建器读取 Git archive，白名单复制，统一全部 cmd 回调为 0755；
根 manifest/config、app/ui 与 app/server 分开，校验实际 FPK 的回调
模式及内层载荷；记录源码提交、版本、上游及补丁哈希、依赖版本、文件哈希和模式。
输入相同则 staging 内容一致；fnpack 可能带时间戳/签名随机性，
不承诺 FPK 字节级可复现。默认版本 0.1.0 是本阶段候选，不是 V1.0 发布；
升级前读取已安装版本，必要时用 --version 指定经确认的更高合法版本。
仓库缺失原有图标，使用简单候选图标，不替代品牌评审。仅声明 x86，ARM 未验证。
保持 codex-mobile-link、codex-mobile-link.Application、/app/codex-mobile-link。
包账户运行，Socket 在 TRIM_APPDEST/link.sock，PID 和生命周期锁在 TRIM_PKGVAR。

签名：P4.1 实际验证 fnpack build --nosign 本地安装，不能把 unsigned
称为正式签名包。正式签发需用户取得官方授权开发者证书，按官方流程
在受控构建机导入后使用 --signed（不传 --nosign）。构建器仅调用 fnpack，
不获取或保存证书/私钥。验收实际签名及 fnOS 接受情况，不绕过系统签名检查；
本阶段不发布 GitHub Release 或应用商店。

## 2. 隔离 FPK 安装及生命周期

通过测试 NAS 应用中心安装候选包；核对安装版本与 checksum。先预配非秘密
settings 文件，再启动。无 CA 时页面仍可启动，地址检查失败关闭，不降低 TLS 校验。
检查所有 cmd 回调实际 0755；启动返回成功且真正管理员页面可访问；缺少身份头
的 Socket 请求返回 403；停止后 PID 不运行、Socket 消失；重复启停；
启动失败（缺文件/权限/非法配置）不得留下可用假状态。
升级和卸载由 fnOS 负责包事务；回调只检查/停止本包，不修改外部服务或授权数据。
不以回调 exit 0 代替应用中心真实状态。失败先检查 status、PID、Socket、
应用中心事务；只清理确认属于本包的残留，不盲删活跃 Socket。
回调不会自动安装或卸载 root helper。

## 3. 配置外部依赖与 helper（独立管理员步骤）

独立安装并配置固定版本 Codex Mobile，确认 Node.js、HTTPS、WebSocket、
账户与数据所有者。使用 [兼容性与升级回退](UPGRADE_ROLLBACK.md)。
不自动升级 Node.js、安装其他依赖或更改授权记录。

仅管理员在专门批准的隔离维护窗口执行安装。先把已审核提交中必需文件
复制到管理员控制且全级父目录不可由应用/服务账号写入的 staging。
用 namei -l 逐层核对路径；目录 root:root 0755、普通代码和 unit root:root 0644，
配置 root:root 0644（只含非秘密）。不把 root helper 放在应用可替换目录。
已存在的文件先备份到 root 0700 私有目录，记录哈希与权限，不覆盖未审查配置。

| 源 | 目标 |
|---|---|
| adapters/fnos/device/device-service.py、device-query.mjs | /usr/local/libexec/agent-access-manager/ |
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

FPK launcher 不执行 settings shell 代码，根路径须可信；强制 HTTP 写门禁 0。
helper 默认 legacy、TEST_WRITES=0。固定补丁后的服务可选择 patched mode
进行只读查询（审核 root unit/drop-in，gate 为 0）；独立隔离功能验收可复用 P4.1
专用测试入口，不修改正式 FPK gate、不接触生产。生产写操作须另行批准。
旧版继续走 legacy 查询；指纹不符明确不可用。安装、升级及回退不开启写。
