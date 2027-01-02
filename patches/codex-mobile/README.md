# Codex Mobile fixed upstream patch — AAM v1.1.0 / protocol v3

- Upstream: https://github.com/Ike-li/codex-mobile
- Exact commit: `a6a8c7fe61b016985848271ea0edb0fc83a80988` (0.1.0).
- Git tree verified: `2f4f13b9119a1cdfdbcd22d725f973cea67d74ae`.
- Patch: `a6a8c7f-device-admin.patch`, SHA256 `2c0bdee2d30b6aeef7a4e3e7c6b0545f4031c01026330f0ea47786f2360eaa2b`.
- MIT license: see LICENSE. This directory contains the reviewed replacement diff, not the complete upstream project. Real NAS upgrade and AF_UNIX acceptance remain pending; follow the [v1.1.0 upgrade handoff](../../docs/V1_1_0_UPGRADE.md). Do not layer this patch on v2.

## Reproduce, isolated Linux only

Use a clean checkout of the exact upstream revision (or the independently
verified exact tree). Do not apply to a deployed service, do not use real data.

```sh
git rev-parse HEAD
git rev-parse HEAD^{tree}
git apply --check /path/to/AAM/patches/codex-mobile/a6a8c7f-device-admin.patch
git apply /path/to/AAM/patches/codex-mobile/a6a8c7f-device-admin.patch
# Install exactly the locked dependencies in an isolated environment if absent.
npm ci
AAM_TEST_UPSTREAM_ROOT="$PWD" node --test /path/to/AAM/tests/upstream-device-admin.mjs
AAM_TEST_UPSTREAM_ROOT="$PWD" node --test /path/to/AAM/tests/upstream-device-recovery.mjs
npm test
```

The test script refuses known deployed locations and existing runtime data.
It creates temporary private state, uses a mock agent, and binds HTTP only
on loopback. Use a non-root test account. Linux AF_UNIX bind/connect,
SO_PEERCRED, flock, /usr/bin/python3 and an inherited descriptor must work.
For actual credential isolation tests use two distinct non-root accounts,
not a mock UID. Do not weaken filesystem permissions on the real service.

Rollback of the **source** in the disposable checkout:

```sh
git apply -R --check /path/to/AAM/patches/codex-mobile/a6a8c7f-device-admin.patch
git apply -R /path/to/AAM/patches/codex-mobile/a6a8c7f-device-admin.patch
```

Never blindly roll back authorization state or restore an old secret file.
An operational rollback (not authorized here) requires a service stop,
reviewed single-writer transition, and a separate retention/backup plan.

## P2.3 behavior and review gates

This is a replacement patch against the original pinned commit, not an
incremental patch applied on top of P2.1. Reverse the previous patch on
a clean disposable source copy before applying this version. No production
files, credentials or runtime data should be copied into AAM.

- AAM default remains legacy read-only, with explicit patched mode and
  test-only write gate at both gateway and helper. See
  [API contract](../../docs/DEVICE_APPROVAL_API.md).
- Patched gateway revision / opaque refs now support native Web pending
  approve/deny and trusted revoke through the same synchronous controller
  as Unix Socket. Old cached clients lacking revision/ref fail closed;
  reload the patched Web resources. Legacy/default native behavior remains
  for unmanaged upstream. Managed TTY Enter/deny remains disabled until
  an explicit revision-bound target confirmation UX is approved.
- Trusted grants carry a random authorization generation; push subscriptions
  bind to that generation, so a disk residual cannot reactivate after a new grant.
  Existing legacy trusted grants remain readable; legacy subscriptions only
  match legacy grants, and local-only legacy/default bindings are process-bound.
  Managed mode requires real trust for push. Cleanup retries every two seconds,
  at startup and on relevant queries/notifications; send rechecks after DNS.
  Unreadable push data is preserved and delivery blocked pending recovery.
- Process crash between pending removal and trust commit or repeated restore
  failure can lose a pending request; never automatically restore a trust grant,
  credential or approval. Reapply via normal authentication as needed.
- Run new recovery tests under isolated Linux; they exercise real store faults
  and native gateway Socket.IO without requiring AF_UNIX. The separate admin
  test exercises actual management socket and AAM helper when AF_UNIX is allowed.
  Cloud AF_UNIX EPERM remains a real test blocker, not a passing test.

Local Codex should rerun both test scripts at the fixed base tree, including
a distinct UID for each peer rejection check, real socket-activated helper and
HTTP gateway with opt-in test gate, CSRF positive/negative cases and
partial/unknown mapping. Verify cached browser resource compatibility,
native UI click-through, concurrent CLI and manage requests, process crash
and push recovery, service timeout, and actual fnOS isolation. Do not install
or restart production without separate authorization. Do not set the test
gate on production. See design and API docs for deployment prerequisites.

P3 changes only the upstream waiting-page instruction: use an approved management UI or the running management CLI, not Enter. The revised HTML is pinned by the helper; P2.3 acceptance refers to the previous patch and does not establish P4 acceptance.

P4 must additionally verify the natural Service Worker cache update sequence with the old PWA (no disabling SW during acceptance), native Web/CLI compatibility, and managed waiting-screen instructions.

P4.2: use tools/prepare_upstream.py CHECKOUT OUTPUT from AAM for isolated source-only candidates, pinned tree/fingerprint, idempotence and actual reverse/reapply checks. See [upgrade and rollback](../../docs/UPGRADE_ROLLBACK.md). Never overwrite authorization state.


## V1.1 instruction 23 (protocol v3)

This is a replacement patch against the same fixed upstream tree, not an
incremental v2 patch. The prior approved v2 patch fingerprint was
`63f806a2e071494db6dc5bfa471a72f9f05e67325afeaae154dbec0bdef9eb52`.
v3 changes only the existing device admin projection, same-token pending
reconnect, first-only device secret issuance using the existing enrollment
endpoint, and browser session recovery. The browser utility is included and
pinned by the AAM helper. No auth data migration and no new privileged endpoint.
Run the focused test after preparing the fixed tree:
```sh
AAM_TEST_UPSTREAM_ROOT="$PWD" node --test /path/to/AAM/tests/upstream-device-identity.mjs
```
See [DEVICE_IDENTITY.md](../../docs/DEVICE_IDENTITY.md) for behavior, tests,
compatibility and manual acceptance.
