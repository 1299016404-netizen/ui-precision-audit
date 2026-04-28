#!/usr/bin/env python
from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps


PROPERTY_PRIORITY = {
    "text": 0,
    "icon": 1,
    "color": 2,
    "typography": 3,
    "position": 4,
    "size": 5,
    "spacing": 6,
    "radius": 7,
    "border": 8,
    "shadow": 9,
    "pixel-diff": 10,
}
PROPERTY_LABEL_ZH = {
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
SEVERITY_ORDER = {"P0": 0, "P1": 1, "P2": 2}
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
]
RED = (225, 25, 0, 255)
RED_TINT = (225, 25, 0, 44)
WHITE = (255, 255, 255, 255)
CARD_BG = (245, 247, 251, 255)
CARD_BORDER = (208, 213, 221, 255)
TEXT_MAIN = (16, 24, 40, 255)
TEXT_MUTED = (71, 84, 103, 255)
PANEL_BG = (248, 250, 252, 255)
PANEL_ITEM_BG = (255, 255, 255, 255)
SEVERITY_FILL = {
    "P0": (225, 25, 0, 255),
    "P1": (255, 145, 43, 255),
    "P2": (255, 189, 46, 255),
}
ACTUAL_OVERLAY_ALPHA = 153


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render fixed UI audit deliverables.")
    parser.add_argument("--report", required=True, help="Path to internal/report.json")
    parser.add_argument("--design", required=True, help="Path to aligned design image")
    parser.add_argument("--actual", required=True, help="Path to aligned actual image")
    parser.add_argument("--output-dir", required=True, help="Deliverables directory")
    parser.add_argument("--raw-actual", help="Optional raw actual image for before/after card")
    parser.add_argument("--compare-output", help="Optional before/after card output")
    parser.add_argument("--page-name", help="Optional page name override")
    parser.add_argument("--audit-date", help="Optional audit date override")
    parser.add_argument("--dpr", help="Optional dpr override")
    parser.add_argument("--alignment-method", help="Optional alignment override")
    parser.add_argument("--spotlight-limit", type=int, default=6, help="Fallback spotlight count")
    return parser.parse_args()


def load_report(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def safe_text(value: Any, fallback: str = "待确认") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(value, maximum))


def issue_bbox(item: dict[str, Any]) -> dict[str, int]:
    bbox = item.get("bbox") or {}
    return {
        "x": int(bbox.get("x", 0)),
        "y": int(bbox.get("y", 0)),
        "width": int(bbox.get("width", 0)),
        "height": int(bbox.get("height", 0)),
    }


def union_bbox(boxes: list[dict[str, int]]) -> dict[str, int]:
    if not boxes:
        return {"x": 0, "y": 0, "width": 0, "height": 0}
    left = min(box["x"] for box in boxes)
    top = min(box["y"] for box in boxes)
    right = max(box["x"] + box["width"] for box in boxes)
    bottom = max(box["y"] + box["height"] for box in boxes)
    return {"x": left, "y": top, "width": right - left, "height": bottom - top}


def property_priority(item: dict[str, Any]) -> int:
    return PROPERTY_PRIORITY.get(safe_text(item.get("property"), ""), 99)


def sort_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        issues,
        key=lambda issue: (
            issue_bbox(issue)["y"],
            issue_bbox(issue)["x"],
            property_priority(issue),
            safe_text(issue.get("id"), ""),
        ),
    )


def sort_display_spotlights(spotlights: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        spotlights,
        key=lambda item: (
            issue_bbox(item)["y"],
            issue_bbox(item)["x"],
            SEVERITY_ORDER.get(safe_text(item.get("severity"), "P2"), 99),
            safe_text(item.get("title_zh"), ""),
        ),
    )


def count_by_severity(issues: list[dict[str, Any]], severity: str) -> int:
    return sum(1 for issue in issues if issue.get("severity") == severity)


def format_bbox(item: dict[str, Any]) -> str:
    box = issue_bbox(item)
    return f"x={box['x']}, y={box['y']}, w={box['width']}, h={box['height']}"


def spotlight_properties(spotlight: dict[str, Any]) -> list[str]:
    properties = spotlight.get("properties") or [spotlight.get("property")]
    return [safe_text(prop, "") for prop in properties if safe_text(prop, "")]


def is_pixel_only_spotlight(spotlight: dict[str, Any]) -> bool:
    properties = spotlight_properties(spotlight)
    return bool(properties) and all(prop == "pixel-diff" for prop in properties)


def display_design_baseline(spotlight: dict[str, Any]) -> str:
    title = safe_text(spotlight.get("title_zh"), "")
    if title == "底部按钮组存在多项偏差":
        return "底部按钮组的文案、字号字重、填充颜色、宽高和整体位置应与设计稿一致。"
    if title.endswith("卡片存在多项偏差"):
        return "整张卡片的标题、说明文案、字号字重、颜色、位置和卡片留白应与设计稿一致。"
    if "顶部说明文案" in title and "存在多项偏差" in title:
        return "顶部说明文案的文字样式、括号样式、横向留白和整体位置应与设计稿一致。"
    if title.endswith("按钮存在多项偏差"):
        return "按钮的文案、字号字重、填充颜色、宽高和居中关系应与设计稿一致。"
    if is_pixel_only_spotlight(spotlight):
        if "顶部说明文案" in title:
            return "顶部提示文案的字重、括号样式和左右留白应与设计稿一致。"
        if "完成按钮" in title or title.endswith("按钮视觉不一致"):
            return "完成按钮的宽高、圆角、填充颜色和文字居中应与设计稿一致。"
        if "一整行卡片" in title or "这一行样式不一致" in title:
            return "该行卡片的标题、描述和横向留白应与设计稿保持同一节奏。"
        if "内容卡片" in title:
            return "该内容卡片的图片、标题、描述和卡片内边距应与设计稿一致。"
        return "该业务区域的整体视觉应与设计稿保持一致。"
    return safe_text(spotlight.get("design_baseline_zh"))


def display_actual_state(spotlight: dict[str, Any]) -> str:
    title = safe_text(spotlight.get("title_zh"), "")
    if title == "底部按钮组存在多项偏差":
        return "当前底部按钮组的文案、样式或整体位置仍与设计稿存在可见偏差。"
    if title.endswith("卡片存在多项偏差"):
        return "当前卡片的标题、说明文案或排版样式还没有整体贴齐设计稿。"
    if "顶部说明文案" in title and "存在多项偏差" in title:
        return "当前顶部说明文案的文字样式、留白或整体位置仍未贴齐设计稿。"
    if title.endswith("按钮存在多项偏差"):
        return "当前按钮的文案、样式或位置仍与设计稿存在可见偏差。"
    if is_pixel_only_spotlight(spotlight):
        if "顶部说明文案" in title:
            return "当前顶部提示文案的样式和留白仍未贴齐设计稿。"
        if "完成按钮" in title or title.endswith("按钮视觉不一致"):
            return "当前完成按钮的整体外形和文字居中仍存在可见偏差。"
        if "一整行卡片" in title or "这一行样式不一致" in title:
            return "当前这一行卡片的样式节奏和留白仍未对齐设计稿。"
        if "内容卡片" in title:
            return "当前内容卡片的版式和留白仍未完全贴齐设计稿。"
        return "当前该业务区域仍存在需要修正的可见偏差。"
    return safe_text(spotlight.get("actual_state_zh"))


def display_reference_note(spotlight: dict[str, Any]) -> str:
    title = safe_text(spotlight.get("title_zh"), "")
    if title.endswith("卡片存在多项偏差") or "顶部说明文案" in title or title.endswith("按钮存在多项偏差"):
        return compact_spotlight_note(spotlight)
    note = safe_text(spotlight.get("reference_note_zh"), "")
    if note:
        return note
    return safe_text(spotlight.get("summary_zh"))


def format_ignore_regions(ignore_regions: list[Any]) -> str:
    if not ignore_regions:
        return "无"
    parts: list[str] = []
    for item in ignore_regions:
        if isinstance(item, dict):
            name = safe_text(item.get("name"), "")
            reason = safe_text(item.get("reason"), "")
            if name and reason and reason != "待确认":
                parts.append(f"{name}（{reason}）")
            elif name:
                parts.append(name)
        else:
            parts.append(safe_text(item))
    return "；".join(parts) if parts else "无"


def default_title(issue: dict[str, Any]) -> str:
    prop = safe_text(issue.get("property"), "")
    mapping = {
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
    }
    return mapping.get(prop, "界面差异")


def default_summary(issue: dict[str, Any]) -> str:
    prop = safe_text(issue.get("property"), "")
    expected = safe_text(issue.get("expected"))
    actual = safe_text(issue.get("actual"))
    delta = safe_text(issue.get("delta"))
    if prop == "text":
        return f"设计稿为“{expected}”，当前实现为“{actual}”。"
    if prop == "pixel-diff":
        return f"该区域仍存在可见像素残差：{delta}。"
    return f"设计值为“{expected}”，当前值为“{actual}”，差异为 {delta}。"


def default_cause(issue: dict[str, Any]) -> str:
    prop = safe_text(issue.get("property"), "")
    mapping = {
        "text": "文案源、埋点文案或国际化资源未与设计基线同步。",
        "icon": "图标映射或组件默认状态未与设计稿同步。",
        "color": "颜色 token 或状态色映射未与设计稿同步。",
        "typography": "字号、字重或行高 token 未与设计稿同步。",
        "position": "布局约束、对齐方式或外边距未按设计稿落地。",
        "size": "组件尺寸、内容约束或换行规则未按设计稿落地。",
        "spacing": "容器 padding、gap 或 sibling spacing 未按设计稿落地。",
        "radius": "圆角 token 或组件状态样式未与设计稿同步。",
        "border": "边框样式或状态边框未与设计稿同步。",
        "shadow": "阴影 token 未与设计稿同步。",
        "pixel-diff": "局部边缘、颜色、阴影或抗锯齿仍存在肉眼可见残差。",
    }
    return mapping.get(prop, "当前实现与设计基线未完全同步。")


def default_fix(issue: dict[str, Any]) -> str:
    prop = safe_text(issue.get("property"), "")
    mapping = {
        "text": "按设计稿修正文案，并复核对应数据源、多语言资源和回填逻辑。",
        "icon": "替换为设计稿指定图标，并复核尺寸、颜色和状态映射。",
        "color": "按设计稿 token 校准前景色、背景色和状态色。",
        "typography": "按设计稿校准字号、字重、行高和字体回退。",
        "position": f"按设计稿回调位置与相邻留白，当前需要处理 {safe_text(issue.get('delta'))}。",
        "size": "按设计稿校准组件尺寸、文本约束与内部布局。",
        "spacing": "按设计稿校准间距、padding 和栅格节奏。",
        "radius": "按设计稿校准圆角值，并复核不同状态的一致性。",
        "border": "按设计稿校准边框颜色、粗细和存在性。",
        "shadow": "按设计稿校准阴影颜色、模糊和偏移。",
        "pixel-diff": "结合结构化样式与像素 diff 复核该区域，确认边缘、颜色或阴影残差是否仍存在。",
    }
    return mapping.get(prop, "按设计稿逐项回调对应样式属性。")


def default_acceptance(issue: dict[str, Any]) -> str:
    prop = safe_text(issue.get("property"), "")
    mapping = {
        "text": "文案与设计稿逐字一致，且不引入新的换行或错位。",
        "icon": "图标资源、尺寸与位置与设计稿一致。",
        "color": "颜色与设计稿一致，不再出现肉眼可见色偏。",
        "typography": "字号、字重、行高和字体回退与设计稿一致。",
        "position": "位置回到设计基线，同组元素对齐一致。",
        "size": "尺寸、行高和留白与设计稿一致。",
        "spacing": "间距、padding 和 sibling spacing 与设计稿一致。",
        "radius": "圆角与设计稿一致，不再出现肉眼可见圆角差。",
        "border": "边框与设计稿一致，不再出现边框缺失或粗细偏差。",
        "shadow": "阴影与设计稿一致，不再出现明显阴影残差。",
        "pixel-diff": "该区域不再出现明显可见残差。",
    }
    return mapping.get(prop, "对应样式属性与设计稿一致。")


def severity_from_linked_issues(linked_issues: list[dict[str, Any]]) -> str:
    if not linked_issues:
        return "P1"
    return sorted(linked_issues, key=lambda item: SEVERITY_ORDER.get(item.get("severity"), 99))[0].get("severity", "P1")


def build_spotlights(report: dict[str, Any], spotlight_limit: int) -> list[dict[str, Any]]:
    issues = sort_issues(report.get("issues", []))
    issue_by_id = {issue.get("id"): issue for issue in issues}
    raw_spotlights = report.get("spotlights") or []
    if raw_spotlights:
        normalized: list[dict[str, Any]] = []
        for index, spotlight in enumerate(raw_spotlights, start=1):
            linked_ids = [safe_text(item) for item in spotlight.get("issue_ids", []) if safe_text(item, "") != ""]
            linked_issues = [issue_by_id[item] for item in linked_ids if item in issue_by_id]
            lead = linked_issues[0] if linked_issues else {}
            bbox = spotlight.get("bbox")
            if not isinstance(bbox, dict):
                bbox = union_bbox([issue_bbox(issue) for issue in linked_issues])
            normalized.append(
                {
                    "id": safe_text(spotlight.get("id"), f"SPOT-{index:03d}"),
                    "severity": safe_text(spotlight.get("severity"), severity_from_linked_issues(linked_issues)),
                    "property": safe_text(spotlight.get("property"), safe_text(lead.get("property"))),
                    "properties": [safe_text(item) for item in spotlight.get("properties", []) if safe_text(item, "")],
                    "title_zh": safe_text(spotlight.get("title_zh"), default_title(lead)),
                    "summary_zh": safe_text(spotlight.get("summary_zh"), default_summary(lead)),
                    "design_baseline_zh": safe_text(spotlight.get("design_baseline_zh"), safe_text(lead.get("expected"))),
                    "actual_state_zh": safe_text(spotlight.get("actual_state_zh"), safe_text(lead.get("actual"))),
                    "suspected_cause_zh": safe_text(spotlight.get("suspected_cause_zh"), default_cause(lead)),
                    "fix_suggestion_zh": safe_text(spotlight.get("fix_suggestion_zh"), default_fix(lead)),
                    "acceptance_criteria_zh": safe_text(spotlight.get("acceptance_criteria_zh"), default_acceptance(lead)),
                    "reference_note_zh": safe_text(spotlight.get("reference_note_zh"), ""),
                    "issue_ids": linked_ids,
                    "bbox": issue_bbox({"bbox": bbox}),
                    "fix_order": int(spotlight.get("fix_order", index)),
                    "raw_issue_count": int(spotlight.get("raw_issue_count", len(linked_issues))),
                    "match_mode": safe_text(spotlight.get("match_mode"), ""),
                    "match_mode_zh": safe_text(spotlight.get("match_mode_zh"), ""),
                    "highlight_style": safe_text(spotlight.get("highlight_style"), ""),
                }
            )
        return sorted(
            normalized,
            key=lambda item: (
                int(item.get("fix_order", 999)),
                SEVERITY_ORDER.get(item.get("severity"), 99),
                item["bbox"]["y"],
                item["bbox"]["x"],
                item["id"],
            ),
        )

    fallback = [issue for issue in issues if issue.get("severity") in {"P0", "P1"}][: max(spotlight_limit, 0)]
    normalized = []
    for index, issue in enumerate(fallback, start=1):
        normalized.append(
            {
                "id": f"SPOT-{index:03d}",
                "severity": safe_text(issue.get("severity"), "P1"),
                "title_zh": safe_text(issue.get("title_zh"), default_title(issue)),
                "summary_zh": safe_text(issue.get("summary_zh"), default_summary(issue)),
                "design_baseline_zh": safe_text(issue.get("design_baseline_zh"), safe_text(issue.get("expected"))),
                "actual_state_zh": safe_text(issue.get("actual_state_zh"), safe_text(issue.get("actual"))),
                "suspected_cause_zh": safe_text(issue.get("suspected_cause_zh"), default_cause(issue)),
                "fix_suggestion_zh": safe_text(issue.get("fix_suggestion_zh"), default_fix(issue)),
                "acceptance_criteria_zh": safe_text(issue.get("acceptance_criteria_zh"), default_acceptance(issue)),
                "reference_note_zh": safe_text(issue.get("reference_note_zh"), ""),
                "issue_ids": [safe_text(issue.get("id"))],
                "bbox": issue_bbox(issue),
                "fix_order": index,
                "highlight_style": safe_text(issue.get("highlight_style"), ""),
            }
        )
    return normalized


def image_to_data_uri(path: Path) -> str:
    mime = "image/png" if path.suffix.lower() != ".jpg" and path.suffix.lower() != ".jpeg" else "image/jpeg"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def render_markdown(report: dict[str, Any], issues: list[dict[str, Any]], spotlights: list[dict[str, Any]], context: dict[str, str]) -> str:
    high_priority = "\n".join(
        f"{index}. [{spotlight['severity']}] {spotlight['title_zh']}: {display_reference_note(spotlight)}"
        for index, spotlight in enumerate(spotlights, start=1)
    )
    spotlight_rows = "\n".join(
        "| {index} | {severity} | {title} | {design} | {actual} | {note} | {bbox} |".format(
            index=index,
            severity=safe_text(spotlight.get("severity")),
            title=safe_text(spotlight.get("title_zh")).replace("|", "\\|"),
            design=display_design_baseline(spotlight).replace("|", "\\|"),
            actual=display_actual_state(spotlight).replace("|", "\\|"),
            note=display_reference_note(spotlight).replace("|", "\\|"),
            bbox=format_bbox(spotlight).replace("|", "\\|"),
        )
        for index, spotlight in enumerate(spotlights, start=1)
    )
    fix_order = "\n".join(
        f"{index}. {spotlight['title_zh']}"
        for index, spotlight in enumerate(spotlights, start=1)
    )
    return "\n".join(
        [
            "# UI自动验收总结报告",
            "",
            "## 1. 验收结论",
            f"- 状态：`{context['status']}`",
            f"- 页面：`{context['page_name']}`",
            f"- 结论：{context['conclusion']}",
            "",
            "## 2. 输入信息",
            f"- 审核日期：`{context['audit_date']}`",
            f"- 设计基线：`{context['design_source']}`",
            f"- Figma 节点：`{context['figma_node_id']}`",
            f"- 开发截图：`{context['actual_source']}`",
            f"- 平台：`{context['platform']}`",
            f"- DPR：`{context['dpr']}`",
            "",
            "## 3. 排除范围",
            f"- 已忽略区域：{context['ignored_regions']}",
            f"- 忽略原因：{context['ignore_reason']}",
            "",
            "## 4. 问题概览",
            f"- 问题总数：`{context['issue_total']}`",
            f"- 已收敛重点问题：`{context['visible_issue_total']}`",
            f"- 原始差异候选：`{context['raw_issue_total']}`",
            f"- P0：`{context['p0_count']}`",
            f"- P1：`{context['p1_count']}`",
            f"- P2：`{context['p2_count']}`",
            f"- 对齐方式：`{context['alignment_method']}`",
            f"- 备注：{context['warning_summary']}",
            "",
            "## 5. 高优先问题",
            high_priority or "无",
            "",
            "## 6. 重点问题对照表",
            "| 序号 | 严重级别 | 问题 | 设计基线 | 当前实现 | 差异说明 | 位置 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
            spotlight_rows or "| 无 | 无 | 无 | 无 | 无 | 无 | 无 |",
            "",
            "## 7. 修复顺序",
            fix_order or "1. 待确认",
            "",
            "## 8. 交付件",
            "- `deliverables/summary-report.md`",
            "- `deliverables/issue-annotated.png`",
            "- `deliverables/overlay-preview.png`",
            "- `deliverables/dev-fix.md`",
            "- `deliverables/summary-report.html`",
            "",
        ]
    )


def render_dev_fix(spotlights: list[dict[str, Any]], context: dict[str, str]) -> str:
    blocks: list[str] = []
    for index, spotlight in enumerate(spotlights, start=1):
        blocks.extend(
            [
                f"### {index}. [{spotlight['severity']}] {spotlight['title_zh']}",
                f"- 设计基线：{display_design_baseline(spotlight)}",
                f"- 当前实现：{display_actual_state(spotlight)}",
                f"- 差异说明：{display_reference_note(spotlight)}",
                f"- 疑似原因：{spotlight['suspected_cause_zh']}",
                f"- 修复建议：{spotlight['fix_suggestion_zh']}",
                f"- 验收标准：{spotlight['acceptance_criteria_zh']}",
                "",
            ]
        )
    section_blocks = blocks or [
        "### 1. [P1] 待确认",
        "- 设计基线：待确认",
        "- 当前实现：待确认",
        "- 差异说明：待确认",
        "- 疑似原因：待确认",
        "- 修复建议：待确认",
        "- 验收标准：待确认",
        "",
    ]
    lines = [
        "# UI开发修复文档",
        "",
        "## 1. 修复目标",
        f"- 页面：`{context['page_name']}`",
        f"- 修复范围：{context['fix_scope']}",
        f"- 验收目标：{context['acceptance_goal']}",
        "",
        "## 2. 修复优先级",
        "1. 先处理 P0 的文案、语义、数字和状态错误。",
        "2. 再处理 P1 的位置、尺寸、间距、圆角、颜色和换行问题。",
        "3. 最后清理 P2 的低风险像素残差。",
        "",
        "## 3. 逐项修复说明",
    ]
    lines.extend(section_blocks)
    lines.extend(
        [
            "## 4. 回归检查清单",
            "- 文案与数字是否与设计稿一致。",
            "- 间距、位置、圆角、边框、颜色是否回到设计基线。",
            "- 忽略区域之外是否仍存在新增偏差。",
            "- 标注图里的高优先问题是否全部关闭。",
            "",
        ]
    )
    return "\n".join(lines)


def html_escape(value: Any) -> str:
    return html.escape(safe_text(value))


def render_html(
    issues: list[dict[str, Any]],
    spotlights: list[dict[str, Any]],
    context: dict[str, str],
    actual_preview_path: Path,
    design_preview_path: Path,
    issue_annotated_path: Path,
    overlay_preview_path: Path,
) -> str:
    issue_summary_items = "\n".join(
        f"<li><span class=\"summary-severity\">[{html_escape(spotlight['severity'])}]</span> {html_escape(spotlight['title_zh'])}：{html_escape(display_reference_note(spotlight))}</li>"
        for spotlight in spotlights
    ) or "<li>无</li>"
    spotlight_rows = "\n".join(
        "\n".join(
            [
                "<tr>",
                f"  <td>{index}</td>",
                f"  <td>{html_escape(spotlight.get('severity'))}</td>",
                f"  <td>{html_escape(spotlight.get('title_zh'))}</td>",
                f"  <td>{html_escape(display_design_baseline(spotlight))}</td>",
                f"  <td>{html_escape(display_actual_state(spotlight))}</td>",
                f"  <td>{html_escape(display_reference_note(spotlight))}</td>",
                f"  <td>{html_escape(format_bbox(spotlight))}</td>",
                "</tr>",
            ]
        )
        for index, spotlight in enumerate(spotlights, start=1)
    ) or "<tr><td colspan=\"7\">无</td></tr>"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>UI自动验收总结报告</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #eef2f7;
      --sheet: #ffffff;
      --panel: #ffffff;
      --border: #d9dee8;
      --text: #101828;
      --muted: #667085;
      --danger: #e11900;
      --p0-bg: #ffe7e3;
      --p1-bg: #fff4de;
      --p2-bg: #eef4ff;
      --shadow: 0 20px 48px rgba(15, 23, 42, 0.08);
      --radius: 24px;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: "SF Pro Text", "PingFang SC", "Microsoft YaHei", sans-serif;
    }}
    main {{
      max-width: 1260px;
      margin: 0 auto;
      padding: 32px 20px 56px;
    }}
    .sheet {{
      background: var(--sheet);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      box-shadow: var(--shadow);
      padding: 32px;
    }}
    h1, h2, p, dl, dd, dt, ul, li, table {{ margin: 0; padding: 0; }}
    .eyebrow {{
      font-size: 13px;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 10px;
    }}
    h1 {{
      font-size: clamp(30px, 4vw, 46px);
      line-height: 1.08;
      margin-bottom: 10px;
    }}
    .method {{
      color: var(--muted);
      line-height: 1.7;
      max-width: 920px;
    }}
    .metrics {{
      display: grid;
      grid-template-columns: repeat(6, minmax(0, 1fr));
      gap: 12px;
      margin-top: 24px;
    }}
    .metric {{
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 14px 16px;
      background: #fafbfc;
    }}
    .metric strong {{
      display: block;
      color: var(--muted);
      font-size: 12px;
      line-height: 1.4;
      margin-bottom: 6px;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    .metric span {{
      display: block;
      font-size: 22px;
      line-height: 1.2;
      font-weight: 700;
      word-break: break-word;
    }}
    .meta-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px;
      margin-top: 24px;
    }}
    .meta-panel, .section {{
      border: 1px solid var(--border);
      border-radius: 20px;
      background: var(--panel);
      padding: 22px;
    }}
    .meta-panel h2, .section h2 {{
      font-size: 22px;
      margin-bottom: 16px;
    }}
    .meta-list {{
      display: grid;
      grid-template-columns: 120px 1fr;
      gap: 10px 14px;
    }}
    .meta-list dt {{
      color: var(--muted);
      font-weight: 600;
    }}
    .meta-list dd {{
      word-break: break-word;
      line-height: 1.6;
    }}
    .meta-notes {{
      list-style: none;
      display: grid;
      gap: 10px;
    }}
    .meta-notes li {{
      border: 1px solid var(--border);
      border-radius: 14px;
      background: #fbfcfe;
      padding: 12px 14px;
      line-height: 1.65;
    }}
    .compare-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 24px;
      margin-top: 24px;
    }}
    .compare-card {{
      border: 1px solid var(--border);
      border-radius: 22px;
      background: var(--panel);
      overflow: hidden;
    }}
    .compare-card h2 {{
      padding: 18px 22px;
      font-size: 20px;
      border-bottom: 1px solid var(--border);
    }}
    .compare-frame {{
      padding: 22px;
    }}
    .compare-frame img {{
      display: block;
      width: 100%;
      height: auto;
      border: 1px solid var(--border);
      border-radius: 16px;
      background: #fff;
    }}
    .summary-list {{
      padding-left: 24px;
      display: grid;
      gap: 12px;
      line-height: 1.75;
    }}
    .summary-list li::marker {{
      font-weight: 700;
      color: var(--danger);
    }}
    .summary-list strong {{
      color: var(--danger);
    }}
    .summary-severity {{
      color: var(--danger);
      font-weight: 700;
    }}
    .pill-row {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      margin-bottom: 16px;
    }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      border-radius: 999px;
      padding: 8px 12px;
      font-size: 13px;
      font-weight: 700;
    }}
    .pill.p0 {{ background: var(--p0-bg); color: var(--danger); }}
    .pill.p1 {{ background: var(--p1-bg); color: #b54708; }}
    .pill.p2 {{ background: var(--p2-bg); color: #175cd3; }}
    .table-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{
      padding: 12px 10px;
      border-top: 1px solid var(--border);
      text-align: left;
      vertical-align: top;
      font-size: 14px;
      line-height: 1.6;
    }}
    th {{
      color: var(--muted);
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
    }}
    .stack {{
      display: grid;
      gap: 24px;
      margin-top: 24px;
    }}
    @media (max-width: 1080px) {{
      .metrics, .meta-grid, .compare-grid {{
        grid-template-columns: 1fr;
      }}
      .meta-list {{
        grid-template-columns: 1fr;
      }}
      .sheet {{
        padding: 24px 18px;
      }}
    }}
  </style>
</head>
<body>
  <main>
    <section class="sheet">
      <div class="eyebrow">UI Precision Audit</div>
      <h1>开发还原 VS Figma设计稿</h1>
      <p class="method">{html_escape(context['compare_method'])}</p>
      <div class="metrics">
        <div class="metric"><strong>状态</strong><span>{html_escape(context['status'])}</span></div>
        <div class="metric"><strong>问题总数</strong><span>{html_escape(context['issue_total'])}</span></div>
        <div class="metric"><strong>重点问题</strong><span>{html_escape(context['visible_issue_total'])}</span></div>
        <div class="metric"><strong>原始差异</strong><span>{html_escape(context['raw_issue_total'])}</span></div>
        <div class="metric"><strong>P0</strong><span>{html_escape(context['p0_count'])}</span></div>
        <div class="metric"><strong>P1</strong><span>{html_escape(context['p1_count'])}</span></div>
        <div class="metric"><strong>P2</strong><span>{html_escape(context['p2_count'])}</span></div>
        <div class="metric"><strong>DPR</strong><span>{html_escape(context['dpr'])}</span></div>
      </div>
      <div class="meta-grid">
        <section class="meta-panel">
          <h2>输入信息</h2>
          <dl class="meta-list">
            <dt>页面</dt><dd>{html_escape(context['page_name'])}</dd>
            <dt>审核日期</dt><dd>{html_escape(context['audit_date'])}</dd>
            <dt>设计基线</dt><dd>{html_escape(context['design_source'])}</dd>
            <dt>Figma 节点</dt><dd>{html_escape(context['figma_node_id'])}</dd>
            <dt>开发截图</dt><dd>{html_escape(context['actual_source'])}</dd>
            <dt>平台</dt><dd>{html_escape(context['platform'])}</dd>
            <dt>对齐方式</dt><dd>{html_escape(context['alignment_method'])}</dd>
          </dl>
        </section>
        <section class="meta-panel">
          <h2>备注</h2>
          <ul class="meta-notes">
            <li><strong>忽略区域：</strong>{html_escape(context['ignored_regions'])}</li>
            <li><strong>忽略原因：</strong>{html_escape(context['ignore_reason'])}</li>
            <li><strong>警告：</strong>{html_escape(context['warning_summary'])}</li>
            <li><strong>结论：</strong>{html_escape(context['conclusion'])}</li>
          </ul>
        </section>
      </div>
      <div class="compare-grid">
        <section class="compare-card">
          <h2>开发还原</h2>
          <div class="compare-frame"><img src="{image_to_data_uri(actual_preview_path)}" alt="开发还原"></div>
        </section>
        <section class="compare-card">
          <h2>Figma设计稿</h2>
          <div class="compare-frame"><img src="{image_to_data_uri(design_preview_path)}" alt="Figma设计稿"></div>
        </section>
        <section class="compare-card">
          <h2>问题标注图</h2>
          <div class="compare-frame"><img src="{image_to_data_uri(issue_annotated_path)}" alt="问题标注图"></div>
        </section>
        <section class="compare-card">
          <h2>叠层预览图</h2>
          <div class="compare-frame"><img src="{image_to_data_uri(overlay_preview_path)}" alt="叠层预览图"></div>
        </section>
      </div>
      <div class="stack">
        <section class="section">
          <h2>问题摘要</h2>
          <div class="pill-row">
            <span class="pill p0">P0 {html_escape(context['p0_count'])}</span>
            <span class="pill p1">P1 {html_escape(context['p1_count'])}</span>
            <span class="pill p2">P2 {html_escape(context['p2_count'])}</span>
          </div>
          <ol class="summary-list">
            {issue_summary_items}
          </ol>
        </section>
        <section class="section">
          <h2>重点问题对照表</h2>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>序号</th>
                  <th>严重级别</th>
                  <th>问题</th>
                  <th>设计基线</th>
                  <th>当前实现</th>
                  <th>差异说明</th>
                  <th>位置</th>
                </tr>
              </thead>
              <tbody>
                {spotlight_rows}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </section>
  </main>
</body>
</html>
"""


def suggest_lane_center(
    used_centers: list[int],
    desired_center: int,
    badge_radius: int,
    top_limit: int,
    bottom_limit: int,
) -> int:
    minimum_gap = badge_radius * 2 + 18
    desired_center = clamp(desired_center, top_limit, bottom_limit)
    candidates = [desired_center]
    for step in range(1, 18):
        offset = step * minimum_gap
        candidates.extend([desired_center - offset, desired_center + offset])
    for raw_value in candidates:
        value = clamp(raw_value, top_limit, bottom_limit)
        if all(abs(value - existing) >= minimum_gap for existing in used_centers):
            return value
    return desired_center


def reserve_lane_center(
    used_centers: list[int],
    desired_center: int,
    badge_radius: int,
    top_limit: int,
    bottom_limit: int,
) -> int:
    value = suggest_lane_center(used_centers, desired_center, badge_radius, top_limit, bottom_limit)
    used_centers.append(value)
    used_centers.sort()
    return value


def wrap_text_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: Any,
    max_width: int,
    max_lines: int,
) -> list[str]:
    content = safe_text(text, "")
    if not content:
        return []
    lines: list[str] = []
    current = ""
    for char in content:
        candidate = f"{current}{char}"
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if current and bbox[2] - bbox[0] > max_width:
            lines.append(current.rstrip())
            current = char.lstrip()
            if len(lines) >= max_lines - 1:
                break
        else:
            current = candidate
    remainder = content[len("".join(lines)) :]
    if current:
        remainder = content[len("".join(lines + [current])) :]
        lines.append(current.rstrip())
    if remainder.strip():
        last_line = lines[-1] if lines else ""
        ellipsis = "…"
        while last_line:
            test = f"{last_line}{ellipsis}"
            bbox = draw.textbbox((0, 0), test, font=font)
            if bbox[2] - bbox[0] <= max_width:
                break
            last_line = last_line[:-1]
        if lines:
            lines[-1] = f"{last_line}{ellipsis}"
        else:
            lines = [ellipsis]
    return lines[:max_lines]


def render_issue_annotated(actual_path: Path, output_path: Path, spotlights: list[dict[str, Any]]) -> None:
    source_image = Image.open(actual_path).convert("RGBA")
    min_side = min(source_image.size)
    box_radius = clamp(int(round(min_side * 0.022)), 14, 30)
    stroke_width = clamp(int(round(min_side * 0.008)), 5, 12)
    halo_width = stroke_width + 4
    badge_radius = clamp(int(round(min_side * 0.024)), 14, 24)
    outer_padding_y = clamp(int(round(min_side * 0.06)), 42, 104)
    lane_gutter = clamp(int(round(min_side * 0.09)), badge_radius * 2 + 22, 124)

    frame = Image.new(
        "RGBA",
        (source_image.size[0] + lane_gutter * 2, source_image.size[1] + outer_padding_y * 2),
        WHITE,
    )
    image_offset = (lane_gutter, outer_padding_y)
    frame.alpha_composite(source_image, image_offset)

    translated_spotlights: list[dict[str, Any]] = []
    for spotlight in spotlights:
        box = issue_bbox(spotlight)
        translated = dict(spotlight)
        translated["bbox"] = {
            "x": box["x"] + image_offset[0],
            "y": box["y"] + image_offset[1],
            "width": box["width"],
            "height": box["height"],
        }
        translated_spotlights.append(translated)
    translated_spotlights = sort_display_spotlights(translated_spotlights)

    image_rect = (
        image_offset[0],
        image_offset[1],
        image_offset[0] + source_image.size[0],
        image_offset[1] + source_image.size[1],
    )
    frame_rect = (0, 0, frame.size[0], frame.size[1])

    overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    for spotlight in translated_spotlights:
        box = issue_bbox(spotlight)
        group_kind = safe_text(spotlight.get("group_kind"), "")
        highlight_style = safe_text(spotlight.get("highlight_style"), "")
        context_only = highlight_style == "context" or (group_kind == "spacing" and box["width"] >= int(source_image.size[0] * 0.45))
        if not context_only:
            overlay_draw.rounded_rectangle(
                (box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]),
                radius=box_radius,
                fill=RED_TINT,
            )
    frame = Image.alpha_composite(frame, overlay)

    draw = ImageDraw.Draw(frame)
    badge_font = load_font(clamp(int(round(badge_radius * 1.2)), 30, 60))
    left_centers: list[int] = []
    right_centers: list[int] = []
    top_limit = frame_rect[1] + badge_radius + 12
    bottom_limit = frame_rect[3] - badge_radius - 12
    left_cx = image_rect[0] - max(badge_radius + 18, (image_rect[0] - frame_rect[0]) // 2)
    right_cx = image_rect[2] + max(badge_radius + 18, (frame_rect[2] - image_rect[2]) // 2)

    for index, spotlight in enumerate(translated_spotlights, start=1):
        box = issue_bbox(spotlight)
        left = box["x"]
        top = box["y"]
        right = left + box["width"]
        bottom = top + box["height"]
        group_kind = safe_text(spotlight.get("group_kind"), "")
        highlight_style = safe_text(spotlight.get("highlight_style"), "")
        context_only = highlight_style == "context" or (group_kind == "spacing" and box["width"] >= int(source_image.size[0] * 0.45))
        if context_only:
            draw.rounded_rectangle((left, top, right, bottom), radius=box_radius, outline=WHITE, width=max(2, halo_width - 2))
            draw.rounded_rectangle((left, top, right, bottom), radius=box_radius, outline=RED, width=max(2, stroke_width - 1))
        else:
            draw.rounded_rectangle((left, top, right, bottom), radius=box_radius, outline=WHITE, width=halo_width)
            draw.rounded_rectangle((left, top, right, bottom), radius=box_radius, outline=RED, width=stroke_width)

        desired_cy = clamp(box["y"] + badge_radius // 2 + 6, top_limit, bottom_limit)
        preferred_side = "left" if (box["x"] + box["width"] / 2) <= ((image_rect[0] + image_rect[2]) / 2) else "right"
        alternate_side = "right" if preferred_side == "left" else "left"
        preferred_centers = left_centers if preferred_side == "left" else right_centers
        alternate_centers = right_centers if preferred_side == "left" else left_centers
        preferred_y = suggest_lane_center(preferred_centers, desired_cy, badge_radius, top_limit, bottom_limit)
        alternate_y = suggest_lane_center(alternate_centers, desired_cy, badge_radius, top_limit, bottom_limit)
        if abs(alternate_y - desired_cy) + 12 < abs(preferred_y - desired_cy):
            chosen_side = alternate_side
            badge_cy = reserve_lane_center(alternate_centers, desired_cy, badge_radius, top_limit, bottom_limit)
        else:
            chosen_side = preferred_side
            badge_cy = reserve_lane_center(preferred_centers, desired_cy, badge_radius, top_limit, bottom_limit)
        if chosen_side == "left":
            badge_cx = left_cx
        else:
            badge_cx = right_cx
        badge_rect = (badge_cx - badge_radius, badge_cy - badge_radius, badge_cx + badge_radius, badge_cy + badge_radius)
        draw.ellipse(badge_rect, fill=RED, outline=WHITE, width=halo_width)
        label_text = str(index)
        text_box = draw.textbbox((0, 0), label_text, font=badge_font)
        text_x = badge_cx - (text_box[2] - text_box[0]) / 2
        text_y = badge_cy - (text_box[3] - text_box[1]) / 2 - 1
        draw.text((text_x, text_y), label_text, fill=WHITE, font=badge_font)

    if max(source_image.size) < 2400:
        frame = frame.resize((frame.size[0] * 2, frame.size[1] * 2), Image.Resampling.LANCZOS)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.save(output_path)


def render_overlay_preview(design_path: Path, actual_path: Path, output_path: Path) -> None:
    design = Image.open(design_path).convert("RGBA")
    actual = Image.open(actual_path).convert("RGBA")
    if actual.size != design.size:
        actual = actual.resize(design.size, Image.Resampling.LANCZOS)
    # Preserve the design in original color. Only the implementation content should turn
    # red; pale backgrounds should stay mostly transparent so the overlay reads like
    # "actual in red over design" instead of a full-page pink wash.
    actual_rgb = actual.convert("RGB")
    actual_luma = ImageOps.grayscale(actual_rgb)
    source_alpha = actual.getchannel("A")
    red_channel, green_channel, blue_channel = actual_rgb.split()
    actual_hsv = actual_rgb.convert("HSV")
    saturation_channel = actual_hsv.getchannel("S")
    darkness = ImageOps.invert(actual_luma)
    min_channel = ImageChops.darker(red_channel, ImageChops.darker(green_channel, blue_channel))
    white_distance = ImageOps.invert(min_channel)
    edge_mask = ImageOps.autocontrast(actual_luma.filter(ImageFilter.FIND_EDGES), cutoff=4)
    contrast_mask = ImageOps.autocontrast(
        ImageChops.difference(actual_luma, actual_luma.filter(ImageFilter.GaussianBlur(8.0))),
        cutoff=2,
    )
    detail_mask = ImageOps.autocontrast(
        actual_luma.filter(ImageFilter.UnsharpMask(radius=1.0, percent=180, threshold=2)),
        cutoff=3,
    )
    edge_boost = edge_mask.point(
        lambda value: 0 if value <= 12 else min(54, int(round((((value - 12) / 243) ** 1.08) * 54)))
    )
    text_boost = darkness.point(
        lambda value: 0 if value <= 86 else min(34, int(round((((value - 86) / 169) ** 1.18) * 34)))
    )

    darkness_alpha = darkness.point(
        lambda value: 0 if value <= 42 else min(ACTUAL_OVERLAY_ALPHA, int(round((((value - 42) / 213) ** 1.65) * 108)))
    )
    white_distance_alpha = white_distance.point(
        lambda value: 0 if value <= 26 else min(ACTUAL_OVERLAY_ALPHA, int(round((((value - 26) / 229) ** 1.52) * 116)))
    )
    saturation_alpha = saturation_channel.point(
        lambda value: 0 if value <= 48 else min(14, int(round((((value - 48) / 207) ** 1.28) * 14)))
    )
    edge_alpha = edge_mask.point(
        lambda value: 0 if value <= 24 else min(56, int(round((((value - 24) / 231) ** 1.18) * 56)))
    )
    contrast_alpha = contrast_mask.point(
        lambda value: 0 if value <= 18 else min(44, int(round((((value - 18) / 237) ** 1.16) * 44)))
    )
    detail_alpha = detail_mask.point(
        lambda value: 0 if value <= 48 else min(14, int(round((((value - 48) / 207) ** 1.2) * 14)))
    )

    overlay_alpha = ImageChops.lighter(darkness_alpha, white_distance_alpha)
    overlay_alpha = ImageChops.lighter(overlay_alpha, saturation_alpha)
    overlay_alpha = ImageChops.lighter(overlay_alpha, edge_alpha)
    overlay_alpha = ImageChops.lighter(overlay_alpha, contrast_alpha)
    overlay_alpha = ImageChops.lighter(overlay_alpha, detail_alpha)
    overlay_alpha = ImageChops.multiply(overlay_alpha, source_alpha)
    near_white = actual_luma.point(lambda value: 255 if value >= 224 else 0)
    low_saturation = saturation_channel.point(lambda value: 255 if value <= 72 else 0)
    low_contrast = contrast_mask.point(lambda value: 255 if value <= 14 else 0)
    background_suppress = ImageChops.multiply(near_white, low_saturation)
    background_suppress = ImageChops.multiply(background_suppress, low_contrast).point(
        lambda value: int(round((value / 255) * 176))
    )
    overlay_alpha = ImageChops.subtract(overlay_alpha, background_suppress)
    overlay_alpha = ImageChops.lighter(overlay_alpha, ImageChops.multiply(edge_boost, source_alpha))
    overlay_alpha = ImageChops.lighter(overlay_alpha, ImageChops.multiply(text_boost, source_alpha))
    overlay_alpha = overlay_alpha.filter(ImageFilter.GaussianBlur(0.32))
    overlay_alpha = overlay_alpha.point(
        lambda value: 0 if value < 34 else min(ACTUAL_OVERLAY_ALPHA, int(round(value * 0.94)))
    )

    detail_red = Image.new("RGBA", design.size, (196, 0, 0, 255))
    detail_red.putalpha(
        ImageChops.multiply(ImageChops.lighter(ImageChops.lighter(detail_alpha, contrast_alpha), edge_boost), source_alpha)
    )
    design_rgb = design.convert("RGB")
    red_plate = Image.new("RGB", design.size, (236, 24, 24))
    red_fill = Image.new("RGBA", design.size, (236, 24, 24, 255))
    red_fill.putalpha(overlay_alpha)
    alpha_rgb = Image.alpha_composite(design, red_fill).convert("RGB")
    screen_rgb = Image.composite(ImageChops.screen(design_rgb, red_plate), design_rgb, overlay_alpha)
    light_background = actual_luma.point(lambda value: 255 if value >= 176 else 0).filter(ImageFilter.GaussianBlur(0.6))
    hybrid_rgb = Image.composite(alpha_rgb, screen_rgb, light_background)

    composite = hybrid_rgb.convert("RGBA")
    composite = Image.alpha_composite(composite, detail_red)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    composite.save(output_path)


def resize_to_width(image: Image.Image, width: int) -> Image.Image:
    ratio = width / image.size[0]
    height = max(1, int(round(image.size[1] * ratio)))
    return image.resize((width, height), Image.Resampling.LANCZOS)


def draw_card(draw: ImageDraw.ImageDraw, rect: tuple[int, int, int, int], title: str, title_font: Any) -> None:
    draw.rounded_rectangle(rect, radius=18, fill=WHITE, outline=CARD_BORDER, width=2)
    draw.text((rect[0] + 18, rect[1] + 14), title, fill=TEXT_MAIN, font=title_font)
    draw.line((rect[0], rect[1] + 52, rect[2], rect[1] + 52), fill=CARD_BORDER, width=2)


def draw_connector(
    draw: ImageDraw.ImageDraw,
    points: list[tuple[int, int]],
    color: tuple[int, int, int, int],
    width: int,
) -> None:
    for start, end in zip(points, points[1:]):
        draw.line((start[0], start[1], end[0], end[1]), fill=color, width=width)


def compact_spotlight_note(spotlight: dict[str, Any]) -> str:
    title = safe_text(spotlight.get("title_zh"), "")
    properties = spotlight.get("properties") or [spotlight.get("property")]
    properties = [safe_text(prop, "") for prop in properties if safe_text(prop, "")]
    if title.endswith("卡片存在多项偏差"):
        return "整张卡片的标题、说明文案、字号字重、颜色和位置不一致"
    if title == "底部按钮组存在多项偏差":
        return "底部按钮组的文案、字号字重、颜色、宽高和整体位置不一致"
    if title.endswith("按钮存在多项偏差"):
        return "按钮的文案、字号字重、填充颜色、宽高和居中关系不一致"
    if "顶部说明文案" in title and "存在多项偏差" in title:
        return "顶部说明文案的文字样式、括号样式、横向留白和位置不一致"
    if properties == ["pixel-diff"] and "顶部筛选" in title:
        return "重点复核筛选文字、箭头图标和左右留白"
    if properties == ["pixel-diff"] and "顶部说明文案" in title:
        return "先看这行提示文案的字重、括号样式和左右留白"
    if properties == ["pixel-diff"] and "一整行卡片" in title:
        return "这一行卡片的字重、居中或留白没有贴齐设计稿"
    if properties == ["pixel-diff"] and "卡片标题" in title:
        return "重点复核标题的字重、字号和居中关系"
    if properties == ["pixel-diff"] and "卡片说明文案" in title:
        return "重点复核说明文案的换行、行高和上下留白"
    if properties == ["pixel-diff"] and ("主按钮" in title or "按钮" in title):
        return "按钮宽高、圆角、填充或文字居中不一致"
    if properties == ["pixel-diff"] and "内容卡片" in title:
        return "卡片里的图片、标题或正文排版还没有贴齐设计稿"
    if properties == ["spacing"]:
        return "底部留白不足，卡内 gap 偏小"
    if "卡片" in title and "text" in properties and any(prop in {"position", "size"} for prop in properties):
        return "文案有误，且说明文字块位置或高度不对"
    if "卡片" in title and "text" in properties:
        return "标题或文案与设计稿不一致"
    if title.endswith("描述存在多项偏差") and properties == ["position", "size"]:
        return "说明文字块上移，且高度偏大"
    raw = safe_text(spotlight.get("reference_note_zh"), "")
    summary = safe_text(spotlight.get("summary_zh"), "")
    if not raw:
        return summary
    parts = [item.strip() for item in raw.split("；") if item.strip()]
    if len(parts) <= 2:
        return "；".join(parts)
    text_parts = [item for item in parts if "文案" in item or "图标" in item]
    geometry_parts = [item for item in parts if item not in text_parts]
    selected: list[str] = []
    if text_parts:
        selected.append(text_parts[0])
    if geometry_parts:
        selected.append(geometry_parts[0])
    if not selected:
        selected = parts[:2]
    suffix = "；等" if len(parts) > len(selected) else ""
    return "；".join(selected) + suffix


def compact_spotlight_note(spotlight: dict[str, Any]) -> str:
    title = safe_text(spotlight.get("title_zh"), "")
    properties = spotlight.get("properties") or [spotlight.get("property")]
    properties = [safe_text(prop, "") for prop in properties if safe_text(prop, "")]
    raw = safe_text(spotlight.get("reference_note_zh"), "")
    summary = safe_text(spotlight.get("summary_zh"), "")
    has_text = "text" in properties
    has_typography = "typography" in properties
    has_color = "color" in properties
    has_geometry = any(prop in {"position", "size", "spacing"} for prop in properties)
    if raw and ("变成" in raw or "文案" in raw):
        parts = [item.strip() for item in raw.split("；") if item.strip()]
        if parts:
            text_parts = [item for item in parts if "变成" in item or "文案" in item]
            typography_parts = [
                item
                for item in parts
                if "字号字重" in item or "字重字号" in item or "行高" in item or "font-" in item
            ]
            color_parts = [item for item in parts if item not in typography_parts and ("颜色" in item or "字色" in item)]
            geometry_parts = [
                item for item in parts if item not in text_parts and item not in typography_parts and item not in color_parts and any(
                    token in item for token in ("位置", "尺寸", "宽高", "留白")
                )
            ]
            selected: list[str] = []
            if text_parts:
                selected.append(text_parts[0])
            if typography_parts:
                selected.append(typography_parts[0])
            elif color_parts:
                selected.append(color_parts[0])
            if geometry_parts:
                selected.append(geometry_parts[0])
            elif color_parts and (not typography_parts) and color_parts[0] not in selected:
                selected.append(color_parts[0])
            if not selected:
                selected = parts[:3]
            suffix = "；等" if len(parts) > len(selected) else ""
            return "；".join(selected) + suffix
    if title.endswith("卡片存在多项偏差"):
        if has_text and has_typography and has_color and has_geometry:
            return "标题或说明文案有误，字号字重、颜色和文字块位置也没有贴齐设计"
        if has_text and has_geometry:
            return "标题或说明文案有误，且文字块位置、宽度或高度没有贴齐设计"
        if has_typography and has_color:
            return "标题和说明文案的字号字重、颜色与设计稿不一致"
        return "整张卡片的标题、说明文案、字号字重、颜色和位置不一致"
    if title == "底部按钮组存在多项偏差":
        return "重置和完成按钮的字号字重、颜色、宽高与纵向位置不一致"
    if title.endswith("按钮存在多项偏差"):
        return "按钮的文案、字号字重、填充颜色、宽高和居中关系不一致"
    if "顶部说明文案" in title and "存在多项偏差" in title:
        return "顶部说明文案整体偏移，字色、行高和横向留白都没有贴齐设计"
    if properties == ["pixel-diff"] and "顶部筛选" in title:
        return "重点复核筛选文案、箭头图标和左右留白"
    if properties == ["pixel-diff"] and "顶部说明文案" in title:
        return "先看这行提示文案的字重、括号样式和左右留白"
    if properties == ["pixel-diff"] and "一整行卡片" in title:
        return "这一行卡片的字重、居中或留白没有贴齐设计稿"
    if properties == ["pixel-diff"] and "卡片标题" in title:
        return "重点复核标题的字重、字号和居中关系"
    if properties == ["pixel-diff"] and "卡片说明文案" in title:
        return "重点复核说明文案的换行、行高和上下留白"
    if properties == ["pixel-diff"] and ("主按钮" in title or "按钮" in title):
        return "按钮宽高、圆角、填充或文字居中不一致"
    if properties == ["pixel-diff"] and "内容卡片" in title:
        return "卡片里的图片、标题或正文排版还没有贴齐设计稿"
    if properties == ["spacing"]:
        return "底部留白不足，卡内 gap 偏小"
    if "卡片" in title and has_text and any(prop in {"position", "size"} for prop in properties):
        return "文案有误，且说明文字块位置或高度不对"
    if "卡片" in title and has_text:
        return "标题或文案与设计稿不一致"
    if title.endswith("描述存在多项偏差") and properties == ["position", "size"]:
        return "说明文字块上移，且高度偏大"
    if not raw:
        return summary
    parts = [item.strip() for item in raw.split("；") if item.strip()]
    if len(parts) <= 2:
        return "；".join(parts)
    text_parts = [item for item in parts if "文案" in item or "图标" in item]
    style_parts = [item for item in parts if "颜色" in item or "字重字号" in item]
    geometry_parts = [item for item in parts if item not in text_parts and item not in style_parts]
    selected: list[str] = []
    if text_parts:
        selected.append(text_parts[0])
    if style_parts:
        selected.append(style_parts[0])
    if geometry_parts:
        selected.append(geometry_parts[0])
    if not selected:
        selected = parts[:2]
    suffix = "；等" if len(parts) > len(selected) else ""
    return "；".join(selected) + suffix


def display_reference_note(spotlight: dict[str, Any]) -> str:
    title = safe_text(spotlight.get("title_zh"), "")
    if (
        title.endswith("卡片存在多项偏差")
        or title == "底部按钮组存在多项偏差"
        or "顶部说明文案" in title
        or title.endswith("按钮存在多项偏差")
    ):
        return compact_spotlight_note(spotlight)
    note = safe_text(spotlight.get("reference_note_zh"), "")
    if note:
        return note
    return safe_text(spotlight.get("summary_zh"))


def render_before_after(raw_actual_path: Path, annotated_path: Path, output_path: Path) -> None:
    before = Image.open(raw_actual_path).convert("RGBA")
    after = Image.open(annotated_path).convert("RGBA")
    target_width = 420
    before = resize_to_width(before, target_width)
    after = resize_to_width(after, target_width)
    card_w = target_width + 32
    card_h = max(before.size[1], after.size[1]) + 84
    board = Image.new("RGBA", (card_w * 2 + 48, card_h + 32), CARD_BG)
    draw = ImageDraw.Draw(board)
    title_font = load_font(22)
    cards = [("开发还原", before), ("问题标注图", after)]
    for index, (title, panel) in enumerate(cards):
        x = 16 + index * (card_w + 16)
        y = 16
        rect = (x, y, x + card_w, y + card_h)
        draw_card(draw, rect, title, title_font)
        panel_x = x + (card_w - panel.size[0]) // 2
        panel_y = y + 60
        board.alpha_composite(panel, (panel_x, panel_y))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(output_path)


def render_context(report: dict[str, Any], issues: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, str]:
    summary = report.get("summary", {})
    sources = report.get("sources", {})
    warnings = [safe_text(item) for item in report.get("warnings", [])]
    raw_issue_total = safe_text(summary.get("raw_issue_total"), safe_text(summary.get("issue_total"), str(len(issues))))
    visible_issue_total = safe_text(summary.get("visible_issue_total"), str(len(report.get("spotlights") or [])))
    report_spotlights = report.get("spotlights") or []
    screenshot_only = bool(report_spotlights) and all(is_pixel_only_spotlight(item) for item in report_spotlights)
    conclusion = (
        f"第三方审计已将 {raw_issue_total} 处原始差异收敛为 {visible_issue_total} 个重点问题，当前结果更适合直接安排修复。"
        if screenshot_only
        else safe_text(summary.get("conclusion_zh"), "待确认")
    )
    compare_method = (
        f"截图自动对齐 + OCR 辅助命名 + 像素复核，当前重点结论已收敛为 {visible_issue_total} 个业务问题。"
        if screenshot_only
        else safe_text(summary.get("compare_method_zh"), "待确认")
    )
    return {
        "status": safe_text(summary.get("status"), "DONE_WITH_CONCERNS"),
        "page_name": safe_text(args.page_name or sources.get("page_name")),
        "conclusion": safe_text(summary.get("conclusion_zh"), "本次审核运行完成。"),
        "compare_method": safe_text(summary.get("compare_method_zh"), "比对方式：结构化节点 + 自动对齐 + 像素复核。"),
        "audit_date": safe_text(args.audit_date or sources.get("audit_date")),
        "design_source": safe_text(sources.get("design_source")),
        "figma_node_id": safe_text(sources.get("figma_node_id")),
        "actual_source": safe_text(sources.get("actual_source")),
        "platform": safe_text(sources.get("platform")),
        "dpr": safe_text(args.dpr or sources.get("dpr"), "auto"),
        "ignored_regions": format_ignore_regions(report.get("ignore_regions", [])),
        "ignore_reason": safe_text(summary.get("ignore_reason_zh"), "当前忽略区域只用于排除系统或平台 chrome。"),
        "issue_total": raw_issue_total,
        "raw_issue_total": raw_issue_total,
        "visible_issue_total": visible_issue_total,
        "p0_count": safe_text(summary.get("p0_count"), str(count_by_severity(issues, "P0"))),
        "p1_count": safe_text(summary.get("p1_count"), str(count_by_severity(issues, "P1"))),
        "p2_count": safe_text(summary.get("p2_count"), str(count_by_severity(issues, "P2"))),
        "alignment_method": safe_text(args.alignment_method or sources.get("alignment_method")),
        "warning_summary": "；".join(warnings) if warnings else "无",
        "fix_scope": safe_text(summary.get("fix_scope_zh"), "优先处理高信号问题。"),
        "acceptance_goal": safe_text(summary.get("acceptance_goal_zh"), "回到设计基线并清掉高优先级可见偏差。"),
    }


def render_context_v2(report: dict[str, Any], issues: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, str]:
    summary = report.get("summary", {})
    sources = report.get("sources", {})
    warnings = [safe_text(item) for item in report.get("warnings", [])]
    spotlights = report.get("spotlights") or []
    raw_issue_total = safe_text(summary.get("raw_issue_total"), safe_text(summary.get("issue_total"), str(len(issues))))
    visible_issue_total = safe_text(summary.get("visible_issue_total"), str(len(spotlights)))
    screenshot_only = bool(spotlights) and all(is_pixel_only_spotlight(item) for item in spotlights)
    screenshot_review = screenshot_only or any("OCR 已" in warning or "OCR 未" in warning for warning in warnings)
    conclusion = (
        f"第三方审计已将 {raw_issue_total} 处原始差异收敛为 {visible_issue_total} 个重点问题，当前结果更适合直接安排修复。"
        if screenshot_review
        else safe_text(summary.get("conclusion_zh"), "待确认")
    )
    compare_method = (
        f"截图自动对齐 + OCR 辅助命名 + 像素复核，当前重点结论已收敛为 {visible_issue_total} 个业务问题。"
        if screenshot_review
        else safe_text(summary.get("compare_method_zh"), "待确认")
    )
    return {
        "status": safe_text(summary.get("status"), "DONE_WITH_CONCERNS"),
        "page_name": safe_text(args.page_name or sources.get("page_name")),
        "conclusion": conclusion,
        "compare_method": compare_method,
        "audit_date": safe_text(args.audit_date or sources.get("audit_date")),
        "design_source": safe_text(sources.get("design_source")),
        "figma_node_id": safe_text(sources.get("figma_node_id")),
        "actual_source": safe_text(sources.get("actual_source")),
        "platform": safe_text(sources.get("platform")),
        "dpr": safe_text(args.dpr or sources.get("dpr"), "auto"),
        "ignored_regions": format_ignore_regions(report.get("ignore_regions", [])),
        "ignore_reason": safe_text(summary.get("ignore_reason_zh"), "当前忽略区域只用于排除系统或平台 chrome，不参与业务模块验收。"),
        "issue_total": raw_issue_total,
        "raw_issue_total": raw_issue_total,
        "visible_issue_total": visible_issue_total,
        "p0_count": safe_text(summary.get("p0_count"), str(count_by_severity(issues, "P0"))),
        "p1_count": safe_text(summary.get("p1_count"), str(count_by_severity(issues, "P1"))),
        "p2_count": safe_text(summary.get("p2_count"), str(count_by_severity(issues, "P2"))),
        "alignment_method": safe_text(args.alignment_method or sources.get("alignment_method")),
        "warning_summary": "；".join(warnings) if warnings else "无",
        "fix_scope": safe_text(summary.get("fix_scope_zh"), "优先处理高信号问题。"),
        "acceptance_goal": safe_text(summary.get("acceptance_goal_zh"), "回到设计基线并清掉高优先级可见偏差。"),
    }


def main() -> None:
    args = parse_args()
    report = load_report(Path(args.report).resolve())
    issues = sort_issues(report.get("issues", []))
    spotlights = sort_display_spotlights(build_spotlights(report, args.spotlight_limit))
    context = render_context_v2(report, issues, args)
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    design_path = Path(args.design).resolve()
    actual_path = Path(args.actual).resolve()
    issue_annotated_path = output_dir / "issue-annotated.png"
    overlay_preview_path = output_dir / "overlay-preview.png"

    write_text(output_dir / "summary-report.md", render_markdown(report, issues, spotlights, context))
    write_text(output_dir / "dev-fix.md", render_dev_fix(spotlights, context))
    render_issue_annotated(actual_path, issue_annotated_path, spotlights)
    render_overlay_preview(design_path, actual_path, overlay_preview_path)
    html_report = render_html(
        issues,
        spotlights,
        context,
        actual_path,
        design_path,
        issue_annotated_path,
        overlay_preview_path,
    )
    write_text(output_dir / "summary-report.html", html_report)

    if args.raw_actual and args.compare_output:
        render_before_after(
            Path(args.raw_actual).resolve(),
            issue_annotated_path,
            Path(args.compare_output).resolve(),
        )


if __name__ == "__main__":
    main()
