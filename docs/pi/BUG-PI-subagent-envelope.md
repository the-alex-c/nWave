# Pi Bug: Agent tool fails with generic "no valid submit call" error and discards the child transcript

## Summary

When a subagent dispatched via the `Agent` tool fails to produce an acceptable
`submit_<agent-name>` envelope, pi reports only:

```text
Agent failed (envelope): no valid submit_nw_solution_architect call
```

and **persists no transcript of the child session**. The user cannot distinguish
"model never called the submit tool" (e.g. exhausted `maxTurns`) from "model called
it with a malformed payload" (schema validation failure). Minutes of real model work
are silently lost.

## Environment

- Host: pi coding agent harness
- Affected tool: `Agent` (subagent dispatch)
- Agent spec: `~/.pi/agent/agents/nw-solution-architect.md`
  (frontmatter declares `tools: read, write, find, grep, bash, submit_nw_solution_architect`, `maxTurns: 40`)
- Provider/model used by the child: `z-ai` / `glm-5.3-flash`
- Date of reproductions: 2026-11-23 (UTC times below)

## Reproduction

### A. Probe — submit tool works (control)

Dispatch `nw-solution-architect` with a trivial prompt:

> Repro probe: reply with exactly the word PROBE-OK and nothing else. Do not use
> any tools. Do not record anything with nwdes.

**Result: success.** The child returns a valid structured envelope (full
schema-shaped design JSON, `outcome: accepted`). This proves the
`submit_nw_solution_architect` tool is registered and the model can emit a valid
envelope.

### B. Real task — envelope rejection (bug)

Dispatch `nw-solution-architect` with a substantial role bundle (~313-line
generated `nwdes prompt` bundle instructing the role to read files, run `nwdes
design` CLI verbs via Bash, and close). Three attempts, all identical result:

```text
Agent failed (envelope): no valid submit_nw_solution_architect call
```

Observed child runtimes (from the request log, see Evidence below):
02:19:43–02:22:20Z (~2.6 min), 02:22:23–02:27:24Z (~5 min), plus one later retry.
All of the child's work is lost.

## Expected behavior

Either:
1. The envelope error names the actual cause (e.g. "subagent ended without calling
   the submit tool after N turns" vs. "submit call failed schema validation:
   <detail>"), **and**
2. The child's full transcript is persisted (at least on failure), so the failure
   is diagnosable and the model work is not silently discarded.

## Actual behavior

- Generic one-line envelope error only.
- No child transcript anywhere: nothing under `~/.pi/agent/sessions/**` for the
  child; only metadata (no messages) in
  `~/.pi/agent/nwave-requests/<parent-session-id>.jsonl`.

## Evidence

- Only surviving child metadata (no chat content):
  `~/.pi/agent/nwave-requests/01a20630-890c-7152-b196-956d41dc85c7.jsonl`:

```json
{"role":"nw-solution-architect","task":null,"slice":null,"start":"2026-11-23T02:19:43.293Z","end":"2026-11-23T02:22:20.365Z","continuation":false,"rework":false,"model":{"provider":"z-ai","model":"glm-5.3-flash"}}
{"role":"nw-solution-architect","task":null,"slice":null,"start":"2026-11-23T02:22:23.219Z","end":"2026-11-23T02:27:24.668Z","continuation":false,"rework":false,"model":{"provider":"z-ai","model":"glm-5.3-flash"}}
```

- Exact error string returned to the parent as the tool result:
  `Agent failed (envelope): no valid submit_nw_solution_architect call`

## Impact

- Silent loss of child model work (observed: ~8 minutes across two runs).
- Undiagnosable failure: no transcript, no cause, no distinction between model
  error and harness validation error.
- With role agents that declare `maxTurns` and receive large work bundles (e.g.
  nWave's generated role prompts), "out of turns before submitting" is a
  structurally likely failure mode that this error makes impossible to confirm.

## Suggested fix directions

- Persist the child session transcript even when the envelope check fails
  (e.g. under the parent session or a dedicated failed-subagents directory).
- Differentiate the error: turn budget exhausted vs. missing submit call vs.
  schema-invalid payload (include the validation detail).
- Optionally: on turn-budget exhaustion, still attempt one final submit-turn
  before failing.
