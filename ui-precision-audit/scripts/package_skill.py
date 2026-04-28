#!/usr/bin/env python
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


EXCLUDE_PARTS = {"__pycache__", ".DS_Store"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Package the ui-precision-audit skill into a zip archive.")
    parser.add_argument(
        "--skill-dir",
        default=str(Path(__file__).resolve().parents[1]),
        help="Skill directory to package. Defaults to the current skill root.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Destination zip file path.",
    )
    parser.add_argument(
        "--skip-validate",
        action="store_true",
        help="Skip quick validation before creating the zip archive.",
    )
    return parser.parse_args()


def should_include(path: Path) -> bool:
    return not any(part in EXCLUDE_PARTS for part in path.parts)


def main() -> None:
    args = parse_args()
    skill_dir = Path(args.skill_dir).resolve()
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    if not args.skip_validate:
        validator = skill_dir / "scripts" / "quick_validate.py"
        subprocess.run(
            [sys.executable, str(validator), "--skill-dir", str(skill_dir)],
            check=True,
        )

    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(skill_dir.rglob("*")):
            if path.is_dir() or not should_include(path.relative_to(skill_dir)):
                continue
            archive.write(path, arcname=str(path.relative_to(skill_dir.parent)))


if __name__ == "__main__":
    main()
