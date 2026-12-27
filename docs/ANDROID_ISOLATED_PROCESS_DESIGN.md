# Android isolated-process execution design

## Status

The first Android integration milestone is now implemented in source: a non-exported isolated service, AIDL Binder contract, UID/private-file/permission probe, and a 64 KiB bounded echo. This is a boundary probe and transport test only; it does not execute arbitrary skill commands and does not yet prove device-level isolation.

## Bash scope decision (2026-12-27)

The Bash tool acceptance scope is **Linux hosts with a verified Bubblewrap kernel sandbox only**. Android/Termux is explicitly unsupported for Bash in this milestone: the tool must refuse execution when Bubblewrap or the required kernel isolation is unavailable. No fallback to the app UID, a same-UID subprocess, PRoot, or an ordinary shell is permitted. This is an accepted scope boundary, not a claim that Android Bash execution is implemented.

The Android isolated-process service remains a separate security-boundary experiment. Its UID, private-file, network, Binder-size, cancellation, and lifecycle checks do not establish Bash execution capability and are not part of the Linux Bash acceptance gate.

## Goal

Move untrusted task execution out of RA7IM's normal application UID by using an
Android Service declared with `android:isolatedProcess="true"`. Android assigns
the isolated service a separate, temporary UID with no permissions of its own.
The service must not receive broad access to the app's private files, network,
or credentials.

## Important platform boundary

An isolated service is not a drop-in subprocess wrapper for Termux. It cannot
simply execute binaries stored in the app's private directory, nor inherit the
Termux environment. The app's files and the service's isolated UID are separated.
A safe implementation must define an explicit, narrow IPC protocol and pass only
task-specific input/output handles or bounded byte payloads.

Arbitrary skill workflows that depend on Chromium, FFmpeg, Node, Python packages,
or Termux paths will not automatically work inside this service. Those tools
would need a separately designed runtime distribution and compatibility review.
Do not silently fall back to running the same command under the main app UID.

## Proposed components

1. **Execution broker (main app UID)**
   - Receives the user's approved execution manifest.
   - Validates task ID, argv schema, declared inputs/outputs, limits, and approval.
   - Creates task-scoped input/output pipes or file descriptors.
   - Never sends API keys, app preferences, cookies, or unrestricted filesystem paths.

2. **Isolated execution service**
   - Android Service with `android:isolatedProcess="true"`.
   - Non-exported; bind-only; no intent filters.
   - Uses Binder IPC with a versioned request/response schema.
   - Accepts a bounded task payload and explicit file descriptors only.
   - Enforces wall-clock timeout, output byte limits, cancellation, and cleanup.
   - Does not expose a generic arbitrary-path file API.

3. **Task transport**
   - Prefer pipes or read-only input descriptors and a dedicated output descriptor.
   - If temporary files are required, use a broker-created per-task staging area and
     pass only already-open descriptors; do not grant broad directory access.
   - Treat every byte returned by the service as untrusted and verify output paths,
     sizes, MIME/type expectations, and task ownership before importing it.

4. **Runtime strategy**
   - First milestone: isolated service performs a harmless identity/capability probe
     and demonstrates that its UID differs from the app UID.
   - Second milestone: prove it cannot read a private sentinel file belonging to
     the main app and cannot access network resources.
   - Third milestone: run a deliberately tiny, packaged test executable only after
     its provenance, ABI, dynamic libraries, and service accessibility are verified.
   - Full animator/media tools are a separate compatibility project, not implied by
     successful service startup.

## Required Android checks

On a real target device, record results for:

- Service process UID differs from the main application UID.
- Service cannot read a private sentinel created by the main app.
- Service cannot access network endpoints.
- Service cannot enumerate or read unrelated app files.
- Only explicitly passed descriptors can be read or written.
- Oversized requests and responses are rejected.
- Timeout and cancellation terminate the isolated operation.
- Service death, app restart, and device restart clean up task state.
- No credentials or unrestricted paths cross the IPC boundary.

A test is not considered passed merely because the service starts or reports
`isolatedProcess=true` in its manifest.

## Security and compatibility decision

The isolated service is a stronger Android-native boundary than a second process
under the same app UID, but it is not automatically a complete sandbox for arbitrary
native tools. The implementation must preserve fail-closed behavior for unsupported
commands and unsupported device configurations. Compatibility execution, if ever
offered, must be explicit per task and visibly marked **not sandboxed**.

## Current implementation status (2026-12-23)

- Python Bubblewrap adapter: implemented as a capability-gated fail-closed adapter.
- Python adapter/runner tests: passed in GitHub Actions after isolating runtime-directory setup in the test fixtures.
- Android service: implemented with `android:isolatedProcess="true"`, `android:exported="false"`, and a private process name.
- Binder IPC: AIDL probe plus bounded echo (64 KiB maximum) implemented; client is lifecycle-bound to `MainActivity`; privileged Binder methods are not exposed to JavaScript. Startup diagnostics now perform an exact-64-KiB round-trip and directly submit a 64-KiB+1 payload to verify service-side rejection; results are written to Android logcat under `RA7IM-Sandbox`.
- Private-file probe: app creates one fixed private sentinel; isolated service attempts to read only that fixed filename.
- Network capability: probe checks the isolated UID's `INTERNET` permission and attempts a TCP connection to a temporary loopback listener created by the main app. The result is logged on-device; the actual outcome still requires a physical-device run.
- Android Gradle/AIDL and isolated-process instrumentation checks: separate follow-up validation; not required for the accepted Linux-only Bash scope.
- Real-device UID, private-file, socket/network, oversized-payload, cancellation, restart, and process-death tests: not yet run.
- Arbitrary command execution inside the isolated service: intentionally not implemented; the current service is a boundary/transport probe only.
- Bash acceptance scope: Linux + verified Bubblewrap only; Android/Termux Bash is unsupported and must fail closed.
- Android isolated-service acceptance: remains open as a separate future task; this document does not claim it is complete.
