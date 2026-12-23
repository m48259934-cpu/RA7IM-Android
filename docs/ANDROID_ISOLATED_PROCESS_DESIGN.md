# Android isolated-process execution design

## Status

Design proposal only. This document does not claim that kernel isolation is implemented.
The current Python runner remains fail-closed when Bubblewrap is unavailable.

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

## Current implementation status

- Python Bubblewrap adapter: implemented as a capability-gated fail-closed adapter.
- Unit tests for adapter/runner: latest GitHub Actions run passed.
- Android isolated service: initial non-exported isolated-process Binder probe implemented; identity-only IPC, no command execution or filesystem API.
- Automated manifest/IPC contract tests: added; CI result pending.
- Device-level UID, filesystem, and network isolation tests: not run.
- Full task 2 acceptance: still open.
