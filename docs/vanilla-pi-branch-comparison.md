# Vanilla Pi: `pi-platform` branch vs `v4.12.0` — gap analysis

Basis: `git diff v4.12.0..pi-platform` (59 commits ahead, 10 behind) and
`docs/pi/TODO-PARITY.md` on the branch. Only vanilla Pi functionality is compared.

The two lines take **different architectures for the same host**:

- **v4.12.0**: a *rendered TypeScript extension* (`pi-nwave-hooks-extension.ts.template`)
  dropped into stock pi's `<agent dir>/extensions/`, translating pi `tool_call`
  events to the shared Python guard. Guard only — no skills, agents, or docs.
- **pi-platform branch**: a *laddered, levelled install* (levels 1–3) built around
  **pinned `pi-code` 1.7.0** (a pi fork with a hooks module), a `CLAUDE_CONFIG_DIR`
  shell wrapper, skills + role agents + a delegation extension.

## Gaps: pi-platform → v4.12.0 (branch has it, v4.12.0 lacks it)

1. **Skills deployment** — `pi_skills_plugin.py` copies public skills to
   `~/.pi/agent/skills/` with a manifest; `PI_PATH_REWRITES` maps `~/.claude/...`
   paths. v4.12.0 installs nothing but the guard extension.
2. **Role agents deployment** — `pi_agents_plugin.py` installs agent files with
   `tools:` ceilings mapped to pi-code's `--tools` enforcement; `pi_role_mapping.py`
   / `pi_role_validation.py` own the mapping contract.
3. **Role delegation + typed replies** — `pi-code-nwave/` extension
   (spawn/delegation, `role_envelope` schemas, classify/submit) — the Codex-rung
   equivalent. Nothing like it exists in v4.12.0.
4. **Guard hardening beyond the extension** — guard via pi-code's `settings.json`
   `PreToolUse` entry plus the `CLAUDE_CONFIG_DIR` shell rc wrapper
   (`pi_shell_rc.py`); `patch_pi_code_sessions.py`; levelled uninstall/verify.
5. **Levelled install UX** — `--pi-level` (1 skills / 2 +guard / 3 +delegation),
   `--shell-rc`, legacy manifest migration (`pi_options.py`).
6. **Evidence base** — ~2,300 lines of tests (`tests/pi/`, including real-pi e2e
   under `NWAVE_PI_E2E=1`, delegation e2e, tool-ceiling live tests) and the whole
   `docs/pi/` research corpus (ADRs, falsifiers, parity ladder, known bug
   BUG-PI-subagent-envelope.md, TODO-SESSION-FORMAT).
7. **Known gaps the branch itself tracks as open**: `--platform auto` doesn't
   detect pi; no wall-clock cap on delegated children; no per-role model pinning
   (decided against); session format not native to `nwdes measure`.

## Gaps: v4.12.0 → pi-platform (v4.12.0 has it, branch lacks/dropped it)

1. **The stock-pi guard path is gone.** v4.12.0's rendered extension works with
   *vanilla* `@earendil-works/pi-coding-agent` (its public `tool_call` extension
   API, `~/.pi/agent/extensions/`). The branch deleted the template and requires
   **pinned pi-code** + `settings.json` hooks + `CLAUDE_CONFIG_DIR`. On a plain
   upstream pi install (no pi-code, no wrapper), the branch's guard **fails open**
   (documented as a warning, not a refusal) — v4.12.0's approach fails closed and
   needs no fork.
2. **v4.12.0's installer safety rails for the extension** — symlink refusal,
   foreign-file ownership refusal, cold-start runtime probe — were removed with
   the plugin rewrite; the branch's `pi_guard.py` has different (looser) failure
   semantics.
3. **Upstream release commits (10)** — the branch is behind v4.12.0 and carries
   none of its last deltas (copilot docs/observations, nwwork epics,
   `nwcore/text/escaping.py`, `pack_pin`, `account_copies`, GitHub public-issues
   tooling). Not pi-specific, but a rebase/merge debt for any upstream PR.
4. **Docs parity** — v4.12.0's `vendor-support.md` / installation guide still
   don't mention pi; the branch adds `docs/pi/README.md` but (from what the tree
   shows) doesn't wire pi into the main vendor-support table either. Neither is
   fully documented; the branch documents more.

## Net assessment

- The branch is **strictly ahead** on pi capability surface
  (skills > guard > delegation ladder, tests, evidence).
- v4.12.0 is **ahead on vanilla-pi compatibility of the guard**: its extension
  works on upstream pi out of the box, while the branch trades that for the
  pi-code fork's stronger hook surface — at the cost of a pinned-fork dependency
  and a fail-open fallback without the shell wrapper.
- Recommended reconciliation: keep the branch's ladder, but retain v4.12.0's
  rendered-extension guard as a level-2 fallback for stock pi (fail-closed), and
  rebase onto v4.12.0 before any upstream PR.
