"""A declared executable that is a shebang script must run under `nwdes examine probe`.

Context: docs/nwdes-probe-fd-exec-fallback.md. FAILS today on macOS, where
execve("/dev/fd/N") of a shebang script is refused with EACCES.
"""

import os
import sys
from pathlib import Path

from nwdes import packets
from nwdes.shell import probe


def test_declared_shebang_script_runs(tmp_path: Path, capfd):
    script = tmp_path / "tool"
    script.write_text("#!/usr/bin/env bash\necho ran:\"$1\"\n")
    script.chmod(0o755)
    plan = packets.ProbePlan(
        argv=("tool", "arg"),
        cwd=str(tmp_path),
        environment=(("PATH", os.environ["PATH"]),),
        candidate=str(tmp_path),
        executable="tool",
        remedy="rebuild",
    )

    code = probe._run_declared(tmp_path, plan)

    assert code == 0, f"declared script was refused: {code!r}"
    assert capfd.readouterr().out.strip() == "ran:arg"
