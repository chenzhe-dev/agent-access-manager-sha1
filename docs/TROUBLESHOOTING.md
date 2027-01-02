# 故障排查

- FPK 回调异常 10237：检查解包后的 cmd 全部 0755，而不是只改源文件。
  校验 SHA256SUMS、manifest、签名及 fnOS 安装日志（脱敏）。
- 构建无 FPK：检查官方 fnpack 1.3.3、工具哈希、签名、输出是否为空；
  --stage-only 不是安装包。禁止重命名普通 tar 为 FPK。
- 应用启动失败：检查 TRIM_APPDEST/TRIM_PKGVAR、Python、flock、文件权限、
  root settings 父目录与键值格式，PID/Socket 是否属于本包。
  不删除活跃或他人的 Socket；依照应用中心事务回退。
- 地址不可用：检查指定接口、可用公网 IPv6、DER CA 与 TLS/WS；
  不关闭 TLS 校验。
- 设备服务不可用：检查 helper Socket、实际账号/组、FD、有效 unit、
  运行状态及固定上游指纹。失败不返回空列表，不绕过授权。
- 只读：默认正常；版本不符、gate 0、能力未确认均不得打开写。
- unknown/partial：不自动重试写。刷新真实列表，管理员按结果重新确认。
- 日志：仅记录用例编号、状态/错误类别。禁止分享 HAR、HTTP 头、请求体、
  API 响应、Cookie、口令、真实设备引用及服务配置；外部浏览器工具请求失败时
  不输出完整异常对象。测试会话明确退出/作废。
- 证书修复：仅在独立容器与 CA 上验收、核对源配置与回退状态；
  不通过重启生产服务排错。

V1.1.0 网络、证书及授权核验见 [网络管理](NETWORK_MANAGEMENT.md)、[证书管理](CERTIFICATE_MANAGEMENT.md)、[生产写门禁](PRODUCTION_DEVICE_APPROVAL.md)；升级故障按 [中文升级交接](V1_1_0_UPGRADE.md) 停止并回退，不恢复旧许可。
