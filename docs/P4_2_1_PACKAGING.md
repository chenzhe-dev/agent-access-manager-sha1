# P4.2.1 正式打包阻断项修复记录（待本地复验）

失败验收 Commit：50a4095e4bb8a0239dc8edc8576efc9103c561de。
本轮以其后双渠道交付规范 Commit 2d7ca4359b4caafd2197093fb5c653a862bac9f6
为基线。固定 Codex Mobile 版本、补丁及生产认证行为不变。

## 真实诊断依据

从用户提供的五份诊断材料读取，SHA256SUMS 校验失败诊断 FPK 通过：
2a63cf5b25516ba0fdee5e0a1ed4e06c3f6ae71ee561df4022eb7bc5c02c2c3f。
该 FPK 只读检查归档，不运行、不安装、不提交产物。历史报告脱敏后在 reports/。

- A：fnpack 1.3.3 已成功生成真实 FPK；根归档含 LICENSE、manifest、图标、
  cmd、config 和 app.tgz，不含 NOTICE；旧 verifier 对根 NOTICE 索引触发
  KeyError。保留根 LICENSE，并将原始 LICENSE/NOTICE 两者放入 app/，
  指纹及内层检查随之调整。缺项、字节或模式错误拒绝，不吞异常。
- B：构建前 manifest SHA-256（以原始 staging-build-info.json 为准）
  517c14dfc8fa124b2b2ecbe9826263be1a745793ea8eec346ad8d7eb0e39834d；实际 FPK
  manifest SHA-256 5bf19ea93e2c6e85539778415bd13ccdb2fbddf3940cf1557ae4eeffec40a841。
  本地 snapshot 原始 manifest 字节哈希与 staging 值相同：比较完整十个字段
  均等值，fnpack 对齐等号并追加 checksum=65149ffa9f4743add8c21b3d4872edd2，
  与实际 app.tgz MD5 完全一致；app.tgz SHA-256
  adcf949ea5c2e13754584b0f8cce10401f8679178e1afaa4c0878305edcb2def。
  MD5 只用于厂商格式一致性，不作为安全完整性校验。新增严格字段映射、
  重复/未知字段拒绝、实际 app.tgz checksum、所有业务文件 SHA-256/模式检查
  及最终 manifest SHA-256；内层重复 config 若存在须与根一致。
  未验证签名额外成员拒绝。内容级复现不等于压缩或签名后的字节级一致。
- C：固定 production/isolated-test 配置生成包标识、网关、helper 与 unit；
  独立 UID、目录、Socket、配置和数据根；运行及生命周期别名防护，默认 0/0，
  隔离 root repair 禁用。生成 deployment 附件单独校验，不自动安装。
  见 [隔离配置](P4_2_ISOLATED.md)。真实平台账号/目录映射、挂载隔离、
  上游独立 unit 和 nginx/CA 修复链路仍须本地验证，不能宣称 C 已端到端验收。
- 源码: Git checkout 与带 Git commit PAX comment 的完整 Git tar/tar.gz
  共用构建器，独立 SHA-256 及构建脚本匹配校验。来源元数据不充分拒绝。
  生产与隔离 staging/归档路径纳入 CI；不依赖私有构建链。

## 当前限制

云端无真实 fnpack 1.3.3 或 fnOS 安装环境，测试结构夹具与失败诊断包仅提供
实现依据；没有生成新的真实 FPK，未验证实际签名格式及手动安装政策。
V1.0 GitHub Releases + 自主源码构建，均手动安装；unsigned-test 是隔离候选，
不得发行；不以官方商店或取得开发者证书作为独立交付目标。
本轮不修改生产服务、上游补丁或真实授权数据。真实 Unix Socket 测试部分受
云端 EPERM 限制。详见 [本地验收清单](P4_2_ACCEPTANCE.md)。

## 云端测试结果（本轮）

- AAM Python unittest：50/50 通过（原 45 项 + 新增 5 项专项测试）。
- Python/JS 源码检查通过；前端与实际补丁等待页 10/10 通过。
- 固定上游 Git tree、patch SHA-256、正反应用及恢复核验通过；
  从经核验 tree 重建候选（本地重建 Commit 不冒充远端 Commit）。
- 上游完整 npm test 1401/1401 通过；实际恢复/原生接口 3/3、
  专用管理接口 1/2（AF_UNIX connect/bind EPERM，不能标记通过）。
- 通过独立本地 Git 夹具提交测试 production/isolated-test stage-only，
  从对应完整源码 tar.gz（无 .git）构建隔离 staging 与 checkout 逐文件一致，
  独立 deployment/SHA256SUMS 10/10 通过。真实 FPK 未构建。
- 隔离生命周期生产路径及 symlink 拒绝测试未改变夹具 sentinel/PID，
  UID 碰撞拒绝，默认只读及合法/恶意 manifest 变化通过。
- 真实 fnOS 安装、签名验签、生产与隔离挂载别名检查、实际 unit 激活、
  完整升级/回退及真实 iframe 等未执行，须由本地 Codex 重新验收。
