# Agent Access Manager 版本记录

## 1.1.0

- 模块化管理界面，地址按需查看，待审批及授权设备按申请/最近记录排序。
- root 持久授权意愿与独立的运行许可，核验 worker/systemd timer 支持同一安装重启安全恢复，升级/回退不继承旧许可。
- 固定 Codex Mobile 上游管理协议 v3；同 token 申请去重、专属凭据续会话、首次注册补签保护；浏览器类型识别及 AAM 独立脱敏授权代次备注，不参与实际认证。
- 网络接口与地址查询、IPv6 变化监测，分阶段 TCP/TLS/HTTPS/WebSocket 检查。
- 飞牛及 Codex Mobile 实际证书检查、有效期及 SAN/链验证、固定指纹审核公开根 CA 的 CER/PEM 下载、公开证书临时检查；统一应用内异常提醒。
- 继续保留 codex-mobile-link 内部 ID、项目名称与 Logo，生产写门禁默认关闭，源码独立构建及手动安装。不公开分发未签名调试包。
- 源码与 deployment 附件及 SHA256SUMS 对应同一正式 Commit。前序代码级测试已通过；真实 fnOS 安装升级/终端信任/设备授权及 AF_UNIX 集成仍待用户验收。
- 未新增 CA 自动签发/续期、自主 Agent 服务端或手机 APP。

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
