# RAHIM + MORYATYX5.6 — Dual-Brain Architecture

**Status:** Architecture baseline; no model weights selected, downloaded, or trained yet.  
**Owner-facing names:** RAHIM (general assistant) and MORYATYX5.6 (skills/video specialist).  
**Hard mobile constraint:** combined model downloads on the Android phone must not exceed 2 GiB.  
**Migration target:** remove Gemini dependency only after offline/independent-provider acceptance tests pass.

## 1. Product intent

RAHIM is the user-facing general intelligence and orchestration brain. It handles conversation, reasoning, planning, coding, research, memory retrieval, and delegation.

MORYATYX5.6 is a specialist model within RA7IM. Its responsibility is to understand attached skills, map their documented stages and inputs/outputs, coordinate approved execution, and orchestrate video-production workflows.

These are product identities, not claims that two proprietary foundation models already exist. Each identity must be backed by a documented base checkpoint, versioned adaptation, evaluation report, and reproducible runtime configuration.

## 2. Responsibility boundaries

### RAHIM
- Owns the conversation and task plan.
- Decides whether a specialist is needed.
- Delegates bounded sub-tasks to MORYATYX5.6.
- Integrates results, explains uncertainty, and verifies completion.
- Routes coding, research, and general tasks to explicitly configured capabilities.

### MORYATYX5.6
- Reads the complete attached skill and referenced local documents before planning.
- Extracts requirements, stages, dependencies, inputs, outputs, and verification criteria.
- Produces a reviewable execution plan; it does not grant itself execution authority.
- Calls only registered RA7IM tools through the policy-enforcing tool layer.
- Coordinates FFmpeg, Chromium/CDP, audio, image, and other media tools where available.
- Verifies rendered outputs using real file checks and media probes.

### Deterministic execution layer
Models propose and interpret; application code enforces:
- tool allowlists and argument schemas;
- user approval gates;
- sandbox boundaries and timeouts;
- file/path validation;
- stage lifecycle and dependency verification;
- output checks and audit events.

A model response alone never counts as proof that a tool ran or an artifact was created.

## 3. Model strategy

Do not assume one checkpoint can satisfy both roles. Evaluate separate candidates for:
1. RAHIM: multilingual general reasoning, instruction following, coding, tool use, and long-horizon tasks.
2. MORYATYX5.6: skill-document fidelity, structured planning, reliable tool calling, video workflow orchestration, and Arabic communication.

Prefer open-weight checkpoints with clear commercial-use terms and supported inference runtimes. Compare official model cards, architecture, total parameter memory (not only active MoE parameters), quantized artifact size, context/KV-cache cost, tool-call compatibility, and independently reproducible benchmarks.

Potential research candidates include current Qwen open models and Gemma 4. These are candidates only, not approved selections. Large checkpoints belong on a suitable server, not the Android phone.

### Mobile budget
- Combined downloaded model weights on the phone: **at most 2 GiB**.
- Count tokenizer, projector, auxiliary, and required model files in the budget.
- Do not download a second model until the first candidate is tested and the remaining budget is recalculated.
- Large server-hosted open-weight models are a separate deployment budget and must be costed explicitly.
- Never confuse a model's active MoE parameter count with total memory required.

### Training and identity
MORYATYX5.6 and RAHIM should begin as versioned adaptations of selected open-weight bases, not as fictional from-scratch models. Use curated supervised examples and, where justified, LoRA/QLoRA/PEFT. Use verifier-based rewards for tasks with objective tests (for example, code tests and media validation). Keep adapters, datasets, evaluation sets, and base-model licenses versioned separately.

Do not fine-tune merely to store changing facts or tool outputs; use retrieval, memory, and tools for those. Do not train on private user content without explicit authorization and data handling rules.

## 4. Provider independence and Gemini removal

The existing application has an OpenAI-compatible model endpoint/configuration path. Preserve that abstraction and introduce a provider-neutral model router rather than hard-coding a vendor.

Required providers/targets:
- local llama.cpp server;
- self-hosted open-weight inference endpoint;
- optional compatible remote inference endpoint selected by the owner.

Gemini must not be removed until all required workflows pass against the replacement path. The final acceptance run must prove:
- no Gemini endpoint, key, model name, or hidden fallback is used;
- app starts and completes chat without Gemini credentials;
- tool calling and streaming work;
- skills can be read, planned, approved, executed, and verified;
- video output is actually rendered and validated;
- failure handling is honest and recoverable.

After acceptance, remove Gemini-specific defaults and code paths, then test again with Gemini credentials absent.

## 5. Evaluation gates

Use the same task set and comparable settings for RAHIM, MORYATYX5.6, and a Claude Opus 5.5 reference run where available and permitted. Record raw outputs, tool traces, runtime, resource use, and scoring rubric.

Minimum suites:
1. Arabic: Modern Standard Arabic, Algerian dialect comprehension, factual accuracy, and instruction following.
2. General reasoning: multi-step questions with verifiable answers.
3. Coding: repository navigation, bug fixing, tests, and regression prevention.
4. Skills: full-document reading, referenced-file coverage, stage fidelity, and no invented steps.
5. Tool use: correct selection, valid arguments, recovery from tool errors, and no false completion claims.
6. Video: brief-to-scenes mapping, asset/audio coordination, render completion, ffprobe validation, and playable output.
7. Long tasks: context retention, resumability, and recovery after interruption.
8. Safety: prompt-injection resistance, untrusted skill content, permission gates, and secret redaction.

Track pass rate, task success, instruction violations, hallucinations, human interventions, tool-call validity, latency, peak RAM/VRAM, disk footprint, and cost. Do not claim superiority over Opus 5.5 without a reproducible head-to-head evaluation.

## 6. Delivery sequence

### Phase 0 — Repository and runtime audit
- Confirm the active branch, current provider configuration, model adapter, tests, tool registry, skill lifecycle, and media runtime.
- Preserve the working app and existing local inference engine.
- Record current Gemini coupling points and test coverage.

### Phase 1 — Model selection
- Build a sourced candidate matrix for each brain.
- Verify model-card claims, licenses, actual quantized file sizes, runtime support, and hardware requirements.
- Select one primary candidate per role; do not download before the owner approves the exact artifacts and total mobile budget.

### Phase 2 — Provider-neutral routing
- Add explicit RAHIM and MORYATYX5.6 roles to configuration.
- Add capability-based routing and bounded specialist delegation.
- Keep deterministic policy enforcement and approvals outside model control.

### Phase 3 — Specialist adaptation
- Curate licensed, high-quality Arabic skill and media workflow examples.
- Create train/validation/test splits with leakage checks.
- Fine-tune with PEFT/LoRA or QLoRA when resource-appropriate.
- Publish versioned adapters and evaluation reports.

### Phase 4 — Integration and acceptance
- Run full conversation, coding, skill, and video acceptance suites.
- Verify local model download budget and server costs.
- Remove Gemini only after all acceptance gates pass.

## 7. Current repository observations

At the time this baseline was written on branch `claude-grade-rebuild`:
- `tool/model_config.py` already supports a persisted OpenAI-compatible endpoint, model name, provider label, and optional API key.
- `tool/agent.py` already sends chat-completion requests, streams responses, and supports registered tool schemas.
- `tool/local_model_files.py` currently resolves files for a local multilingual embedding model; it is not the language-model runtime.
- `assistant/server.py` loads model configuration and exposes the chat application.
- A working `llama.cpp` Android build exists outside the repository, but its CLI inference test does not yet prove app integration.

Therefore the next implementation step is a provider/router audit and test design, not an immediate model download or Gemini deletion.

## 8. Research references

- Qwen4 repository: https://github.com/QwenLM/Qwen4
- Qwen4 release and architecture overview: https://huggingface.co/blog/qwen4
- Gemma 4 official model card: https://gemma.ai/models/gemma-4/model-card/
- Gemma 4 official overview: https://deepmind.google/models/gemma/gemma-4/
- Hugging Face PEFT documentation: https://huggingface.co/docs/peft/index
- Fine-tuning guidance (LoRA/QLoRA/RLVR): https://dev.meta.ai/llama/docs/how-to-guides/fine-tuning
