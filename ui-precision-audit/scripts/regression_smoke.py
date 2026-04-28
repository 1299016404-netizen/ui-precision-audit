#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run an end-to-end regression smoke for ui-precision-audit."
    )
    parser.add_argument(
        "--skill-dir",
        default=str(Path(__file__).resolve().parents[1]),
        help="Skill directory. Defaults to the current skill root.",
    )
    parser.add_argument(
        "--workspace-root",
        default=str(Path(__file__).resolve().parents[2]),
        help="Workspace root that contains refs/ and temporary smoke assets.",
    )
    parser.add_argument(
        "--output-root",
        default="",
        help="Optional root directory for smoke outputs. Defaults to <workspace-root>/skill-regression-smoke.",
    )
    return parser.parse_args()


def run_cmd(args: list[str]) -> None:
    subprocess.run(args, check=True)


def load_summary(report_path: Path) -> dict[str, object]:
    data = json.loads(report_path.read_text(encoding="utf-8"))
    return {
        "summary": data.get("summary") or {},
        "spotlights": data.get("spotlights") or [],
        "warnings": data.get("warnings") or [],
    }


def load_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"SMOKE FAILED: {message}")


def require_deliverables(output_dir: Path) -> None:
    deliverables = output_dir / "deliverables"
    internal = output_dir / "internal"
    for relative in (
        deliverables / "summary-report.md",
        deliverables / "issue-annotated.png",
        deliverables / "overlay-preview.png",
        deliverables / "dev-fix.md",
        deliverables / "summary-report.html",
        internal / "report.json",
    ):
        require(relative.exists(), f"missing expected output: {relative}")


def load_expectations(skill_dir: Path) -> dict[str, object]:
    path = skill_dir / "references" / "regression-expectations.json"
    return json.loads(path.read_text(encoding="utf-8"))


def assert_spotlights(label: str, actual: dict[str, object], expected: dict[str, object]) -> None:
    spotlights = actual["spotlights"]
    titles = [item.get("title_zh", "") for item in spotlights]
    require(
        len(spotlights) == int(expected["spotlight_count"]),
        f"{label} spotlight count changed: expected {expected['spotlight_count']}, got {len(spotlights)}",
    )
    require(
        titles == list(expected["spotlight_titles"]),
        f"{label} spotlight titles changed: expected {expected['spotlight_titles']}, got {titles}",
    )
    required_warning = expected.get("required_warning")
    if required_warning:
        require(required_warning in actual["warnings"], f"{label} warning missing: {required_warning}")


def assert_runner_warning(label: str, runner_payload: dict[str, object], expected: dict[str, object]) -> None:
    required_warning = expected.get("required_runner_warning")
    if required_warning:
        warnings = runner_payload.get("warnings") or []
        require(required_warning in warnings, f"{label} runner warning missing: {required_warning}")


def main() -> None:
    args = parse_args()
    skill_dir = Path(args.skill_dir).resolve()
    workspace_root = Path(args.workspace_root).resolve()
    output_root = Path(args.output_root).resolve() if args.output_root else (workspace_root / "skill-regression-smoke")

    if output_root.exists():
        shutil.rmtree(output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    script_dir = skill_dir / "scripts"
    expectations = load_expectations(skill_dir)
    refs_root = workspace_root / "refs" / "design-audit" / "design-audit-20260417"
    screenshot_dir = refs_root / "screenshots"
    precision_dir = refs_root / "precision-compare"
    tmp_appium_root = workspace_root / "tmp-appium-smoke"
    standard_output = output_root / "standard"
    native_output = output_root / "native"
    screenshot_output = output_root / "screenshot"

    run_cmd([sys.executable, str(script_dir / "quick_validate.py"), "--skill-dir", str(skill_dir)])

    run_cmd(
        [
            sys.executable,
            str(script_dir / "precision_compare.py"),
            "--design",
            str(screenshot_dir / "figma-design.png"),
            "--actual",
            str(screenshot_dir / "actual-dev.png"),
            "--design-snapshot",
            str(precision_dir / "figma_snapshot.json"),
            "--actual-snapshot",
            str(precision_dir / "page_snapshot.json"),
            "--platform",
            "iOS",
            "--page-name",
            "回归全页Smoke",
            "--figma-node-id",
            "0:1",
            "--output-dir",
            str(standard_output),
        ]
    )
    require_deliverables(standard_output)
    standard = load_summary(standard_output / "internal" / "report.json")
    require(int(standard["summary"].get("issue_total", 0)) > 0, "standard smoke should find issues")
    assert_spotlights("standard", standard, expectations["standard"])

    run_cmd(
        [
            sys.executable,
            str(script_dir / "run_native_audit.py"),
            "--design",
            str(screenshot_dir / "figma-design.png"),
            "--actual",
            str(screenshot_dir / "actual-dev.png"),
            "--design-snapshot",
            str(precision_dir / "figma_snapshot.json"),
            "--page-source",
            str(tmp_appium_root / "sample.xml"),
            "--platform",
            "Android",
            "--page-name",
            "回归NativeSmoke",
            "--figma-node-id",
            "0:1",
            "--focus-key",
            "option-card-2",
            "--output-dir",
            str(native_output),
        ]
    )
    require_deliverables(native_output)
    require((native_output / "internal" / "appium-mapping.generated.json").exists(), "native smoke must generate mapping")
    require((native_output / "internal" / "actual_snapshot.json").exists(), "native smoke must generate snapshot")
    native = load_summary(native_output / "internal" / "report.json")
    require(int(native["summary"].get("issue_total", 0)) > 0, "native smoke should find issues")
    assert_spotlights("native", native, expectations["native"])

    run_cmd(
        [
            sys.executable,
            str(script_dir / "run_screenshot_audit.py"),
            "--design",
            str(screenshot_dir / "figma-design.png"),
            "--actual",
            str(screenshot_dir / "actual-dev.png"),
            "--platform",
            "iOS",
            "--page-name",
            "截图回归Smoke",
            "--output-dir",
            str(screenshot_output),
        ]
    )
    require_deliverables(screenshot_output)
    require((screenshot_output / "internal" / "run_screenshot_audit.json").exists(), "screenshot smoke must persist runner payload")
    screenshot = load_summary(screenshot_output / "internal" / "report.json")
    screenshot_runner = load_json(screenshot_output / "internal" / "run_screenshot_audit.json")
    require(int(screenshot["summary"].get("issue_total", 0)) > 0, "screenshot smoke should find issues")
    assert_spotlights("screenshot", screenshot, expectations["screenshot"])
    assert_runner_warning("screenshot", screenshot_runner, expectations["screenshot"])

    print(
        json.dumps(
            {
                "status": "OK",
                "standard_output": str(standard_output),
                "native_output": str(native_output),
                "screenshot_output": str(screenshot_output),
                "standard_spotlights": len(standard["spotlights"]),
                "native_spotlights": len(native["spotlights"]),
                "screenshot_spotlights": len(screenshot["spotlights"]),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
