"""Patch the installed pi-code package to make subagent session logging toggleable.

pi-code spawns subagent children with ``--no-session`` and gives background
children a temp session dir it deletes when the run leaves the registry. That
is why a failed child (e.g. an envelope rejection) leaves no transcript to
autopsy. This script patches the installed pi-code so that, when
``PI_CODE_SUBAGENT_SESSIONS`` is on (``1``/``on``/``true``/``yes``):

- every child persists its session under a dedicated root
  (``PI_CODE_SUBAGENT_SESSIONS_DIR`` or ``~/.pi/agent/subagent-sessions``),
  one ``mkdtemp`` dir per child, so ``pi -c``/``/resume`` never see them;
- background runs keep their session dir instead of deleting it.

Unset or ``off`` restores pi-code's exact default behavior. The patch itself is
idempotent and guarded by ``nwave-patch`` markers, so it is safe to re-run after
a pi-code upgrade.

Usage: python scripts/install/patch_pi_code_sessions.py [--pi-code-root PATH]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


DEFAULT_ROOT = Path("~/.pi/agent/npm/node_modules/pi-code").expanduser()

# child.ts: foreground and background children both take their base args from
# agentInvocationArgs; swap --no-session for a per-child persistent dir when on.
# The helpers are anchored before the function's doc comment so they stay top-level.
CHILD_TS_ANCHOR = "/** CLI args shared by foreground and background children, from the agent's config. */"
CHILD_TS_HELPERS = """/** nwave-patch: PI_CODE_SUBAGENT_SESSIONS=on persists each child's session
 * under a dedicated root instead of --no-session, so a failed child (e.g. an
 * envelope rejection) leaves a transcript to autopsy. One mkdtemp dir per
 * child: in the project's session dir a child would be the newest session
 * there, which `pi -c` and /resume would offer as the user's previous one.
 * Unset or off restores pi-code's default. */
export function subagentSessionsOn(): boolean {
  const flag = (process.env.PI_CODE_SUBAGENT_SESSIONS ?? '').toLowerCase()
  return ['1', 'on', 'true', 'yes'].includes(flag)
}

/** nwave-patch: the root children persist sessions under when logging is on;
 * tmpdir when off, matching pi-code's default. */
export function subagentSessionsRoot(): string {
  return subagentSessionsOn()
    ? process.env.PI_CODE_SUBAGENT_SESSIONS_DIR ?? path.join(os.homedir(), '.pi', 'agent', 'subagent-sessions')
    : os.tmpdir()
}

/** nwave-patch: args that keep the child ephemeral when logging is off and
 * persist its session in its own dir when on. */
function subagentSessionArgs(): string[] {
  if (!subagentSessionsOn()) return ['--no-session']
  const root = subagentSessionsRoot()
  fs.mkdirSync(root, { recursive: true })
  return ['--session-dir', fs.mkdtempSync(path.join(root, 'subagent-'))]
}

"""
CHILD_TS_OLD = """  const args: string[] = ['--mode', 'json', '-p', '--no-session']"""
CHILD_TS_NEW = (
    """  const args: string[] = ['--mode', 'json', '-p', ...subagentSessionArgs()]"""
)
CHILD_TS_HELPERS_OLD = CHILD_TS_ANCHOR
CHILD_TS_HELPERS_NEW = CHILD_TS_HELPERS + CHILD_TS_ANCHOR
# Fallback for a file where the v1 repair removed the args line: anchor on the
# function signature followed by its first body line. Matches only when the
# args call is absent, since the replacement re-inserts it.
CHILD_TS_FALLBACK_OLD = """export function agentInvocationArgs(agent: AgentConfig, aliasModel?: string): string[] {
  // A concrete model wins"""
CHILD_TS_FALLBACK_NEW = f"""export function agentInvocationArgs(agent: AgentConfig, aliasModel?: string): string[] {{
{CHILD_TS_NEW}
  // A concrete model wins"""

# background.ts: move the background session dir out of tmpdir when on, and
# keep it instead of deleting it with the run.
BACKGROUND_MKDTEMP_OLD = """  const sessionDir = fs.mkdtempSync(path.join(os.tmpdir(), 'pi-code-bg-session-'))"""
BACKGROUND_MKDTEMP_NEW = """  // nwave-patch: when PI_CODE_SUBAGENT_SESSIONS is on the session lands under
  // the persistent root, so a failed run's transcript survives the registry.
  const sessionDir = fs.mkdtempSync(path.join(subagentSessionsRoot(), 'pi-code-bg-session-'))"""

BACKGROUND_RM_OLD = """function removeRunFiles(run: BackgroundRun): void {
  for (const dir of [run.rebuiltPromptDir, run.sessionDir]) {
    if (dir) fs.rmSync(dir, { recursive: true, force: true })
  }"""
BACKGROUND_RM_NEW = """function removeRunFiles(run: BackgroundRun): void {
  // nwave-patch: a session dir under the persistent root is kept when logging
  // is on; it is not the run's temp dir and must survive the run.
  for (const dir of [run.rebuiltPromptDir, run.sessionDir]) {
    if (dir && !(dir === run.sessionDir && subagentSessionsOn() && dir.startsWith(subagentSessionsRoot() + path.sep))) fs.rmSync(dir, { recursive: true, force: true })
  }"""

# background.ts already imports child.ts; extend that import with the helpers.
BACKGROUND_IMPORT_OLD = "import { taskWithStartContext } from './child.ts'"
BACKGROUND_IMPORT_NEW = "import { subagentSessionsOn, subagentSessionsRoot, taskWithStartContext } from './child.ts'"

# background.ts: os may become unused for the tmpdir call, but os.homedir is not
# used there; verify os is still referenced before rewriting imports (it is:
# path.join(os.tmpdir(), ...) is the only use, now moved). Rewrite it to keep
# `os` only if still needed.
BACKGROUND_OS_CHECK = "os."


def patch_file(path: Path, replacements: list[tuple[str, str]]) -> tuple[str, bool]:
    """Apply replacements; return (report line, fatal).

    fatal is True when the file matches neither the pristine nor the patched
    package content — such a tree is not a pi-code package and nothing is
    written. An already-patched file (every replacement's new text present)
    is an idempotent skip, not a fatal.
    """
    text = path.read_text(encoding="utf-8")
    applied = 0
    replaced = False
    missing: list[str] = []
    for old, new in replacements:
        if new in text:
            applied += 1  # already applied
            continue
        if old not in text:
            missing.append(old.splitlines()[0])
            continue
        text = text.replace(old, new, 1)
        applied += 1
        replaced = True
    if missing:
        if replaced:
            return (
                f"FATAL {path.name}: partially patched, anchors not found: "
                f"{'; '.join(missing)}"
            ), True
        return (
            f"FATAL {path.name}: expected package content not found: "
            f"{'; '.join(missing)}"
        ), True
    if not replaced:
        return f"SKIP {path.name}: already patched", False
    path.write_text(text, encoding="utf-8")
    return f"OK   {path.name}: patched", False


def patch(pi_code_root: Path, repair: bool = False) -> int:
    subagent = pi_code_root / "extensions" / "subagent"
    if (
        not (subagent / "child.ts").is_file()
        or not (subagent / "background.ts").is_file()
    ):
        print(
            f"ERROR {pi_code_root} does not look like a pi-code package",
            file=sys.stderr,
        )
        return 1

    if repair:
        # Undo the v1 misplacement: the helper block landed inside agentInvocationArgs.
        child = subagent / "child.ts"
        text = child.read_text(encoding="utf-8")
        start = text.find("// nwave-patch: toggled session persistence\n")
        if start != -1:
            text = text.replace("// nwave-patch: toggled session persistence\n", "")
            end = text.find("  // A concrete model wins")
            misplaced = text[start:end]
            text = text[:start] + text[end:]
            text = text.replace(
                CHILD_TS_ANCHOR,
                CHILD_TS_HELPERS.rstrip("\n") + "\n\n" + CHILD_TS_ANCHOR,
                1,
            )
            # The v1 block contained the replaced args line; make sure the
            # replacement form is back inside agentInvocationArgs.
            if CHILD_TS_NEW not in text:
                text = text.replace(
                    "aliasModel?: string): string[] {\n",
                    "aliasModel?: string): string[] {\n" + CHILD_TS_NEW + "\n",
                    1,
                )
            if CHILD_TS_NEW not in text:
                text = text.replace(
                    "  // A concrete model wins",
                    "  " + CHILD_TS_NEW.lstrip() + "\n  // A concrete model wins",
                    1,
                )
            child.write_text(text, encoding="utf-8")
            print(
                f"OK   child.ts: repaired v1 misplacement ({len(misplaced)} bytes moved)"
            )
        else:
            print("SKIP child.ts: no v1 misplacement found")

    results = [
        patch_file(
            subagent / "child.ts",
            [
                (CHILD_TS_OLD, CHILD_TS_NEW),
                (CHILD_TS_FALLBACK_OLD, CHILD_TS_FALLBACK_NEW),
                (CHILD_TS_HELPERS_OLD, CHILD_TS_HELPERS_NEW),
            ],
        ),
        patch_file(
            subagent / "background.ts",
            [
                (BACKGROUND_IMPORT_OLD, BACKGROUND_IMPORT_NEW),
                (BACKGROUND_MKDTEMP_OLD, BACKGROUND_MKDTEMP_NEW),
                (BACKGROUND_RM_OLD, BACKGROUND_RM_NEW),
            ],
        ),
    ]
    for line, _fatal in results:
        print(line)
    if any(fatal for _, fatal in results):
        print(
            f"ERROR {pi_code_root} does not look like a pi-code package",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pi-code-root",
        type=Path,
        default=DEFAULT_ROOT,
        help="Path to the installed pi-code package",
    )
    parser.add_argument(
        "--no-repair", action="store_true", help="Skip repairing the v1 misplacement"
    )
    args = parser.parse_args()
    result = patch(args.pi_code_root.expanduser(), repair=not args.no_repair)
    if result == 0:
        print(
            "\nToggle with PI_CODE_SUBAGENT_SESSIONS=on (persist) or =off/unset (pi-code default)."
        )
    return result


if __name__ == "__main__":
    sys.exit(main())
