# Standard procedure: integrating main into a feature stack, step by step

Use this whenever a long-lived branch (or stack of branches) has drifted behind
`main` and must be brought up to date. Written after the 2026-11 pi-platform
rebase, where a single big rebase of a stacked branch chain produced ~50 commits
of repeated conflicts and silently destroyed untracked working files.

## The rule that prevents all of this

**Nothing untracked may exist outside git when an integration starts.**
Untracked files do not survive branch switches, rebases, or aborts. Before any
integration work:

1. `git status --short` — every `??` entry is either committed, added to
   `.gitignore`, or copied to a dated backup (`/tmp/<repo>-untracked-<date>/`).
2. `git stash list` — note what is stashed and why; a stash is not a home.

## The procedure

### 0. Preserve before touching anything

```bash
git switch <working-branch>
git switch -c <working-branch>-pre-integration   # snapshot, even if "clean"
```

A checked-out reference copy of the last known-good tree (for this repo:
`~/nWave_org/`) is also required. It is the comparison target for every step.

### 1. Choose the shape of the integration

- **Default: cherry-pick main's commits onto the working branch, one at a
  time, oldest first.** Branch history is never rewritten, no force-push is
  needed, and each conflict is one commit-sized decision made while its
  context is fresh.
- Rebase/merge of the whole branch in one leap is allowed only when the
  branch has fewer than ~5 of its own commits.

For a stacked chain (branch B contains A, C contains B): integrate **the tip
branch first**, then reset each lower branch to the matching point, or repeat
the procedure per branch from the bottom up. Never one big rebase across the
whole chain.

#### Parallel variant: integrated branches in a separate worktree

Preferred when the reviewer wants per-rung sign-off, or when other lanes must
keep working against the live stack during the integration. The originals stay
untouched until one final, human-approved pointer swap.

```bash
# separate checkout, so no untracked files in the main tree are ever at risk
git worktree add ../<repo>-integration <target-base>   # e.g. v4.4.0
cd ../<repo>-integration

# one copy branch per rung, bottom up
git switch -c <branch>-integrated                      # = target-base + cherry-picks
# ... run the integration loop and gates ...
git switch -c <next-branch>-integrated <branch>-integrated
# ... repeat for the next branch up the stack ...
```

Properties and costs:

- Originals (`<branch>`, remote and local) never move during the work; abort is
  just deleting the `-integrated` branch and the worktree.
- Side-by-side review is direct: `git diff <branch> <branch>-integrated` shows
  exactly what the integration changed.
- The history rewrite is **deferred, not avoided**: the final swap still moves
  the original branches and still needs `--force-with-lease` pushes.
- The stack must be **frozen** while the integration runs. A commit landing on
  any original branch during the pass means redoing that branch's pass.
- The untracked-file rule still applies to the *integration worktree*, but the
  main tree's untracked files are simply never touched.
- The branches are sequentially dependent: rung 2 rebases onto the new rung 1,
  rung 3 onto the new rung 2. Only the integration lane runs in parallel with
  unrelated work, never the per-branch passes against each other.

Finish with one atomic swap: `git branch -f <branch> <branch>-integrated` per
branch (bottom-up order no longer matters at this point), then
`--force-with-lease` push each, then remove the worktree and the copy branches.

### 2. Enumerate the commits to integrate

```bash
git merge-base main <working-branch>          # where we diverged
git log --oneline <merge-base>..main          # the steps, oldest first
```

### 3. The integration loop — one main commit at a time

For each commit C, oldest first:

```bash
git cherry-pick C
```

Then, before moving on, ALL of these must hold:

- **Gate: `make test` must pass with ZERO skips.** Skipped tests are
  unverified tests: run them. In this repo the E2E tests are gated behind
  `NWAVE_PI_E2E=1` with `pi` on PATH, so the full gate is
  `NWAVE_PI_E2E=1 make test` (or `NWAVE_PI_E2E=1 uv run --extra test pytest tests -n auto`).
  A step is not "done" because the cherry-pick applied cleanly. If
  `make test` does not exist, run every test the repo has and record the
  command used.
- **Gate: diff against the reference copy.** For every file the step touched:
  `git diff <working-branch>-pre-integration -- <path>` and, where the
  reference copy holds the intended result, `diff` against it. A resolution
  that matches the reference tree is presumed right; one that diverges from
  both main and the reference needs an explicit reason written into the
  commit message.
- **Gate: human sign-off.** Each completed step (commit applied, gates green,
  resolution explained) is presented to the requester, who approves it before
  the next step starts. No step is "done" until approved.
- On conflict: resolve only this collision. Prefer the side that matches the
  reference copy's semantics; when both sides added different things, keep
  both. Do not silently drop a hunk. If a `--ours`/`--theirs` shortcut is
  used, run `git show C -- <file>` afterwards and confirm the commit's
  content is actually present in the result — `--ours` on a genuinely new
  commit deletes its work.

### 4. Gate on failure

If `make test` fails after a step:

1. Fix it in this step; do not carry a red suite into the next pick.
2. If the failure pre-dates the step (verify on the pre-integration snapshot
   or the reference copy), record it and continue — but list it as known
   debt at the end.
3. Never skip a test to make a step green.

### 5. Finish

- Run the full gate one last time: `make test` (or equivalent) on the
  integrated tip.
- Compare the whole tree against the reference copy:
  `diff -rq <reference> .` (excluding build artifacts) and explain every
  difference.
- Push with `--force-with-lease` only if history was rewritten; plain `push`
  for cherry-pick lines.
- Update the lower branches of a stack to the integrated state, or repeat
  the procedure per branch.
- Delete the pre-integration snapshot only after the push is confirmed.

## Anti-patterns that caused the 2026-11 incident

- Rebasing a 5-branch stacked chain in one pass: the same three files
  conflicted in ~50 commits; each resolution was re-fought and context was
  lost.
- `git checkout --ours <many files>` in a loop during a rebase: it silently
  discarded genuinely-new commit content and left conflict markers behind.
- Untracked working files (`tests/support/`, `uv.lock`) treated as if they
  would survive branch switching. They did not, and the pytest config
  referenced the lost plugins, breaking `make test`.
- Trusting a clean `git status` as proof of correctness instead of running
  the test gate.
