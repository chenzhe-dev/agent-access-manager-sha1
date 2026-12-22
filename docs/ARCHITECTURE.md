# 架构与信任边界

## 当前实现

```text
飞牛管理员 HTTPS 桌面
  └─ 应用网关 /app/codex-mobile-link
      └─ link.sock → server.py（应用账号）
          ├─ linkprobe.py → HTTPS + WebSocket 就绪检查
          ├─ /run/codex-mobile-link-token.sock
          │   └─ token-server.py（nas-codex）→ 当前 AUTH_TOKEN
          └─ /run/codex-mobile-link-repair.sock（可选）
              └─ repair.py（root）→ 证书、来源白名单及服务重载
```

`index.html` 只包含交互页面。`server.py` 在每次请求中要求唯一的 `X-Trim-Userid` 和 `X-Trim-Isadmin: true`，用户 ID 默认 1000，可通过环境配置调整。口令 POST 与修复 POST 额外要求动作请求头，并拒绝标记为跨站的请求。

这些 HTTP 身份头只有在受控的 Unix socket 和可信飞牛网关后才有意义。不能把这些服务改为对公网监听的 HTTP 服务，也不能接受由普通客户端任意设置的身份头。

口令读取服务使用独立进程和 socket 权限，不需要给应用进程读取整个 Codex 用户目录的权限。它只返回当前配置中的 `AUTH_TOKEN`，不打印口令。响应设置 `Cache-Control: no-store`，口令复制仅在用户点击后请求。

可选修复服务以 root 运行，socket 仅允许应用用户连接。连接仅作为触发信号，不接收用户提供的路径、命令或证书内容。修复操作包含 45 秒节流、候选证书验证、原子替换及失败回滚；它仍会重载 nginx 或重启 Codex Mobile，应在了解现有部署后启用。

## 当前限制

- 桌面入口及接口仍使用 `codex-mobile-link`，保留现有 fnOS 应用注册兼容性。
- 地址发现只针对指定网卡的公网 IPv6，不负责 DDNS、穿透或公网防火墙配置。
- 健康检查使用 Codex Mobile 的 Socket.IO 路径，不适用于任意大模型服务。
- `AUTH_TOKEN` 是共享访问口令，口令复制不等于设备已批准。
- 当前并无设备审批接口、通知集成或通用服务注册表。
- token/repair 的 systemd 模板针对现有服务账号和路径，尚未自动绑定飞牛包安装、卸载生命周期。

## 后续适配边界（规划）

1. 宿主适配器：身份验证、桌面入口、通知、服务启停、凭据存储。
2. 服务适配器：连接信息、健康检查、凭据读取、设备申请与授权撤销。
3. 公共管理界面：按适配器能力显示可用操作，不要求所有服务都有设备审批。

这些边界是设计方向，尚未形成稳定 API。
