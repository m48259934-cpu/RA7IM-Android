# RA7IM System Architecture

**Status:** implementation architecture baseline  
**Scope:** requirement 2 — general architecture  
**Decision date:** 2026-12-22

## 1. Product constraints and architecture decision

RA7IM is a general assistant that runs on Android/Termux and on the web. Skills are user-supplied, optional task inputs; no skill is permanently baked into the application. The architecture is therefore local-first and portable rather than dependent on a cloud-only deployment.

The requirement's example technologies (Next.js/React, React Native/Flutter, FastAPI/Node, PostgreSQL/Redis/S3, Docker/gVisor/Firecracker) are alternatives, not mandatory brands. The selected implementation preserves the working Android runtime and provides a separate web client.

## 2. Logical architecture

```text
Web client (React + Vite) ───────┐
                                 ├── HTTP JSON + SSE ──> Python application server
Android client (WebView UI) ─────┘                           │
                                                            ├── Agent loop / tool registry
                                                            ├── Model provider adapter
                                                            ├── Web research (search + page fetch)
                                                            ├── File and skill ingestion
                                                            ├── Skill planning / approval / execution controller
                                                            └── Output and memory services
                                                                  │
                       ┌──────────────────────────────────────────┼─────────────┐
                       ▼                                          ▼             ▼
                SQLite stores                           Local file storage   External model API
                conversations,                          attachments,        (OpenAI-compatible
                sessions/events,                          workspaces,         endpoint; provider
                memory, tasks                             generated outputs   configured at runtime)
```

## 3. Component responsibilities

| Layer | Selected implementation | Responsibility |
|---|---|---|
| Web client | React 19 + Vite + TypeScript | Browser chat experience and artifacts |
| Android client | Native Android shell + WebView chat UI | Android packaging, device integration, local UI |
| Application server | Python standard-library HTTP server | Local API, request validation, lifecycle, static assets |
| Live transport | Server-Sent Events (SSE) | Token deltas, tool lifecycle events, task updates, reconnectable event stream |
| Agent orchestration | `tool/agent.py` + `tool/registry.py` | Model/tool loop, bounded rounds/calls, argument validation |
| Model integration | `tool/model_config.py` + `tool/agent.py` | Runtime-configured OpenAI-compatible chat endpoint, secret-safe configuration |
| Research | `tool/web_research.py` | Public HTTPS search/page retrieval with URL and destination protections |
| Persistence | SQLite with WAL | Local conversations, sessions, event journal and memory |
| File storage | App-private local directories | Uploaded files, pending skills, workspaces and outputs |
| Skill execution | `engine/runtime/*` | Read/analyze/plan, explicit approval, staged execution and verification lifecycle |

## 4. Runtime and data flows

### Chat
1. Client submits a bounded JSON request to `/api/chat/stream`.
2. Server validates local origin, request size, message structure and attachments.
3. A durable request session is created with an idempotency key.
4. Agent invokes the configured model and dispatches only registered, schema-validated tools.
5. SSE events are persisted with sequence numbers and streamed to the client.
6. Completion/failure is recorded; clients can recover events after reconnecting.

### Skill task
1. Uploaded ZIP is stored as a pending attachment and inspected as untrusted data.
2. Reader/analyzer/planner produce a reviewable task plan and workspace.
3. No skill command runs during reading or planning.
4. Explicit user approval is required before execution.
5. Stage results are recorded and passed through verification before completion.

### Files and outputs
Uploads are type/size checked and stored in app-private directories. Skill workspaces separate skill source, inputs and outputs. Output APIs resolve paths under the task output root rather than accepting arbitrary filesystem paths.

## 5. Security boundaries

- The local server accepts only recognized local host/origin combinations.
- Model API keys are not returned by the public model-configuration endpoint and are written with restrictive file permissions on POSIX.
- Tool calls are schema-validated and bounded by agent round, call and result-size limits.
- Web retrieval is HTTPS-only, rejects redirects, and blocks private/non-global destinations.
- Skill archives and their contents are untrusted; archive extraction validates paths, links, counts and sizes.
- Skill execution is approval-gated and uses a per-task workspace with separate input/output directories.
- The current Android deployment is a single-user, device-local runtime. It must not be represented as a multi-tenant cloud sandbox.

## 6. Persistence decision

SQLite is the selected default for the Android/local-first deployment because it is embedded, durable and requires no separate database daemon. PostgreSQL/Redis/S3 are not silently claimed as installed. If a hosted multi-user service is introduced later, the repository will add a separate deployment profile with PostgreSQL for shared relational data, Redis for ephemeral coordination and object storage for large artifacts.

## 7. Known architecture limits (not misrepresented as complete)

- The server currently uses Python's threaded HTTP server, not FastAPI.
- Persistence is SQLite, not PostgreSQL or Redis.
- Uploaded files and outputs use local app-private storage, not S3.
- Model integration is an OpenAI-compatible endpoint configured at runtime; no fixed Anthropic dependency is assumed.
- The task workspace is filesystem isolation and policy enforcement; it is not equivalent to a hardened Docker/gVisor/Firecracker kernel sandbox.
- Android chat UI is WebView-based, not React Native or Flutter.

These are deliberate deployment choices where appropriate, and explicit hardening/hosting work where stronger isolation or multi-user service guarantees are needed.

## 8. Architecture completion checklist

- [x] Web and Android clients have a documented boundary to the same API.
- [x] Backend and SSE transport are identified and implemented.
- [x] Agent/tool orchestration and runtime model configuration are identified.
- [x] Search/page-fetch, file, skill and output services are identified.
- [x] Persistence and local storage boundaries are identified.
- [x] Skill approval and workspace lifecycle are documented.
- [x] Security boundaries and non-equivalent sandbox limitations are explicit.
- [ ] Hardened OS/container sandbox for untrusted arbitrary code (separate security work; not claimed by this architecture baseline).
- [ ] Hosted multi-user PostgreSQL/Redis/object-storage profile (not required by local Android deployment).
