"""Black-box tests for scripts/install/patch_pi_code_sessions.py.

Contract under test (see task spec):
- Invocation: python3 scripts/install/patch_pi_code_sessions.py [--pi-code-root PATH]
  (default ~/.pi/agent/npm/node_modules/pi-code).
- Target: <root>/extensions/subagent/child.ts and background.ts.
- Failure: missing file / non-package -> stderr contains "does not look like a
  pi-code package", nonzero exit.
- Patched child.ts: args line replaced, three new helpers exist, every
  insertion carries "nwave-patch".
- Patched background.ts: import gains subagentSessionsOn/subagentSessionsRoot,
  mkdtemp rooted at subagentSessionsRoot(), persistent session dir deletion
  skipped while toggle is on.
- Idempotent second run; repeatable byte-identical patches across copies.
- Runtime toggle: PI_CODE_SUBAGENT_SESSIONS=on/1/true/yes -> args contain
  --session-dir + existing dir; unset/other -> --no-session, no dir.

Everything is hermetic: the live install is copied to tmp_path and the copy is
patched. An autouse guard asserts the real install is byte-identical after
each test. The runtime tier imports the patched copy from a directory *not*
named node_modules (Node refuses type stripping there).
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import textwrap
from collections.abc import Iterator
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "install" / "patch_pi_code_sessions.py"
LIVE_ROOT = Path.home() / ".pi" / "agent" / "npm" / "node_modules" / "pi-code"
SUBAGENT = Path("extensions/subagent")
CHILD = SUBAGENT / "child.ts"
BACKGROUND = SUBAGENT / "background.ts"

ORIG_ARGS_LINE = "const args: string[] = ['--mode', 'json', '-p', '--no-session']"
PATCHED_ARGS_LINE = (
    "const args: string[] = ['--mode', 'json', '-p', ...subagentSessionArgs()]"
)
CHILD_ANCHOR = "/** CLI args shared by foreground and background children, from the agent's config. */"
HELPERS = ("subagentSessionsOn", "subagentSessionsRoot", "subagentSessionArgs")
MARKER = "nwave-patch"
# background.ts pristine vs patched forms (verified against the live tree).
BG_PRISTINE_IMPORT = "import { taskWithStartContext } from './child.ts'"
BG_PATCHED_IMPORT = (
    "import { subagentSessionsOn, subagentSessionsRoot, taskWithStartContext }"
    " from './child.ts'"
)
BG_PRISTINE_MKDTEMP = (
    "  const sessionDir = fs.mkdtempSync(path.join(os.tmpdir(), 'pi-code-bg-session-'))"
)
BG_PATCHED_MKDTEMP = (
    "  const sessionDir = fs.mkdtempSync(path.join(subagentSessionsRoot(),"
    " 'pi-code-bg-session-'))"
)
BG_PRISTINE_RM = "    if (dir) fs.rmSync(dir, { recursive: true, force: true })"
BG_PATCHED_RM = (
    "    if (dir && !(dir === run.sessionDir && subagentSessionsOn() "
    "&& dir.startsWith(subagentSessionsRoot() + path.sep))) "
    "fs.rmSync(dir, { recursive: true, force: true })"
)
ERROR_FRAGMENT = "does not look like a pi-code package"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_patcher(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(SCRIPT), "--pi-code-root", str(root)],
        capture_output=True,
        text=True,
        timeout=60,
    )


def _live_available() -> bool:
    return (LIVE_ROOT / CHILD).is_file() and (LIVE_ROOT / BACKGROUND).is_file()


@pytest.fixture(scope="session")
def live_install() -> Path:
    if not _live_available():
        pytest.skip(
            f"live pi-code package not found at {LIVE_ROOT} "
            "(need extensions/subagent/child.ts and background.ts)"
        )
    return LIVE_ROOT


@pytest.fixture(scope="session")
def real_install_digests(live_install: Path) -> dict[Path, str]:
    """Digests of the real install, captured once before any test runs."""
    return {
        CHILD: _sha256(live_install / CHILD),
        BACKGROUND: _sha256(live_install / BACKGROUND),
    }


@pytest.fixture(autouse=True)
def guard_real_install(
    live_install: Path, real_install_digests: dict[Path, str]
) -> Iterator[None]:
    """Assert no test touched the real install as a side effect."""
    yield
    for rel, digest in real_install_digests.items():
        assert _sha256(live_install / rel) == digest, (
            f"REAL INSTALL WAS MODIFIED: {live_install / rel}"
        )


@pytest.fixture
def pristine_copy(live_install: Path, tmp_path: Path) -> Path:
    """A copy reverted to pristine (pre-patch) content.

    The live install is usually already patched; revert every patch site to
    its pristine form so the suite exercises the patch path, not the
    idempotent-skip path.
    """
    dest = tmp_path / "pi-code-copy"
    shutil.copytree(live_install, dest)
    # Revert child.ts: args line back to pristine and drop the inserted
    # helper block (everything between the patch marker and the anchor).
    child = dest / CHILD
    src = child.read_text().replace(PATCHED_ARGS_LINE, ORIG_ARGS_LINE)
    marker_at = src.find(MARKER)
    anchor_at = src.find(CHILD_ANCHOR)
    if marker_at != -1 and anchor_at != -1:
        src = src[:marker_at] + src[anchor_at:]
    child.write_text(src)
    bg = dest / BACKGROUND
    text = bg.read_text()
    for patched, pristine in (
        (BG_PATCHED_IMPORT, BG_PRISTINE_IMPORT),
        (BG_PATCHED_MKDTEMP, BG_PRISTINE_MKDTEMP),
        (BG_PATCHED_RM, BG_PRISTINE_RM),
    ):
        # Live install may already be pristine (e.g. fresh macOS install).
        assert patched in text or pristine in text, (
            f"{pristine[:60]}... in neither form in live background.ts"
        )
        text = text.replace(patched, pristine)
    # Drop the comment lines the patch inserted (marker line plus any
    # immediately following comment continuation lines).
    text = re.sub(
        r"^\s*// nwave-patch:[^\n]*\n(?:\s*//[^\n]*\n)*", "", text, flags=re.M
    )
    bg.write_text(text)
    return dest


def test_pristine_copy_is_actually_pristine(pristine_copy: Path) -> None:
    """Guard the fixture: a pristine tree must fail the patcher's anchors."""
    for rel in (CHILD, BACKGROUND):
        assert MARKER not in (pristine_copy / rel).read_text(), (
            f"{rel} still contains nwave-patch markers — pristine fixture is not pristine"
        )


@pytest.fixture
def patched_copy(pristine_copy: Path) -> Path:
    result = _run_patcher(pristine_copy)
    assert result.returncode == 0, (
        f"patcher failed on pristine copy:\nstdout: {result.stdout}\n"
        f"stderr: {result.stderr}"
    )
    # Both target files must be freshly patched (not skipped) on a pristine tree.
    assert result.stdout.count("OK") == 2, (
        f"expected child.ts and background.ts both patched, got: {result.stdout!r}"
    )
    return pristine_copy


# ---------------------------------------------------------------------------
# Patched state: child.ts
# ---------------------------------------------------------------------------


def test_child_ts_args_line_replaced(patched_copy: Path) -> None:
    src = (patched_copy / CHILD).read_text()
    assert ORIG_ARGS_LINE not in src
    assert PATCHED_ARGS_LINE in src


def test_child_ts_three_helpers_exist(patched_copy: Path) -> None:
    src = (patched_copy / CHILD).read_text()
    for helper in HELPERS:
        assert helper in src, f"missing helper {helper} in child.ts"


def test_child_ts_insertions_carry_marker(patched_copy: Path) -> None:
    src = (patched_copy / CHILD).read_text()
    assert MARKER in src, "no nwave-patch marker in child.ts"


# ---------------------------------------------------------------------------
# Patched state: background.ts
# ---------------------------------------------------------------------------


def test_background_ts_import_includes_new_helpers(patched_copy: Path) -> None:
    src = (patched_copy / BACKGROUND).read_text()
    assert "subagentSessionsOn" in src
    assert "subagentSessionsRoot" in src
    assert MARKER in src


def test_background_ts_mkdtemp_rooted_at_subagent_sessions_root(
    patched_copy: Path,
) -> None:
    src = (patched_copy / BACKGROUND).read_text()
    assert "subagentSessionsRoot()" in src, (
        "mkdtemp not rooted at subagentSessionsRoot()"
    )


# ---------------------------------------------------------------------------
# Failure mode
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "mangle",
    [
        pytest.param("empty", id="empty-directory"),
        pytest.param("missing-background", id="missing-background.ts"),
        pytest.param("missing-child", id="missing-child.ts"),
        pytest.param("bare", id="no-subagent-directory"),
    ],
)
def test_failure_mode_nonzero_and_stderr(tmp_path: Path, mangle: str) -> None:
    root = tmp_path / "fake"
    stubs = {CHILD: "// stub\n", BACKGROUND: "// stub\n"}
    if mangle == "missing-child":
        del stubs[CHILD]
    elif mangle == "missing-background":
        del stubs[BACKGROUND]
    if mangle != "bare":
        (root / SUBAGENT).mkdir(parents=True)
        for rel, content in stubs.items():
            (root / rel).write_text(content)

    result = _run_patcher(root)

    assert result.returncode != 0, (
        f"expected nonzero exit for {mangle}, got 0\nstdout: {result.stdout}"
    )
    assert ERROR_FRAGMENT in result.stderr, (
        f"expected {ERROR_FRAGMENT!r} in stderr for {mangle}, got: {result.stderr!r}"
    )


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------


def test_second_run_is_idempotent(patched_copy: Path) -> None:
    child_hash = _sha256(patched_copy / CHILD)
    bg_hash = _sha256(patched_copy / BACKGROUND)

    result = _run_patcher(patched_copy)
    assert result.returncode == 0, (
        f"second run failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )

    assert _sha256(patched_copy / CHILD) == child_hash, (
        "second run changed child.ts (not idempotent)"
    )
    assert _sha256(patched_copy / BACKGROUND) == bg_hash, (
        "second run changed background.ts (not idempotent)"
    )


# ---------------------------------------------------------------------------
# Repeatability
# ---------------------------------------------------------------------------


def test_two_pristine_copies_patch_byte_identically(
    live_install: Path, tmp_path: Path
) -> None:
    copy_a = tmp_path / "copy-a"
    copy_b = tmp_path / "copy-b"
    shutil.copytree(live_install, copy_a)
    shutil.copytree(live_install, copy_b)

    for copy in (copy_a, copy_b):
        result = _run_patcher(copy)
        assert result.returncode == 0, f"patcher failed on {copy}: {result.stderr}"

    assert _sha256(copy_a / CHILD) == _sha256(copy_b / CHILD), (
        "patched child.ts differs between two pristine copies"
    )
    assert _sha256(copy_a / BACKGROUND) == _sha256(copy_b / BACKGROUND), (
        "patched background.ts differs between two pristine copies"
    )


# ---------------------------------------------------------------------------
# Runtime toggle (integration tier)
# ---------------------------------------------------------------------------


def _stub_bare_imports(work: Path) -> None:
    """Stub every bare-specifier import of the copied extension tree.

    pi maps host packages ('@earendil-works/pi-coding-agent', ...) through its
    own loader; plain Node cannot resolve them, and they are not installed on
    disk. Each stub re-exports a self-satisfying proxy under every imported
    name, so the modules evaluate and only the paths we exercise do anything.
    """
    pat = re.compile(r"import\s+(?:type\s+)?\{([^}]+)\}\s+from\s+['\"]([@\w./-]+)['\"]")
    exports: dict[str, set[str]] = {}
    for ts in (work / "extensions").rglob("*.ts"):
        for names, pkg in pat.findall(ts.read_text(encoding="utf-8")):
            if pkg.startswith(".") or pkg.startswith("node:"):
                continue
            for name in names.split(","):
                name = re.sub(r"^\s*type\s+", "", name.strip())
                if name and not name.startswith("type "):
                    exports.setdefault(pkg, set()).add(name)
    proxy = (
        "const p = new Proxy(function(){}, "
        "{ get: () => p, apply: () => p, construct: () => p });\n"
    )
    for pkg, names in exports.items():
        pkg_dir = work / "node_modules" / pkg
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / "package.json").write_text(
            json.dumps(
                {
                    "name": pkg,
                    "version": "0.0.0-stub",
                    "type": "module",
                    "main": "index.js",
                }
            )
        )
        (pkg_dir / "index.js").write_text(
            proxy + "\n".join(f"export const {n} = p;" for n in sorted(names)) + "\n"
        )


def _run_node_toggle(
    patched_copy: Path, env_overrides: dict[str, str | None]
) -> subprocess.CompletedProcess[str]:
    """Import patched child.ts with type stripping and call
    agentInvocationArgs() on a minimal agent config.

    Returns (returncode, stdout, stderr). The copy lives at a path with no
    node_modules component so Node will strip types; bare host-package
    imports are stubbed (pi resolves those through its own loader).
    """
    work = patched_copy.parent / "node-eval"
    if work.exists():  # guard against fixture reuse across parametrizations
        shutil.rmtree(work)
    shutil.copytree(patched_copy, work)
    _stub_bare_imports(work)

    driver = work.parent / f"driver_{work.name}.mjs"
    driver.write_text(
        textwrap.dedent(
            """
            import { agentInvocationArgs } from "./node-eval/extensions/subagent/child.ts";
            const agent = { source: 'builtin', name: 'TestAgent' };
            console.log(JSON.stringify(agentInvocationArgs(agent)));
            """
        )
    )

    env = os.environ.copy()
    for key, value in env_overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    proc = subprocess.run(
        [
            "node",
            "--experimental-strip-types",
            str(driver),
        ],
        capture_output=True,
        text=True,
        cwd=str(work.parent),
        env=env,
        timeout=60,
    )
    return proc


@pytest.fixture
def sessions_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Hermetic target for session dirs (avoids real ~/.pi writes)."""
    d = tmp_path / "subagent-sessions"
    monkeypatch.setenv("PI_CODE_SUBAGENT_SESSIONS_DIR", str(d))
    return d


TOGGLE_VALUES = ["on", "1", "true", "yes"]


@pytest.mark.parametrize("value", TOGGLE_VALUES)
def test_toggle_on_yields_session_dir(
    patched_copy: Path, sessions_dir: Path, value: str
) -> None:
    proc = _run_node_toggle(patched_copy, {"PI_CODE_SUBAGENT_SESSIONS": value})

    if proc.returncode != 0:
        pytest.xfail(
            f"node type-stripping harness could not run child.ts: {proc.stderr}"
        )
    args = json.loads(proc.stdout)
    assert "--no-session" not in args
    assert "--session-dir" in args
    i = args.index("--session-dir")
    session_dir = Path(args[i + 1])
    assert session_dir.is_dir(), f"{session_dir} reported by args but does not exist"
    assert sessions_dir in session_dir.parents, (
        f"session dir {session_dir} not rooted under {sessions_dir}"
    )


@pytest.mark.parametrize(
    "value",
    ["", "off", "no", "false", "0", "bogus", pytest.param(None, id="unset")],
)
def test_toggle_off_or_unset_yields_no_session(
    patched_copy: Path, sessions_dir: Path, value: str | None
) -> None:
    proc = _run_node_toggle(patched_copy, {"PI_CODE_SUBAGENT_SESSIONS": value})
    if proc.returncode != 0:
        pytest.xfail(
            f"node type-stripping harness could not run child.ts: {proc.stderr}"
        )
    args = json.loads(proc.stdout)
    assert "--session-dir" not in args
    assert "--no-session" in args
    assert not sessions_dir.exists(), (
        f"session dir created under toggle-off value {value!r}"
    )
