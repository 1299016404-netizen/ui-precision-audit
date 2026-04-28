#!/usr/bin/env python
from __future__ import annotations

import argparse
import difflib
import json
import statistics
import subprocess
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps


PROPERTY_ORDER = [
    "text",
    "icon",
    "color",
    "typography",
    "position",
    "size",
    "spacing",
    "radius",
    "border",
    "shadow",
    "pixel-diff",
]
PROPERTY_PRIORITY = {name: index for index, name in enumerate(PROPERTY_ORDER)}
SEVERITY_ORDER = {"P0": 0, "P1": 1, "P2": 2}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deterministic UI precision compare with structured node diffs and stable deliverables."
    )
    parser.add_argument("--design", required=True, help="Design baseline screenshot.")
    parser.add_argument("--actual", required=True, help="Implementation screenshot.")
    parser.add_argument("--output-dir", required=True, help="Root output directory.")
    parser.add_argument("--design-snapshot", help="Optional structured design snapshot json.")
    parser.add_argument("--actual-snapshot", help="Optional structured implementation snapshot json.")
    parser.add_argument("--design-hint-snapshot", help="Optional OCR or hint snapshot used only for screenshot labeling.")
    parser.add_argument("--actual-hint-snapshot", help="Optional OCR or hint snapshot used only for screenshot labeling.")
    parser.add_argument("--annotation-source", help="Optional designer annotation screenshot or note path.")
    parser.add_argument("--platform", default="unknown", help="Platform label.")
    parser.add_argument("--page-name", default="", help="Page name.")
    parser.add_argument("--figma-node-id", default="", help="Figma node id.")
    parser.add_argument(
        "--focus-key",
        default="",
        help="Optional structured key, data_ui, id, or name to audit a single module instead of the full page.",
    )
    parser.add_argument("--diff-threshold", type=int, default=24, help="Pixel diff threshold.")
    parser.add_argument("--search-radius", type=int, default=48, help="Image translation search radius.")
    parser.add_argument("--crop-padding", type=int, default=24, help="Padding around structured crop.")
    parser.add_argument("--spotlight-limit", type=int, default=6, help="Fallback spotlight count.")
    parser.add_argument(
        "--ignore-preset",
        default="auto",
        choices=[
            "auto",
            "none",
            "ios",
            "android",
            "wechat",
            "taobao",
            "alipay",
            "figma-mobile",
            "figma-web",
        ],
        help="Optional ignore preset for screenshots that still contain chrome.",
    )
    parser.add_argument(
        "--skip-render",
        action="store_true",
        help="Only produce internal machine files, skip five deliverables rendering.",
    )
    return parser.parse_args()


def load_json(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return json.loads(data.decode(encoding))
        except UnicodeDecodeError:
            continue
    return json.loads(data.decode("latin-1"))


def save_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(value, maximum))


def safe_text(value: Any, fallback: str = "待确认") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(round(float(value)))
    except Exception:
        return default


def parse_number(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().lower().replace("px", "")
    if not text:
        return None
    if text.endswith("%"):
        text = text[:-1]
    try:
        return float(text)
    except ValueError:
        return None


def parse_color(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.startswith("#"):
        digits = text[1:]
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        if len(digits) in {6, 8}:
            return f"#{digits.upper()}"
    return text


def normalize_style_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return text if text else None
    text = str(value).strip()
    return text if text else None


def parse_border_width(styles: dict[str, Any]) -> float | None:
    return parse_number(styles.get("borderWidth") or styles.get("strokeWidth") or styles.get("outlineWidth"))


def parse_border_color(styles: dict[str, Any]) -> str | None:
    return parse_color(styles.get("borderColor") or styles.get("strokeColor") or styles.get("outlineColor"))


def parse_shadow(styles: dict[str, Any]) -> str | None:
    return normalize_style_value(styles.get("boxShadow") or styles.get("shadow") or styles.get("effects"))


def parse_icon_reference(node: dict[str, Any]) -> str | None:
    styles = node.get("styles") if isinstance(node.get("styles"), dict) else {}
    for key in ("icon", "iconName", "assetName", "componentName", "src", "url"):
        value = normalize_style_value(styles.get(key))
        if value:
            return value
    node_name = safe_text(node.get("name"), "")
    node_type = safe_text(node.get("type"), "")
    if node_type in {"INSTANCE", "VECTOR", "BOOLEAN_OPERATION", "REGULAR_POLYGON"} and node_name:
        return node_name
    return None


def bbox_from_node(node: dict[str, Any]) -> dict[str, int]:
    bbox = node.get("bbox") or {}
    return {
        "x": to_int(bbox.get("x")),
        "y": to_int(bbox.get("y")),
        "width": max(0, to_int(bbox.get("width"))),
        "height": max(0, to_int(bbox.get("height"))),
    }


def union_bbox(boxes: list[dict[str, int]]) -> dict[str, int]:
    if not boxes:
        return {"x": 0, "y": 0, "width": 0, "height": 0}
    left = min(box["x"] for box in boxes)
    top = min(box["y"] for box in boxes)
    right = max(box["x"] + box["width"] for box in boxes)
    bottom = max(box["y"] + box["height"] for box in boxes)
    return {"x": left, "y": top, "width": right - left, "height": bottom - top}


def snapshot_text_nodes(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    nodes, _ = normalize_snapshot(snapshot)
    text_nodes = [node for node in nodes if safe_text(node.get("text"), "") or safe_text(node.get("name"), "")]
    for node in text_nodes:
        node["text"] = safe_text(node.get("text"), safe_text(node.get("name"), ""))
    return text_nodes


def shift_bbox(box: dict[str, int], dx: int, dy: int) -> dict[str, int]:
    return {"x": box["x"] + dx, "y": box["y"] + dy, "width": box["width"], "height": box["height"]}


def overlap_area(a: dict[str, int], b: dict[str, int]) -> int:
    left = max(a["x"], b["x"])
    top = max(a["y"], b["y"])
    right = min(a["x"] + a["width"], b["x"] + b["width"])
    bottom = min(a["y"] + a["height"], b["y"] + b["height"])
    if right <= left or bottom <= top:
        return 0
    return (right - left) * (bottom - top)


def expand_bbox(box: dict[str, int], padding: int, width: int, height: int) -> dict[str, int]:
    left = clamp(box["x"] - padding, 0, width)
    top = clamp(box["y"] - padding, 0, height)
    right = clamp(box["x"] + box["width"] + padding, 0, width)
    bottom = clamp(box["y"] + box["height"] + padding, 0, height)
    return {"x": left, "y": top, "width": max(0, right - left), "height": max(0, bottom - top)}


def crop_image(image: Image.Image, box: dict[str, int]) -> Image.Image:
    return image.crop((box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]))


def sort_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        issues,
        key=lambda item: (
            SEVERITY_ORDER.get(item.get("severity"), 99),
            bbox_from_node(item)["y"],
            bbox_from_node(item)["x"],
            PROPERTY_PRIORITY.get(item.get("property"), 99),
            safe_text(item.get("id"), ""),
        ),
    )


def issue_box(issue: dict[str, Any]) -> dict[str, int]:
    return bbox_from_node(issue)


def normalize_snapshot(snapshot: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw_nodes = snapshot.get("nodes") or []
    nodes: list[dict[str, Any]] = []
    for raw in raw_nodes:
        bbox = bbox_from_node(raw)
        key = safe_text(raw.get("data_ui") or raw.get("id") or raw.get("name"), "")
        if not key or bbox["width"] <= 0 or bbox["height"] <= 0:
            continue
        styles = raw.get("styles") if isinstance(raw.get("styles"), dict) else {}
        nodes.append(
            {
                "key": key,
                "data_ui": safe_text(raw.get("data_ui"), ""),
                "id": safe_text(raw.get("id"), key),
                "name": safe_text(raw.get("name"), key),
                "type": safe_text(raw.get("type"), "UNKNOWN"),
                "parent_id": safe_text(raw.get("parent_id"), ""),
                "text": safe_text(raw.get("text"), ""),
                "bbox": bbox,
                "styles": styles,
            }
        )
    by_key = {node["key"]: node for node in nodes}
    by_id = {node["id"]: node for node in nodes}
    return nodes, {"by_key": by_key, "by_id": by_id, "tokens": snapshot.get("tokens") or {}}


def focus_match_rank(node: dict[str, Any], focus_key: str) -> tuple[int, int, int, int, str]:
    needle = safe_text(focus_key, "").strip().lower()
    candidates = [
        safe_text(node.get("key"), ""),
        safe_text(node.get("data_ui"), ""),
        safe_text(node.get("id"), ""),
        safe_text(node.get("name"), ""),
    ]
    lowered = [value.lower() for value in candidates if value]
    if needle in lowered:
        match_level = 0
    elif any(value.endswith(needle) for value in lowered):
        match_level = 1
    elif any(needle in value for value in lowered):
        match_level = 2
    else:
        match_level = 9
    box = bbox_from_node(node)
    area = box["width"] * box["height"]
    return (match_level, box["y"], box["x"], -area, safe_text(node.get("key"), ""))


def scoped_nodes_by_focus(nodes: list[dict[str, Any]], focus_key: str) -> tuple[list[dict[str, Any]], dict[str, str] | None]:
    needle = safe_text(focus_key, "").strip()
    if not needle:
        return nodes, None
    matches = sorted((node for node in nodes if focus_match_rank(node, needle)[0] < 9), key=lambda item: focus_match_rank(item, needle))
    if not matches:
        return nodes, None
    root = matches[0]
    children_by_parent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        parent_id = safe_text(node.get("parent_id"), "")
        if parent_id:
            children_by_parent[parent_id].append(node)
    included_ids = {root["id"]}
    queue: deque[str] = deque([root["id"]])
    while queue:
        parent_id = queue.popleft()
        for child in children_by_parent.get(parent_id, []):
            if child["id"] in included_ids:
                continue
            included_ids.add(child["id"])
            queue.append(child["id"])
    scoped = [node for node in nodes if node["id"] in included_ids]
    meta = {
        "focus_key": safe_text(root.get("key"), needle),
        "focus_name": safe_text(root.get("name"), needle),
    }
    return scoped or nodes, meta


def is_ocr_snapshot_node(node: dict[str, Any]) -> bool:
    styles = node.get("styles") if isinstance(node.get("styles"), dict) else {}
    return safe_text(styles.get("ocrEngine"), "") in {"tesseract", "rapidocr"}


def normalized_match_text(value: str) -> str:
    return (
        safe_text(value, "")
        .replace("（", "(")
        .replace("）", ")")
        .replace("：", ":")
        .replace("，", ",")
        .replace("“", "\"")
        .replace("”", "\"")
        .replace(" ", "")
        .strip()
        .lower()
    )


def match_ocr_pairs(design_nodes: list[dict[str, Any]], actual_nodes: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    candidates: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
    for dnode in design_nodes:
        dbox = dnode["bbox"]
        d_center_x = dbox["x"] + dbox["width"] / 2
        d_center_y = dbox["y"] + dbox["height"] / 2
        d_text = normalized_match_text(safe_text(dnode.get("text"), safe_text(dnode.get("name"), "")))
        for anode in actual_nodes:
            abox = anode["bbox"]
            a_center_x = abox["x"] + abox["width"] / 2
            a_center_y = abox["y"] + abox["height"] / 2
            dy = abs(d_center_y - a_center_y)
            row_tolerance = max(30.0, max(dbox["height"], abox["height"]) * 1.8)
            if dy > row_tolerance:
                continue
            dx = abs(d_center_x - a_center_x)
            text_similarity = difflib.SequenceMatcher(
                None,
                d_text,
                normalized_match_text(safe_text(anode.get("text"), safe_text(anode.get("name"), ""))),
            ).ratio()
            width_scale = max(36.0, (dbox["width"] + abox["width"]) / 2)
            height_scale = max(24.0, (dbox["height"] + abox["height"]) / 2)
            size_penalty = abs(dbox["width"] - abox["width"]) / width_scale + abs(dbox["height"] - abox["height"]) / height_scale
            position_penalty = dx / width_scale + dy / height_scale
            score = position_penalty + size_penalty + (1.0 - text_similarity) * 0.8
            candidates.append((score, dnode, anode))

    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    used_design: set[str] = set()
    used_actual: set[str] = set()
    for _, dnode, anode in sorted(candidates, key=lambda item: item[0]):
        if dnode["id"] in used_design or anode["id"] in used_actual:
            continue
        used_design.add(dnode["id"])
        used_actual.add(anode["id"])
        pairs.append((dnode, anode))
    return pairs


def matched_pairs(design_nodes: list[dict[str, Any]], actual_nodes: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    if design_nodes and actual_nodes and all(is_ocr_snapshot_node(node) for node in design_nodes + actual_nodes):
        return match_ocr_pairs(design_nodes, actual_nodes)
    actual_by_key = {node["key"]: node for node in actual_nodes}
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for dnode in design_nodes:
        anode = actual_by_key.get(dnode["key"])
        if anode:
            pairs.append((dnode, anode))
    return pairs


def median_or_default(values: list[float], default: float) -> float:
    if not values:
        return default
    return statistics.median(values)


def estimate_alignment_from_pairs(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> tuple[float, float, int, int]:
    if not pairs:
        return 1.0, 1.0, 0, 0
    ratio_x: list[float] = []
    ratio_y: list[float] = []
    for dnode, anode in pairs:
        if anode["bbox"]["width"] > 0 and dnode["bbox"]["width"] > 0:
            ratio_x.append(dnode["bbox"]["width"] / anode["bbox"]["width"])
        if anode["bbox"]["height"] > 0 and dnode["bbox"]["height"] > 0:
            ratio_y.append(dnode["bbox"]["height"] / anode["bbox"]["height"])
    scale_x = median_or_default([value for value in ratio_x if 0.5 <= value <= 2.0], 1.0)
    scale_y = median_or_default([value for value in ratio_y if 0.5 <= value <= 2.0], 1.0)

    offsets_x = [
        dnode["bbox"]["x"] - int(round(anode["bbox"]["x"] * scale_x))
        for dnode, anode in pairs
    ]
    offsets_y = [
        dnode["bbox"]["y"] - int(round(anode["bbox"]["y"] * scale_y))
        for dnode, anode in pairs
    ]
    return scale_x, scale_y, to_int(median_or_default(offsets_x, 0)), to_int(median_or_default(offsets_y, 0))


def to_gray_array(image: Image.Image) -> np.ndarray:
    return np.asarray(ImageOps.grayscale(image), dtype=np.float32)


def apply_alignment(image: Image.Image, target_size: tuple[int, int], scale_x: float, scale_y: float, offset_x: int, offset_y: int) -> Image.Image:
    resized = image
    scaled_size = (
        max(1, int(round(image.size[0] * scale_x))),
        max(1, int(round(image.size[1] * scale_y))),
    )
    if scaled_size != image.size:
        resized = image.resize(scaled_size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", target_size, (255, 255, 255, 0))
    canvas.alpha_composite(resized, (offset_x, offset_y))
    return canvas


def horizontal_edge_density(gray: np.ndarray) -> np.ndarray:
    """Compute horizontal edge density per row using gradient."""
    gy, _ = np.gradient(gray.astype(np.float32))
    return np.mean(np.abs(gy), axis=1)


def horizontal_projection(gray: np.ndarray) -> np.ndarray:
    """Compute average brightness per row."""
    return np.mean(gray, axis=1)


def normalized_cross_correlation(a: np.ndarray, b: np.ndarray) -> float:
    """Compute normalized cross-correlation between two 1D arrays."""
    a = a - np.mean(a)
    b = b - np.mean(b)
    denom = np.sqrt(np.sum(a ** 2) * np.sum(b ** 2))
    if denom < 1e-10:
        return 0.0
    return float(np.sum(a * b) / denom)


def estimate_alignment_from_images(design: Image.Image, actual: Image.Image, search_radius: int) -> tuple[int, int]:
    # Determine if widths match (after considering minor differences)
    width_ratio = design.size[0] / max(actual.size[0], 1)
    widths_match = 0.95 <= width_ratio <= 1.05
    
    max_width = 320
    scale = min(1.0, max_width / max(design.size[0], 1))
    small_design = design
    small_actual = actual
    if scale < 1.0:
        new_design_size = (
            max(1, int(round(design.size[0] * scale))),
            max(1, int(round(design.size[1] * scale))),
        )
        new_actual_size = (
            max(1, int(round(actual.size[0] * scale))),
            max(1, int(round(actual.size[1] * scale))),
        )
        small_design = design.resize(new_design_size, Image.Resampling.LANCZOS)
        small_actual = actual.resize(new_actual_size, Image.Resampling.LANCZOS)

    design_gray = to_gray_array(small_design)
    actual_gray = to_gray_array(small_actual)
    
    best_dx = 0
    best_dy = 0
    best_score = float("inf")
    
    if widths_match:
        # Smart vertical alignment: search only in Y direction across full image height
        max_dy = max(design_gray.shape[0], actual_gray.shape[0])
        
        # Pre-compute features for efficiency
        design_edges = horizontal_edge_density(design_gray)
        actual_edges = horizontal_edge_density(actual_gray)
        design_proj = horizontal_projection(design_gray)
        actual_proj = horizontal_projection(actual_gray)
        
        for dy in range(-max_dy, max_dy + 1):
            y1a = max(0, dy)
            y1d = max(0, -dy)
            overlap_h = min(design_gray.shape[0] - y1d, actual_gray.shape[0] - y1a)
            if overlap_h < 24:
                continue
                
            # Pixel-level MAE score (70% weight)
            design_slice = design_gray[y1d : y1d + overlap_h, :]
            actual_slice = actual_gray[y1a : y1a + overlap_h, :]
            mae_score = float(np.mean(np.abs(design_slice.astype(np.float32) - actual_slice.astype(np.float32)))) / 255.0
            
            # Horizontal edge alignment (20% weight)
            design_edge_slice = design_edges[y1d : y1d + overlap_h]
            actual_edge_slice = actual_edges[y1a : y1a + overlap_h]
            edge_corr = normalized_cross_correlation(design_edge_slice, actual_edge_slice)
            edge_score = 1.0 - max(0.0, edge_corr)  # Lower is better
            
            # Horizontal projection alignment (10% weight)
            design_proj_slice = design_proj[y1d : y1d + overlap_h]
            actual_proj_slice = actual_proj[y1a : y1a + overlap_h]
            proj_corr = normalized_cross_correlation(design_proj_slice, actual_proj_slice)
            proj_score = 1.0 - max(0.0, proj_corr)  # Lower is better
            
            # Composite score
            score = mae_score * 0.7 + edge_score * 0.2 + proj_score * 0.1
            
            if score < best_score:
                best_score = score
                best_dy = dy
                
        # If match quality is poor, fall back to top-left
        if best_score > 0.5:
            best_dy = 0
            
    else:
        # Original 2D search for when widths differ significantly
        height = min(design_gray.shape[0], actual_gray.shape[0])
        width = min(design_gray.shape[1], actual_gray.shape[1])
        scaled_radius = max(1, int(round(search_radius * scale)))

        for dy in range(-scaled_radius, scaled_radius + 1):
            y1a = max(0, dy)
            y1d = max(0, -dy)
            overlap_h = min(design_gray.shape[0] - y1d, actual_gray.shape[0] - y1a, height)
            if overlap_h < 24:
                continue
            for dx in range(-scaled_radius, scaled_radius + 1):
                x1a = max(0, dx)
                x1d = max(0, -dx)
                overlap_w = min(design_gray.shape[1] - x1d, actual_gray.shape[1] - x1a, width)
                if overlap_w < 24:
                    continue
                design_slice = design_gray[y1d : y1d + overlap_h, x1d : x1d + overlap_w]
                actual_slice = actual_gray[y1a : y1a + overlap_h, x1a : x1a + overlap_w]
                score = float(np.mean(np.abs(design_slice.astype(np.float32) - actual_slice.astype(np.float32)))) / 255.0
                if score < best_score:
                    best_score = score
                    best_dx = dx
                    best_dy = dy

    if scale < 1.0:
        return int(round(best_dx / scale)), int(round(best_dy / scale))
    return best_dx, best_dy


def preset_ignore_regions(preset: str, width: int, height: int) -> list[dict[str, Any]]:
    if preset in {"none", "auto"}:
        return []
    regions: list[dict[str, Any]] = []
    if preset == "ios":
        regions.append({"name": "iOS status bar", "bbox": {"x": 0, "y": 0, "width": width, "height": int(round(height * 0.06))}})
        regions.append(
            {
                "name": "iOS home indicator",
                "bbox": {"x": 0, "y": height - int(round(height * 0.05)), "width": width, "height": int(round(height * 0.05))},
            }
        )
    elif preset == "android":
        regions.append({"name": "Android status bar", "bbox": {"x": 0, "y": 0, "width": width, "height": int(round(height * 0.05))}})
        regions.append(
            {
                "name": "Android navigation bar",
                "bbox": {"x": 0, "y": height - int(round(height * 0.06)), "width": width, "height": int(round(height * 0.06))},
            }
        )
    elif preset in {"wechat", "taobao", "alipay", "figma-mobile"}:
        regions.append(
            {
                "name": f"{preset} top chrome",
                "bbox": {"x": 0, "y": 0, "width": width, "height": int(round(height * 0.16))},
            }
        )
        regions.append(
            {
                "name": f"{preset} bottom chrome",
                "bbox": {"x": 0, "y": height - int(round(height * 0.12)), "width": width, "height": int(round(height * 0.12))},
            }
        )
    elif preset == "figma-web":
        regions.append(
            {
                "name": "Figma web viewer header",
                "bbox": {"x": 0, "y": 0, "width": width, "height": int(round(height * 0.12))},
            }
        )
    return regions


def mask_from_regions(size: tuple[int, int], regions: list[dict[str, Any]]) -> np.ndarray:
    width, height = size
    mask = np.zeros((height, width), dtype=bool)
    for region in regions:
        box = bbox_from_node(region)
        x1 = clamp(box["x"], 0, width)
        y1 = clamp(box["y"], 0, height)
        x2 = clamp(box["x"] + box["width"], 0, width)
        y2 = clamp(box["y"] + box["height"], 0, height)
        if x2 > x1 and y2 > y1:
            mask[y1:y2, x1:x2] = True
    return mask


def dilate(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    result = mask.copy()
    for _ in range(iterations):
        padded = np.pad(result, 1, mode="constant", constant_values=False)
        neighbors = [
            padded[1 + dy : 1 + dy + result.shape[0], 1 + dx : 1 + dx + result.shape[1]]
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
        ]
        result = np.logical_or.reduce(neighbors)
    return result


def erode(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    result = mask.copy()
    for _ in range(iterations):
        padded = np.pad(result, 1, mode="constant", constant_values=True)
        neighbors = [
            padded[1 + dy : 1 + dy + result.shape[0], 1 + dx : 1 + dx + result.shape[1]]
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
        ]
        result = np.logical_and.reduce(neighbors)
    return result


def close_mask(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    return erode(dilate(mask, iterations=iterations), iterations=iterations)


def connected_components(mask: np.ndarray) -> list[dict[str, int]]:
    height, width = mask.shape
    visited = np.zeros_like(mask, dtype=bool)
    components: list[dict[str, int]] = []
    for y in range(height):
        for x in range(width):
            if not mask[y, x] or visited[y, x]:
                continue
            queue: deque[tuple[int, int]] = deque([(x, y)])
            visited[y, x] = True
            min_x = max_x = x
            min_y = max_y = y
            area = 0
            while queue:
                current_x, current_y = queue.popleft()
                area += 1
                min_x = min(min_x, current_x)
                min_y = min(min_y, current_y)
                max_x = max(max_x, current_x)
                max_y = max(max_y, current_y)
                for next_y in range(max(0, current_y - 1), min(height, current_y + 2)):
                    for next_x in range(max(0, current_x - 1), min(width, current_x + 2)):
                        if mask[next_y, next_x] and not visited[next_y, next_x]:
                            visited[next_y, next_x] = True
                            queue.append((next_x, next_y))
            components.append(
                {
                    "x": min_x,
                    "y": min_y,
                    "width": max_x - min_x + 1,
                    "height": max_y - min_y + 1,
                    "area": area,
                }
            )
    return components


def render_diff_mask(mask: np.ndarray, output_path: Path) -> None:
    image = Image.fromarray(np.where(mask, 255, 0).astype(np.uint8), mode="L")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path)


def build_diff_mask(
    design_image: Image.Image,
    actual_image: Image.Image,
    ignore_mask: np.ndarray | None,
    threshold: int,
) -> np.ndarray:
    design_rgb = np.asarray(design_image.convert("RGB"), dtype=np.int16)
    actual_rgb = np.asarray(actual_image.convert("RGB"), dtype=np.int16)
    rgb_delta = np.abs(design_rgb - actual_rgb)
    luminance_delta = np.abs(
        np.asarray(ImageOps.grayscale(design_image), dtype=np.int16)
        - np.asarray(ImageOps.grayscale(actual_image), dtype=np.int16)
    )
    mask = (rgb_delta.max(axis=2) >= threshold) | (luminance_delta >= max(12, threshold // 2))
    if ignore_mask is not None:
        mask &= ~ignore_mask
    mask = close_mask(mask, iterations=2)
    return mask


def diff_components(mask: np.ndarray, min_area: int) -> list[dict[str, int]]:
    components = connected_components(mask)
    return [component for component in components if component["area"] >= min_area]


def severity_for_delta(delta: float, p1_threshold: float, p2_threshold: float = 1.0) -> str | None:
    absolute = abs(delta)
    if absolute >= p1_threshold:
        return "P1"
    if absolute >= p2_threshold:
        return "P2"
    return None


def normalize_space(text: str) -> str:
    return " ".join(text.replace("\n", " ").split())


def make_issue(
    issue_index: int,
    severity: str,
    prop: str,
    expected: str,
    actual: str,
    delta: str,
    bbox: dict[str, int],
    title_zh: str,
    summary_zh: str,
    suspected_cause_zh: str,
    fix_suggestion_zh: str,
    acceptance_criteria_zh: str,
    group_key: str = "",
    issue_ids: list[str] | None = None,
    target_key: str = "",
    target_name: str = "",
    group_kind: str = "",
) -> dict[str, Any]:
    issue = {
        "id": f"ISSUE-{issue_index:03d}",
        "severity": severity,
        "property": prop,
        "expected": expected,
        "actual": actual,
        "delta": delta,
        "bbox": bbox,
        "title_zh": title_zh,
        "summary_zh": summary_zh,
        "design_baseline_zh": expected,
        "actual_state_zh": actual,
        "suspected_cause_zh": suspected_cause_zh,
        "fix_suggestion_zh": fix_suggestion_zh,
        "acceptance_criteria_zh": acceptance_criteria_zh,
    }
    if group_key:
        issue["group_key"] = group_key
    if issue_ids:
        issue["issue_ids"] = issue_ids
    if target_key:
        issue["target_key"] = target_key
    if target_name:
        issue["target_name"] = target_name
    if group_kind:
        issue["group_kind"] = group_kind
    return issue


def is_presence_worthy(node: dict[str, Any], missing_keys: set[str]) -> bool:
    if not safe_text(node.get("data_ui"), ""):
        return False
    parent_key = safe_text(node.get("parent_id"), "")
    if parent_key and parent_key in missing_keys and safe_text(node.get("text"), ""):
        return False
    if safe_text(node.get("text"), ""):
        return True
    return safe_text(node.get("type"), "") in {"INSTANCE", "VECTOR", "BOOLEAN_OPERATION", "REGULAR_POLYGON"}


def compare_presence_nodes(
    design_nodes: list[dict[str, Any]],
    actual_nodes: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    issue_counter: list[int],
) -> None:
    design_by_key = {node["key"]: node for node in design_nodes}
    actual_by_key = {node["key"]: node for node in actual_nodes}
    missing_keys = set(design_by_key) - set(actual_by_key)
    extra_keys = set(actual_by_key) - set(design_by_key)

    for key in sorted(missing_keys, key=lambda item: (design_by_key[item]["bbox"]["y"], design_by_key[item]["bbox"]["x"], item)):
        node = design_by_key[key]
        if not is_presence_worthy(node, missing_keys):
            continue
        title = "缺少文本元素" if safe_text(node.get("text"), "") else "缺少业务元素"
        summary = (
            f"{node['name']} 在设计稿中存在，但当前实现中没有对应元素。"
            if safe_text(node.get("text"), "")
            else f"{node['name']} 在设计稿中存在，但当前实现中缺失。"
        )
        issue_counter[0] += 1
        issues.append(
            make_issue(
                issue_counter[0],
                "P0",
                "icon" if not safe_text(node.get("text"), "") else "text",
                safe_text(node.get("text"), node["name"]),
                "缺失",
                "missing",
                node["bbox"],
                title,
                summary,
                "实现侧缺少对应节点、状态分支或渲染条件，导致业务元素未落地。",
                "按设计稿补齐缺失元素，并复核其层级、尺寸和状态是否与设计一致。",
                "对应业务元素已补齐，且与设计稿在文案、位置和样式上保持一致。",
                group_key=f"node:{node['key']}",
                target_key=node["key"],
                target_name=node["name"],
                group_kind="node",
            )
        )

    for key in sorted(extra_keys, key=lambda item: (actual_by_key[item]["bbox"]["y"], actual_by_key[item]["bbox"]["x"], item)):
        node = actual_by_key[key]
        if not is_presence_worthy(node, extra_keys):
            continue
        issue_counter[0] += 1
        issues.append(
            make_issue(
                issue_counter[0],
                "P0" if safe_text(node.get("text"), "") else "P1",
                "icon" if not safe_text(node.get("text"), "") else "text",
                "无此元素",
                safe_text(node.get("text"), node["name"]),
                "extra",
                node["bbox"],
                "出现多余业务元素",
                f"{node['name']} 在当前实现中出现，但设计稿中没有对应元素。",
                "实现侧残留了旧状态、测试内容或错误的条件分支。",
                "移除该多余元素，并复核相关条件分支、埋点和状态切换逻辑。",
                "页面中不再出现设计稿以外的多余元素。",
                group_key=f"node:{node['key']}",
                target_key=node["key"],
                target_name=node["name"],
                group_kind="node",
            )
        )


def compare_text_nodes(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    issues: list[dict[str, Any]],
    issue_counter: list[int],
) -> None:
    for dnode, anode in pairs:
        if not dnode["text"] and not anode["text"]:
            continue
        if normalize_space(dnode["text"]) == normalize_space(anode["text"]):
            continue
        if normalized_match_text(dnode["text"]) == normalized_match_text(anode["text"]):
            continue
        issue_counter[0] += 1
        issues.append(
            make_issue(
                issue_counter[0],
                "P0",
                "text",
                dnode["text"] or "设计稿缺失",
                anode["text"] or "当前实现缺失",
                "changed",
                dnode["bbox"],
                "文案不一致",
                f"设计稿为“{dnode['text']}”，当前实现为“{anode['text']}”。",
                "文案源、埋点文案或国际化资源未与设计基线同步。",
                "按设计稿修正文案，并复核对应数据源与多语言资源。",
                "文案与设计稿逐字一致，且不引入新的换行或错位。",
                group_key=f"node:{dnode['key']}",
                target_key=dnode["key"],
                target_name=dnode["name"],
                group_kind="node",
            )
        )


def compare_geometry_nodes(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    issues: list[dict[str, Any]],
    issue_counter: list[int],
) -> None:
    for dnode, anode in pairs:
        dx = anode["bbox"]["x"] - dnode["bbox"]["x"]
        dy = anode["bbox"]["y"] - dnode["bbox"]["y"]
        severity = severity_for_delta(max(abs(dx), abs(dy)), p1_threshold=3.0)
        if severity:
            issue_counter[0] += 1
            axis = "纵向" if abs(dy) >= abs(dx) else "横向"
            issues.append(
                make_issue(
                    issue_counter[0],
                    severity,
                    "position",
                    f"x={dnode['bbox']['x']}px, y={dnode['bbox']['y']}px",
                    f"x={anode['bbox']['x']}px, y={anode['bbox']['y']}px",
                    f"x {dx:+d}px, y {dy:+d}px",
                    dnode["bbox"],
                    f"{axis}位置偏移",
                    f"{dnode['name']} 当前相对设计稿发生位移，偏差为 x {dx:+d}px, y {dy:+d}px。",
                    "容器位移、对齐规则或布局约束未完全按设计稿落地。",
                    "按设计稿回调容器位置、对齐方式和相邻留白。",
                    "元素位置回到设计基线，同组元素对齐一致。",
                    group_key=f"node:{dnode['key']}",
                    target_key=dnode["key"],
                    target_name=dnode["name"],
                    group_kind="node",
                )
            )

        dw = anode["bbox"]["width"] - dnode["bbox"]["width"]
        dh = anode["bbox"]["height"] - dnode["bbox"]["height"]
        severity = severity_for_delta(max(abs(dw), abs(dh)), p1_threshold=3.0)
        if severity:
            issue_counter[0] += 1
            issues.append(
                make_issue(
                    issue_counter[0],
                    severity,
                    "size",
                    f"{dnode['bbox']['width']}x{dnode['bbox']['height']}px",
                    f"{anode['bbox']['width']}x{anode['bbox']['height']}px",
                    f"width {dw:+d}px, height {dh:+d}px",
                    dnode["bbox"],
                    "尺寸偏差",
                    f"{dnode['name']} 当前尺寸从 {dnode['bbox']['width']}x{dnode['bbox']['height']}px 变为 {anode['bbox']['width']}x{anode['bbox']['height']}px。",
                    "尺寸、文本换行约束或组件内部布局未与设计稿同步。",
                    "按设计稿校准组件尺寸、文本约束与内部布局。",
                    "尺寸、行高和留白与设计稿一致。",
                    group_key=f"node:{dnode['key']}",
                    target_key=dnode["key"],
                    target_name=dnode["name"],
                    group_kind="node",
                )
            )


def compare_style_nodes(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    issues: list[dict[str, Any]],
    issue_counter: list[int],
) -> None:
    for dnode, anode in pairs:
        dstyles = dnode["styles"]
        astyles = anode["styles"]

        design_icon = parse_icon_reference(dnode)
        actual_icon = parse_icon_reference(anode)
        if design_icon and actual_icon and design_icon != actual_icon and not (dnode["text"] or anode["text"]):
            issue_counter[0] += 1
            issues.append(
                make_issue(
                    issue_counter[0],
                    "P0",
                    "icon",
                    design_icon,
                    actual_icon,
                    f"{actual_icon} -> {design_icon}",
                    dnode["bbox"],
                    "图标资源不一致",
                    f"{dnode['name']} 的图标资源与设计稿不一致，设计稿为 {design_icon}，当前实现为 {actual_icon}。",
                    "图标资源映射、组件状态或切图引用未与设计稿同步。",
                    "按设计稿替换图标资源，并复核不同状态下的图标引用是否一致。",
                    "图标资源、尺寸和含义与设计稿保持一致。",
                    group_key=f"node:{dnode['key']}",
                    target_key=dnode["key"],
                    target_name=dnode["name"],
                    group_kind="node",
                )
            )

        design_color = parse_color(dstyles.get("color") or dstyles.get("backgroundColor") or dstyles.get("fill"))
        actual_color = parse_color(astyles.get("color") or astyles.get("backgroundColor") or astyles.get("fill"))
        if design_color and actual_color and design_color != actual_color:
            issue_counter[0] += 1
            issues.append(
                make_issue(
                    issue_counter[0],
                    "P1",
                    "color",
                    design_color,
                    actual_color,
                    f"{design_color} -> {actual_color}",
                    dnode["bbox"],
                    "颜色偏差",
                    f"{dnode['name']} 颜色与设计稿不一致，设计为 {design_color}，当前为 {actual_color}。",
                    "样式变量、设计 token 或状态色未正确映射。",
                    "按设计稿 token 校准前景色、背景色和状态色。",
                    "颜色与设计稿一致，不再出现可见色偏。",
                    group_key=f"node:{dnode['key']}",
                    target_key=dnode["key"],
                    target_name=dnode["name"],
                    group_kind="node",
                )
            )

        d_font_size = parse_number(dstyles.get("fontSize"))
        a_font_size = parse_number(astyles.get("fontSize"))
        d_font_weight = safe_text(dstyles.get("fontWeight"), "")
        a_font_weight = safe_text(astyles.get("fontWeight"), "")
        d_line_height = parse_number(dstyles.get("lineHeight"))
        a_line_height = parse_number(astyles.get("lineHeight"))
        d_letter_spacing = parse_number(dstyles.get("letterSpacing"))
        a_letter_spacing = parse_number(astyles.get("letterSpacing"))
        typo_parts: list[str] = []
        if d_font_size is not None and a_font_size is not None and abs(d_font_size - a_font_size) >= 1:
            typo_parts.append(f"font-size {a_font_size:g}px -> {d_font_size:g}px")
        if d_font_weight and a_font_weight and d_font_weight != a_font_weight:
            typo_parts.append(f"font-weight {a_font_weight} -> {d_font_weight}")
        if d_line_height is not None and a_line_height is not None and abs(d_line_height - a_line_height) >= 1:
            typo_parts.append(f"line-height {a_line_height:g}px -> {d_line_height:g}px")
        if d_letter_spacing is not None and a_letter_spacing is not None and abs(d_letter_spacing - a_letter_spacing) >= 0.5:
            typo_parts.append(f"letter-spacing {a_letter_spacing:g}px -> {d_letter_spacing:g}px")
        if typo_parts:
            issue_counter[0] += 1
            issues.append(
                make_issue(
                    issue_counter[0],
                    "P1",
                    "typography",
                    ", ".join(part.replace("->", "设计稿 ") for part in typo_parts),
                    ", ".join(typo_parts),
                    "; ".join(typo_parts),
                    dnode["bbox"],
                    "字号或字重偏差",
                    f"{dnode['name']} 的字体样式与设计稿不一致：{'；'.join(typo_parts)}。",
                    "字体、字重、行高或排版 token 未按设计稿同步。",
                    "按设计稿校准字号、字重、行高和字体回退。",
                    "文字样式与设计稿一致，不再出现明显排版差异。",
                    group_key=f"node:{dnode['key']}",
                    target_key=dnode["key"],
                    target_name=dnode["name"],
                    group_kind="node",
                    )
                )

        d_border_width = parse_border_width(dstyles)
        a_border_width = parse_border_width(astyles)
        d_border_color = parse_border_color(dstyles)
        a_border_color = parse_border_color(astyles)
        border_parts: list[str] = []
        if d_border_width is not None or a_border_width is not None:
            design_width = 0.0 if d_border_width is None else d_border_width
            actual_width = 0.0 if a_border_width is None else a_border_width
            if abs(design_width - actual_width) >= 0.5:
                border_parts.append(f"border-width {actual_width:g}px -> {design_width:g}px")
        if d_border_color or a_border_color:
            if safe_text(d_border_color, "none") != safe_text(a_border_color, "none"):
                border_parts.append(f"border-color {safe_text(a_border_color, 'none')} -> {safe_text(d_border_color, 'none')}")
        if border_parts:
            issue_counter[0] += 1
            issues.append(
                make_issue(
                    issue_counter[0],
                    "P1",
                    "border",
                    "；".join(border_parts),
                    "；".join(border_parts),
                    "; ".join(border_parts),
                    dnode["bbox"],
                    "边框样式偏差",
                    f"{dnode['name']} 的边框样式与设计稿不一致：{'；'.join(border_parts)}。",
                    "边框 token、描边颜色或不同状态的样式未与设计稿同步。",
                    "按设计稿修正边框宽度、颜色和显示状态，并复核交互态是否一致。",
                    "边框粗细、颜色和显示状态与设计稿一致。",
                    group_key=f"node:{dnode['key']}",
                    target_key=dnode["key"],
                    target_name=dnode["name"],
                    group_kind="node",
                )
            )

        d_shadow = parse_shadow(dstyles)
        a_shadow = parse_shadow(astyles)
        if d_shadow or a_shadow:
            if safe_text(d_shadow, "none") != safe_text(a_shadow, "none"):
                issue_counter[0] += 1
                issues.append(
                    make_issue(
                        issue_counter[0],
                        "P1",
                        "shadow",
                        safe_text(d_shadow, "none"),
                        safe_text(a_shadow, "none"),
                        "shadow changed",
                        dnode["bbox"],
                        "阴影样式偏差",
                        f"{dnode['name']} 的阴影样式与设计稿不一致。",
                        "阴影 token、卡片状态或组件层级样式未同步到实现侧。",
                        "按设计稿修正阴影参数和显示状态，并复核不同状态下的视觉层级。",
                        "阴影效果与设计稿一致，不再出现明显层级差异。",
                        group_key=f"node:{dnode['key']}",
                        target_key=dnode["key"],
                        target_name=dnode["name"],
                        group_kind="node",
                    )
                )

        d_radius = parse_number(dstyles.get("borderRadius") or dstyles.get("radius"))
        a_radius = parse_number(astyles.get("borderRadius") or astyles.get("radius"))
        if d_radius is not None and a_radius is not None:
            severity = severity_for_delta(a_radius - d_radius, p1_threshold=2.0)
            if severity:
                issue_counter[0] += 1
                issues.append(
                    make_issue(
                        issue_counter[0],
                        severity,
                        "radius",
                        f"{d_radius:g}px",
                        f"{a_radius:g}px",
                        f"radius {a_radius - d_radius:+g}px",
                        dnode["bbox"],
                        "圆角偏差",
                        f"{dnode['name']} 圆角设计稿为 {d_radius:g}px，当前实现为 {a_radius:g}px。",
                        "组件圆角 token 或状态样式未与设计稿同步。",
                        "按设计稿修正圆角值，并复核组件不同状态的一致性。",
                        "圆角与设计稿一致，不再出现肉眼可见的圆角差。",
                        group_key=f"node:{dnode['key']}",
                        target_key=dnode["key"],
                        target_name=dnode["name"],
                        group_kind="node",
                    )
                )

        d_padding = parse_padding(dstyles.get("padding"))
        a_padding = parse_padding(astyles.get("padding"))
        if d_padding and a_padding and d_padding != a_padding:
            deltas = [a_padding[index] - d_padding[index] for index in range(4)]
            if max(abs(value) for value in deltas) >= 1:
                issue_counter[0] += 1
                issues.append(
                    make_issue(
                        issue_counter[0],
                        "P1" if max(abs(value) for value in deltas) >= 3 else "P2",
                        "spacing",
                        format_padding(d_padding),
                        format_padding(a_padding),
                        f"top {deltas[0]:+d}px, right {deltas[1]:+d}px, bottom {deltas[2]:+d}px, left {deltas[3]:+d}px",
                        dnode["bbox"],
                        "内边距偏差",
                        f"{dnode['name']} 的内边距与设计稿不一致，当前偏差为 top {deltas[0]:+d}px, right {deltas[1]:+d}px, bottom {deltas[2]:+d}px, left {deltas[3]:+d}px。",
                        "组件 padding 或布局 token 未按设计稿落地。",
                        "按设计稿修正内边距，并复核同组组件的节奏一致性。",
                        "容器内边距与设计稿一致。",
                        group_key=f"node:{dnode['key']}",
                        target_key=dnode["key"],
                        target_name=dnode["name"],
                        group_kind="node",
                    )
                )


def parse_padding(value: Any) -> tuple[int, int, int, int] | None:
    if value is None:
        return None
    text = str(value).strip().lower().replace("px", " ").replace(",", " ")
    parts = [part for part in text.split() if part]
    if not parts:
        return None
    numbers = [to_int(part) for part in parts]
    if len(numbers) == 1:
        numbers = [numbers[0], numbers[0], numbers[0], numbers[0]]
    elif len(numbers) == 2:
        numbers = [numbers[0], numbers[1], numbers[0], numbers[1]]
    elif len(numbers) == 3:
        numbers = [numbers[0], numbers[1], numbers[2], numbers[1]]
    elif len(numbers) >= 4:
        numbers = numbers[:4]
    return tuple(numbers)


def format_padding(values: tuple[int, int, int, int]) -> str:
    return f"{values[0]}px {values[1]}px {values[2]}px {values[3]}px"


def bbox_insets(parent_box: dict[str, int], content_box: dict[str, int]) -> tuple[int, int, int, int]:
    return (
        content_box["y"] - parent_box["y"],
        (parent_box["x"] + parent_box["width"]) - (content_box["x"] + content_box["width"]),
        (parent_box["y"] + parent_box["height"]) - (content_box["y"] + content_box["height"]),
        content_box["x"] - parent_box["x"],
    )


def group_children_by_parent(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
) -> dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]]:
    groups: dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for dnode, anode in pairs:
        if dnode["parent_id"] and anode["parent_id"]:
            groups[(dnode["parent_id"], anode["parent_id"])].append((dnode, anode))
    return groups


def row_clusters(nodes: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for node in sorted(nodes, key=lambda item: (item["bbox"]["y"], item["bbox"]["x"])):
        center_y = node["bbox"]["y"] + node["bbox"]["height"] / 2
        placed = False
        for row in rows:
            sample = row[0]
            sample_center = sample["bbox"]["y"] + sample["bbox"]["height"] / 2
            tolerance = max(12, min(sample["bbox"]["height"], node["bbox"]["height"]) * 0.45)
            if abs(center_y - sample_center) <= tolerance:
                row.append(node)
                placed = True
                break
        if not placed:
            rows.append([node])
    return [sorted(row, key=lambda item: item["bbox"]["x"]) for row in rows]


def compare_spacing_groups(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    design_nodes_by_id: dict[str, dict[str, Any]],
    actual_nodes_by_id: dict[str, dict[str, Any]],
    issues: list[dict[str, Any]],
    issue_counter: list[int],
) -> None:
    for (design_parent_id, actual_parent_id), children in group_children_by_parent(pairs).items():
        if len(children) < 2:
            continue
        design_nodes = [item[0] for item in children]
        actual_nodes = {item[1]["key"]: item[1] for item in children}
        for row in row_clusters(design_nodes):
            if len(row) < 2:
                continue
            for left_node, right_node in zip(row, row[1:]):
                actual_left = actual_nodes[left_node["key"]]
                actual_right = actual_nodes[right_node["key"]]
                design_gap = right_node["bbox"]["x"] - (left_node["bbox"]["x"] + left_node["bbox"]["width"])
                actual_gap = actual_right["bbox"]["x"] - (actual_left["bbox"]["x"] + actual_left["bbox"]["width"])
                gap_delta = actual_gap - design_gap
                severity = severity_for_delta(gap_delta, p1_threshold=3.0)
                if not severity:
                    continue
                issue_counter[0] += 1
                gap_box = union_bbox([left_node["bbox"], right_node["bbox"]])
                issues.append(
                    make_issue(
                        issue_counter[0],
                        severity,
                        "spacing",
                        f"{design_gap}px",
                        f"{actual_gap}px",
                        f"gap {gap_delta:+d}px",
                        gap_box,
                        "同组横向间距偏差",
                        f"{left_node['name']} 与 {right_node['name']} 的横向间距设计稿为 {design_gap}px，当前为 {actual_gap}px。",
                        "同组组件间距或网格规则未按设计稿保持一致。",
                        "按设计稿校准同组组件的横向间距与栅格节奏。",
                        "同组横向间距与设计稿一致。",
                        group_key=f"spacing-parent:{safe_text(design_parent_id, 'root')}",
                        target_key=safe_text(design_parent_id, "root"),
                        target_name="同组组件",
                        group_kind="spacing",
                    )
                )

        row_boxes = [union_bbox([node["bbox"] for node in row]) for row in row_clusters(design_nodes) if row]
        if len(row_boxes) < 2:
            continue
        actual_rows = row_clusters([item[1] for item in children])
        actual_row_boxes = [union_bbox([node["bbox"] for node in row]) for row in actual_rows if row]
        for design_top, design_bottom, actual_top, actual_bottom in zip(row_boxes, row_boxes[1:], actual_row_boxes, actual_row_boxes[1:]):
            design_gap = design_bottom["y"] - (design_top["y"] + design_top["height"])
            actual_gap = actual_bottom["y"] - (actual_top["y"] + actual_top["height"])
            gap_delta = actual_gap - design_gap
            severity = severity_for_delta(gap_delta, p1_threshold=3.0)
            if not severity:
                continue
            issue_counter[0] += 1
            issues.append(
                make_issue(
                    issue_counter[0],
                    severity,
                    "spacing",
                    f"{design_gap}px",
                    f"{actual_gap}px",
                    f"gap {gap_delta:+d}px",
                    union_bbox([design_top, design_bottom]),
                    "同组纵向间距偏差",
                    f"相邻两行模块的纵向间距设计稿为 {design_gap}px，当前为 {actual_gap}px。",
                    "纵向节奏、行间距或栅格规则未按设计稿落地。",
                    "按设计稿回调相邻行的垂直间距。",
                    "同组纵向间距与设计稿一致。",
                    group_key=f"spacing-parent:{safe_text(design_parent_id, 'root')}",
                    target_key=safe_text(design_parent_id, "root"),
                    target_name="同组组件",
                    group_kind="spacing",
                )
            )

        design_parent = design_nodes_by_id.get(design_parent_id)
        actual_parent = actual_nodes_by_id.get(actual_parent_id)
        if design_parent and actual_parent:
            design_insets = bbox_insets(design_parent["bbox"], union_bbox([node["bbox"] for node in design_nodes]))
            actual_insets = bbox_insets(actual_parent["bbox"], union_bbox([node["bbox"] for node in actual_nodes.values()]))
            inset_deltas = [actual_insets[index] - design_insets[index] for index in range(4)]
            if max(abs(value) for value in inset_deltas) >= 1:
                issue_counter[0] += 1
                issues.append(
                    make_issue(
                        issue_counter[0],
                        "P1" if max(abs(value) for value in inset_deltas) >= 3 else "P2",
                        "spacing",
                        format_padding(design_insets),
                        format_padding(actual_insets),
                        f"top {inset_deltas[0]:+d}px, right {inset_deltas[1]:+d}px, bottom {inset_deltas[2]:+d}px, left {inset_deltas[3]:+d}px",
                        design_parent["bbox"],
                        "容器留白节奏偏差",
                        f"{design_parent['name']} 的内容留白与设计稿不一致，当前偏差为 top {inset_deltas[0]:+d}px, right {inset_deltas[1]:+d}px, bottom {inset_deltas[2]:+d}px, left {inset_deltas[3]:+d}px。",
                        "容器内边距、子元素对齐或布局约束未按设计稿落地。",
                        "按设计稿回调容器内容区域的四边留白与子元素对齐方式。",
                        "容器四边留白与设计稿一致，组件节奏恢复稳定。",
                        group_key=f"spacing-parent:{safe_text(design_parent_id, 'root')}",
                        target_key=safe_text(design_parent_id, "root"),
                        target_name=design_parent["name"],
                        group_kind="spacing",
                    )
                )


def build_pixel_diff_issues(
    components: list[dict[str, int]],
    structured_boxes: list[dict[str, int]],
    node_boxes: list[dict[str, int]],
    hint_nodes: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    issue_counter: list[int],
    canvas_size: tuple[int, int],
    structured_mode: bool,
) -> None:
    width, height = canvas_size
    for component in components:
        box = expand_bbox(component, padding=4, width=width, height=height)
        component_area = box["width"] * box["height"]
        if component_area <= 0:
            continue
        overlap_ratio = 0.0
        for structured_box in structured_boxes:
            overlap_ratio = max(overlap_ratio, overlap_area(box, structured_box) / max(1, component_area))
        if overlap_ratio >= 0.55:
            continue
        node_overlap_ratio = 0.0
        for node_box in node_boxes:
            node_overlap_ratio = max(node_overlap_ratio, overlap_area(box, node_box) / max(1, component_area))
        if structured_mode:
            if node_overlap_ratio >= 0.65:
                continue
            if component["area"] < 600:
                continue
            if node_overlap_ratio >= 0.35 and component["area"] < 3200:
                continue
            if node_overlap_ratio >= 0.2 and component["area"] < 1800:
                continue
            if component["height"] < 28 and node_overlap_ratio >= 0.25:
                continue
            if component["width"] < 48 and component["height"] < 48:
                continue
        severity = "P1" if component["area"] >= 900 else "P2"
        profile = pixel_issue_profile(box, canvas_size, hint_nodes)
        issue_counter[0] += 1
        issues.append(
            make_issue(
                issue_counter[0],
                severity,
                "pixel-diff",
                "设计稿该区域应与基线一致",
                "当前区域仍有明显视觉差异",
                f"{component['area']}px^2 residual",
                box,
                profile["title"],
                profile["summary"],
                profile["cause"],
                profile["fix"],
                profile["acceptance"],
                group_key=f"pixel:{box['x']}:{box['y']}",
                target_key=f"pixel:{box['x']}:{box['y']}",
                target_name=profile["target_name"],
                group_kind="pixel",
            )
        )


def dedupe_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[Any, ...]] = set()
    deduped: list[dict[str, Any]] = []
    for issue in issues:
        box = issue["bbox"]
        key = (
            issue["property"],
            issue["expected"],
            issue["actual"],
            issue["delta"],
            box["x"],
            box["y"],
            box["width"],
            box["height"],
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(issue)
    return deduped


def renumber_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for index, issue in enumerate(issues, start=1):
        issue["id"] = f"ISSUE-{index:03d}"
    return issues


def issue_property_name(item: dict[str, Any]) -> str:
    property_name = item.get("property")
    if not property_name and item.get("properties"):
        return "、".join(property_label_zh(prop) for prop in item["properties"])
    if not property_name and item.get("issue_ids"):
        return "综合问题"
    return property_label_zh(property_name)


def property_label_zh(property_name: str | None) -> str:
    mapping = {
        "text": "文案",
        "icon": "图标",
        "color": "颜色",
        "typography": "字重字号",
        "position": "位置",
        "size": "尺寸",
        "spacing": "间距",
        "radius": "圆角",
        "border": "边框",
        "shadow": "阴影",
        "pixel-diff": "像素残差",
    }
    return mapping.get(safe_text(property_name, ""), "综合问题")


def ordered_properties(items: list[dict[str, Any]]) -> list[str]:
    properties = {safe_text(item.get("property"), "") for item in items if safe_text(item.get("property"), "")}
    return sorted(properties, key=lambda name: PROPERTY_PRIORITY.get(name, 99))


def property_phrase(properties: list[str]) -> str:
    labels = [property_label_zh(prop) for prop in properties]
    if not labels:
        return "综合问题"
    if len(labels) <= 3:
        return "、".join(labels)
    return f"{'、'.join(labels[:3])}等"


def spotlight_target_name(members: list[dict[str, Any]]) -> str:
    names = [safe_text(item.get("target_name"), "") for item in members if safe_text(item.get("target_name"), "")]
    if names:
        return Counter(names).most_common(1)[0][0]
    title = safe_text(members[0].get("title_zh"), "")
    return title if title else "局部模块"


def summarize_issue_value(issue: dict[str, Any]) -> str:
    prop = safe_text(issue.get("property"), "")
    title = safe_text(issue.get("title_zh"), "")
    expected = safe_text(issue.get("expected"), "")
    actual = safe_text(issue.get("actual"), "")
    delta = safe_text(issue.get("delta"), "")
    if prop == "text":
        return f"文案“{expected}”变成“{actual}”"
    if prop == "color":
        return f"颜色 {expected} -> {actual}"
    if prop == "typography":
        return f"字重字号 {delta or actual}"
    if prop == "spacing" and "内边距" in title:
        return f"内边距 {delta or actual}"
    if prop == "spacing":
        return f"间距 {delta or actual}"
    if prop == "position":
        return f"位置 {delta or actual}"
    if prop == "size":
        return f"尺寸 {delta or actual}"
    if prop == "radius":
        return f"圆角 {delta or actual}"
    if prop == "pixel-diff":
        if "顶部筛选" in title:
            return "顶部筛选区域样式不一致"
        if "顶部说明文案" in title:
            return "顶部说明文案样式不一致"
        if "主按钮" in title or "按钮" in title:
            return "按钮区域视觉不一致"
        if "整行卡片" in title or "一整行" in title:
            return "这一行卡片样式不一致"
        if "内容卡片" in title:
            return "内容卡片视觉不一致"
        return "该区域仍有明显视觉差异"
    return f"{property_label_zh(prop)} {delta or actual}"


def overlap_ratio_against(box: dict[str, int], node: dict[str, Any]) -> float:
    node_box = bbox_from_node(node)
    node_area = max(1, node_box["width"] * node_box["height"])
    return overlap_area(box, node_box) / node_area


def hint_text_nodes_for_box(box: dict[str, int], hint_nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for node in hint_nodes:
        ratio = overlap_ratio_against(box, node)
        if ratio <= 0.18:
            continue
        entry = dict(node)
        entry["_overlap_ratio"] = ratio
        matches.append(entry)
    return sorted(
        matches,
        key=lambda item: (
            -float(item.get("_overlap_ratio", 0.0)),
            bbox_from_node(item)["y"],
            bbox_from_node(item)["x"],
        ),
    )


def compact_hint_label(text: str) -> str:
    cleaned = (
        safe_text(text, "")
        .replace("（", "(")
        .replace("）", ")")
        .replace("“", "")
        .replace("”", "")
        .replace("：", "")
        .replace("，", "")
        .replace("。", "")
    )
    if len(cleaned) > 10:
        return cleaned[:10]
    return cleaned


def pixel_issue_profile(box: dict[str, int], canvas_size: tuple[int, int], hint_nodes: list[dict[str, Any]]) -> dict[str, str]:
    canvas_width, canvas_height = canvas_size
    center_y = box["y"] + box["height"] / 2
    bottom = box["y"] + box["height"]
    wide = box["width"] >= canvas_width * 0.56
    medium_wide = box["width"] >= canvas_width * 0.34
    row_like = box["height"] <= max(72, int(round(canvas_height * 0.14)))
    near_top = box["y"] <= canvas_height * 0.28
    near_bottom = bottom >= canvas_height * 0.72
    large_panel = box["height"] >= canvas_height * 0.18 and box["width"] >= canvas_width * 0.24
    matched_hints = hint_text_nodes_for_box(box, hint_nodes)
    matched_texts = [safe_text(item.get("text"), "") for item in matched_hints]
    short_labels = list(dict.fromkeys(compact_hint_label(text) for text in matched_texts if 0 < len(compact_hint_label(text)) <= 10))

    if near_top and wide and row_like:
        long_hint = next((text for text in matched_texts if len(text) >= 12), "")
        if long_hint:
            return {
                "title": "顶部说明文案视觉不一致",
                "summary": f"顶部说明文案这一行与设计稿存在明显差异。",
                "cause": "截图复核显示顶部说明文案的字重、字宽、括号样式或横向留白没有完全贴合设计稿。",
                "fix": "优先复核顶部说明文案这一行的字重、字号、括号样式、横向留白和整体居中关系，不要拆成单个字修。",
                "acceptance": "顶部说明文案这一行的文字样式和留白与设计稿一致。",
                "target_name": "顶部说明文案",
            }
        return {
            "title": "顶部筛选区域视觉不一致",
            "summary": "顶部筛选文字、箭头或左右留白与设计稿存在明显差异。",
            "cause": "截图复核显示顶部筛选项的字体、字重、箭头图标或横向留白没有完全贴合设计稿。",
            "fix": "优先复核顶部筛选项的字重、字号、箭头图标、左右留白和整体居中关系，不要只看单个字。",
            "acceptance": "顶部筛选区域的文字、箭头和横向留白与设计稿一致。",
            "target_name": "顶部筛选区域",
        }
    if near_bottom and medium_wide and box["height"] >= max(56, int(round(canvas_height * 0.08))):
        button_name = next((text for text in matched_texts if text in {"完成", "重置"}), "")
        return {
            "title": f"{button_name or '底部主按钮'}按钮视觉不一致",
            "summary": f"{button_name or '底部主按钮'}按钮区域存在明显视觉差异。",
            "cause": "主按钮的宽高、圆角、填充颜色或文字居中关系没有完全对齐设计稿。",
            "fix": f"把{button_name or '主按钮'}作为整块组件复核宽高、圆角、填充和文字居中，不要拆成多个局部单独微调。",
            "acceptance": f"{button_name or '主按钮'}按钮的外形、填充和文字位置与设计稿一致。",
            "target_name": f"{button_name or '底部主按钮'}按钮",
        }
    if wide and row_like:
        if len(short_labels) >= 2:
            target_label = " / ".join(short_labels[:3])
            return {
                "title": f"{target_label}这一行样式不一致",
                "summary": f"{target_label}这一行的文字样式、居中或左右留白与设计稿不一致。",
                "cause": "这一行卡片的字重、字宽、文本容器宽度或横向节奏没有完全贴合设计稿。",
                "fix": f"把 {target_label} 这一行作为一组统一复核字重、字号、居中和左右留白，不要逐个卡片手调。",
                "acceptance": f"{target_label} 这一行的文字样式、居中和留白与设计稿一致。",
                "target_name": f"{target_label}这一行",
            }
        return {
            "title": "一整行卡片样式不一致",
            "summary": "这一整行卡片的文字样式、居中或左右留白与设计稿不一致。",
            "cause": "整行卡片的字重、字宽、文本容器宽度或横向节奏没有完全贴合设计稿。",
            "fix": "把这一整行卡片作为一组统一复核字重、字号、居中和左右留白，不要逐个卡片手调。",
            "acceptance": "整行卡片的文字样式、居中和留白与设计稿一致。",
            "target_name": "整行卡片区域",
        }
    if medium_wide and center_y >= canvas_height * 0.18 and center_y <= canvas_height * 0.72:
        short_hint = next((label for label in short_labels if label), "")
        if box["height"] <= 26:
            return {
                "title": f"{short_hint or '卡片标题'}样式不一致",
                "summary": f"{short_hint or '卡片标题'}的字重、字号或居中方式与设计稿不一致。",
                "cause": "标题的字重、字号、文字宽度或标题容器居中关系没有完全贴合设计稿。",
                "fix": "优先复核这张卡片标题的字重、字号、左右留白和居中关系，避免只修单个字的边缘。",
                "acceptance": f"{short_hint or '卡片标题'}的字重、字号和居中方式与设计稿一致。",
                "target_name": short_hint or "卡片标题",
            }
        return {
            "title": f"{short_hint or '卡片说明文案'}样式不一致",
            "summary": f"{short_hint or '卡片说明文案'}的换行、字距或留白与设计稿不一致。",
            "cause": "说明文案的文本宽度、行高、字距或上下留白没有完全贴合设计稿。",
            "fix": "把说明文案作为一整块复核文本宽度、换行、行高和上下留白，不要只修局部字边缘。",
            "acceptance": f"{short_hint or '卡片说明文案'}的换行、字距和留白与设计稿一致。",
            "target_name": short_hint or "卡片说明文案",
        }
    if large_panel and center_y >= canvas_height * 0.28 and center_y <= canvas_height * 0.72:
        return {
            "title": "内容卡片视觉不一致",
            "summary": "内容卡片区域仍有明显视觉差异。",
            "cause": "卡片内部的图片、标题、描述或留白节奏没有完全对齐设计稿。",
            "fix": "以整张内容卡片为单位复核图片裁切、标题位置、正文排版和卡片内边距。",
            "acceptance": "内容卡片的图片、文案排版和留白与设计稿一致。",
            "target_name": "内容卡片",
        }
    return {
        "title": "局部区域视觉不一致",
        "summary": "该区域存在明显视觉差异，当前仅凭截图还不能稳定拆分到单一属性。",
        "cause": "截图模式下只能确认这里有明显视觉差异，但还需要结构化快照进一步拆解到圆角、间距或字体属性。",
        "fix": "先按整块区域复核文案、字号、间距、圆角和颜色；如果要追到像素级原因，补充结构化实现快照后再审。",
        "acceptance": "该区域与设计稿在肉眼可见层面重新一致。",
        "target_name": "局部区域",
    }


def aggregate_issue_field(members: list[dict[str, Any]], field_name: str) -> str:
    values: list[str] = []
    for issue in members:
        prop = safe_text(issue.get("property"), "")
        label = "内边距" if prop == "spacing" and "内边距" in safe_text(issue.get("title_zh"), "") else property_label_zh(prop)
        value = safe_text(issue.get(field_name), "")
        if not value:
            continue
        entry = f"{label}：{value}"
        if entry not in values:
            values.append(entry)
    if not values:
        return "待确认"
    if len(values) <= 3:
        return "；".join(values)
    return f"{'；'.join(values[:3])}；等"


def aggregate_member_text(members: list[dict[str, Any]], field_name: str, fallback: str) -> str:
    values: list[str] = []
    for issue in members:
        value = safe_text(issue.get(field_name), "")
        if value and value not in values:
            values.append(value)
    if not values:
        return fallback
    if len(values) <= 3:
        return "；".join(values)
    return f"{'；'.join(values[:3])}；等"


def suggest_match_mode(properties: list[str], group_kind: str) -> tuple[str, str]:
    if properties == ["pixel-diff"] or group_kind == "pixel":
        return "exact", "像素"
    if group_kind == "spacing":
        return "layout", "布局"
    if any(prop in {"text", "icon", "typography", "color", "radius", "border", "shadow"} for prop in properties):
        return "strict", "严格"
    if any(prop in {"position", "size", "spacing"} for prop in properties):
        return "layout", "布局"
    return "strict", "严格"


def grouped_target_key(spotlight: dict[str, Any]) -> str:
    target_key = safe_text(spotlight.get("target_key"), "")
    for suffix in ("-title", "-sub", "-desc", "-description", "-icon", "-tag", "-badge", "-button", "-btn"):
        if target_key.endswith(suffix):
            return target_key[: -len(suffix)]
    return target_key


def base_target_name(name: str) -> str:
    text = safe_text(name, "")
    for suffix in ("标题", "描述", "文案", "副文案", "说明", "图标", "按钮", "标签"):
        if text.endswith(suffix) and len(text) > len(suffix):
            return text[: -len(suffix)]
    return text


def grouped_target_name(members: list[dict[str, Any]], group_key: str) -> str:
    base_names = [
        base_target_name(safe_text(item.get("target_name"), ""))
        for item in members
        if base_target_name(safe_text(item.get("target_name"), ""))
    ]
    if base_names:
        name = Counter(base_names).most_common(1)[0][0]
        if "card" in group_key.lower() and not name.endswith("卡片"):
            return f"{name}卡片"
        return name
    return spotlight_target_name(members)


def merge_related_node_spotlights(spotlights: list[dict[str, Any]]) -> list[dict[str, Any]]:
    passthrough: list[dict[str, Any]] = []
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for spotlight in spotlights:
        if safe_text(spotlight.get("group_kind"), "") != "node":
            passthrough.append(spotlight)
            continue
        group_key = grouped_target_key(spotlight)
        if group_key:
            buckets[group_key].append(spotlight)
        else:
            passthrough.append(spotlight)

    merged: list[dict[str, Any]] = []
    for group_key, members in buckets.items():
        members = sorted(
            members,
            key=lambda item: (
                bbox_from_node(item)["y"],
                bbox_from_node(item)["x"],
                SEVERITY_ORDER.get(safe_text(item.get("severity"), "P2"), 99),
            ),
        )
        if len(members) == 1:
            passthrough.append(members[0])
            continue
        lead = members[0]
        issue_ids = [issue_id for item in members for issue_id in item.get("issue_ids", [])]
        properties = ordered_properties(
            [{"property": prop} for item in members for prop in (item.get("properties") or [item.get("property")])]
        )
        target_name = grouped_target_name(members, group_key)
        title, _ = build_spotlight_title_summary(members, "node", properties, target_name)
        human_bundle = node_cluster_human_bundle(members, target_name, properties)
        merged.append(
            {
                **lead,
                "bbox": union_bbox([bbox_from_node(item) for item in members]),
                "issue_ids": issue_ids,
                "raw_issue_count": sum(int(item.get("raw_issue_count", 1)) for item in members),
                "properties": properties,
                "property": properties[0] if len(properties) == 1 else "",
                "target_key": group_key,
                "target_name": target_name,
                "title_zh": title,
                "summary_zh": human_bundle["summary_zh"],
                "reference_note_zh": human_bundle["reference_note_zh"],
                "design_baseline_zh": human_bundle["design_baseline_zh"],
                "actual_state_zh": human_bundle["actual_state_zh"],
                "suspected_cause_zh": aggregate_member_text(members, "suspected_cause_zh", safe_text(lead.get("suspected_cause_zh"), "")),
                "fix_suggestion_zh": human_bundle["fix_suggestion_zh"],
                "acceptance_criteria_zh": human_bundle["acceptance_criteria_zh"],
                "match_mode": "strict" if any(prop in {"text", "icon", "typography", "color", "radius", "border", "shadow"} for prop in properties) else "layout",
                "match_mode_zh": "严格" if any(prop in {"text", "icon", "typography", "color", "radius", "border", "shadow"} for prop in properties) else "布局",
            }
        )
    return passthrough + merged


def is_ocr_spotlight(item: dict[str, Any]) -> bool:
    return safe_text(item.get("target_key"), "").startswith("ocr-line-")


def ocr_canvas_size(spotlights: list[dict[str, Any]]) -> tuple[int, int]:
    if not spotlights:
        return 0, 0
    right = max(bbox_from_node(item)["x"] + bbox_from_node(item)["width"] for item in spotlights)
    bottom = max(bbox_from_node(item)["y"] + bbox_from_node(item)["height"] for item in spotlights)
    return right, bottom


def clean_ocr_card_label(text: str) -> str:
    value = safe_text(text, "").replace("（", "(").replace("）", ")").strip()
    for token in ("分钟", "小时"):
        if token in value:
            value = value.split(token, 1)[0]
            break
    for number in ("20", "15", "10", "5"):
        value = value.replace(number, "")
    return value.strip("：:，, ") or safe_text(text, "")


def ocr_cluster_signature(cluster: list[dict[str, Any]]) -> tuple[str, str]:
    ordered = sorted(cluster, key=lambda item: (bbox_from_node(item)["y"], bbox_from_node(item)["x"]))
    label = clean_ocr_card_label(safe_text(ordered[0].get("target_name"), safe_text(ordered[0].get("title_zh"), "")))
    if not label:
        label = "卡片"
    if label in {"完成", "重置"}:
        return label, f"{label}按钮"
    if "方式" in label or "广场" in label:
        return label, "顶部说明文案"
    return label, f"{label}卡片" if not label.endswith("卡片") else label


def is_candidate_ocr_card(box: dict[str, int], canvas_width: int, canvas_height: int) -> bool:
    if box["width"] >= canvas_width * 0.55:
        return False
    if box["y"] + box["height"] >= canvas_height * 0.76:
        return False
    return True


def same_ocr_card_lane(box_a: dict[str, int], box_b: dict[str, int], canvas_width: int) -> bool:
    center_a = box_a["x"] + box_a["width"] / 2
    center_b = box_b["x"] + box_b["width"] / 2
    center_delta = abs(center_a - center_b)
    overlap = max(0, min(box_a["x"] + box_a["width"], box_b["x"] + box_b["width"]) - max(box_a["x"], box_b["x"]))
    overlap_ratio = overlap / max(1, min(box_a["width"], box_b["width"]))
    vertical_gap = box_b["y"] - (box_a["y"] + box_a["height"])
    max_vertical_gap = max(14, int(round(max(box_a["height"], box_b["height"]) * 1.25)))
    return (
        center_delta <= max(box_a["width"], box_b["width"], canvas_width * 0.16)
        and -6 <= vertical_gap <= max_vertical_gap
        and overlap_ratio >= 0.18
    )


def merge_ocr_card_spotlights(spotlights: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ocr_nodes = [item for item in spotlights if safe_text(item.get("group_kind"), "") == "node" and is_ocr_spotlight(item)]
    passthrough = [item for item in spotlights if item not in ocr_nodes]
    if len(ocr_nodes) < 2:
        return spotlights

    canvas_width, canvas_height = ocr_canvas_size(ocr_nodes)
    pending = sorted(
        ocr_nodes,
        key=lambda item: (
            bbox_from_node(item)["y"],
            bbox_from_node(item)["x"],
            SEVERITY_ORDER.get(safe_text(item.get("severity"), "P2"), 99),
        ),
    )
    merged: list[dict[str, Any]] = []
    while pending:
        lead = pending.pop(0)
        lead_box = bbox_from_node(lead)
        if not is_candidate_ocr_card(lead_box, canvas_width, canvas_height):
            merged.append(lead)
            continue
        cluster = [lead]
        remainder: list[dict[str, Any]] = []
        for candidate in pending:
            candidate_box = bbox_from_node(candidate)
            if is_candidate_ocr_card(candidate_box, canvas_width, canvas_height) and same_ocr_card_lane(lead_box, candidate_box, canvas_width):
                cluster.append(candidate)
            else:
                remainder.append(candidate)
        pending = remainder
        if len(cluster) == 1:
            merged.append(cluster[0])
            continue

        cluster = sorted(cluster, key=lambda item: (bbox_from_node(item)["y"], bbox_from_node(item)["x"]))
        lead = cluster[0]
        issue_ids = [issue_id for item in cluster for issue_id in item.get("issue_ids", [])]
        properties = ordered_properties(
            [{"property": prop} for item in cluster for prop in (item.get("properties") or [item.get("property")])]
        )
        short_label, target_name = ocr_cluster_signature(cluster)
        reference_values = list(
            dict.fromkeys(
                safe_text(member.get("reference_note_zh"), safe_text(member.get("summary_zh"), ""))
                for member in cluster
                if safe_text(member.get("reference_note_zh"), safe_text(member.get("summary_zh"), ""))
            )
        )
        reference_note = "；".join(reference_values[:3]) + ("；等" if len(reference_values) > 3 else "")
        match_mode, match_mode_zh = suggest_match_mode(properties, "node")
        merged.append(
            {
                **lead,
                "bbox": union_bbox([bbox_from_node(item) for item in cluster]),
                "issue_ids": issue_ids,
                "raw_issue_count": sum(int(item.get("raw_issue_count", 1)) for item in cluster),
                "properties": properties,
                "property": properties[0] if len(properties) == 1 else "",
                "target_key": f"ocr-card:{safe_text(lead.get('target_key'), '')}",
                "target_name": target_name,
                "title_zh": f"{target_name}存在多项偏差",
                "summary_zh": f"{target_name}的标题、说明文案或排版样式与设计稿不一致，共 {len(issue_ids)} 项，建议按整张卡片一次修正。",
                "reference_note_zh": reference_note,
                "design_baseline_zh": aggregate_member_text(cluster, 'design_baseline_zh', safe_text(lead.get('design_baseline_zh'), '')),
                "actual_state_zh": aggregate_member_text(cluster, 'actual_state_zh', safe_text(lead.get('actual_state_zh'), '')),
                "suspected_cause_zh": "OCR 复核显示同一卡片内部同时存在文案、字号字重、颜色或位置偏差，建议不要拆成单行分别手修。",
                "fix_suggestion_zh": f"以{short_label}这一张卡片为单位，统一回调标题、说明文案、字号字重、颜色、位置和卡片留白。",
                "acceptance_criteria_zh": f"{target_name}的标题、说明文案、字号字重、颜色和位置与设计稿一致。",
                "match_mode": match_mode,
                "match_mode_zh": match_mode_zh,
            }
        )
    return passthrough + merged


def normalize_ocr_single_spotlights(spotlights: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ocr_nodes = [item for item in spotlights if is_ocr_spotlight(item)]
    if not ocr_nodes:
        return spotlights
    canvas_width, canvas_height = ocr_canvas_size(ocr_nodes)
    normalized: list[dict[str, Any]] = []
    for spotlight in spotlights:
        if not is_ocr_spotlight(spotlight):
            normalized.append(spotlight)
            continue
        box = bbox_from_node(spotlight)
        updated = dict(spotlight)
        target_name = safe_text(spotlight.get("target_name"), "")
        properties = spotlight.get("properties") or [spotlight.get("property")]
        properties = [safe_text(prop, "") for prop in properties if safe_text(prop, "")]
        if box["y"] <= canvas_height * 0.35 and box["width"] >= canvas_width * 0.5:
            updated["target_name"] = "顶部说明文案"
            updated["title_zh"] = "顶部说明文案存在多项偏差"
            updated["summary_zh"] = "顶部说明文案的文字样式、横向留白或整体位置与设计稿不一致。"
            updated["fix_suggestion_zh"] = "把顶部说明文案作为整行统一回调字重、字号、括号样式、横向留白和整体位置。"
        elif box["y"] <= canvas_height * 0.1 and box["width"] <= canvas_width * 0.28 and "text" not in properties:
            updated["target_name"] = "页面标题"
            updated["title_zh"] = "页面标题样式不一致"
            updated["summary_zh"] = "页面标题的字号、字重、颜色或位置与设计稿存在差异。"
            updated["fix_suggestion_zh"] = "按设计稿回调页面标题的字号、字重、颜色和顶部留白。"
        elif box["y"] + box["height"] >= canvas_height * 0.72 and target_name in {"完成", "重置"}:
            updated["target_name"] = f"{target_name}按钮"
            updated["title_zh"] = f"{target_name}按钮存在多项偏差"
            updated["summary_zh"] = f"{target_name}按钮的文字样式、填充颜色、宽高或居中关系与设计稿不一致。"
            updated["fix_suggestion_zh"] = f"把{target_name}按钮作为整块组件统一回调文案、字号字重、颜色、尺寸和居中关系。"
        normalized.append(updated)
    return normalized


def merge_button_group_spotlights(spotlights: list[dict[str, Any]]) -> list[dict[str, Any]]:
    button_items = [
        item
        for item in spotlights
        if safe_text(item.get("title_zh"), "").endswith("按钮存在多项偏差")
    ]
    passthrough = [item for item in spotlights if item not in button_items]
    if len(button_items) < 2:
        return spotlights
    button_items = sorted(button_items, key=lambda item: (bbox_from_node(item)["y"], bbox_from_node(item)["x"]))
    lead = button_items[0]
    issue_ids = [issue_id for item in button_items for issue_id in item.get("issue_ids", [])]
    properties = ordered_properties(
        [{"property": prop} for item in button_items for prop in (item.get("properties") or [item.get("property")])]
    )
    reference_values = list(
        dict.fromkeys(
            safe_text(item.get("reference_note_zh"), safe_text(item.get("summary_zh"), ""))
            for item in button_items
            if safe_text(item.get("reference_note_zh"), safe_text(item.get("summary_zh"), ""))
        )
    )
    match_mode, match_mode_zh = suggest_match_mode(properties, "node")
    passthrough.append(
        {
            **lead,
            "bbox": union_bbox([bbox_from_node(item) for item in button_items]),
            "issue_ids": issue_ids,
            "raw_issue_count": sum(int(item.get("raw_issue_count", 1)) for item in button_items),
            "properties": properties,
            "property": properties[0] if len(properties) == 1 else "",
            "target_key": "ocr-button-group",
            "target_name": "底部按钮组",
            "title_zh": "底部按钮组存在多项偏差",
            "summary_zh": "底部按钮组的文案、字号字重、颜色、宽高或整体位置与设计稿不一致。",
            "reference_note_zh": "；".join(reference_values[:3]) + ("；等" if len(reference_values) > 3 else ""),
            "design_baseline_zh": "底部按钮组的文案、字号字重、颜色、宽高和整体位置应与设计稿一致。",
            "actual_state_zh": "当前底部按钮组仍存在文案、样式或整体位置偏差。",
            "suspected_cause_zh": "底部按钮组的组件映射、文案回填或整体布局约束未按设计稿同步。",
            "fix_suggestion_zh": "把底部按钮组作为一整块统一回调文案、字号字重、颜色、宽高和整体位置，不要分成两个按钮各自手修。",
            "acceptance_criteria_zh": "底部按钮组的文案、字号字重、颜色、宽高和整体位置与设计稿一致。",
            "match_mode": match_mode,
            "match_mode_zh": match_mode_zh,
        }
    )
    return passthrough


def build_spotlight_title_summary(
    members: list[dict[str, Any]],
    group_kind: str,
    properties: list[str],
    target_name: str,
) -> tuple[str, str]:
    lead = members[0]
    if group_kind == "spacing":
        return (
            "同组间距不一致",
            f"同一组元素共有 {len(members)} 处间距或内边距异常，建议整体按设计稿回调，不要逐个手修。",
        )
    if group_kind == "pixel":
        return lead["title_zh"], lead["summary_zh"]
    if group_kind == "node" and len(properties) > 1:
        return (
            f"{target_name}存在多项偏差",
            f"{target_name}同时出现{property_phrase(properties)}问题，共 {len(members)} 项，建议按同一节点一次修正。",
        )
    if group_kind == "node" and properties:
        single_title = {
            "text": "文案不一致",
            "icon": "图标不一致",
            "color": "颜色偏差",
            "typography": "字重字号偏差",
            "position": "位置偏移",
            "size": "尺寸偏差",
            "spacing": "间距偏差",
            "radius": "圆角偏差",
            "border": "边框偏差",
            "shadow": "阴影偏差",
            "pixel-diff": "局部像素残差",
        }.get(properties[0], "存在偏差")
        return f"{target_name}{single_title}", lead["summary_zh"]
    return lead["title_zh"], lead["summary_zh"]


def node_cluster_human_bundle(
    members: list[dict[str, Any]],
    target_name: str,
    properties: list[str],
) -> dict[str, str]:
    text_issues = [item for item in members if safe_text(item.get("property"), "") == "text"]
    typo_issues = [item for item in members if safe_text(item.get("property"), "") == "typography"]
    color_issues = [item for item in members if safe_text(item.get("property"), "") == "color"]
    geometry_issues = [
        item for item in members if safe_text(item.get("property"), "") in {"position", "size", "spacing"}
    ]

    if target_name == "顶部说明文案":
        return {
            "summary_zh": "顶部说明文案的文字样式、横向留白和整体位置与设计稿不一致。",
            "reference_note_zh": "顶部说明文案整体偏移，字色、行高和横向留白都没有贴齐设计",
            "design_baseline_zh": "顶部说明文案的字色、行高、横向留白和整体位置应与设计稿一致。",
            "actual_state_zh": "当前顶部说明文案的字色、行高或整体位置仍未贴齐设计稿。",
            "fix_suggestion_zh": "把顶部说明文案作为一整行统一回调字色、行高、横向留白和整体位置，不要拆成单字微调。",
            "acceptance_criteria_zh": "顶部说明文案的字色、行高、横向留白和位置与设计稿一致。",
        }

    if target_name == "底部按钮组":
        return {
            "summary_zh": "底部按钮组的文字样式、颜色、宽高和纵向位置与设计稿不一致。",
            "reference_note_zh": "重置和完成按钮的字号字重、颜色、宽高与纵向位置不一致",
            "design_baseline_zh": "重置和完成按钮的文字样式、颜色、宽高和整体位置应与设计稿一致。",
            "actual_state_zh": "当前重置和完成按钮仍存在文字样式、颜色、宽高或纵向位置偏差。",
            "fix_suggestion_zh": "把底部按钮组作为一整块统一回调字号字重、颜色、宽高和纵向位置，不要拆成两个按钮分别手修。",
            "acceptance_criteria_zh": "重置和完成按钮的文字样式、颜色、宽高和整体位置与设计稿一致。",
        }

    text_note = ""
    if len(text_issues) >= 2:
        first = text_issues[0]
        second = text_issues[1]
        text_note = (
            f"“{safe_text(first.get('expected'))}”被改成“{safe_text(first.get('actual'))}”，"
            f"“{safe_text(second.get('expected'))}”也没有按设计落地"
        )
    elif text_issues:
        issue = text_issues[0]
        text_note = f"“{safe_text(issue.get('expected'))}”被改成“{safe_text(issue.get('actual'))}”"

    style_bits: list[str] = []
    if typo_issues:
        style_bits.append("字号字重")
    if color_issues:
        style_bits.append("颜色")
    if geometry_issues:
        style_bits.append("文字块位置")
    style_note = "、".join(style_bits)

    if text_note and style_note:
        reference_note = f"{text_note}，同时{style_note}也没有贴齐设计"
        summary = f"{target_name}存在文案错误，并伴随{style_note}偏差。"
    elif text_note:
        reference_note = text_note
        summary = f"{target_name}的文案与设计稿不一致。"
    elif style_note:
        reference_note = f"{target_name}的{style_note}与设计稿不一致"
        summary = f"{target_name}存在{style_note}偏差。"
    else:
        reference_note = f"{target_name}存在多项偏差"
        summary = f"{target_name}的样式与设计稿不一致。"

    return {
        "summary_zh": summary,
        "reference_note_zh": reference_note,
        "design_baseline_zh": f"{target_name}的标题、说明文案、字号字重、颜色和文字块位置应与设计稿一致。",
        "actual_state_zh": f"当前{target_name}仍存在文案、样式或文字块位置偏差。",
        "fix_suggestion_zh": f"把{target_name}作为整张卡片统一回调文案、字号字重、颜色和文字块位置，不要拆成标题和说明分别手修。",
        "acceptance_criteria_zh": f"{target_name}的文案、字号字重、颜色和文字块位置与设计稿一致。",
    }


def spotlight_business_rank(item: dict[str, Any]) -> int:
    group_kind = safe_text(item.get("group_kind"), "node")
    properties = item.get("properties") or [item.get("property")]
    properties = [safe_text(prop, "") for prop in properties if safe_text(prop, "")]
    if group_kind == "pixel" or properties == ["pixel-diff"]:
        return 5
    if any(prop in {"text", "icon"} for prop in properties):
        return 0
    if any(prop in {"typography", "color", "border", "shadow", "radius"} for prop in properties):
        return 1
    if any(prop in {"position", "size"} for prop in properties):
        return 2
    if any(prop == "spacing" for prop in properties):
        return 3
    return 4


def same_row_band(box_a: dict[str, int], box_b: dict[str, int]) -> bool:
    center_a = box_a["y"] + box_a["height"] / 2
    center_b = box_b["y"] + box_b["height"] / 2
    tolerance = max(box_a["height"], box_b["height"], 80)
    return abs(center_a - center_b) <= tolerance


def merge_spacing_spotlights(spotlights: list[dict[str, Any]]) -> list[dict[str, Any]]:
    passthrough: list[dict[str, Any]] = []
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for spotlight in spotlights:
        properties = spotlight.get("properties") or [spotlight.get("property")]
        properties = [safe_text(prop, "") for prop in properties if safe_text(prop, "")]
        if safe_text(spotlight.get("group_kind"), "") == "spacing" and properties == ["spacing"]:
            key = (
                safe_text(spotlight.get("severity"), "P1"),
                safe_text(spotlight.get("title_zh"), ""),
            )
            buckets[key].append(spotlight)
        else:
            passthrough.append(spotlight)

    merged: list[dict[str, Any]] = []
    for bucket in buckets.values():
        pending = sorted(
            bucket,
            key=lambda item: (
                bbox_from_node(item)["y"],
                bbox_from_node(item)["x"],
                safe_text(item.get("target_name"), ""),
            ),
        )
        while pending:
            lead = pending.pop(0)
            cluster = [lead]
            lead_box = bbox_from_node(lead)
            remainder: list[dict[str, Any]] = []
            for candidate in pending:
                candidate_box = bbox_from_node(candidate)
                if same_row_band(lead_box, candidate_box):
                    cluster.append(candidate)
                    lead_box = union_bbox([lead_box, candidate_box])
                else:
                    remainder.append(candidate)
            pending = remainder
            if len(cluster) == 1:
                merged.append(cluster[0])
                continue

            target_names = list(
                dict.fromkeys(safe_text(item.get("target_name"), "") for item in cluster if safe_text(item.get("target_name"), ""))
            )
            target_label = "、".join(target_names[:3])
            if len(target_names) > 3:
                target_label = f"{target_label}等"
            issue_ids = [issue_id for item in cluster for issue_id in item.get("issue_ids", [])]
            raw_issue_count = sum(int(item.get("raw_issue_count", 1)) for item in cluster)
            note_values = list(
                dict.fromkeys(safe_text(item.get("reference_note_zh"), "") for item in cluster if safe_text(item.get("reference_note_zh"), ""))
            )
            summary = f"{target_label} 这组区域共 {len(cluster)} 处存在同类间距或留白偏差，建议按同一节奏整体回调。"
            merged.append(
                {
                    **lead,
                    "bbox": union_bbox([bbox_from_node(item) for item in cluster]),
                    "issue_ids": issue_ids,
                    "raw_issue_count": raw_issue_count,
                    "target_name": target_label or safe_text(lead.get("target_name"), ""),
                    "summary_zh": summary,
                    "reference_note_zh": "；".join(note_values[:3]) if note_values else summary,
                    "fix_suggestion_zh": "不要逐个手修，按同一组卡片或同一排元素统一回调 gap、padding 和内容留白。",
                    "match_mode": "layout",
                    "match_mode_zh": "布局",
                    "highlight_style": "context",
                }
            )

    return passthrough + merged


def filter_low_signal_spotlights(spotlights: list[dict[str, Any]], limit: int, focused: bool = False) -> list[dict[str, Any]]:
    minor_headers = [item for item in spotlights if safe_text(item.get("target_name"), "") == "页面标题"]
    if minor_headers:
        important = [item for item in spotlights if item not in minor_headers]
        if len(important) >= max(1, limit - 1):
            spotlights = important
    non_pixel = [
        item
        for item in spotlights
        if "pixel-diff" not in (item.get("properties") or [item.get("property")])
    ]
    pixel = [
        item
        for item in spotlights
        if "pixel-diff" in (item.get("properties") or [item.get("property")])
    ]
    if focused and non_pixel:
        return non_pixel[:limit]
    if not non_pixel and pixel:
        actionable_pixel = [item for item in pixel if safe_text(item.get("title_zh"), "") != "局部区域视觉不一致"]
        generic_pixel = [item for item in pixel if item not in actionable_pixel]
        if actionable_pixel:
            if len(actionable_pixel) >= limit:
                return actionable_pixel[:limit]
            if len(actionable_pixel) >= 2:
                return actionable_pixel[:limit]
            return (actionable_pixel + generic_pixel[: max(0, limit - len(actionable_pixel))])[:limit]
    if len(non_pixel) >= 4:
        return non_pixel[:limit]
    primary_non_pixel = [item for item in non_pixel if safe_text(item.get("severity"), "P2") in {"P0", "P1"}]
    if len(primary_non_pixel) >= 2 and pixel:
        return (non_pixel + pixel[:1])[:limit]
    return (non_pixel + pixel)[:limit]


def keep_teammate_facing_spotlights(spotlights: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if limit <= 0:
        return []
    if len(spotlights) <= limit:
        return spotlights
    primary = [item for item in spotlights if safe_text(item.get("severity"), "P2") in {"P0", "P1"}]
    if len(primary) >= limit:
        return primary[:limit]
    context_layout = [
        item
        for item in spotlights
        if safe_text(item.get("highlight_style"), "") == "context" and item not in primary
    ]
    preferred = primary + context_layout
    if len(preferred) >= limit:
        return preferred[:limit]
    fallback = [item for item in spotlights if item not in preferred]
    return (preferred + fallback)[:limit]


def build_spotlights(issues: list[dict[str, Any]], limit: int, focused: bool = False) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for issue in issues:
        groups[safe_text(issue.get("group_key"), issue["id"])].append(issue)

    spotlights: list[dict[str, Any]] = []
    for group_key, members in groups.items():
        members = sorted(
            members,
            key=lambda item: (
                bbox_from_node(item)["y"],
                bbox_from_node(item)["x"],
                PROPERTY_PRIORITY.get(item["property"], 99),
                item["id"],
            ),
        )
        lead = members[0]
        bbox = union_bbox([issue["bbox"] for issue in members])
        severity = sorted(members, key=lambda item: SEVERITY_ORDER.get(item["severity"], 99))[0]["severity"]
        properties = ordered_properties(members)
        group_kind = safe_text(lead.get("group_kind"), "node")
        target_name = spotlight_target_name(members)
        title, summary = build_spotlight_title_summary(members, group_kind, properties, target_name)
        match_mode, match_mode_zh = suggest_match_mode(properties, group_kind)
        reference_note = "；".join(
            list(dict.fromkeys(summarize_issue_value(member) for member in members if summarize_issue_value(member)))
        )
        if len(reference_note) > 150:
            reference_note = f"{'；'.join(reference_note.split('；')[:3])}；等"
        spotlights.append(
            {
                "id": "",
                "severity": severity,
                "property": properties[0] if len(properties) == 1 else "",
                "properties": properties,
                "title_zh": title,
                "summary_zh": summary,
                "design_baseline_zh": aggregate_issue_field(members, "design_baseline_zh"),
                "actual_state_zh": aggregate_issue_field(members, "actual_state_zh"),
                "suspected_cause_zh": aggregate_member_text(members, "suspected_cause_zh", lead["suspected_cause_zh"]),
                "fix_suggestion_zh": aggregate_member_text(members, "fix_suggestion_zh", lead["fix_suggestion_zh"]),
                "acceptance_criteria_zh": aggregate_member_text(members, "acceptance_criteria_zh", lead["acceptance_criteria_zh"]),
                "reference_note_zh": reference_note or summary,
                "issue_ids": [issue["id"] for issue in members],
                "bbox": bbox,
                "group_key": group_key,
                "group_kind": group_kind,
                "target_key": safe_text(lead.get("target_key"), ""),
                "target_name": target_name,
                "raw_issue_count": len(members),
                "match_mode": match_mode,
                "match_mode_zh": match_mode_zh,
            }
        )

    spotlights = merge_related_node_spotlights(spotlights)
    spotlights = merge_ocr_card_spotlights(spotlights)
    spotlights = normalize_ocr_single_spotlights(spotlights)
    spotlights = merge_button_group_spotlights(spotlights)
    spotlights = merge_spacing_spotlights(spotlights)
    spotlights.sort(
        key=lambda item: (
            SEVERITY_ORDER.get(item["severity"], 99),
            spotlight_business_rank(item),
            bbox_from_node(item)["y"],
            bbox_from_node(item)["x"],
            item["title_zh"],
        )
    )
    spotlights = filter_low_signal_spotlights(spotlights, max(0, limit if limit else len(spotlights)), focused=focused)
    spotlights = keep_teammate_facing_spotlights(spotlights, max(0, limit if limit else len(spotlights)))
    for index, spotlight in enumerate(spotlights, start=1):
        spotlight["id"] = f"SPOT-{index:03d}"
        spotlight["fix_order"] = index
    return spotlights


def summarize_fix_scope(spotlights: list[dict[str, Any]]) -> str:
    if not spotlights:
        return "待确认"
    properties_by_spotlight: list[list[str]] = []
    property_names: list[str] = []
    for spotlight in spotlights:
        properties = spotlight.get("properties") or [spotlight.get("property")]
        cleaned_properties = [safe_text(prop, "") for prop in properties if safe_text(prop, "")]
        properties_by_spotlight.append(cleaned_properties)
        for prop in properties:
            label = property_label_zh(prop)
            if label not in property_names:
                property_names.append(label)
    if properties_by_spotlight and all(props == ["pixel-diff"] for props in properties_by_spotlight):
        target_names: list[str] = []
        for spotlight in spotlights:
            target_name = safe_text(spotlight.get("target_name"), "")
            if target_name and target_name not in target_names:
                target_names.append(target_name)
        if target_names:
            return f"优先处理这些区域：{'、'.join(target_names)}。"
    return f"优先处理这些类型的问题：{'、'.join(property_names)}。"


def audit_summary(
    issues: list[dict[str, Any]],
    spotlights: list[dict[str, Any]],
    used_snapshots: bool,
) -> dict[str, Any]:
    p0_count = sum(1 for issue in issues if issue["severity"] == "P0")
    p1_count = sum(1 for issue in issues if issue["severity"] == "P1")
    p2_count = sum(1 for issue in issues if issue["severity"] == "P2")
    method = (
        "比对方式：优先读取结构化设计节点、样式 token 和实现节点，再做自动对齐与像素残差复核。"
        if used_snapshots
        else "比对方式：当前仅基于截图自动对齐和像素残差复核，结构化精度有限。"
    )
    return {
        "status": "DONE_WITH_CONCERNS" if issues else "PASS",
        "issue_total": len(issues),
        "p0_count": p0_count,
        "p1_count": p1_count,
        "p2_count": p2_count,
        "conclusion_zh": (
            f"本次审核运行了确定性的结构化比对与像素复核流程，共识别 {len(issues)} 个问题。"
            if used_snapshots
            else f"本次审核运行了截图自动对齐与像素复核流程，共识别 {len(issues)} 个问题。"
        ),
        "compare_method_zh": method,
        "fix_scope_zh": summarize_fix_scope(spotlights),
        "acceptance_goal_zh": "让文案、位置、尺寸、间距、圆角和颜色都回到设计基线，并清掉高优先级可见偏差。",
        "ignore_reason_zh": "当前忽略区域只用于排除系统或平台 chrome，不参与业务模块验收。",
    }


def build_report(
    args: argparse.Namespace,
    design_path: Path,
    actual_path: Path,
    aligned_design_path: Path,
    aligned_actual_path: Path,
    issues: list[dict[str, Any]],
    spotlights: list[dict[str, Any]],
    ignore_regions: list[dict[str, Any]],
    warnings: list[str],
    alignment_method: str,
    used_snapshots: bool,
) -> dict[str, Any]:
    summary = audit_summary(issues, spotlights, used_snapshots)
    return {
        "summary": summary,
        "sources": {
            "design_source": str(design_path),
            "actual_source": str(actual_path),
            "platform": args.platform,
            "figma_node_id": args.figma_node_id,
            "page_name": args.page_name or design_path.stem,
            "focus_key": safe_text(args.focus_key, ""),
            "dpr": "auto",
            "alignment_method": alignment_method,
            "annotation_source": safe_text(args.annotation_source, ""),
            "aligned_design": str(aligned_design_path),
            "aligned_actual": str(aligned_actual_path),
        },
        "ignore_regions": ignore_regions,
        "issues": issues,
        "spotlights": spotlights,
        "warnings": warnings,
    }


def main() -> None:
    args = parse_args()
    design_path = Path(args.design).resolve()
    actual_path = Path(args.actual).resolve()
    output_root = Path(args.output_dir).resolve()
    internal_dir = output_root / "internal"
    deliverables_dir = output_root / "deliverables"
    internal_dir.mkdir(parents=True, exist_ok=True)
    deliverables_dir.mkdir(parents=True, exist_ok=True)

    design_image = Image.open(design_path).convert("RGBA")
    actual_image = Image.open(actual_path).convert("RGBA")

    warnings: list[str] = []
    design_nodes: list[dict[str, Any]] = []
    actual_nodes: list[dict[str, Any]] = []
    hint_nodes: list[dict[str, Any]] = []
    used_snapshots = False
    focus_meta: dict[str, str] | None = None

    if args.design_snapshot and Path(args.design_snapshot).exists():
        design_snapshot = load_json(Path(args.design_snapshot).resolve())
        design_nodes, _ = normalize_snapshot(design_snapshot)
        used_snapshots = used_snapshots or bool(design_nodes)
    if args.actual_snapshot and Path(args.actual_snapshot).exists():
        actual_snapshot = load_json(Path(args.actual_snapshot).resolve())
        actual_nodes, _ = normalize_snapshot(actual_snapshot)
        used_snapshots = used_snapshots or bool(actual_nodes)
    if args.design_hint_snapshot and Path(args.design_hint_snapshot).exists():
        hint_nodes.extend(snapshot_text_nodes(load_json(Path(args.design_hint_snapshot).resolve())))
    if args.actual_hint_snapshot and Path(args.actual_hint_snapshot).exists():
        hint_nodes.extend(snapshot_text_nodes(load_json(Path(args.actual_hint_snapshot).resolve())))

    if args.focus_key and design_nodes:
        scoped_design_nodes, focus_meta = scoped_nodes_by_focus(design_nodes, args.focus_key)
        if focus_meta:
            design_nodes = scoped_design_nodes
            allowed_keys = {node["key"] for node in design_nodes}
            if actual_nodes:
                actual_nodes = [node for node in actual_nodes if node["key"] in allowed_keys]
            warnings.append(f"当前按焦点模块 `{focus_meta['focus_name']}` 进行局部审计。")
            if not args.page_name:
                args.page_name = focus_meta["focus_name"]
            args.focus_key = focus_meta["focus_key"]
        else:
            warnings.append(f"未在结构化设计快照中找到焦点模块 `{args.focus_key}`，本次仍按全页范围审计。")

    pairs = matched_pairs(design_nodes, actual_nodes) if design_nodes and actual_nodes else []
    ocr_snapshot_mode = bool(design_nodes and actual_nodes and all(is_ocr_snapshot_node(node) for node in design_nodes + actual_nodes))
    if design_nodes and actual_nodes and not pairs:
        warnings.append("结构化快照存在，但没有通过 data_ui 或节点 key 建立映射，本次退回截图比对。")

    if pairs:
        scale_x, scale_y, offset_x, offset_y = estimate_alignment_from_pairs(pairs)
        alignment_method = "structured-mapping + translation"
    else:
        scale_x = 1.0
        scale_y = 1.0
        offset_x, offset_y = estimate_alignment_from_images(design_image, actual_image, search_radius=args.search_radius)
        # Determine alignment method name based on width match
        width_ratio = design_image.size[0] / max(actual_image.size[0], 1)
        if 0.95 <= width_ratio <= 1.05:
            alignment_method = "maximum-content-match-vertical"
        else:
            alignment_method = "image-translation-search"
        warnings.append("当前未提供可用的结构化双侧快照，圆角、间距、字号与颜色精度会弱于结构化模式。")

    aligned_actual = apply_alignment(actual_image, design_image.size, scale_x, scale_y, offset_x, offset_y)
    aligned_design = design_image.copy()

    crop_box = {"x": 0, "y": 0, "width": design_image.size[0], "height": design_image.size[1]}
    if design_nodes:
        crop_box = expand_bbox(union_bbox([node["bbox"] for node in design_nodes]), args.crop_padding, design_image.size[0], design_image.size[1])
        aligned_design = crop_image(aligned_design, crop_box)
        aligned_actual = crop_image(aligned_actual, crop_box)

    projected_design_nodes: list[dict[str, Any]] = []
    for dnode in design_nodes:
        projected_design = dict(dnode)
        projected_design["bbox"] = shift_bbox(dnode["bbox"], -crop_box["x"], -crop_box["y"])
        projected_design_nodes.append(projected_design)

    projected_actual_nodes: list[dict[str, Any]] = []
    for anode in actual_nodes:
        projected_actual = dict(anode)
        projected_actual["bbox"] = shift_bbox(
            {
                "x": int(round(anode["bbox"]["x"] * scale_x)),
                "y": int(round(anode["bbox"]["y"] * scale_y)),
                "width": int(round(anode["bbox"]["width"] * scale_x)),
                "height": int(round(anode["bbox"]["height"] * scale_y)),
            },
            offset_x - crop_box["x"],
            offset_y - crop_box["y"],
        )
        projected_actual_nodes.append(projected_actual)

    projected_design_by_key = {node["key"]: node for node in projected_design_nodes}
    projected_design_by_id = {node["id"]: node for node in projected_design_nodes}
    projected_actual_by_id = {node["id"]: node for node in projected_actual_nodes}

    projected_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for dnode, anode in pairs:
        projected_design = projected_design_by_id.get(dnode["id"])
        projected_actual = projected_actual_by_id.get(anode["id"])
        if projected_design and projected_actual:
            projected_pairs.append((projected_design, projected_actual))

    ignore_regions = preset_ignore_regions(args.ignore_preset, aligned_design.size[0], aligned_design.size[1])
    ignore_mask = mask_from_regions(aligned_design.size, ignore_regions) if ignore_regions else None
    diff_mask = build_diff_mask(aligned_design, aligned_actual, ignore_mask, threshold=args.diff_threshold)
    min_area = max(48, int(round(aligned_design.size[0] * aligned_design.size[1] * 0.00018)))
    components = diff_components(diff_mask, min_area=min_area)

    issues: list[dict[str, Any]] = []
    issue_counter = [0]
    if projected_design_nodes and projected_actual_nodes and not ocr_snapshot_mode:
        compare_presence_nodes(projected_design_nodes, projected_actual_nodes, issues, issue_counter)
    if projected_pairs:
        compare_text_nodes(projected_pairs, issues, issue_counter)
        compare_geometry_nodes(projected_pairs, issues, issue_counter)
        compare_style_nodes(projected_pairs, issues, issue_counter)
        compare_spacing_groups(projected_pairs, projected_design_by_id, projected_actual_by_id, issues, issue_counter)

    structured_boxes = [issue["bbox"] for issue in issues]
    node_boxes = [item[0]["bbox"] for item in projected_pairs]
    build_pixel_diff_issues(
        components,
        structured_boxes,
        node_boxes,
        hint_nodes,
        issues,
        issue_counter,
        aligned_design.size,
        structured_mode=bool(projected_pairs),
    )

    issues = dedupe_issues(issues)
    issues = sorted(
        issues,
        key=lambda item: (
            1 if item["property"] == "pixel-diff" else 0,
            issue_box(item)["y"],
            issue_box(item)["x"],
            PROPERTY_PRIORITY.get(item["property"], 99),
            item["title_zh"],
        ),
    )
    issues = renumber_issues(issues)
    spotlights = build_spotlights(issues, args.spotlight_limit, focused=bool(safe_text(args.focus_key, "")))

    aligned_design_path = internal_dir / "aligned-design.png"
    aligned_actual_path = internal_dir / "aligned-actual.png"
    diff_mask_path = internal_dir / "diff-mask.png"
    aligned_design.save(aligned_design_path)
    aligned_actual.save(aligned_actual_path)
    render_diff_mask(diff_mask, diff_mask_path)

    report = build_report(
        args,
        design_path,
        actual_path,
        aligned_design_path,
        aligned_actual_path,
        issues,
        spotlights,
        ignore_regions,
        warnings,
        alignment_method,
        used_snapshots=bool(projected_pairs),
    )
    report_path = internal_dir / "report.json"
    save_json(report_path, report)

    if not args.skip_render:
        render_script = Path(__file__).resolve().parent / "render_audit_pack.py"
        command = [
            sys.executable,
            str(render_script),
            "--report",
            str(report_path),
            "--design",
            str(aligned_design_path),
            "--actual",
            str(aligned_actual_path),
            "--output-dir",
            str(deliverables_dir),
            "--spotlight-limit",
            str(args.spotlight_limit),
            "--page-name",
            report["sources"]["page_name"],
            "--alignment-method",
            alignment_method,
        ]
        subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
