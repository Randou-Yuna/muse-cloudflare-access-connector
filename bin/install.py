#!/usr/bin/env python3
"""Install or update the connector code in a Muse custom-connectors folder.

Code and data stay separate during installation:

- Core code files (CONNECTOR.md, connector.yaml, bin/*.py, the example
  data) are copied from this repository and may be overwritten on update.
- Service examples are optional. --example NAME installs one: its helper
  into bin/, its README and example data into examples/NAME/. An update
  also refreshes the examples that are already installed.
- The data file profiles.json in the install folder belongs to the user.
  This script never overwrites or deletes it. When it is missing, the
  script copies profiles.example.json as a starting point and says so.
  Helpers that the user added to bin/ are left alone as well.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
CODE_FILES = ["CONNECTOR.md", "connector.yaml", "profiles.example.json"]
CODE_BIN_FILES = ["cf_access.py", "cf-access.py", "install.py"]
EXAMPLES_DIR = REPO_DIR / "examples"
EXAMPLE_DOC_FILES = ["README.md", "profiles.example.json"]
# Early versions installed this helper for everyone, without examples/sd-webui/.
LEGACY_EXAMPLE = "sd-webui"


def available_examples() -> list[str]:
    """Names of the examples shipped here. Each has examples/NAME/NAME.py."""
    helpers = EXAMPLES_DIR.glob("*/*.py")
    return sorted(p.stem for p in helpers if p.stem == p.parent.name)


def is_installed(target: Path, name: str) -> bool:
    helper = target / "bin" / f"{name}.py"
    return helper.exists() and (
        name == LEGACY_EXAMPLE or (target / "examples" / name).is_dir()
    )


def install_example(target: Path, name: str) -> list[str]:
    source, docs = EXAMPLES_DIR / name, target / "examples" / name
    docs.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / f"{name}.py", target / "bin" / f"{name}.py")
    for doc in EXAMPLE_DOC_FILES:
        shutil.copyfile(source / doc, docs / doc)
    return [f"installed example {name}: bin/{name}.py and examples/{name}/"]


def install(target: Path, examples: Sequence[str] = ()) -> list[str]:
    if target.resolve() == REPO_DIR:
        raise ValueError(
            f"{target} is the folder this installer runs from; "
            "to update, run bin/install.py from a clone of the repository"
        )
    wanted = []
    for name in available_examples():
        if is_installed(target, name):
            wanted.append(name)
        elif name in examples:
            if (target / "bin" / f"{name}.py").exists():
                raise ValueError(
                    f"bin/{name}.py in {target} is not from this example; "
                    "rename it first"
                )
            wanted.append(name)
    actions = []
    (target / "bin").mkdir(parents=True, exist_ok=True)
    for name in CODE_FILES:
        shutil.copyfile(REPO_DIR / name, target / name)
        actions.append(f"installed code file {name}")
    for name in CODE_BIN_FILES:
        shutil.copyfile(REPO_DIR / "bin" / name, target / "bin" / name)
        actions.append(f"installed code file bin/{name}")
    for name in wanted:
        actions.extend(install_example(target, name))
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
    parser.add_argument(
        "--example",
        action="append",
        default=[],
        choices=available_examples(),
        help="also install this service example, repeatable",
    )
    args = parser.parse_args()
    target = Path(args.target).expanduser()
    try:
        actions = install(target, args.example)
    except (OSError, ValueError) as exc:
        print(f"install failed: {exc}", file=sys.stderr)
        return 1
    for action in actions:
        print(action)
    print(f"connector installed at {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
