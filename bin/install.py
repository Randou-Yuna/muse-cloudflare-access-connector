#!/usr/bin/env python3
"""Install or update the connector code in a Muse custom-connectors folder.

Code and data stay separate during installation:

- Code files (CONNECTOR.md, connector.yaml, bin/*.py, the example data)
  are copied from this repository and may be overwritten on update.
- The data file profiles.json in the install folder belongs to the user.
  This script never overwrites or deletes it. When it is missing, the
  script copies profiles.example.json as a starting point and says so.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
CODE_FILES = ["CONNECTOR.md", "connector.yaml", "profiles.example.json"]
CODE_BIN_FILES = ["cf_access.py", "cf-access.py", "sd-webui.py", "install.py"]


def install(target: Path) -> list[str]:
    actions = []
    (target / "bin").mkdir(parents=True, exist_ok=True)
    for name in CODE_FILES:
        shutil.copyfile(REPO_DIR / name, target / name)
        actions.append(f"installed code file {name}")
    for name in CODE_BIN_FILES:
        shutil.copyfile(REPO_DIR / "bin" / name, target / "bin" / name)
        actions.append(f"installed code file bin/{name}")
    data_file = target / "profiles.json"
    if data_file.exists():
        actions.append("kept existing data file profiles.json untouched")
    else:
        shutil.copyfile(REPO_DIR / "profiles.example.json", data_file)
        actions.append(
            "created data file profiles.json from the example; edit it "
            "before first use"
        )
    return actions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        default=str(
            Path.home()
            / "workspace/custom-connectors/custom.cloudflare-access"
        ),
        help="install folder (default: %(default)s)",
    )
    args = parser.parse_args()
    target = Path(args.target).expanduser()
    for action in install(target):
        print(action)
    print(f"connector installed at {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
