# Agent Access Manager 版本记录

## 1.0.2

- 统一 fnOS 应用中心、桌面入口、应用页面和产品文档名称为 Agent Access Manager（AAM）。
- 恢复历史红黑应用图标（`1f184a6c1d604bff21bd5606b454f8ca0e2ffea3`），并从同一原图生成 128px 资源。
- 保留内部应用 ID、桌面标识、网关路径、服务名称及安装路径。
- 延续已部署的业务代码基线 `e5efbabc9578330a936e1d1cb3c1b839d5f89681`，包含 root 管理的双层生产设备审批许可、精确可信 HTTPS Origin 和运行进程绑定。安装默认关闭审批写门禁。
- 保留固定 Codex Mobile 上游 commit `a6a8c7fe61b016985848271ea0edb0fc83a80988`、源码独立构建、FPK 手动安装及对应 deployment 附件。
- V1.0.2 正式发布完整源码、独立构建指南及部署附件；未签名本地调试 FPK 供个人构建使用，公开分发遵守 fnOS 平台要求。
- 本版品牌及文档修改无新增业务功能。生产写门禁易用性优化列入 V1.1。

## 1.0.1

- 修复 Token helper 对 systemd 已监听 Unix Socket 的接管。
- 完成生产只读部署、手动安装、升级及回退流程验证。

## V1.0 开发基线

- 实现 fnOS + Codex Mobile 地址、口令、HTTPS/WebSocket 健康检查和设备管理能力。
- 实现固定上游补丁、独立的设备与口令 helper，以及生产和隔离构建 profile。
- 支持完整源码归档构建、FPK 文件与 deployment 附件的完整性检查。
