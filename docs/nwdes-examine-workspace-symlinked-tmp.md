# nwdes: examine workspace refused when the system temp dir is a symlink

Test: `tests/nwdes/test_probe_workspace_symlinked_tmp.py` (fails on 4.3.0).
Fixed upstream in v4.12.0 (`_new_workspace()` in `src/nwdes/shell/probe.py`);
this branch (`pi-platform`, 4.3.0) lacks it.

## Symptom

On macOS, `nwdes prompt --role nw-user-examiner --task examine --handoff H`
always refuses, so EXAMINE cannot start and the delivery cannot close:

```
WorkspaceContaminated: workspace
The workspace differs from the committed public projection and scratch,
contains a symlink or checkout path, or is inside a checkout.
```

The hint is misleading: the workspace is clean.

## Cause

`probe.materialize` makes the workspace with `tempfile.mkdtemp(prefix=...)`,
which returns a path under `$TMPDIR` (`/var/folders/...`). `/var` is a symlink
to `/private/var`. `packets.inspect_workspace` compares the created path with
`workspace.resolve()` (`/private/var/...`); they differ, so `"workspace"` is
added to the contamination list.

## Fix

Resolve the temp dir before creating the workspace, as v4.12.0 does:

```python
real = Path(tempfile.gettempdir()).resolve()
Path(tempfile.mkdtemp(prefix=WORKSPACE_PREFIX, dir=real))
```

## Repro

Run from a repo with `.nwave/examine.json`:
`nwdes prompt --role nw-user-examiner --task examine --handoff <h.json>`.
The test reproduces it on any OS by pointing `tempfile.tempdir` at a symlink.
