# Local execution isolation (free / Android-first)

## Security boundary

RA7IM's task workspace, argv validation, output caps, timeout and POSIX
resource limits are useful defense-in-depth. They do **not** isolate arbitrary
skill code from the Android app UID, private files, or the device kernel.

The local sandbox adapter in `engine/runtime/local_sandbox.py` detects
Bubblewrap and builds a networkless namespace command when it is available.
It intentionally fails closed when Bubblewrap is absent. A detected executable
is not proof that Android permits user namespaces: deployment must run a
real namespace smoke test and verify that network access is unavailable and
writes outside the task workspace fail.

## Android / Termux status

Do not assume PRoot, a separate working directory, Python subprocesses, or
environment-variable filtering are a security sandbox. On stock Android,
unprivileged apps generally share the app UID across their own processes.
Termux cannot grant itself kernel namespaces or a different UID.

If Bubblewrap namespace creation is unsupported, the secure behavior for
untrusted skill commands is to refuse execution and explain why. A compatibility
mode may be offered only as an explicit, per-task user decision, clearly
labelled **not sandboxed**. Never silently downgrade.

## Free options

1. Android's platform isolated processes: a minimal non-exported isolated service and AIDL Binder probe are now implemented in the Android app. This verifies IPC plumbing in source; it does not yet provide arbitrary command execution or prove the device's runtime isolation.
2. Bubblewrap on a Linux environment: namespaces and a restricted mount view
   when the host permits user namespaces.
3. WebAssembly/WASI: suitable only for skills whose required tools and
   filesystem/network needs fit the WASI runtime; it cannot transparently run
   arbitrary FFmpeg/Chromium/Node workflows.

GitHub-hosted CI is for tests, not a persistent task-execution sandbox.

## Required deployment verification

- Run a namespace smoke test on the actual target device.
- Verify an attempted network connection fails from inside the sandbox.
- Verify writes outside the task workspace fail.
- Verify the process cannot see host secrets or app-private configuration.
- Verify process, memory, CPU, file-size and wall-clock limits.
- Verify cleanup after success, error, cancellation and timeout.

The Android isolated service currently exposes only a fixed identity/private-sentinel/permission probe and a 64 KiB bounded echo. It does not execute arbitrary commands. Until device-level tests pass, report UID/filesystem/network isolation as **unverified** and do not claim the architecture task is closed.
