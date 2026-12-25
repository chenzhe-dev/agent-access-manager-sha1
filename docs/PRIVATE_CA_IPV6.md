# 私有 CA 与 IPv6 HTTPS

AAM 的 fnOS 管理页面和 Codex Mobile HTTPS 服务需要分别配置适用的 TLS 信任。直接使用公网 IPv6 或内网 IPv4 时，服务端证书必须包含相应地址的 IP SAN。公网 IPv6 URL 使用方括号包围地址，实际入口端口应与 fnOS 访问设置一致。

## 证书和信任

1. 由管理员通过受控的证书管理流程创建或复用私有根 CA，并签发服务器认证证书。服务器证书的 SAN 应包含实际访问所用的 IPv6、IPv4 和 DNS 名称，根 CA 私钥加密离线保存。续期或 IPv6 变化时继续使用同一根 CA。
2. 在每个管理终端，仅将已通过独立渠道核验指纹的公开根证书导入该终端系统信任库。Windows 可选择当前用户的受信任根证书颁发机构；iOS 在安装证书描述文件后，需要在证书信任设置中为该根 CA 开启完全信任。管理员应记录导入位置、指纹及删除方式。
3. 在 fnOS 官方管理界面进入系统设置 → 安全性 → 证书，导入服务器证书及对应服务器私钥。进入服务配置，将「远程访问备用」选择为该私有 CA 签发的证书，保留原证书供回退。FTPS、WebDAV 等服务使用各自的证书配置。
4. 在 NAS 上，仅为 AAM 生产审批配置应用范围的公开 PEM CA 文件，固定位置 `/etc/agent-access-manager/device-approval-ca.pem`，要求 root:root、0644 和可信父目录。生产授权工具使用 `--use-ca`；保持 NAS 系统全局 CA 配置及其他服务的证书独立。

## 核验 IP HTTPS

以下命令由管理员用自己的实际地址和端口替换变量执行。`openssl s_client` 使用无 SNI 请求核验直接访问 IP 时的默认证书及链。

```sh
openssl s_client -connect "$IPV4:$HTTPS_PORT" -noservername \
  -CAfile /etc/agent-access-manager/device-approval-ca.pem \
  -verify_ip "$IPV4" -verify_return_error </dev/null
openssl s_client -connect "[$IPV6]:$HTTPS_PORT" -noservername \
  -CAfile /etc/agent-access-manager/device-approval-ca.pem \
  -verify_ip "$IPV6" -verify_return_error </dev/null
```

确认验证结果成功，实际证书指纹与签发记录一致，再用管理终端浏览器分别打开 IPv4 和 IPv6 HTTPS 页面，核对可信证书及 AAM 界面。需要真实外网验收时使用独立外部网络。正式设备审批还需确认实际浏览器 Origin 与 [生产设备审批启用指南](PRODUCTION_DEVICE_APPROVAL.md) 的要求一致。

若显式 SNI 能返回新证书，而直接 IP HTTPS 仍返回系统旧证书，先检查官方证书「服务配置」中的远程访问备用。必要时可使用证书中已存在且可验证的 DNS SAN 作为临时管理入口，核验后移除临时解析。优先通过官方界面切换备用证书，保留原证书用于恢复。

## 地址变化、续期及回退

先关闭设备审批写许可，核对新地址、证书有效期和当前 Origin。若现有证书不覆盖新地址，使用原根 CA 签发包含新 IP SAN 的服务器叶证书，通过官方界面导入并切换。重新完成终端信任、IP HTTPS 与 Origin 验证后，由管理员重新生成生产许可。

出现证书问题时可通过已核验的 SSH 管理连接进行故障诊断，并在官方证书服务配置中恢复原备用证书。保持 TLS 校验、主机名验证及 Origin/CSRF 校验开启。根 CA 私钥、服务器私钥、真实地址和授权文件均属于个人部署数据，不应进入源码、安装包或公开发行附件。
