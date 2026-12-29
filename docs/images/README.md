# Product screenshot checklist / 产品截图清单

The project homepages use real, sanitized screenshots of the released application. Historical synthetic or isolated UI test captures under `docs/reports/` are not current production screenshots. Only available screenshots are linked from the homepages.

项目首页使用正式版本真实脱敏截图；`docs/reports/` 下的历史测试截图不作为当前正式产品截图展示。首页仅引用已提供的截图。

| Suggested file / 建议文件名 | Capture / 截图内容 |
| --- | --- |
| `dashboard.webp` | Full AAM dashboard: connection status, address and credential controls / AAM 整体管理界面、连接状态、地址及口令操作区 |
| `pending-devices.webp` | Pending device requests and approval / denial controls / 待审批设备列表及批准、拒绝按钮 |
| `authorized-devices.webp` | Authorized device list and revoke control / 已授权设备列表及撤销按钮 |
| `device-approval.gif` | Actual test-device approval flow and visible result / 真实测试设备申请、审批及结果展示 |

Use a test device and redact actual NAS IPv4/IPv6 addresses, domains, hostnames, user identities and IDs, device identifiers, tokens, credentials, certificates, private keys and configuration. Check every GIF frame as well as thumbnails and metadata. Do not show clipboard contents or copy real secrets into any capture. Prefer consistent dimensions, legible text and a compact file size. After review, add the files here and link the same captures with accessible alt text in both READMEs.

使用测试设备，脱敏真实 NAS IPv4/IPv6 地址、域名、主机名、用户及设备标识、口令、凭据、证书、私钥和生产配置。GIF 每一帧、缩略图及元数据均需检查；不展示剪贴板内容或真实秘密。建议统一尺寸、保证文字清晰、控制文件体积。审核后将文件放在本目录，并同步更新两份 README 的图片链接与替代文本。

## Current assets / 当前素材

- `dashboard.webp`, `pending-devices.webp`, `authorized-devices.webp`: real captures, with opaque redaction of connection addresses, device references and timestamps. Exported as lossless WebP without EXIF, IPTC or XMP metadata.
- `device-approval.gif`: awaiting a recording; no link is included until all frames can be checked.

三张 WebP 已完成真实画面脱敏及元数据清理；审批 GIF 待录屏素材提供后逐帧检查再加入。
