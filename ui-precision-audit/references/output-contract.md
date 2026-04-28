# Output Contract

Use this contract as the single source of truth for filenames, section order, image drawing, and HTML layout. Do not improvise around it.

## Directory Layout

Write user-facing artifacts to:

```text
deliverables/
  summary-report.md
  issue-annotated.png
  overlay-preview.png
  dev-fix.md
  summary-report.html
```

Optional machine artifacts may live in:

```text
internal/
  report.json
  aligned-design.png
  aligned-actual.png
  diff-mask.png
  raw-annotated.png
```

Never replace a required deliverable with an internal file.

If `internal/report.json` is produced, keep this top-level key order stable:

```json
{
  "summary": {},
  "sources": {},
  "ignore_regions": [],
  "issues": [],
  "spotlights": [],
  "warnings": []
}
```

Minimum stable fields:
- `summary.status`
- `summary.issue_total`
- `summary.p0_count`
- `summary.p1_count`
- `summary.p2_count`
- `sources.design_source`
- `sources.actual_source`
- `sources.platform`
- `sources.figma_node_id`
- `issues[].id`
- `issues[].severity`
- `issues[].property`
- `issues[].expected`
- `issues[].actual`
- `issues[].delta`
- `issues[].bbox`

Recommended enrichment fields for deterministic rendering:
- `summary.conclusion_zh`
- `summary.compare_method_zh`
- `summary.fix_scope_zh`
- `summary.acceptance_goal_zh`
- `sources.page_name`
- `sources.focus_key`
- `sources.dpr`
- `sources.alignment_method`
- `sources.annotation_source`
- `issues[].title_zh`
- `issues[].summary_zh`
- `issues[].design_baseline_zh`
- `issues[].actual_state_zh`
- `issues[].suspected_cause_zh`
- `issues[].fix_suggestion_zh`
- `issues[].acceptance_criteria_zh`
- `spotlights[].id`
- `spotlights[].severity`
- `spotlights[].title_zh`
- `spotlights[].summary_zh`
- `spotlights[].design_baseline_zh`
- `spotlights[].actual_state_zh`
- `spotlights[].suspected_cause_zh`
- `spotlights[].fix_suggestion_zh`
- `spotlights[].acceptance_criteria_zh`
- `spotlights[].reference_note_zh`
- `spotlights[].asset_reference`
- `spotlights[].issue_ids`
- `spotlights[].bbox`
- `spotlights[].fix_order`

## Mandatory Files

| File | Visible title | Stable rule |
| --- | --- | --- |
| `summary-report.md` | `UI自动验收总结报告` | Stable Chinese headings, fixed section order, spotlight-first table |
| `issue-annotated.png` | `问题标注图` | Base implementation screenshot with fixed red highlight boxes, large numeric markers, and short connectors only |
| `overlay-preview.png` | `叠图预览图` | Single aligned overlay where design keeps original color and implementation is tinted red at 60% max opacity |
| `dev-fix.md` | `UI开发修复文档` | Fixed repair order and fixed per-issue block fields |
| `summary-report.html` | `UI自动验收总结报告` | Fixed one-page compare board with four panels and spotlight-first numbered issue summary |

## `summary-report.md`

Use these exact top-level headings in this exact order:

1. `# UI自动验收总结报告`
2. `## 1. 验收结论`
3. `## 2. 输入信息`
4. `## 3. 排除范围`
5. `## 4. 问题概览`
6. `## 5. 高优先问题`
7. `## 6. 重点问题对照表`
8. `## 7. 修复顺序`
9. `## 8. 交付物`

Formatting rules:
- Keep language in Simplified Chinese.
- Fill `## 5. 高优先问题` from `spotlights[]` when present. If `spotlights[]` is absent, fall back to the first `6` `P0` or `P1` issues after deterministic sorting.
- Use one markdown table in `## 6. 重点问题对照表`.
- Use these exact columns in that table:

```text
序号 | 严重级别 | 问题 | 设计基线 | 当前实现 | 差异说明 | 位置
```

- The user-visible markdown table should come from `spotlights[]` when present; keep raw `issues[]` for machine files only.
- In `## 7. 修复顺序`, list spotlight titles in the intended execution order.
- In `## 8. 交付物`, list exactly the five deliverables with relative paths.

## `dev-fix.md`

Use these exact headings in this exact order:

1. `# UI开发修复文档`
2. `## 1. 修复目标`
3. `## 2. 修复优先级`
4. `## 3. 逐项修复说明`
5. `## 4. 回归检查清单`

Inside `## 3. 逐项修复说明`, use one block per spotlight or issue with this exact sub-structure:

```text
### 1. [P1] 问题标题
- 设计基线：
- 当前实现：
- 差异说明：
- 疑似原因：
- 修复建议：
- 验收标准：
```

Do not skip fields. If one field is unknown, write `待确认` rather than deleting the field.

## `issue-annotated.png`

Stable drawing rules:
- Use the implementation screenshot as the base image.
- Annotate `spotlights[]` when present.
- If `spotlights[]` is absent and the number of `P0` plus `P1` issues is `<= 8`, annotate all `P0` and `P1` issues.
- If `spotlights[]` is absent and the number of `P0` plus `P1` issues is `> 8`, annotate only the first `6` `P0` or `P1` issues after deterministic sorting.
- Sort markers by fix order first when provided, then top-to-bottom and left-to-right.
- Add a neutral outer padding area when needed so markers can sit outside dense UI blocks instead of covering business content.
- Draw a stable rounded rectangle in `#E11900` with a low-opacity red fill.
- Fill each issue box with a low-opacity red tint.
- Draw a filled red circular marker with a white number near the issue box. Marker size must scale from image size but stay readable, never smaller than a `44px` radius, and should keep a white halo for contrast.
- Marker text format is exact: `{序号}`
- Do not draw long text labels inside the screenshot.
- Prefer stable outer lanes for markers when the image is dense. Markers should sit in the left or right gutter before they are allowed to overlap business content.
- Keep `issue-annotated.png` as a pure annotated business image. Do not append a prose side panel into the PNG.
- Prefer lane markers and numbered badges over connector lines. If a marker can sit in a stable outer gutter, do not draw any connector line at all.
- Keep detailed wording in `summary-report.md`, `summary-report.html`, and `dev-fix.md`, not inside this PNG.
- When a spotlight describes a wide spacing group, reduce its fill strength so the box still reads as context but does not overpower nearby node-level defects.
- When a spotlight is explicitly marked as context-only, prefer a lighter lane-style or edge-style marker over a heavy full-box treatment, and avoid tinted area fills if they would cover business content.
- Preserve machine-readable match mode information such as `strict`, `layout`, or `exact` in internal files, even if the user-facing PNG does not print that label.
- When the original screenshot is narrow or only medium-width, export the final annotated PNG at `2x` to preserve readability without changing marker proportions.
- Do not add long arrows, gradients, or multi-color severity markers.

## `overlay-preview.png`

Stable drawing rules:
- Keep the same crop and scale as the audit comparison.
- Use one aligned frame only.
- Keep the design layer in its original colors.
- Recolor the full implementation frame into a red monochrome layer, with a maximum effective opacity of `60%`, while preserving its luminance structure.
- Keep design in original color underneath. Preserve implementation text, fills, images, and contour lines so the result reads as a red-tinted implementation overlay rather than a sparse diff mask.
- Suppress near-white low-saturation background tinting so the overlay does not become a pink wash.
- Do not add headings, legends, or extra thumbnail panels into this PNG.

## `summary-report.html`

Use `assets/templates/summary-report.html` as the base. Fill placeholders only.

Do not change:
- top-level section order
- compare panel order
- heading hierarchy
- issue summary order
- class names used by the template

Fixed page structure:
1. page title `开发还原 VS Figma设计稿`
2. compare method line
3. summary metrics strip
4. four-panel compare grid in this order:
   - `开发还原`
   - `Figma设计稿`
   - `问题标注图`
   - `叠层预览图`
5. `问题摘要`
6. `重点问题对照表`

If a field is empty, replace the placeholder with `待确认`. Do not delete the element.
Prefer embedding preview images as data URIs so the HTML can be opened standalone.
The HTML detail table should use `spotlights[]` when present and keep the same numbering as the annotation image.

## Deterministic Ordering

Use the same ordering everywhere:
- issue numbering
- spotlight ordering
- high-priority list
- markdown issue table
- HTML issue table
- developer fix document
- annotation labels

The stable order is:
- first by `y`
- then by `x`
- then by property priority: `text`, `icon`, `color`, `typography`, `position`, `size`, `spacing`, `radius`, `border`, `shadow`, `pixel-diff`

## Wording Rules

- Prefer direct wording over narrative wording.
- Prefer measured values over subjective phrases.
- Write `无` or `待确认` when needed. Do not omit required fields.
- Never mention ignored system or app chrome as an issue.
