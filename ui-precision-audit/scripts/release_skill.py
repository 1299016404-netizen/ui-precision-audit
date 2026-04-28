#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


EXCLUDE_PARTS = {"__pycache__", ".DS_Store"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Release ui-precision-audit after validation, regression smoke, installed-skill sync, and packaging."
    )
    parser.add_argument(
        "--skill-dir",
        default=str(Path(__file__).resolve().parents[1]),
        help="Skill directory to release. Defaults to the current skill root.",
    )
    parser.add_argument(
        "--workspace-root",
        default=str(Path(__file__).resolve().parents[2]),
        help="Workspace root used by regression_smoke.py.",
    )
    parser.add_argument(
        "--installed-skill-dir",
        default=str(Path.home() / ".codex" / "skills" / "ui-precision-audit"),
        help="Installed skill directory to refresh before export.",
    )
    parser.add_argument(
        "--output",
        default="",
        help="Destination zip path. Defaults to <workspace-root>/ui-precision-audit.zip.",
    )
    return parser.parse_args()


def run_cmd(args: list[str]) -> None:
    subprocess.run(args, check=True)


def should_copy(path: Path) -> bool:
    return not any(part in EXCLUDE_PARTS for part in path.parts)


def sync_skill_tree(source_dir: Path, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    source_entries = {
        path.relative_to(source_dir)
        for path in source_dir.rglob("*")
        if should_copy(path.relative_to(source_dir))
    }
    for path in sorted(target_dir.rglob("*"), reverse=True):
        relative = path.relative_to(target_dir)
        if relative not in source_entries:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    for path in sorted(source_dir.rglob("*")):
        relative = path.relative_to(source_dir)
        if not should_copy(relative):
            continue
        destination = target_dir / relative
        if path.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)


def main() -> None:
    args = parse_args()
    skill_dir = Path(args.skill_dir).resolve()
    workspace_root = Path(args.workspace_root).resolve()
    installed_skill_dir = Path(args.installed_skill_dir).resolve()
    output = Path(args.output).resolve() if args.output else (workspace_root / "ui-precision-audit.zip")
    script_dir = skill_dir / "scripts"

    run_cmd([sys.executable, str(script_dir / "quick_validate.py"), "--skill-dir", str(skill_dir)])
    run_cmd(
        [
            sys.executable,
            str(script_dir / "regression_smoke.py"),
            "--skill-dir",
            str(skill_dir),
            "--workspace-root",
            str(workspace_root),
        ]
    )
    sync_skill_tree(skill_dir, installed_skill_dir)
    run_cmd([sys.executable, str(script_dir / "quick_validate.py"), "--skill-dir", str(installed_skill_dir)])
    run_cmd(
        [
            sys.executable,
            str(script_dir / "package_skill.py"),
            "--skill-dir",
            str(skill_dir),
            "--output",
            str(output),
        ]
    )

    print(
        json.dumps(
            {
                "status": "OK",
                "skill_dir": str(skill_dir),
                "installed_skill_dir": str(installed_skill_dir),
                "output": str(output),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
