#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from appium_page_source_to_snapshot import parse_bounds, parse_bool, safe_text, slugify


IGNORE_HINTS = (
    "statusbar",
    "status-bar",
    "navigationbar",
    "navigation-bar",
    "nav_bar",
    "toolbar",
    "titlebar",
    "tabbar",
    "homeindicator",
    "home-indicator",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a starter Appium mapping JSON from page source XML for ui-precision-audit."
    )
    parser.add_argument("--page-source", required=True, help="Path to the Appium page source XML.")
    parser.add_argument("--output", required=True, help="Destination mapping JSON path.")
    parser.add_argument(
        "--keep-invisible",
        action="store_true",
        help="Keep invisible or zero-sized nodes in the template. Default is to skip them.",
    )
    return parser.parse_args()


def looks_like_chrome(*values: str) -> bool:
    haystack = " ".join(safe_text(value).lower() for value in values if safe_text(value))
    return any(token in haystack for token in IGNORE_HINTS)


def preferred_name(attrs: dict[str, str]) -> str:
    return next(
        (
            value
            for value in (
                attrs.get("text"),
                attrs.get("label"),
                attrs.get("content-desc"),
                attrs.get("name"),
                attrs.get("resource-id"),
            )
            if safe_text(value)
        ),
        "",
    )


def build_entry(attrs: dict[str, str]) -> dict[str, object]:
    resource_id = safe_text(attrs.get("resource-id"))
    accessibility_id = safe_text(attrs.get("content-desc"))
    name = preferred_name(attrs)
    base = resource_id.split("/")[-1] or accessibility_id or name or safe_text(attrs.get("class"))
    key = slugify(base, "node")
    entry: dict[str, object] = {
        "key": key,
        "data_ui": key,
        "name": name or key,
    }
    if looks_like_chrome(resource_id, accessibility_id, name, attrs.get("class")):
        entry["ignore"] = True
    return entry


def should_keep(attrs: dict[str, str], keep_invisible: bool) -> bool:
    if keep_invisible:
        return True
    bbox = parse_bounds(attrs)
    visible = parse_bool(attrs.get("visible") or attrs.get("displayed"), True)
    return visible and bbox["width"] > 0 and bbox["height"] > 0


def build_mapping(page_source_path: Path, keep_invisible: bool = False) -> dict[str, object]:
    root = ET.fromstring(page_source_path.read_text(encoding="utf-8"))
    mapping: dict[str, object] = {
        "tokens": {},
        "by_resource_id": {},
        "by_accessibility_id": {},
        "by_name": {},
    }
    for element in root.iter():
        attrs = {key: safe_text(value) for key, value in element.attrib.items()}
        if not should_keep(attrs, keep_invisible):
            continue
        entry = build_entry(attrs)
        resource_id = safe_text(attrs.get("resource-id"))
        accessibility_id = safe_text(attrs.get("content-desc"))
        name = safe_text(attrs.get("name"))
        if resource_id and resource_id not in mapping["by_resource_id"]:
            mapping["by_resource_id"][resource_id] = entry
        elif accessibility_id and accessibility_id not in mapping["by_accessibility_id"]:
            mapping["by_accessibility_id"][accessibility_id] = entry
        elif name and name not in mapping["by_name"]:
            mapping["by_name"][name] = entry
    return mapping


def main() -> None:
    args = parse_args()
    page_source_path = Path(args.page_source).resolve()
    output_path = Path(args.output).resolve()
    mapping = build_mapping(page_source_path, keep_invisible=args.keep_invisible)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "OK",
                "resource_ids": len(mapping["by_resource_id"]),
                "accessibility_ids": len(mapping["by_accessibility_id"]),
                "names": len(mapping["by_name"]),
                "output": str(output_path),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
