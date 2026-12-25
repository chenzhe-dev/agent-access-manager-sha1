# P4.2 隔离本地验收清单（未验收）

依据 P4.1（7baf6591aa239bbf7fe39aba2150ad0b5f351193）报告：核心真实
网关、设备审批、UID、四组门禁、旧版只读、原生 Web 与 CLI 已通过；
临时 FPK 回调 0644 时安装失败 10237，改 0755 后 fnpack 1.3.3
--nosign 安装通过。正式包与签名、原位升级回退待验证。此处仅保留脱敏事实，
不复制实际地址、账号详情、进程标识或会话数据。

每项在独立 NAS/实例测试，记录提交、工具版本、用例/预期/实测/清理。
不得使用正式标识在生产 NAS 与现有同名应用冲突。

| 项目 | 操作与通过条件 |
|---|---|
| 正式构建 | 两次比较 staging 文件及模式；fnpack 原始 FPK 内全部 cmd 0755，校验 SHA256SUMS、build-info、签名/版本及包身份 |
| 安装失败 | 缺依赖、非法 settings、缺 payload、占用 Socket；应用中心失败或明确未就绪，不影响外部授权；核查残留 PID/Socket/事务后仅清理测试文件 |
| 生命周期 | 首装/重复启动/停止/配置/原位升级/卸载、进程异常退出恢复；实际状态与 main status 一致 |
| helper | root:root 代码、配置、unit 及父目录不可由包与服务账号替换，实际 UID、Socket 0660/0600、继承 FD、drop-in、指纹；不输出秘密 |
| 写门禁 | 安装、升级、回退后两层均 0；独立 fixture 四组门禁；原版只读和篡改指纹拒绝 |
| IPv6 | 独立网卡公网 IPv6，验证 ip JSON、过滤临时/失效地址、括号/端口、实际 HTTPS/WS、浏览器剪贴板；不打印实际地址 |
| 修复 | 独立 nginx 容器及 CA，真实 Docker nginx -t/reload、配置/证书同步及网关 restart；注入故障验证回退及 HTTPS/WS；不调用生产容器 |
| iframe unknown | 真机已登录 HTTPS iframe 注入 helper 断连、504 timeout、503 unknown；中文提示、维度、只读查询恢复、每次点击最多一次 POST，无自动重试 |
| 登录失效 | fnOS 登出或主动使测试会话失效，原 iframe 请求页面/API/静态资源不返回受保护内容；不复制 Cookie、Authorization |
| PWA | 实际移动端在线→离线→更新上游资源→重启→联网；SW 不禁用，旧无 revision 请求拒绝，新资源更新与正常审批 |
| 数据升级/回退 | 合成 legacy token-only/普通记录、patched generation、pending/trusted/push；升级前后对比真实来源，撤销后回退不得恢复旧凭据；拒绝/重申请及旧会话失效 |
| 错误过滤 | 仅记录 HTTP 状态与用例 ID，不记录 Cookie、Authorization、Set-Cookie、JSON 请求体、口令响应、真实 ref/secretHash；检查日志及浏览器失败输出，清理测试会话 |
| 回退 | 注入失败后停止独立服务、备份证据、恢复可信代码/旧 FPK，不恢复旧授权凭据；验证版本、只读、旧功能及清理 |
| 生产边界 | 生产服务 PID/启动时间、文件指纹、授权记录与门禁未改变；main 保持不变 |

只能在经批准隔离环境执行，无法隔离则停下等待确认。

## 云端本轮结果（2026-12-25）

- AAM Python 45/45、前端 API/状态 9/9、原生等待提示 1/1、Python/JS 源码检查通过。
- 固定上游完整 npm test 1401/1401；实际恢复/原生接口 3/3，
  专用管理接口 1/2（AF_UNIX bind/connect EPERM，不能标记通过）。
- 从固定 Git tree 准备补丁、实际反向与重复应用、幂等重复输出通过。
- 包 staging 两次一致、全部回调 0755、测试 tar 容器结构验证通过，
  错误回调执行位拒绝；不是 fnpack 产物。
- 当前环境无 fnpack 1.3.3、签名证书及 fnOS，未构建实际 FPK 或执行安装/升级。
  真实 IPv6、Docker/nginx 重载、fnOS iframe 登录失效/unknown、移动 PWA、
  数据降级回退未实测，仍在本地清单。仅设备类型缺失信息提示改善，无名称伪造。
