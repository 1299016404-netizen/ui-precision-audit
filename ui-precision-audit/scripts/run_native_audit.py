#!/usr/bin/env python
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="One-command native audit entrypoint for ui-precision-audit."
    )
    parser.add_argument("--design", required=True, help="Design baseline screenshot.")
    parser.add_argument("--actual", required=True, help="Actual native screenshot.")
    parser.add_argument("--design-snapshot", required=True, help="Structured design snapshot json.")
    parser.add_argument("--page-source", required=True, help="Appium page source XML.")
    parser.add_argument("--output-dir", required=True, help="Audit output directory.")
    parser.add_argument("--mapping", default="", help="Optional Appium mapping json.")
    parser.add_argument("--mapping-out", default="", help="Optional output path for generated mapping json.")
    parser.add_argument("--platform", default="native", help="Platform label, for example Android or iOS.")
    parser.add_argument("--page-name", default="", help="Page or module name.")
    parser.add_argument("--figma-node-id", default="", help="Optional Figma node id.")
    parser.add_argument("--focus-key", default="", help="Optional business module focus key.")
    parser.add_argument("--annotation-source", default="", help="Optional annotation image or note path.")
    parser.add_argument(
        "--keep-invisible",
        action="store_true",
        help="Keep invisible or zero-sized Appium XML nodes when generating mapping or snapshot.",
    )
    parser.add_argument(
        "--skip-render",
        action="store_true",
        help="Only produce machine files, skip the five teammate-facing deliverables.",
    )
    parser.add_argument(
        "--ignore-preset",
        default="auto",
        choices=["auto", "none", "ios", "android", "wechat", "taobao", "alipay", "figma-mobile", "figma-web"],
        help="Optional ignore preset forwarded to precision_compare.py.",
    )
    return parser.parse_args()


def run_cmd(args: list[str]) -> None:
    subprocess.run(args, check=True)


def main() -> None:
    args = parse_args()
    script_dir = Path(__file__).resolve().parent
    output_dir = Path(args.output_dir).resolve()
    internal_dir = output_dir / "internal"
    internal_dir.mkdir(parents=True, exist_ok=True)

    mapping_path = Path(args.mapping).resolve() if args.mapping else (
        Path(args.mapping_out).resolve() if args.mapping_out else internal_dir / "appium-mapping.generated.json"
    )
    snapshot_path = internal_dir / "actual_snapshot.json"

    if not args.mapping:
        mapping_cmd = [
            sys.executable,
            str(script_dir / "appium_mapping_template.py"),
            "--page-source",
            str(Path(args.page_source).resolve()),
            "--output",
            str(mapping_path),
        ]
        if args.keep_invisible:
            mapping_cmd.append("--keep-invisible")
        run_cmd(mapping_cmd)

    snapshot_cmd = [
        sys.executable,
        str(script_dir / "appium_page_source_to_snapshot.py"),
        "--page-source",
        str(Path(args.page_source).resolve()),
        "--mapping",
        str(mapping_path),
        "--output",
        str(snapshot_path),
        "--screenshot",
        str(Path(args.actual).resolve()),
    ]
    if args.keep_invisible:
        snapshot_cmd.append("--keep-invisible")
    run_cmd(snapshot_cmd)

    compare_cmd = [
        sys.executable,
        str(script_dir / "precision_compare.py"),
        "--design",
        str(Path(args.design).resolve()),
        "--actual",
        str(Path(args.actual).resolve()),
        "--design-snapshot",
        str(Path(args.design_snapshot).resolve()),
        "--actual-snapshot",
        str(snapshot_path),
        "--platform",
        args.platform,
        "--page-name",
        args.page_name,
        "--figma-node-id",
        args.figma_node_id,
        "--ignore-preset",
        args.ignore_preset,
        "--output-dir",
        str(output_dir),
    ]
    if args.focus_key:
        compare_cmd.extend(["--focus-key", args.focus_key])
    if args.annotation_source:
        compare_cmd.extend(["--annotation-source", args.annotation_source])
    if args.skip_render:
        compare_cmd.append("--skip-render")
    run_cmd(compare_cmd)


if __name__ == "__main__":
    main()
