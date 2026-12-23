# Codex Mobile P2.1 review patch — NOT deployment-ready

- Upstream: https://github.com/Ike-li/codex-mobile
- Exact commit: `a6a8c7fe61b016985848271ea0edb0fc83a80988` (0.1.0).
- Git tree verified: `2f4f13b9119a1cdfdbcd22d725f973cea67d74ae`.
- Patch: `a6a8c7f-device-admin.patch`, SHA256 `d382aad2b45ad26bda6dc3e0ed85479f4f95dd3dd54dfd07471b812b65fdc76f`.
- MIT license: see LICENSE. This directory contains the proposed diff, not the complete upstream project.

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
node --test test/unit/devices.test.mjs test/unit/device-cli.test.mjs
node --test test/integration/server-integration.test.mjs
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

## Review gates

The default AAM API still denies every mutation. The opt-in helper
`AAM_DEVICE_ADMIN_REVIEW_QUERY=1` forwards only list requests; it forcibly
advertises false write capabilities. The upstream `CODEX_DEVICE_ADMIN=1`
switch is for isolated testing only. Do not enable it on a deployed service.
The cloud environment denied even a minimal AF_UNIX bind (EPERM); the real
gateway integration test therefore failed before its first management query.
See the design document for results, limitations and mandatory next steps.
