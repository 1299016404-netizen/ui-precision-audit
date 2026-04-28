#!/usr/bin/env python
from __future__ import annotations

import argparse
import importlib.metadata
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
import pytesseract

try:
    from rapidocr_onnxruntime import RapidOCR
except ImportError:  # pragma: no cover - optional dependency
    RapidOCR = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert a screenshot into a lightweight OCR snapshot.")
    parser.add_argument("--image", required=True, help="Input screenshot path.")
    parser.add_argument("--output", required=True, help="Output snapshot json path.")
    parser.add_argument("--backend", choices=["auto", "rapidocr", "tesseract"], default="auto", help="OCR backend preference.")
    parser.add_argument("--tesseract-cmd", default="", help="Optional explicit tesseract executable path.")
    parser.add_argument("--lang", default="chi_sim+eng", help="OCR language pack list.")
    parser.add_argument("--psm", default="6", help="Tesseract page segmentation mode.")
    parser.add_argument("--min-confidence", type=float, default=35.0, help="Minimum OCR confidence to keep.")
    return parser.parse_args()


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def is_tesseract_ready(tesseract_cmd: str = "") -> tuple[bool, str]:
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    try:
        version = pytesseract.get_tesseract_version()
        return True, str(version)
    except Exception as exc:  # pragma: no cover - env dependent
        return False, f"{type(exc).__name__}: {exc}"


def is_rapidocr_ready() -> tuple[bool, str]:
    if RapidOCR is None:
        return False, "ImportError: rapidocr_onnxruntime not installed"
    try:
        version = importlib.metadata.version("rapidocr_onnxruntime")
        return True, version
    except Exception as exc:  # pragma: no cover - env dependent
        return False, f"{type(exc).__name__}: {exc}"


def line_key(item: dict[str, Any]) -> tuple[int, int, int]:
    return (
        int(item.get("block_num", 0)),
        int(item.get("par_num", 0)),
        int(item.get("line_num", 0)),
    )


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#" + "".join(f"{max(0, min(255, int(channel))):02X}" for channel in rgb)


def should_merge_wrapped_line(base: dict[str, Any], candidate: dict[str, Any]) -> bool:
    if candidate["top"] <= base["top"]:
        return False
    vertical_gap = candidate["top"] - (base["top"] + base["height"])
    if vertical_gap < -4 or vertical_gap > max(18, int(round(base["height"] * 0.9))):
        return False
    candidate_text = normalize_text(candidate.get("text", ""))
    base_text = normalize_text(base.get("text", ""))
    if not candidate_text or not base_text:
        return False
    candidate_width = int(candidate["width"])
    base_width = int(base["width"])
    base_left = int(base["left"])
    base_right = base_left + base_width
    candidate_left = int(candidate["left"])
    candidate_right = candidate_left + candidate_width
    horizontal_overlap = max(0, min(base_right, candidate_right) - max(base_left, candidate_left))
    overlap_ratio = horizontal_overlap / max(1, min(base_width, candidate_width))
    center_distance = abs((base_left + base_width / 2) - (candidate_left + candidate_width / 2))
    if overlap_ratio < 0.2 and center_distance > max(30, base_width * 0.28):
        return False
    if len(candidate_text) > max(4, len(base_text)):
        return False
    if candidate_width > base_width * 0.6 and len(candidate_text) > 2:
        return False
    return True


def merge_wrapped_lines(lines: list[dict[str, Any]], image: Image.Image, engine_name: str) -> list[dict[str, Any]]:
    ordered = sorted(lines, key=lambda item: (item["top"], item["left"]))
    merged: list[dict[str, Any]] = []
    for item in ordered:
        target: dict[str, Any] | None = None
        for existing in reversed(merged):
            if should_merge_wrapped_line(existing, item):
                target = existing
                break
        if not target:
            merged.append(dict(item))
            continue
        target["text"] = normalize_text(f"{target['text']}{item['text']}")
        target["left"] = min(int(target["left"]), int(item["left"]))
        target["top"] = min(int(target["top"]), int(item["top"]))
        right = max(int(target["left"]) + int(target["width"]), int(item["left"]) + int(item["width"]))
        bottom = max(int(target["top"]) + int(target["height"]), int(item["top"]) + int(item["height"]))
        target["width"] = max(1, right - int(target["left"]))
        target["height"] = max(1, bottom - int(target["top"]))
        target["conf"] = round(max(float(target.get("conf", 0.0)), float(item.get("conf", 0.0))), 2)
    nodes: list[dict[str, Any]] = []
    for index, item in enumerate(merged, start=1):
        nodes.append(
            {
                "key": f"ocr-line-{index:03d}",
                "id": f"ocr-line-{index:03d}",
                "name": item["text"][:48],
                "data_ui": f"ocr-line-{index:03d}",
                "type": "TEXT",
                "parent_id": "",
                "text": item["text"],
                "bbox": {
                    "x": int(item["left"]),
                    "y": int(item["top"]),
                    "width": int(item["width"]),
                    "height": int(item["height"]),
                },
                "styles": {
                    "ocrConfidence": round(float(item.get("conf", 0.0)), 2),
                    "ocrEngine": engine_name,
                    **estimate_text_styles(
                        image,
                        int(item["left"]),
                        int(item["top"]),
                        int(item["width"]),
                        int(item["height"]),
                    ),
                },
            }
        )
    return nodes


def estimate_text_styles(image: Image.Image, left: int, top: int, width: int, height: int) -> dict[str, Any]:
    crop = image.crop((left, top, left + width, top + height)).convert("RGB")
    array = np.asarray(crop, dtype=np.uint8)
    if array.size == 0:
        return {}
    luminance = (0.299 * array[:, :, 0] + 0.587 * array[:, :, 1] + 0.114 * array[:, :, 2]).astype(np.float32)
    threshold = min(208.0, float(np.quantile(luminance, 0.28)))
    dark_mask = luminance <= threshold
    if int(dark_mask.sum()) < max(12, int(array.shape[0] * array.shape[1] * 0.015)):
        dark_mask = luminance <= min(218.0, threshold + 14.0)
    if int(dark_mask.sum()) == 0:
        return {
            "fontSize": round(max(1.0, height * 0.76), 1),
            "lineHeight": round(float(height), 1),
        }
    dark_pixels = array[dark_mask]
    median_rgb = tuple(int(round(value)) for value in np.median(dark_pixels, axis=0))
    ink_ratio = float(dark_mask.mean())
    if ink_ratio >= 0.16:
        font_weight = "700"
    elif ink_ratio >= 0.11:
        font_weight = "600"
    else:
        font_weight = "400"
    return {
        "fontSize": round(max(1.0, height * 0.76), 1),
        "lineHeight": round(float(height), 1),
        "fontWeight": font_weight,
        "color": rgb_to_hex(median_rgb),
        "inkCoverage": round(ink_ratio, 4),
    }


def build_nodes(data: dict[str, list[Any]], min_confidence: float, image: Image.Image) -> list[dict[str, Any]]:
    grouped: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)
    total = len(data.get("text", []))
    for index in range(total):
        raw_text = str(data["text"][index] or "")
        text = normalize_text(raw_text)
        if not text:
            continue
        try:
            confidence = float(data["conf"][index])
        except Exception:
            confidence = -1.0
        if confidence < min_confidence:
            continue
        entry = {
            "text": text,
            "conf": confidence,
            "left": int(data["left"][index]),
            "top": int(data["top"][index]),
            "width": int(data["width"][index]),
            "height": int(data["height"][index]),
            "block_num": int(data["block_num"][index]),
            "par_num": int(data["par_num"][index]),
            "line_num": int(data["line_num"][index]),
        }
        grouped[line_key(entry)].append(entry)

    lines: list[dict[str, Any]] = []
    ordered_groups = sorted(grouped.values(), key=lambda items: (min(item["top"] for item in items), min(item["left"] for item in items)))
    for index, items in enumerate(ordered_groups, start=1):
        left = min(item["left"] for item in items)
        top = min(item["top"] for item in items)
        right = max(item["left"] + item["width"] for item in items)
        bottom = max(item["top"] + item["height"] for item in items)
        text = normalize_text(" ".join(item["text"] for item in sorted(items, key=lambda item: (item["top"], item["left"]))))
        if not text:
            continue
        average_conf = round(sum(item["conf"] for item in items) / max(1, len(items)), 2)
        lines.append(
            {
                "text": text,
                "conf": average_conf,
                "left": left,
                "top": top,
                "width": right - left,
                "height": bottom - top,
            }
        )
    return merge_wrapped_lines(lines, image, "tesseract")


def build_nodes_from_rapidocr(result: list[list[Any]], min_confidence: float, image: Image.Image) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for raw in result or []:
        if len(raw) < 3:
            continue
        box, text, confidence = raw[0], normalize_text(str(raw[1] or "")), float(raw[2] or 0.0)
        if not text or confidence * 100.0 < min_confidence:
            continue
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        left = int(min(xs))
        top = int(min(ys))
        right = int(max(xs))
        bottom = int(max(ys))
        lines.append(
            {
                "text": text,
                "conf": round(confidence * 100.0, 2),
                "left": left,
                "top": top,
                "width": max(1, right - left),
                "height": max(1, bottom - top),
            }
        )

    return merge_wrapped_lines(lines, image, "rapidocr")


def choose_backend(requested: str, tesseract_cmd: str) -> tuple[str, str]:
    rapid_ok, rapid_detail = is_rapidocr_ready()
    tess_ok, tess_detail = is_tesseract_ready(tesseract_cmd)
    if requested == "rapidocr":
        if rapid_ok:
            return "rapidocr", rapid_detail
        raise SystemExit(
            json.dumps(
                {"status": "OCR_UNAVAILABLE", "reason": rapid_detail, "hint": "Install rapidocr_onnxruntime or use --backend tesseract."},
                ensure_ascii=False,
            )
        )
    if requested == "tesseract":
        if tess_ok:
            return "tesseract", tess_detail
        raise SystemExit(
            json.dumps(
                {"status": "OCR_UNAVAILABLE", "reason": tess_detail, "hint": "Install Tesseract or use --backend rapidocr."},
                ensure_ascii=False,
            )
        )
    if rapid_ok:
        return "rapidocr", rapid_detail
    if tess_ok:
        return "tesseract", tess_detail
    raise SystemExit(
        json.dumps(
            {
                "status": "OCR_UNAVAILABLE",
                "reason": f"rapidocr={rapid_detail}; tesseract={tess_detail}",
                "hint": "Install rapidocr_onnxruntime or Tesseract, or run screenshot audit without OCR.",
            },
            ensure_ascii=False,
        )
    )


def main() -> None:
    args = parse_args()
    backend, detail = choose_backend(args.backend, args.tesseract_cmd)
    image_path = Path(args.image).resolve()
    output_path = Path(args.output).resolve()
    image = Image.open(image_path).convert("RGB")
    if backend == "rapidocr":
        engine = RapidOCR()
        result, _ = engine(str(image_path))
        nodes = build_nodes_from_rapidocr(result or [], args.min_confidence, image)
    else:
        config = f"--psm {args.psm}"
        data = pytesseract.image_to_data(image, lang=args.lang, config=config, output_type=pytesseract.Output.DICT)
        nodes = build_nodes(data, args.min_confidence, image)
    payload = {
        "source": str(image_path),
        "ocr_engine": backend,
        "ocr_version": detail,
        "nodes": nodes,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "OK", "ocr_engine": backend, "node_count": len(nodes), "output": str(output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
