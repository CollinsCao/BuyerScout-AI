"""The installed application must import without the source tree on sys.path."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_editable_install_imports_outside_the_project_tree(tmp_path: Path) -> None:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["PYTHONSAFEPATH"] = "1"
    env["BUYERSCOUT_DISABLE_ENV_FILE"] = "1"
    for name in list(env):
        if name.startswith("BUYERSCOUT_") and name != "BUYERSCOUT_DISABLE_ENV_FILE":
            del env[name]

    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import app\n"
            "from app.main import app as application\n"
            "print(app.__file__)\n"
            "print(application.title)\n",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    module_path, title = completed.stdout.splitlines()
    assert module_path.endswith(f"{Path('app') / '__init__.py'}")
    assert title == "BuyerScout AI"
    assert str(tmp_path) not in module_path
