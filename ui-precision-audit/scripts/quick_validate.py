#!/usr/bin/env python
from __future__ import annotations

import argparse
import ast
from pathlib import Path


REQUIRED_RELATIVE_FILES = [
    "SKILL.md",
    "agents/openai.yaml",
    "assets/templates/summary-report.md",
    "assets/templates/dev-fix.md",
    "assets/templates/summary-report.html",
    "references/requirements-checklist.md",
    "references/output-contract.md",
    "references/audit-policy.md",
    "references/official-sources.md",
    "references/regression-expectations.json",
    "scripts/package_skill.py",
    "scripts/release_skill.py",
    "scripts/run_native_audit.py",
    "scripts/run_screenshot_audit.py",
    "scripts/regression_smoke.py",
    "scripts/appium_mapping_template.py",
    "scripts/appium_page_source_to_snapshot.py",
    "scripts/tesseract_ocr_to_snapshot.py",
    "scripts/precision_compare.py",
    "scripts/render_audit_pack.py",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate the ui-precision-audit skill before packaging.")
    parser.add_argument(
        "--skill-dir",
        default=str(Path(__file__).resolve().parents[1]),
        help="Skill directory to validate. Defaults to the current skill root.",
    )
    return parser.parse_args()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"VALIDATION FAILED: {message}")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def validate_python(path: Path) -> None:
    ast.parse(read_text(path), filename=str(path))


def main() -> None:
    args = parse_args()
    skill_dir = Path(args.skill_dir).resolve()

    for relative in REQUIRED_RELATIVE_FILES:
        require((skill_dir / relative).exists(), f"missing required file: {relative}")

    skill_md = read_text(skill_dir / "SKILL.md")
    audit_policy = read_text(skill_dir / "references" / "audit-policy.md")
    output_contract = read_text(skill_dir / "references" / "output-contract.md")
    official_sources = read_text(skill_dir / "references" / "official-sources.md")
    checklist = read_text(skill_dir / "references" / "requirements-checklist.md")
    checklist_lower = checklist.lower()
    regression_expectations = read_text(skill_dir / "references" / "regression-expectations.json")

    require("references/requirements-checklist.md" in skill_md, "SKILL.md must require the checklist")
    require("badge radius fall below `44px`" in skill_md, "SKILL.md must keep the 44px minimum badge rule")
    require("spotlight-first" in skill_md, "SKILL.md must preserve spotlight-first output guidance")
    require("module focus key" in skill_md, "SKILL.md must describe focused module audits")
    require("Appium page source" in skill_md, "SKILL.md must mention the Appium native capture path")
    require("run_native_audit.py" in skill_md, "SKILL.md must mention the one-command native entrypoint")
    require("run_screenshot_audit.py" in skill_md, "SKILL.md must mention the screenshot-only entrypoint")
    require("tesseract_ocr_to_snapshot.py" in skill_md, "SKILL.md must mention the OCR bootstrap script")
    require("OCR-assisted line snapshots" in skill_md, "SKILL.md must keep the screenshot OCR guidance")
    require("do not synthesize or rebuild a design preview" in skill_md, "SKILL.md must forbid synthetic design previews for pixel audits")
    require("regression_smoke.py" in skill_md, "SKILL.md must mention the end-to-end regression smoke")
    require("release_skill.py" in skill_md, "SKILL.md must mention the controlled release script")
    require("appium_mapping_template.py" in skill_md, "SKILL.md must mention the Appium mapping bootstrap script")
    require("appium_page_source_to_snapshot.py" in skill_md, "SKILL.md must mention the Appium XML conversion script")

    require(
        "cross-check the current compare path against `references/requirements-checklist.md`" in audit_policy,
        "audit-policy.md must mention checklist cross-checking",
    )
    require(
        "spotlight count small enough" in audit_policy,
        "audit-policy.md must keep the teammate-facing spotlight limit guidance",
    )
    require(
        "focus key or module key" in audit_policy,
        "audit-policy.md must preserve focused module guidance",
    )
    require(
        "getPageSource" in audit_policy,
        "audit-policy.md must mention Appium getPageSource or equivalent native tree export",
    )
    require("OCR or extracted text" in audit_policy, "audit-policy.md must mention OCR evidence priority")
    require("cannot replace a real screenshot baseline" in audit_policy, "audit-policy.md must forbid synthetic design previews as pixel baselines")
    require(
        "screenshot-only input is unavoidable" in audit_policy,
        "audit-policy.md must preserve screenshot OCR fallback guidance",
    )

    require(
        "never smaller than a `44px` radius" in output_contract,
        "output-contract.md must keep the 44px marker radius rule",
    )
    require("context-only" in output_contract, "output-contract.md must describe context-only highlight handling")
    require("pink wash" in output_contract, "output-contract.md must preserve the overlay anti-pink-wash rule")
    require("sources.focus_key" in output_contract, "output-contract.md must preserve sources.focus_key")

    for token in (
        "Playwright",
        "Applitools",
        "Percy",
        "Tesseract",
        "PaddleOCR",
        "RapidOCR",
        "config-options",
        "locator.screenshot()",
        "Appium Docs",
        "element rect",
        "deterministic snapshot schema",
    ):
        require(token in official_sources, f"official-sources.md must include {token}")

    for token in (
        "Stable Team Deliverables",
        "Precision Goals",
        "Ignore Rules",
        "Annotation Readability",
        "Overlay Rules",
        "Teammate-Facing Output",
        "Team-Safe Operation",
    ):
        require(token in checklist, f"requirements-checklist.md missing section: {token}")
    require("OCR-assisted screenshot entrypoint" in checklist, "requirements-checklist.md must mention screenshot OCR entrypoint")
    require("do not synthesize or rebuild a design preview" in checklist_lower, "requirements-checklist.md must forbid synthetic design previews")
    require("pure annotation image" in checklist, "requirements-checklist.md must require a pure annotation image")

    require("步行卡片存在多项偏差" in regression_expectations, "regression-expectations.json missing standard spotlight baseline")
    require("同组间距不一致" in regression_expectations, "regression-expectations.json missing spacing spotlight baseline")
    require('"screenshot"' in regression_expectations, "regression-expectations.json missing screenshot baseline")

    validate_python(skill_dir / "scripts" / "precision_compare.py")
    validate_python(skill_dir / "scripts" / "render_audit_pack.py")
    validate_python(skill_dir / "scripts" / "package_skill.py")
    validate_python(skill_dir / "scripts" / "release_skill.py")
    validate_python(skill_dir / "scripts" / "run_native_audit.py")
    validate_python(skill_dir / "scripts" / "run_screenshot_audit.py")
    validate_python(skill_dir / "scripts" / "regression_smoke.py")
    validate_python(skill_dir / "scripts" / "appium_mapping_template.py")
    validate_python(skill_dir / "scripts" / "appium_page_source_to_snapshot.py")
    validate_python(skill_dir / "scripts" / "tesseract_ocr_to_snapshot.py")

    print("VALIDATION OK")


if __name__ == "__main__":
    main()
