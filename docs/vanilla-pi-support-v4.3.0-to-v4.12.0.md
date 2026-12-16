# Vanilla Pi (pi.dev / `@earendil-works/pi-coding-agent`) support: v4.3.0 → v4.12.0

Vanilla Pi support was introduced in **v4.4.0** (first tag containing the pi files)
and refined through v4.12.0. Before this range, only **OMP (oh-my-pi, a Pi fork)**
was supported; this range added Pi-the-original as a distinct host. What changed:

## 1. New `--platform pi` installer target

- `scripts/install/plugins/pi_guard_plugin.py` (new, ~176 lines):
  `PiGuardExtensionPlugin` installs the nWave tool-call guard where Pi auto-loads
  it — `<agent dir>/extensions/nwave-hooks.ts` — plus a sha256 manifest recording
  nWave ownership. It refuses symlinks, foreign unowned files, and fails a runtime
  probe (`python -c "import nwave_ai.hooks"`) before writing.
- Registered in `install_nwave.py` when `"pi"` is in target platforms;
  `--platform pi` is a documented argparse choice ("the nWave tool_call guard
  extension, pi.dev").
- **Scope is deliberately narrow**: for pi, the installer deploys *only* the guard
  extension — not skills, agents, or `/nw-*` commands (unlike OMP, which gets the
  near-full surface).

## 2. New extension template

- `nWave/templates/pi-nwave-hooks-extension.ts.template` (107 lines, copied into
  `.nwave-wheel-assets/` too): a TypeScript Pi extension that translates Pi's
  `tool_call` events (`bash`, `write`, `edit`) into Claude-shaped `PreToolUse`
  payloads and shells out to `python -m nwave_ai.hooks PreToolUse --host pi`.
  It decides nothing itself — every block reason comes from the kept Python
  guard — and **fails closed** (non-zero exit / unreadable reply blocks the
  tool call).

## 3. Hooks core gained `pi` as a host

- `nwave_ai/hooks/__main__.py`: `HOSTS` tuple gained `"pi"` (now
  `claude, codex, cursor, copilot, omp, opencode, pi`).
- `scripts/shared/install_paths.py`: new `pi_agent_dir()` / `pi_extensions_dir()`
  — Pi's own root `~/.pi/agent` (overridable via `PI_CODING_AGENT_DIR`), explicitly
  kept **separate from OMP's** `PI_CONFIG_DIR`/`.omp` root resolution, with
  documented empirical notes on the difference.

## 4. What's *not* there yet

- The `vendor-support.md` table and per-role model rigor (`rigor_hosts.py`
  adapters: omp, opencode, copilot, claude-code, codex, devin) still have **no pi
  entry** — no docs guide (no `installing-pi.md`), no skills/agents deployment,
  and no `nwave-ai rigor` per-role model mapping for pi.

## In short

The range turned vanilla Pi from "only its fork OMP is supported" into a
recognized, minimal-surfaces host — guard enforcement via a generated TypeScript
extension plus hooks plumbing, with everything else (agents, skills, rigor, docs)
still pending.
