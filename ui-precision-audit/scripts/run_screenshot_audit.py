#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="One-command screenshot-only audit with optional OCR bootstrap.")
    parser.add_argument("--design", required=True, help="Design screenshot path.")
    parser.add_argument("--actual", required=True, help="Implementation screenshot path.")
    parser.add_argument("--output-dir", required=True, help="Audit output directory.")
    parser.add_argument("--page-name", default="", help="Optional page name.")
    parser.add_argument("--platform", default="unknown", help="Platform label.")
    parser.add_argument("--figma-node-id", default="", help="Optional Figma node id.")
    parser.add_argument("--annotation-source", default="", help="Optional designer note or annotation path.")
    parser.add_argument("--ignore-preset", default="auto", help="Ignore preset passed through to precision_compare.py.")
    parser.add_argument("--spotlight-limit", type=int, default=6, help="Spotlight limit.")
    parser.add_argument("--search-radius", type=int, default=48, help="Image alignment search radius.")
    parser.add_argument("--diff-threshold", type=int, default=24, help="Pixel diff threshold.")
    parser.add_argument("--crop-padding", type=int, default=24, help="Crop padding.")
    parser.add_argument("--focus-key", default="", help="Optional module focus key.")
    parser.add_argument("--disable-ocr", action="store_true", help="Skip OCR bootstrap even if Tesseract is available.")
    parser.add_argument("--ocr-backend", choices=["auto", "rapidocr", "tesseract"], default="auto", help="OCR backend preference.")
    parser.add_argument("--tesseract-cmd", default="", help="Optional explicit tesseract executable path.")
    parser.add_argument("--ocr-lang", default="chi_sim+eng", help="OCR language pack list.")
    return parser.parse_args()


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=True, capture_output=True, text=True)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def format_report_warning(warning: str) -> str:
    if warning.startswith("ocr_skipped="):
        return warning.split("=", 1)[1]
    if warning.startswith("design_ocr="):
        return f"设计稿 OCR 未启用：{warning.split('=', 1)[1]}"
    if warning.startswith("actual_ocr="):
        return f"开发稿 OCR 未启用：{warning.split('=', 1)[1]}"
    return warning


def load_snapshot_stats(path: Path) -> dict[str, float]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    nodes = payload.get("nodes") or []
    confidences = [float((node.get("styles") or {}).get("ocrConfidence", 0.0)) for node in nodes]
    return {
        "node_count": float(len(nodes)),
        "avg_confidence": (sum(confidences) / len(confidences)) if confidences else 0.0,
    }


def should_use_ocr_snapshots(design_snapshot: Path, actual_snapshot: Path, args: argparse.Namespace) -> tuple[bool, str]:
    design_stats = load_snapshot_stats(design_snapshot)
    actual_stats = load_snapshot_stats(actual_snapshot)
    design_nodes = int(design_stats["node_count"])
    actual_nodes = int(actual_stats["node_count"])
    max_nodes = max(design_nodes, actual_nodes)
    min_nodes = min(design_nodes, actual_nodes)
    min_confidence = min(design_stats["avg_confidence"], actual_stats["avg_confidence"])
    node_ratio = max_nodes / max(1, min_nodes)
    if design_nodes == 0 or actual_nodes == 0:
        return False, "OCR 已生成，但至少一侧没有识别出稳定文本行，回退到像素比对。"
    if min_nodes == 0 or node_ratio > 1.8:
        return False, "OCR 已生成，但双侧文本行数量差异过大，回退到像素比对。"
    if min_confidence < 85.0:
        return False, "OCR 已生成，但平均置信度偏低，回退到像素比对。"
    if args.focus_key:
        return True, "OCR 已启用：当前为焦点模块审计。"
    if max_nodes <= 16 and node_ratio <= 1.35 and min_confidence >= 88.0:
        return True, "OCR 已启用：当前截图清晰且双侧结构接近，启用行级样式比对。"
    if max_nodes > 12:
        return False, "OCR 已生成，但当前截图文字行较多，默认回退到像素比对以避免误分行误报。"
    return True, "OCR 已启用：当前截图文字密度适合行级结构化比对。"


def try_ocr(script_path: Path, image_path: Path, output_path: Path, args: argparse.Namespace) -> tuple[bool, str]:
    if args.disable_ocr:
        return False, "OCR_DISABLED"
    command = [
        sys.executable,
        str(script_path),
        "--image",
        str(image_path),
        "--output",
        str(output_path),
        "--backend",
        args.ocr_backend,
        "--lang",
        args.ocr_lang,
    ]
    if args.tesseract_cmd:
        command.extend(["--tesseract-cmd", args.tesseract_cmd])
    try:
        result = run(command)
        return True, result.stdout.strip()
    except subprocess.CalledProcessError as exc:
        return False, (exc.stdout or exc.stderr or "").strip()


def main() -> None:
    args = parse_args()
    script_dir = Path(__file__).resolve().parent
    compare_script = script_dir / "precision_compare.py"
    ocr_script = script_dir / "tesseract_ocr_to_snapshot.py"

    output_dir = Path(args.output_dir).resolve()
    internal_dir = output_dir / "internal"
    internal_dir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    design_snapshot = internal_dir / "design_ocr_snapshot.json"
    actual_snapshot = internal_dir / "actual_ocr_snapshot.json"
    use_design_snapshot = False
    use_actual_snapshot = False

    ok, detail = try_ocr(ocr_script, Path(args.design).resolve(), design_snapshot, args)
    use_design_snapshot = ok
    if not ok:
        warnings.append(f"design_ocr={detail}")
    ok, detail = try_ocr(ocr_script, Path(args.actual).resolve(), actual_snapshot, args)
    use_actual_snapshot = ok
    if not ok:
        warnings.append(f"actual_ocr={detail}")
    if use_design_snapshot and use_actual_snapshot:
        use_ocr_snapshots, detail = should_use_ocr_snapshots(design_snapshot, actual_snapshot, args)
        if use_ocr_snapshots:
            warnings.append(detail)
        else:
            use_design_snapshot = False
            use_actual_snapshot = False
            warnings.append(f"ocr_skipped={detail}")

    command = [
        sys.executable,
        str(compare_script),
        "--design",
        str(Path(args.design).resolve()),
        "--actual",
        str(Path(args.actual).resolve()),
        "--output-dir",
        str(output_dir),
        "--platform",
        args.platform,
        "--page-name",
        args.page_name or Path(args.design).stem,
        "--figma-node-id",
        args.figma_node_id,
        "--ignore-preset",
        args.ignore_preset,
        "--spotlight-limit",
        str(args.spotlight_limit),
        "--search-radius",
        str(args.search_radius),
        "--diff-threshold",
        str(args.diff_threshold),
        "--crop-padding",
        str(args.crop_padding),
    ]
    if args.annotation_source:
        command.extend(["--annotation-source", args.annotation_source])
    if args.focus_key:
        command.extend(["--focus-key", args.focus_key])
    if use_design_snapshot:
        command.extend(["--design-snapshot", str(design_snapshot)])
    if use_actual_snapshot:
        command.extend(["--actual-snapshot", str(actual_snapshot)])
    if design_snapshot.exists():
        command.extend(["--design-hint-snapshot", str(design_snapshot)])
    if actual_snapshot.exists():
        command.extend(["--actual-hint-snapshot", str(actual_snapshot)])

    result = run(command)
    report_path = internal_dir / "report.json"
    if report_path.exists() and warnings:
        report = load_json(report_path)
        report_warnings = [str(item) for item in report.get("warnings") or []]
        for warning in warnings:
            pretty_warning = format_report_warning(warning)
            if pretty_warning not in report_warnings:
                report_warnings.append(pretty_warning)
        report["warnings"] = report_warnings
        save_json(report_path, report)
        render_command = [
            sys.executable,
            str(script_dir / "render_audit_pack.py"),
            "--report",
            str(report_path),
            "--design",
            str(internal_dir / "aligned-design.png"),
            "--actual",
            str(internal_dir / "aligned-actual.png"),
            "--output-dir",
            str(output_dir / "deliverables"),
            "--spotlight-limit",
            str(args.spotlight_limit),
            "--page-name",
            args.page_name or Path(args.design).stem,
        ]
        run(render_command)

    payload = {
        "status": "OK",
        "output": str(output_dir),
        "ocr_backend": args.ocr_backend,
        "used_design_ocr": use_design_snapshot,
        "used_actual_ocr": use_actual_snapshot,
        "warnings": warnings,
        "compare_stdout": result.stdout.strip(),
    }
    (internal_dir / "run_screenshot_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
