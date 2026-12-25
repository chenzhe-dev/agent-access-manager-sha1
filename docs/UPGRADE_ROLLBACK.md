# P4.2 版本兼容、上游补丁、升级及回退

| 内容 | 基线 |
|---|---|
| Codex Mobile | 0.1.0，a6a8c7fe61b016985848271ea0edb0fc83a80988 |
| 上游树 | 2f4f13b9119a1cdfdbcd22d725f973cea67d74ae |
| 补丁 SHA-256 | 63f806a2e071494db6dc5bfa471a72f9f05e67325afeaae154dbec0bdef9eb52 |
| P4.1 实机 | Node 24.24.0、npm 11.21.3、Python 3.11.2、systemd 252、fnpack 1.3.3 |
| AAM | P4.2 候选，源码指纹见 build-info.json |

本轮上游补丁字节没有改变。认证数据仍归 Codex Mobile。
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

## 升级操作及回退（待授权，先隔离）

生产写门禁必须在任何升级、回退、卸载及服务重启之前关闭：
见 [关闭及状态查询](PRODUCTION_DEVICE_APPROVAL.md)。删除
/run/agent-access-manager/device-approval.json 后验证三项写能力均为 false，
不要把此运行期授权纳入备份或恢复。新机制授权绑定本次 boot、HTTP/helper PID
和 start time、源码版本及内容指纹；任一重启、重新安装或文件变化均拒绝写。
不自动重新授权；升级/回退完成后先验收只读，再等待独立批准。旧版本不认识
生产授权文件，仍不得使用 TEST_WRITES (必须为 0) 开启生产操作。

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
