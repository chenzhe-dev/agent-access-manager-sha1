# Device approval API — P2.3 backend contract

This is the proposed P3 client contract. It is not a production deployment
authorization. The P2 default remains read-only. No public Agent gateway
or proxy device is introduced.

## HTTP (AAM via the trusted fnOS application gateway)

Base: `/app/codex-mobile-link/api/device-approval/v1` (the existing
unprefixed `/api/device-approval/v1` also works behind the trusted gateway).
All requests require the existing fnOS admin identity and exact configured
admin UID. The gateway must strip and supply identity headers itself;
never let a browser supply them. All responses are no-store.

| Method | Path below base | Result |
|---|---|---|
| GET | /devices | Real pending and authorized lists, revision, capabilities |
| GET | /capabilities | Subset of listing: ok, capabilities, runtime, optional mode/push |
| POST | /approve | Approve a pending device |
| POST | /deny | Deny a pending device only |
| POST | /revoke | Revoke an authorized device only |

Write requests require exact root-managed HTTPS `AAM_DEVICE_ADMIN_ORIGIN`,
one matching Origin, `Sec-Fetch-Site: same-origin`,
`X-AAM-Device-Action: 1`, one `Content-Type: application/json` and
one Content-Length (1–1024 bytes); no Transfer-Encoding, CORS or duplicate
JSON keys. Example body (placeholders, not real values):

```json
{"ref":"<64 lowercase hex from row>","revision":"<64 lowercase hex from current list>"}
```

Do not use raw device IDs, device credentials, file names, CLI commands or
Socket.IO events from the AAM UI.

### Listing

`ok: true`, `revision` (opaque 64 hex), `pending` and `authorized` (up to
256 entries each), `source: persisted`, `runtime: unconfirmed`,
`observedAt` (epoch milliseconds), and `capabilities` with boolean
`list/approve/deny/revoke`. Each entry has only `ref`, `deviceType`
(unknown/android/ios/windows/mac/linux), `requestedAt`, `approvedAt`,
`lastSeenAt` (positive epoch milliseconds or null). No user-agent,
IP, full device ID, secret hash, push endpoint or credential is returned.

`mode: legacy` indicates the original fixed-version read-only adapter;
older P2 helpers may omit mode. `mode: live` indicates the pinned patched
adapter; it also returns `push: confirmed|pending` for aggregate cleanup
status. Neither listing nor capabilities proves operation success.
If querying fails, return an error, never a fabricated empty list.

### Operation results

| Outcome | Meaning | Example fields |
|---|---|---|
| success (200) | Target state confirmed on disk and server-side runtime checked | ok:true, persistence:confirmed, runtime:confirmed, push:confirmed (deny/revoke) or not_applicable (approve) |
| failed (400/409/503) or not_executed (503) | Rejected or disabled before mutation | ok:false, error:invalid_request/state_conflict/state_unavailable/upstream_version_mismatch/mutation_disabled, persistence:not_attempted, runtime:not_attempted |
| partial (503) | Operation was attempted; one or more aspects not confirmed | ok:false, error:operation_failed, persistence:confirmed or unknown, runtime:confirmed/unconfirmed/unknown, push:confirmed/pending/not_applicable/unknown |
| unknown (503/504) | Outcome cannot be determined after sending request | ok:false, error:state_unavailable/helper_unavailable/timeout, persistence:unknown, runtime:unknown, push:unknown |

Permission/CSRF rejection is HTTP 403; wrong Content-Type is 415 and
oversize payload 413. Some pre-operation errors omit push (legacy shape).
Server-side runtime confirmed means socket approval/disconnect and session
map checks, not proof that a remote client received every outgoing event.

If persistence and runtime are confirmed but push is pending, show that
authorization has changed and notification cleanup is pending; refresh
rather than retry the revoke. Previously sent or already in-flight push
messages cannot be recalled. Treat timeout/unknown/partial as requiring
a fresh GET and an explicit user decision. Never auto-retry any write.
Global revision intentionally invalidates stale references after any
authorization-related write, server restart, secret issuance or lastSeen
update; a 409 requires refresh. Disable conflicting buttons in-flight.
A failed query is not a permission list with zero devices.

## Gate and adapter

Default `AAM_DEVICE_ADMIN_MODE=legacy` and
`AAM_DEVICE_ADMIN_TEST_WRITES=0` keep all writes disabled. In an isolated
test only, select patched mode and set `AAM_DEVICE_ADMIN_TEST_WRITES=1`
on **both** the AAM HTTP gateway and the trusted helper. The helper verifies
the pinned patched file hashes, data directory 0700 owner, socket 0600
owner and kernel peer UID; it first checks the live protocol and capability
list, then submits the exact revision and ref. The gateway independently
masks write capabilities and refuses to send writes by default.
The old review query flag allows read-only live query only; it cannot enable
writes by itself. No fallback to legacy on patched-mode verification failure.

The service adapter owns the Codex-specific protocol
`aam-device-admin/2`; HTTP exposes generic mode and operation DTOs.
Fixed same-account Unix Socket transport, one bounded JSON line per request;
only list/approve/deny/revoke. AAM never requests upstream CLI-only raw IDs.
The non-root gateway performs the final check and mutation synchronously
under its exclusive writer lock. No direct authorization-file writes from AAM.

The test switch is NOT an approved production switch. Real fnOS identity
forwarding, CSRF, trusted immutable code install path, service accounts,
socket activation/ownership, fixed patch/runtime version, full integration,
rollback and written user approval are required for future production
opening. No production unit or UI is installed in P2.3.

## P3 管理界面调用约定

页面仅访问上述同源 AAM HTTP API（不直接访问上游）。列表与能力分别读取，
取交集决定按钮权限；只有两响应均为 live 才允许写。原版及缺少 mode
的旧版只读。查询失败清除旧列表、计数显示未知，而不是零。

设备动作串行化：拒绝、撤销先二次确认，提交前重新 GET 列表及能力，
若 revision、设备状态或能力变化则取消请求并要求重新确认；批准同样
执行预检查。POST 仅携带当前 ref 和 revision，带固定 CSRF 标头，
不缓存，不跳转。服务端仍独立强制身份、Origin、revision 和双层门禁。

写入不进行乐观更新。成功、拒绝/未执行、冲突、partial 和 unknown 分别
显示；部分/未知结果展示持久化、运行态、推送三个维度，随后仅 GET。
10 秒客户端请求超时或不符合合同的写响应视为 unknown；从不自动重试写。
可见页面每 30 秒刷新、重新可见时刷新，忙碌时跳过刷新。
设备引用仅显示前 12 位，完整引用只用于同源操作；不展示凭据、虚构设备名、
在线状态或未经合同支持的字段。
