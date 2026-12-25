# P4.2.1 固定隔离构建及部署约束（待真实 fnOS 复验）

只在经批准的独立验收实例执行。所有产物为候选；没有授权生产部署或写门禁。
不在生产 NAS 上尝试未经验证的路径映射；任何冲突、别名、符号链接、账号复用、
不符合 fnOS 的路径或权限即停止，不通过放宽校验解决。

## 统一配置

`tools/build_profiles.py` 定义两个闭合配置，构建器只接受
`--profile production|isolated-test`，不接受任意路径或应用 ID 覆盖。
业务源码相同，构建时仅绑定固定资源并生成隔离保护代码、外部 helper/unit、
配置示例与 profile.json。实际应用安装由 fnOS 管理，构建器不执行安装。

| 项目 | production | isolated-test |
|---|---|---|
| App ID / 包账号与组 | codex-mobile-link | aam-isolated-test |
| 桌面入口 | codex-mobile-link.Application | aam-isolated-test.Application |
| gatewayPrefix | /app/codex-mobile-link | /app/aam-isolated-test |
| HTTP Socket | TRIM_APPDEST/link.sock | 独立 TRIM_APPDEST/link.sock |
| PID、锁、生命周期 | TRIM_PKGVAR | 独立 TRIM_PKGVAR |
| 上游服务账号与组 | nas-codex | aam-iso-codex（独立非 root UID/GID） |
| 上游源码 | /home/nas-codex/codex-mobile | /srv/aam-isolated-test/codex-mobile |
| 上游数据 / 内层 Socket | 上游 data/ | /srv/aam-isolated-test/codex-mobile/data（0700）及 device-admin.sock（0600） |
| 配置 | /etc/agent-access-manager | /etc/aam-isolated-test |
| 可信 helper | /usr/local/libexec/agent-access-manager | /usr/local/libexec/aam-isolated-test |
| 外层 device/token Socket | /run/codex-mobile-link-{device,token}.sock | /run/aam-isolated-test-{device,token}.sock |
| systemd helper service/socket | codex-mobile-link-{device,token}.* | aam-isolated-test-{device,token}.* |
| HTTPS 探测端口 | 3443 | 43443（预先确认未占用） |
| 日志、临时目录 | 既有配置 | 各独立 unit journal、PrivateTmp；上游单独 /var/log/aam-isolated-test、/var/tmp/aam-isolated-test |
| root repair | 保留既有可选功能 | 禁用（需另行独立 nginx/CA 修复链路验收，不能调用生产 repair） |
| HTTP/helper 写门禁 | 0/0 | 0/0 |

## 隔离部署步骤（本地 Codex 执行，不是自动安装器）

1. 从评审 Commit 按 [安装指南](INSTALLATION.md) 构建 isolated-test FPK，
   核验 SHA256SUMS 和 deployment/SHA256SUMS。保留 profile.json。先核对目标 fnOS
   能实际分配独立应用账号、组、安装目录和 PKGVAR；所有路径必须绝对、无符号链接
   且包含完整 aam-isolated-test 路径组件，不能处于生产目录或指向生产资源。
   fnOS 若只提供符号链接路径，当前版本会拒绝，须先评审厂商实际可信路径映射。
2. 以独立非 root 用户 aam-iso-codex 和组创建测试实例，确认与生产、包账号 UID/GID
   不同，端口/Socket/units/目录均无冲突。使用 prepare_upstream.py 从固定源码准备
   候选（见 [升级与回退](UPGRADE_ROLLBACK.md)），固定 lockfile npm ci。仅使用虚拟
   设备、独立数据、独立测试口令及测试证书；禁止复制生产配置、授权记录或凭据。
   代码及入口的父目录 root:root 且不可由服务账号写；data/ 为测试服务账号 0700；
   测试 codex.config.json 为该账号持有的独立非链接文件。使用独立上游 unit（名称
   aam-isolated-test-upstream.service），WorkingDirectory 指向上述测试源码目录，
   User/Group=aam-iso-codex，设置 CODEX_DATA_DIR 为上述 data/，
   CODEX_DEVICE_ADMIN=1 仅用于已评审补丁模式；TMPDIR、日志和工作区均独立。
   端口及 TLS 前置代理仅通过实际固定上游的受支持配置设置，确认端口 43443，绝不使用生产
   nginx 容器/证书或生产服务。上游服务配置仍需本地按真实配置格式审查，不能猜测。
3. 安装包与 helper 为独立事务：先核对独立资源无既有实例；按生成 profile 将
   deployment/helpers 文件安装到可信 helper 路径，将 deployment/systemd 文件以
   root:root 0644 安装为独立 unit。严禁执行来自包账号可写目录的 root 代码。
   /etc/aam-isolated-test/settings.env 从生成示例创建为 root:root 0644；
   仅 AAM_ADMIN_UID、AAM_INTERFACE、AAM_DEVICE_ADMIN_ORIGIN、AAM_DEVICE_ADMIN_MODE
   等常规字段可按实际测试配置，端口和 CA 路径不得变更。
   独立 DER CA 放 /etc/aam-isolated-test/ca.cer，root:root 0644。
   token helper 默认 AAM_ADMIN_UID=1000；如需变更，由管理员评审独立 unit drop-in
   使其与 gateway 管理员 UID 一致，不加载任意 shell 环境文件。
4. 先以只读方式核对生成文件及安装位置：
   `python tools/check_deployment.py --isolated-bundle /path/to/output/deployment`。
   再核验有效 systemd unit、drop-in、账号、父目录、Socket 权限、测试实例/
   上游指纹及可信路径。该工具仅静态检查，不证明网关、运行态、上游环境安全；
   任何一项不符即停止。不得改生产 unit 或启用生产门禁。
5. 在真实应用中心使用独立标识手动安装，通过 P4.2 验收表。包启动器强制 HTTP
   写门禁 0；生成 helper 默认 legacy/0，patched 查询须先验证实际上游。
   三种写操作的 1/1 隔离测试继续使用此前独立测试夹具，不修改正式 FPK 或将
   专用测试门禁注入实际安装。原生设备审批和 CLI 测试只允许操作合成测试记录。
6. 升级、卸载、回退只针对同 profile 的包与匹配的 deployment 指纹；核对目标应用
   ID/账号/path/unit，停止隔离服务并按 fnOS 支持的方式回退。只清理确认属于该测试
   实例的资源，绝不自动恢复旧授权凭据、删除生产数据、覆盖生产 helper。跨 profile
   安装/回退不支持。未通过真实 fnOS 安装和完整链路验收不得发布。

隔离 profile 的生成、别名拒绝、默认只读及归档验证已可做云端测试；实际平台
路径映射、账号产生、独立上游服务、真实 unit 激活和包含签名的包格式均待本地验证。
此阶段不增加自动部署服务、自动升级或新认证数据库。
