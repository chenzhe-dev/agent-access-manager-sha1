# 安全说明

不要在 Issue、PR、截图或日志中提交访问口令、GitHub Token、Codex 登录凭据、设备秘密或私钥。

若发现凭据泄露，先撤销或轮换相应凭据；仅删除文件或增加 `.gitignore` 无法清除 Git 历史中的泄露。

服务依赖飞牛可信网关和 Unix socket 的文件权限来保护身份头。不要直接暴露后台服务，不要放宽 socket 权限，不要绕过 TLS 检查。

尚未设置专用漏洞接收邮箱。若仓库启用了 GitHub 私密漏洞报告，请使用 Security 页面中的私密报告；否则先用不包含利用细节或秘密的 Issue 联系维护者，确认私密沟通渠道。

V1.1.0 生产授权意愿与运行许可绑定版本、安装代次、进程、代码及配置。升级/回退先关闭许可与 timer，不继承旧授权。公开根 CA 下载仅允许 root 管理、固定审核指纹且验证为有效自签根的证书；导入仅临时检查，不修改信任、不得上传私钥。详见 [生产写门禁](docs/PRODUCTION_DEVICE_APPROVAL.md) 和 [证书管理](docs/CERTIFICATE_MANAGEMENT.md)。
