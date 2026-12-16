"""An examination workspace must be accepted when the system temp dir is a symlink.

Context: docs/nwdes-examine-workspace-symlinked-tmp.md. FAILS today on macOS
(/var -> /private/var) and on any host whose temp dir is reached through a link.
"""

import os
import subprocess
from pathlib import Path

from nwdes import packets
from nwdes.shell import probe


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_workspace_built_when_tmp_is_symlink(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / ".nwave").mkdir(parents=True)
    (repo / ".nwave" / "examine.json").write_text(
        '{"commands":[{"name":"tool","path":"tool"}]}'
    )
    tool = repo / "tool"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    (repo / "docs" / "guides").mkdir(parents=True)
    (repo / "docs" / "guides" / "a.md").write_text("guide\n")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")

    real_tmp = tmp_path / "real_tmp"
    real_tmp.mkdir()
    link = tmp_path / "link_tmp"
    os.symlink(real_tmp, link)
    monkeypatch.setattr("tempfile.tempdir", str(link))

    result = probe.materialize(repo, tmp_path / "records", tmp_path / "h.json")

    assert not isinstance(result, packets.Refused), (
        f"workspace refused under a symlinked temp dir: {result}"
    )
