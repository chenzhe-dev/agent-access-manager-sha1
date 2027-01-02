# Agent Access Manager v1.1.0 中文升级部署及本地 Codex 交接

## 目标和安全边界

升级用户现有的 fnOS 应用（内部 ID `codex-mobile-link`），名称 Agent Access Manager、Logo、应用目录由平台管理。不要额外创建隔离应用；若平台或数据风险无法安全解决，停止并请用户决定。云端只发布源码，不操作生产 NAS。部署须由用户明确批准；正式审批写入、证书替换、信任库变更均为独立授权。

本版固定 Codex Mobile 0.1.0 commit `a6a8c7fe61b016985848271ea0edb0fc83a80988`、tree `2f4f13b9119a1cdfdbcd22d725f973cea67d74ae`；完整 v3 管理补丁 SHA-256 `2c0bdee2d30b6aeef7a4e3e7c6b0545f4031c01026330f0ea47786f2360eaa2b`。不能把 v3 叠加于 v2；AAM、helper、上游管理协议必须匹配。旧上游仍为实际认证与授权唯一来源。源码发行、应用安装、实际功能验收、正式写权限状态分别记录。

## 1. 获取正式发行并构建（不操作生产服务）

需要 Linux/x86、Git、Python 3.9+、官方 fnpack 1.3.3（来源和 SHA-256 独立核验）、Node 24（上游外部依赖）、systemd、OpenSSL CLI；实际 fnOS 支持政策由管理员确认。当前 Release 不提供公开 FPK。使用管理员控制的构建目录，执行：

```sh
set -eu
umask 077
WORK="$(mktemp -d)"
cd "$WORK"
BASE=https://github.com/chenzhe-dev/agent-access-manager-sha1/releases/download/v1.1.0
for file in agent-access-manager-v1.1.0-source.tar.gz agent-access-manager-v1.1.0-deployment.tar.gz SHA256SUMS; do
  curl --fail --location --proto '=https' --tlsv1.2 --output "$file" "$BASE/$file"
done
sha256sum -c SHA256SUMS
SOURCE_SHA="$(sha256sum agent-access-manager-v1.1.0-source.tar.gz | cut -d' ' -f1)"
mkdir source
tar -xzf agent-access-manager-v1.1.0-source.tar.gz -C source
tar -xzf agent-access-manager-v1.1.0-deployment.tar.gz
(cd deployment && sha256sum -c SHA256SUMS)
gzip -dc agent-access-manager-v1.1.0-source.tar.gz | git get-tar-commit-id
cat deployment/release-info.json
cd source
python3 tools/build_fpk.py --source-archive "$WORK/agent-access-manager-v1.1.0-source.tar.gz" \
  --source-archive-sha256 "$SOURCE_SHA" --profile production --version 1.1.0 \
  --stage-only --output "$WORK/staging"
(cd "$WORK/staging/deployment" && sha256sum -c SHA256SUMS)
```

核对归档内 Commit 与 GitHub Release 标签指向一致、deployment/release-info.json 与 staging/app/build-info.json 中 source_commit/version/upstream_commit/patch_sha256 一致。逐一比对生成的 deployment/helpers、systemd、profile.json、settings.env.example 与发布附件；发布附件额外有版本清单和许可证，不用于运行配置。确认后用已独立核验的官方 fnpack 的实际哈希和目标平台支持的模式构建。

```sh
# VERIFIED_FNPACK_SHA256 必须来自独立核验，不可仅以工具自报或任意下载文件为依据。
# 当 fnOS 支持管理员自行构建的未签名本地安装，且用户批准时：
python3 tools/build_fpk.py --source-archive "$WORK/agent-access-manager-v1.1.0-source.tar.gz" \
  --source-archive-sha256 "$SOURCE_SHA" --profile production --version 1.1.0 \
  --unsigned-test --fnpack-sha256 "$VERIFIED_FNPACK_SHA256" --output "$WORK/fpk"
(cd "$WORK/fpk" && sha256sum -c SHA256SUMS)
(cd "$WORK/fpk/deployment" && sha256sum -c SHA256SUMS)
```

需要签名时按平台支持方式选择 `--signed`（不使用 --unsigned-test），核验真实签名及产物；无法安装则停止，不绕过签名或权限。保留外层 build-info.json、FPK、生成的 deployment 及校验值；不能以 staging 代替 FPK。详见 [安装指南](INSTALLATION.md)。

## 2. 本地 Codex 实际部署指令（复制本节执行）

**前置条件：由用户明确批准现有 NAS 原应用的升级维护窗口；本地 Codex 需能访问该 NAS 与实际应用中心。** 先以只读方式识别实际 AAM 版本/内部 ID/安装目录、fnOS 版本、管理 Origin、上游 checkout/service、Node、fnpack、应用账号与服务账号、unit/drop-in、配置/数据位置、证书及旧批准状态。不采集或回传秘密。若当前不是预期 v1.0.2 或已审核兼容版、上游树/已安装补丁无法确认、权限或平台不符合，报告并停止。

1. 在用户批准后的维护窗口完成第 1 节独立构建；核验 v1.1.0 源码和部署附件哈希、同 Commit、协议 v3、固定补丁和 FPK build-info。保留 v1.0.2 已审核源码、部署附件、旧 FPK 与原有上游源文件；准备 root 私有备份，确认真实备份可读/可恢复、空间足够。记录权限和脱敏数量/哈希，备份配置、证书及私钥（仅管理员私有存储）、真实授权及推送数据、工作区、已有备注目录；不得上传到 GitHub/日志。不恢复任何历次运行许可或持久意愿。
2. **关闭旧写许可，确认只读后才更新。** v1.0.2 仅运行许可：使用旧版已审核关闭步骤，确认 `/run/agent-access-manager/device-approval.json` 已安全失效/移除且两个角色都拒绝写；若已部署 V1.1 工具，使用 `/usr/bin/python3 -E -s /usr/local/libexec/agent-access-manager/production_gate_config.py disable`，确认意愿和运行文件均已删除。存在 timer 时停止并禁用 `codex-mobile-link-authorization.timer`；等待在途修改完成，核对真实列表。绝不能以 TEST_WRITES 或旧许可替代。发现异常保持停用并停止。
3. 固定上游准备：从已核验干净原始源码 checkout 执行 `python3 tools/prepare_upstream.py /实际/干净/固定上游目录 "$WORK/codex-v3-candidate"`。只有独立验证过相同 tree 的重建快照才加 `--allow-verified-tree`。核验候选的 AAM-PATCH-PROVENANCE.json、patch hash、变化前后哈希及 lockfile；当前 v1/v2 补丁必须先按旧版已核验源码做差异比较，在停止服务后使用审核候选源文件切换；不直接在运行目录叠加 v3。先验证已安装各旧源文件与旧版候选对应，未知修改停止评审。仅切换已审核变化源文件（含应删除的旧补丁独有文件），不覆盖用户的真实配置、data/、TLS、node_modules、工作区，不升级依赖；需要调整依赖先审核 lockfile，保留服务账号和权限。
4. 停止 AAM（应用中心）及相应 upstream、helper socket/service，确认授权单写者已停止。以目标应用中心提供的原应用升级方式导入本地 FPK，核对应用 ID、版本与安装代次。优先直接升级，不卸载、不删除数据、不另建 app。平台不支持原位升级时停止，先确认备份/恢复、用户明确批准才使用受支持的卸载重装或替换方式。不得绕过平台验签或安装策略。
5. 从同一次 FPK 构建的 `$WORK/fpk/deployment` 安装匹配的可信 helper 与 systemd 单元；比对发布附件对应文件。root 控制、全级父目录不可由应用/服务账号改写；目录 0755，文件 root:root 0644。使用平台实际路径，仅在确认目标一致后：

   ```sh
   # root，已备份、已停止相关单位并确认目录可信
   D="$WORK/fpk/deployment"
   for name in device-service.py device-query.mjs production_gate.py production_gate_config.py token-server.py; do
     install -o root -g root -m 0644 "$D/helpers/$name" "/usr/local/libexec/agent-access-manager/$name"
   done
   for name in codex-mobile-link-device.service codex-mobile-link-device.socket codex-mobile-link-token.service codex-mobile-link-token.socket codex-mobile-link-authorization.service codex-mobile-link-authorization.timer; do
     install -o root -g root -m 0644 "$D/systemd/$name" "/etc/systemd/system/$name"
   done
   python3 "$WORK/source/tools/check_deployment.py"
   systemd-analyze verify /etc/systemd/system/codex-mobile-link-{device,token}.{service,socket} /etc/systemd/system/codex-mobile-link-authorization.{service,timer}
   systemctl daemon-reload
   ```

   上述示例保留既有可选修复服务，不将其部署作为默认动作。审核现有 drop-in、账户 UID/组、socket 模式及 root 路径，保留合法配置。只读查询用已核验 v3 时设置 AAM_DEVICE_ADMIN_MODE=patched、AAM_DEVICE_ADMIN_REVIEW_QUERY=0；TEST_WRITES 固定 0。真实协议不匹配保持不可用，禁止通过 legacy 掩盖错误；原始上游只读兼容路径仅在经过审核的回退场景使用。
6. 在 root 管理的 `/etc/agent-access-manager/settings.env` 保留现有合法配置，设置实际经验证的 `AAM_FNOS_HTTPS_ORIGIN`（没有尾斜杠，默认 443 不写端口；IPv6 规范方括号）；保留既有 AAM_INTERFACE、AAM_PORT、AAM_CA_FILE。公开根 CA 为另行审核的单张 X.509 自签公开根证书，不是叶证书/私钥。经用户确认后放 `/etc/agent-access-manager/public-root-ca.cer`（root:root 0644，无链接，父目录可信），使用下列核验结果与独立已审核指纹比对，再填写 AAM_PUBLIC_CA_SHA256；未配置则下载禁用，不自动签发或安装信任。

   ```sh
   openssl x509 -inform DER -in /etc/agent-access-manager/public-root-ca.cer -noout -subject -issuer -dates -fingerprint -sha256
   openssl x509 -inform DER -in /etc/agent-access-manager/public-root-ca.cer -outform DER | sha256sum
   # 如审核材料为 PEM，省略 -inform DER。
   ```

   不修改原生证书及私钥，不从客户端 Origin 猜测目标。证书管理与审批 CA 信任分别配置；参考 [证书管理](CERTIFICATE_MANAGEMENT.md)、[私有 CA](PRIVATE_CA_IPV6.md)。配置变更影响生产许可时保持只读。
7. 使用实际受控服务启动已核验 v3 Codex Mobile，通过固定管理通道验证协议与只读列表、真实授权数据连续性；启动 token/device socket 和 AAM。先核对新版安装代次、build-info、应用中心状态、helper、root 管理路径；启动 timer（缺少意愿仍只读）：

   ```sh
   systemctl enable --now codex-mobile-link-token.socket codex-mobile-link-device.socket
   systemctl enable --now codex-mobile-link-authorization.timer
   /usr/bin/python3 -E -s /usr/local/libexec/agent-access-manager/production_gate_config.py status
   ```

   实际验证 fnOS gateway 身份头清洗、非管理员拒绝、HTTPS/TLS/CSRF/Origin、HTTP/helper SO_PEERCRED、AF_UNIX、实际 v3 管理接口、读设备列表与口令复制不泄露；核对原真实授权记录（不得通过复制旧快照恢复已经撤销记录）。如任何关键条件不满足，保持只读停止，不标记部署完成。
8. **启用审批不是安装步骤。** 仅在用户另行批准、实际安全条件和审核通过后，由本地 root 使用 [生产写门禁](PRODUCTION_DEVICE_APPROVAL.md) 的 enable 命令，传入同一 FPK 的外层审核 build-info、实际可信 app-dir 和真实已验证 HTTPS Origin，必要时 `--use-ca` 使用独立审核 PEM。保持默认关闭直到授权；禁止恢复 v1.0.2 运行许可、移植旧持久授权或关闭 TLS。正常同一安装重启后验证 worker/timer 重新绑定运行许可；disable 后重启仍只读。测试审批仅用用户批准的专用测试客户端，不操作真实授权记录。
9. 将实际安装版本、Commit、FPK 哈希、构建/更新命令、备份与恢复验证、服务/权限和只读状态、失败与回退结果脱敏反馈。若缺少 NAS 权限、目标平台支持或用户授权，说明阻断并等待；不要将命令建议冒充部署。用户自行执行下一节功能验收。

## 3. 用户人工验收

| 项目 | 操作及预期 |
| --- | --- |
| 原应用与地址 | fnOS 桌面打开 AAM，内部 ID 不变；切换 5 个模块。默认不显示完整地址，查看/隐藏/复制有效；失败清除旧值。 |
| 网络 | 实际接口、IPv4/IPv6 状态、候选与连接分阶段显示；外网验证另外通过真实外部入口进行，不把 NAS 本机检查当作外网成功。 |
| 证书 | 飞牛与 Agent 实际证书、SAN、有效期和链；核对当前 Origin；CER/PEM 转换 DER 后指纹一致；错误证书/私钥类型拒绝（用合成测试材料，不上传真实私钥）。导入只预览且无写入。 |
| 异常 | 已存在网络/证书/门禁异常在总览去重显示，恢复消除；不为测试破坏生产网络。 |
| 设备 | 已有授权记录不丢失，列表按时间排序，设备同 Origin 重启稳定；独立客户端可按真实授权流程申请。浏览器识别/备注仅展示；无授权不能写。 |
| 写门禁 | 默认只读；如已独立授权，验证新运行许可、重启恢复和 disable 不自动恢复，使用批准的测试设备操作。非管理员、错误 Origin、失配指纹及过期/错误证书阻断。 |

任何异常先保持只读、记录脱敏证据、拒绝放宽权限。真实用户功能验收由用户确认，不等同于安装完成。

## 4. 回退

停用新版写许可及 timer、停 AAM/上游/helper，保存升级后当前真实授权状态、防止并发。通过受支持的原应用回退方式恢复此前已审核的旧 FPK、旧 helper/unit 和原来的上游审核源文件；不要反向应用未知补丁、覆盖工作区或盲目恢复旧授权数据/旧运行许可。若平台仅支持卸载重装，先确认数据备份可恢复并获用户授权。旧版可能不识别新版备注或授权代次，应先证明安全兼容，否则停用相应能力等待评审。恢复后重新核对证书、配置、实际数据、只读状态；不自动开启正式授权。详见 [升级回退](UPGRADE_ROLLBACK.md)。
