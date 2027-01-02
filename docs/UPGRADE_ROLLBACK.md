# 版本兼容、上游补丁、升级及回退

| 内容 | 基线 |
|---|---|
| Codex Mobile | 0.1.0，a6a8c7fe61b016985848271ea0edb0fc83a80988 |
| 上游树 | 2f4f13b9119a1cdfdbcd22d725f973cea67d74ae |
| 补丁 SHA-256 | 2c0bdee2d30b6aeef7a4e3e7c6b0545f4031c01026330f0ea47786f2360eaa2b |
| P4.1 实机 | Node 24.24.0、npm 11.21.3、Python 3.11.2、systemd 252、fnpack 1.3.3 |
| AAM | v1.1.0，源码指纹见 build-info.json；管理协议 v3 |

v1.1.0 使用指令 23 已审核的 v3 完整替换补丁；不在 v2 上叠加。认证数据仍归 Codex Mobile。
设备类型只来自已有 userAgent（自报信息、非可靠身份），旧字符串记录、
缺失或无法识别 UA 保留 unknown；没有可信设备名称字段。
页面不将未知设备伪装成某种设备或在线状态。

## 准备补丁（仅源代码候选）

    python tools/prepare_upstream.py /path/to/clean-pinned-codex-mobile /tmp/aam-codex-candidate
    # 已核验固定 Git tree（本地源码快照重建索引）才可明确选择 --allow-verified-tree

检查 HEAD 与 tree、补丁 SHA，Git archive 仅导出固定无运行数据源树，
应用前 check，通过 reverse check 与实际反向恢复原始文件哈希，重复正向
得到相同文件。输出含 AAM-PATCH-PROVENANCE.json（变更前后文件 SHA-256、
lockfile SHA），同样输出重复运行无改动；不同输出拒绝覆盖。输入不被修改。
工具不操作 NAS 或安装依赖。在独立候选目录按原 lockfile npm ci，
运行完整回归。legacy 原版只读；patched 版本选择 patched 查询；不匹配拒绝。

## 升级操作及回退（用户授权后执行）

现有生产应用升级见 [v1.1.0 中文升级交接](V1_1_0_UPGRADE.md)。默认不额外创建隔离应用，实际风险需要隔离时先获得用户批准。

生产写门禁必须在任何升级、回退、卸载及外部 helper/上游更新前关闭。
V1.1 指令 22 使用 [本机 disable 命令](PRODUCTION_DEVICE_APPROVAL.md) 同时删除持久
意愿与运行许可，先验证三项写能力均为 false，再停止并禁用
`codex-mobile-link-authorization.timer`；不要仅删除 /run 许可，也不要备份或恢复旧意愿。
旧 v1.0.2 使用原手动关闭机制，不存在自动恢复。V1.1 正常同一安装重启时可重新核验
已批准的持久意愿，重新绑定当前 boot 与进程，而非复制旧许可；版本、文件、安装代次、
UID、可信 Origin/CA/配置失配保持只读。安装/升级/卸载回调维护安装代次，不执行根权限操作。
升级、回退完成后先验收只读，匹配安装新的审核 helper/worker/unit，只有独立管理员批准
才重新 enable。旧版不认识 v2 运行许可，不允许 TEST_WRITES（必须为 0）替代生产授权。

P4.2.1 增加固定 profile 及对应独立 helper bundle。升级和回退须使用同 profile
的 FPK、匹配的 deployment/SHA256SUMS 及源码 provenance；生产与隔离资源不可互换。
隔离按 [固定隔离构建约束](P4_2_ISOLATED.md) 核对实际 app ID、账号/组、路径、
挂载、unit 及 Socket，遇符号链接、资源冲突或旧版无可信 profile 证据即停下评审。
helper 按对应生成目录安装，勿手工替换文本或使用其他 profile 的单元。


1. 确认目标实例、版本、签名、FPK SHA、已安装版本、账号、卷、有效 unit、
   gate 0、维护窗口。旧包、helper/配置、原始上游及变更文件备份至 root 私有目录。
   授权数据备份加密或仅服务账号/管理员可读，记录时间点，不上传仓库。
2. 停止 AAM，再停止独立上游及任何 CLI 写入；确定单写者锁不持有。
   保存当前授权状态快照及校验值作为验收依据。复制候选审核过的源代码
   变更到停止的独立 checkout 前，以 git apply --check 和 provenance 逐项核验；
   不覆盖 codex.config.json、data/、TLS、工作区或 node_modules。新增文件按
   provenance 列表，旧文件先备份。版本不符或任一步失败立即停止，不开启写。
3. 包升级由 fnOS 事务执行，helper 单独安装，停用 Socket/service 后以可信
   文件替换，复核全级路径、权限、unit/drop-in 和 hash。恢复仍为只读的
   Socket 与应用；实际页面、地址、口令、列表、非管理员拒绝、版本指纹、
   服务重启恢复、数据条目一致性逐项验收。
4. 若失败：停止新应用与 helper，保留脱敏故障证据，通过应用中心支持的
   回退/重装方式装回已校验旧 FPK，恢复对应 helper 代码/unit，验证 gate
   关闭、旧版只读可用。fnOS 是否允许低版本原位覆盖待实机验证，不绕过平台
   策略；必要时先卸载 AAM 再装旧包。
5. 上游回退：停止服务，确认当前代码正是已验证 patched 候选，执行
   git apply --reverse --check 后反向应用同一补丁（或恢复审核的源文件备份）。
   不自动恢复旧数据快照！已经撤销凭据不得复活。真实 legacy 记录、
   patched generation 与 push 状态降级须隔离验收；无法证明安全则保持服务
   停用或使用经评审的兼容路径，等待人工处理。

全过程不得启用生产写门禁。未验证的升级/降级不得承诺无损。


### V1.1 instruction 23 note metadata and upstream patch transition

Do not apply the v3 patch over v2. Prepare a separate clean copy of the fixed
upstream tree, verify its fingerprint, apply/verify v3 and use the documented
approved stop/switch procedure; keep authorization data unchanged. The v2
helper and v3 upstream (or reverse) are incompatible and fail closed. Retain
the previous reviewed artifact and original patch for source rollback. An
upgrade/rollback invalidates production approval; reauthorize only after
reviewing the new artifact, never restore a previous run permit.

AAM notes reside in the platform's package variable directory
`TRIM_PKGVAR/device-notes.json` (owner-only). Back up separately if desired,
without copying auth files. Platform removal of package data may delete notes;
an older AAM ignores this metadata. Never restore revoked credentials or
copy notes between unrelated installations. Orphan notes cannot grant access.
