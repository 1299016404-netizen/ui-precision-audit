#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


BOUNDS_RE = re.compile(r"\[(?P<x1>-?\d+),(?P<y1>-?\d+)\]\[(?P<x2>-?\d+),(?P<y2>-?\d+)\]")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert Appium page source XML into the deterministic snapshot schema used by precision_compare.py."
    )
    parser.add_argument("--page-source", required=True, help="Path to the Appium page source XML.")
    parser.add_argument("--output", required=True, help="Destination snapshot JSON path.")
    parser.add_argument("--screenshot", default="", help="Optional screenshot path to preserve in the snapshot.")
    parser.add_argument(
        "--mapping",
        default="",
        help="Optional JSON mapping for resource ids, accessibility ids, text, type, and ignore rules.",
    )
    parser.add_argument(
        "--keep-invisible",
        action="store_true",
        help="Keep nodes marked invisible or zero-sized. Default is to drop them.",
    )
    return parser.parse_args()


def load_mapping(path_text: str) -> dict[str, Any]:
    if not path_text:
        return {}
    path = Path(path_text)
    return json.loads(path.read_text(encoding="utf-8"))


def safe_text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def slugify(text: str, fallback: str) -> str:
    raw = safe_text(text).lower()
    raw = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", raw).strip("-")
    return raw or fallback


def parse_bool(value: Any, default: bool = True) -> bool:
    text = safe_text(value).lower()
    if not text:
        return default
    return text not in {"0", "false", "no", "hidden"}


def parse_bounds(attrs: dict[str, str]) -> dict[str, int]:
    bounds = safe_text(attrs.get("bounds"))
    if bounds:
        match = BOUNDS_RE.fullmatch(bounds)
        if match:
            x1 = int(match.group("x1"))
            y1 = int(match.group("y1"))
            x2 = int(match.group("x2"))
            y2 = int(match.group("y2"))
            return {
                "x": x1,
                "y": y1,
                "width": max(0, x2 - x1),
                "height": max(0, y2 - y1),
            }
    x = int(float(safe_text(attrs.get("x")) or 0))
    y = int(float(safe_text(attrs.get("y")) or 0))
    width = int(float(safe_text(attrs.get("width")) or 0))
    height = int(float(safe_text(attrs.get("height")) or 0))
    return {"x": x, "y": y, "width": max(0, width), "height": max(0, height)}


def first_non_empty(*values: Any) -> str:
    for value in values:
        text = safe_text(value)
        if text:
            return text
    return ""


def resolve_override(attrs: dict[str, str], mapping: dict[str, Any]) -> dict[str, Any]:
    for bucket_name, attr_name in (
        ("by_resource_id", "resource-id"),
        ("by_accessibility_id", "content-desc"),
        ("by_text", "text"),
        ("by_name", "name"),
        ("by_type", "class"),
    ):
        bucket = mapping.get(bucket_name) or {}
        key = safe_text(attrs.get(attr_name))
        if key and key in bucket:
            return bucket[key]
    return {}


def should_keep(attrs: dict[str, str], bbox: dict[str, int], override: dict[str, Any], keep_invisible: bool) -> bool:
    if override.get("ignore") is True:
        return False
    if keep_invisible:
        return True
    visible = parse_bool(first_non_empty(attrs.get("displayed"), attrs.get("visible")), True)
    if not visible:
        return False
    return bbox["width"] > 0 and bbox["height"] > 0


def normalize_styles(attrs: dict[str, str], override: dict[str, Any]) -> dict[str, Any]:
    styles = dict(override.get("styles") or {})
    for attr_name, style_name in (
        ("font-size", "fontSize"),
        ("font-weight", "fontWeight"),
        ("line-height", "lineHeight"),
        ("letter-spacing", "letterSpacing"),
        ("color", "color"),
        ("background-color", "backgroundColor"),
        ("border-radius", "borderRadius"),
    ):
        value = safe_text(attrs.get(attr_name))
        if value and style_name not in styles:
            styles[style_name] = value
    return styles


def build_key(attrs: dict[str, str], override: dict[str, Any], path_key: str) -> tuple[str, str, str]:
    explicit_key = safe_text(override.get("key"))
    explicit_data_ui = safe_text(override.get("data_ui"))
    explicit_name = safe_text(override.get("name"))
    resource_id = safe_text(attrs.get("resource-id"))
    accessibility_id = safe_text(attrs.get("content-desc"))
    text = safe_text(attrs.get("text"))
    name = first_non_empty(explicit_name, attrs.get("name"), text, accessibility_id, resource_id, path_key)
    data_ui = first_non_empty(explicit_data_ui, resource_id.split("/")[-1], accessibility_id, "")
    fallback_key = slugify(resource_id.split("/")[-1] or accessibility_id or text or name, path_key)
    key = explicit_key or data_ui or fallback_key
    return key, data_ui, name


def convert_appium_page_source(
    page_source_path: Path,
    output_path: Path,
    screenshot_path: str = "",
    mapping: dict[str, Any] | None = None,
    keep_invisible: bool = False,
) -> dict[str, Any]:
    mapping = mapping or {}
    root = ET.fromstring(page_source_path.read_text(encoding="utf-8"))
    nodes: list[dict[str, Any]] = []

    def visit(element: ET.Element, parent_id: str, index_path: list[int]) -> None:
        attrs = {key: safe_text(value) for key, value in element.attrib.items()}
        bbox = parse_bounds(attrs)
        path_key = "node-" + "-".join(str(part) for part in index_path)
        override = resolve_override(attrs, mapping)
        if not should_keep(attrs, bbox, override, keep_invisible):
            next_path = index_path[:]
            for child_index, child in enumerate(list(element), start=1):
                visit(child, parent_id, next_path + [child_index])
            return

        node_id = safe_text(override.get("id")) or first_non_empty(attrs.get("resource-id"), attrs.get("name"), path_key)
        key, data_ui, name = build_key(attrs, override, path_key)
        text = first_non_empty(override.get("text"), attrs.get("text"), attrs.get("label"), attrs.get("value"), attrs.get("name"))
        node = {
            "id": node_id,
            "key": key,
            "data_ui": data_ui,
            "name": name,
            "type": first_non_empty(attrs.get("class"), element.tag, "UNKNOWN"),
            "parent_id": parent_id,
            "text": text,
            "bbox": bbox,
            "styles": normalize_styles(attrs, override),
        }
        nodes.append(node)
        child_parent_id = node_id
        for child_index, child in enumerate(list(element), start=1):
            visit(child, child_parent_id, index_path + [child_index])

    for root_index, child in enumerate(list(root), start=1):
        visit(child, "", [root_index])

    snapshot = {
        "screenshot": screenshot_path,
        "tokens": mapping.get("tokens") or {},
        "nodes": nodes,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return snapshot


def main() -> None:
    args = parse_args()
    page_source_path = Path(args.page_source).resolve()
    output_path = Path(args.output).resolve()
    mapping = load_mapping(args.mapping)
    snapshot = convert_appium_page_source(
        page_source_path=page_source_path,
        output_path=output_path,
        screenshot_path=args.screenshot,
        mapping=mapping,
        keep_invisible=args.keep_invisible,
    )
    print(
        json.dumps(
            {
                "status": "OK",
                "node_count": len(snapshot["nodes"]),
                "output": str(output_path),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
