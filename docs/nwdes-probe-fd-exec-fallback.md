# nwdes: declared shebang scripts cannot run under `examine probe` on macOS

Branch: `fix/nwdes-probe-fd-exec-fallback` (from `origin/main`). Independent of
pi; merge into `pi-platform` afterwards.

## Symptom

`nwdes examine probe -- <declared command> ...` refuses every declared command
that is a shebang script (bash, python, ...) on macOS:

```
InputUnreadable: tool
the system refuses to run the file (Permission denied); the file system holding
the checkout may be mounted noexec ...
```

The "noexec" hint is wrong. The checkout is exec-mounted and the file is `0755`.
Result: the examiner can observe nothing, every fixed expectation is
`unmet / observation_gap`, and the examine step of a delivery cannot close.

## Cause

`src/nwdes/shell/probe.py::_run_declared` opens the checked file by descriptor
(`_open_declared`) and starts it with `subprocess.run(..., executable=f"/dev/fd/{handle}",
pass_fds=(handle,))` so the program run is the very file the descriptor walk
checked (no check-then-run swap). On macOS `execve("/dev/fd/N")` of a shebang
script fails with `EACCES`. Verified outside nwdes:

```python
fd = os.open("piconfig", os.O_RDONLY)
subprocess.run(["piconfig"], executable=f"/dev/fd/{fd}", pass_fds=(fd,))
# PermissionError: [Errno 13] Permission denied: '/dev/fd/3'
```

`packets.executable_launch_failure` maps `EACCES`/`EPERM` to the misleading
noexec remedy.

## Wanted behaviour

A declared shebang script runs under `probe` on macOS.

Agreed approach (owner accepted the trade-off for local single-user use):
if the `/dev/fd/N` launch fails with `EACCES` or `EPERM`, fall back to running
the declared path by name, still after the descriptor walk succeeded.

Known cost: the guarantee "file run == file checked" is weakened on that
fallback path (swap between check and run becomes possible). nwdes already
documents that it does not confine the examiner process. Consider keeping the
real noexec diagnostic when the by-name launch also fails with `EACCES`.

Alternatives not chosen: a compiled wrapper; waiving EXAMINE.

## Failing test (this branch)

`tests/nwdes/test_probe_declared_script.py` calls `probe._run_declared` with a
`ProbePlan` for a `#!/usr/bin/env bash` script. It fails today on macOS with the
refusal above and should pass after the fix. It passes on Linux already.

Run (main has no test config of its own; `pyproject.toml` needs
`pytest-asyncio` otherwise):

```sh
python3 -m venv /tmp/nwv && /tmp/nwv/bin/pip -q install pytest
PYTHONPATH=src /tmp/nwv/bin/python -m pytest -q tests/nwdes -p no:cacheprovider -c /dev/null --rootdir=.
```

## Separate, related bug (not in scope; has a workaround)

`nwdes prompt --role nw-user-examiner --task examine` fails with
`WorkspaceContaminated: workspace` on macOS because `tempfile.mkdtemp()` returns
`/var/folders/...` while `Path.resolve()` is `/private/var/folders/...`
(`packets.inspect_workspace` requires equality). Workaround: `export
TMPDIR=$(realpath "$TMPDIR")`. Worth its own fix (resolve the workspace path
before comparing/creating).

## Downstream context

Found while delivering feature `piconfig-default-model` in
`murderbox_config_agents/pi`. A sibling fix, `fix/nwdes-head-blobs-subdir`
(`ls-tree --full-tree` in a subdirectory repo gave a false `OracleChanged`), is
already merged into `pi-platform`.
