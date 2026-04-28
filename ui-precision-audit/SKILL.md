---
name: ui-precision-audit
description: Stable pixel-accurate UI design audit with fixed deliverables and ignore rules. Use when Codex needs to compare a Figma file or design screenshot against a development screenshot, web page, or app screen and generate a stable summary report, issue annotated image, overlay preview image, developer fix document, and summary HTML for repeatable team audit workflows.
---

# UI Precision Audit

Deliver a repeatable, team-safe UI acceptance result pack. Prefer structured comparison from Figma node data, exported CSS, or design tokens first, then confirm with OCR and pixel diff.

## First Reads

Read these references before producing anything:
- `references/requirements-checklist.md`: user hard requirements and the self-check list before shipping an updated skill
- `references/output-contract.md`: exact filenames, section order, image drawing rules, and HTML stability rules
- `references/audit-policy.md`: ignore presets, severity thresholds, precision rules, and operational defaults
- `references/official-sources.md`: official guidance behind the capture, Figma, and diff decisions
- `references/regression-expectations.json`: the expected teammate-facing spotlight baseline for regression smoke

Conditional reference:
- Read `references/module-first-alignment.md` when the user asks for module-first alignment, business main-container alignment, maximum common module area, union-canvas overlays, or screenshot-only comparison where equal-width screenshots have different heights.

Use these templates without changing filenames, section order, or CSS class names:
- `assets/templates/summary-report.md`
- `assets/templates/dev-fix.md`
- `assets/templates/summary-report.html`

When you need deterministic comparison and rendering, use:
- `scripts/release_skill.py`
- `scripts/run_native_audit.py`
- `scripts/run_screenshot_audit.py`
- `scripts/regression_smoke.py`
- `scripts/appium_mapping_template.py`
- `scripts/appium_page_source_to_snapshot.py`
- `scripts/tesseract_ocr_to_snapshot.py`
- `scripts/precision_compare.py`
- `scripts/render_audit_pack.py`
- `scripts/quick_validate.py`
- `scripts/package_skill.py`

## Required Deliverables

Always produce exactly these user-facing files in one `deliverables/` directory:
- `summary-report.md`
- `issue-annotated.png`
- `overlay-preview.png`
- `dev-fix.md`
- `summary-report.html`

Optional machine files may live in `internal/`, but they must not replace the five deliverables above.

## Workflow

1. Re-check `references/requirements-checklist.md` and confirm the planned compare path still satisfies the user's non-negotiable requirements.
2. Gather the smallest stable input set: design source, implementation screenshot or page capture, platform, and app context.
   - if the designer also provides an annotated reference image or issue note list, use it as a secondary source for issue titles, expected values, and acceptance wording
3. Apply ignore masks before alignment, OCR, issue counting, or annotation. Never report ignored chrome as an issue.
4. If Figma is available, collect evidence in this order:
   - use `get_metadata` first when the page or frame is large
   - then call `get_design_context` only on the relevant nodes
   - call `get_variable_defs` to capture colors, spacing, typography, and radius tokens
   - call `get_screenshot` to preserve final layout fidelity
   - if `get_screenshot` or another real design screenshot cannot be obtained, do not synthesize or rebuild a design preview from structured nodes for a pixel-accurate audit; stop and ask for an exported design screenshot instead
   - if Code Connect exists, use `get_code_connect_map` and the exact framework label to reduce implementation guesses
5. If the implementation must be captured from a running web page, prefer Playwright with stable screenshot settings from `references/audit-policy.md`.
    - when the target is one dense business module, prefer scoped or per-element capture over full-page capture
    - when using scoped capture, prefer stable locators such as test ids, roles, or robust text anchors
    - if the implementation is a native app under automation, prefer Appium page source, element rects, and element screenshots over blind full-screen raster-only capture
    - when the actual-side structure only exists as Appium XML, prefer `scripts/run_native_audit.py` as the one-command path; it can bootstrap a mapping, convert XML, and run the compare pipeline end to end
    - when the user only has screenshots, prefer `scripts/run_screenshot_audit.py` as the one-command path; it will try OCR line snapshots first, keep them only when the OCR density and confidence stay stable enough for teammate-facing output, and otherwise fall back to raster compare
6. If both structured snapshots are available, compare matched nodes by `data_ui`, `id`, or another deterministic key before trusting screenshot-only signals.
    - when the user only cares about one card or one block, prefer passing a module focus key so the compare and rendering scope collapse to that business area instead of the whole page
7. Align design and implementation using **maximum-content-match vertical alignment** (default strategy):
   - If the user asks for module-first alignment, business main-container alignment, or maximum common module area, use `references/module-first-alignment.md` and record the selected module anchors, union canvas, and confidence in the report.
   - **Smart anchor**: When widths match but heights differ, find the vertical offset (`dy`) that maximizes content overlap similarity rather than blindly anchoring to top-left `(0,0)`.
   - **Matching algorithm**: Extract visual features (text lines, color blocks, edges) from both images. Slide the actual image vertically against the design image within a search range. Calculate overlap-region similarity (SSIM + text-line alignment bonus) for each offset. Select the `dy` with the highest match score.
   - **Search range**: Default to `[-actual_height, design_height]` or a constrained window (e.g., ±20% of image height) for performance.
   - **Fallback**: If no strong match found (score < threshold), fall back to top-left `(0,0)` alignment and warn in the report.
   - **Scale policy**: Strict 1:1 pixel mapping. No resize, no stretch. Record DPR at capture time and normalize before comparison.
   - **Coverage order**: After alignment, scan the overlapping region top-to-bottom, left-to-right. Mark non-overlapping regions as `missing` (design-only) or `extra` (actual-only).
   - When structured-node crop boxes and translations are available, use them to validate the computed `dy`. Warn when only 1x screenshots are available.
8. Detect raw issues, deduplicate them, and sort them top-to-bottom then left-to-right.
9. Build a user-facing spotlight set for the summary, annotation image, and fix document. Prefer node-level grouping so one element's text, icon, color, typography, position, size, spacing, radius, border, and shadow issues become one spotlight when they clearly belong to the same component. Keep same-group spacing issues grouped at the container level.
10. Classify issues using `references/audit-policy.md`. Keep screenshot residuals secondary to structured issues when both exist.
11. Prefer running `scripts/precision_compare.py` so `internal/report.json`, `internal/aligned-actual.png`, `internal/diff-mask.png`, and the five fixed deliverables are produced from one deterministic pipeline.
12. If uncertainty remains in ignored areas or mapping, record the limitation in the report instead of inventing a mismatch.
13. Before shipping or sharing the skill, run `scripts/quick_validate.py` and prefer `scripts/regression_smoke.py` for an end-to-end self-test. When you need a controlled export, prefer `scripts/release_skill.py`; it validates the source, runs the smoke, refreshes the installed skill copy, validates the installed copy, and then packages the zip.

## Capture & Alignment Rules

### Dimension & Scale Policy
- **Strict 1:1 pixel mapping**: Never compress, resize, or stretch either the design or implementation image during comparison.
- **DPR handling**: Record device pixel ratio at capture time. Normalize both images to physical pixels before comparison (design × DPR = physical pixels).
- **Canvas sizing**: Create comparison canvas using the maximum width and height of both images. The smaller image leaves white space (marked as `N/A` in reports) rather than being stretched.
- **Size mismatch threshold**: If width or height difference exceeds 20% after DPR normalization, pause and ask the user to confirm they are the same page/state.

### Alignment & Scan Strategy
- **Default: Maximum-content-match vertical alignment**: When widths match (after DPR normalization) but heights differ, find the vertical offset (`dy`) that maximizes content overlap similarity.
  - When the request or screenshot state calls for module-first behavior, load `references/module-first-alignment.md` and align by the business main container or requested module before using full-frame similarity.
  - **Feature extraction**: Extract text lines (via OCR/edge detection), color block boundaries, and horizontal edge density maps from both images.
  - **Sliding window**: Slide actual image vertically against design image within search range `[-actual_height, design_height]`. For performance, constrain to ±20% of image height when prior context exists.
  - **Match scoring**: For each offset `dy`, compute:
    - SSIM similarity of overlapping region (70% weight)
    - Text-line alignment bonus: count of horizontal text baselines that align (20% weight)
    - Edge/structure alignment bonus: horizontal edge correlation (10% weight)
  - **Select best `dy`**: Choose offset with highest composite score. If best score < 0.6, fall back to top-left `(0,0)` and warn.
  - **Canvas creation**: Create comparison canvas using `max(design_width, actual_width) × max(design_height + |dy|)` to accommodate aligned images.
  - **Region classification**:
    - Overlapping region (intersection): Normal pixel/structured comparison.
    - Design-only regions (outside actual after alignment): Mark as `missing`.
    - Actual-only regions (outside design after alignment): Mark as `extra`.
- **Fallback anchor**: If widths differ significantly (>20%), or match score < 0.6, or user specifies `--alignment=fixed`, fall back to top-left `(0,0)` alignment.
- **Scan order**: After alignment, process overlapping comparison blocks strictly top-to-bottom, left-to-right.
- **Block size**: Use 64×64px or 128×128px tiles with 2px overlap between adjacent blocks to avoid missing edge defects.
- **Long pages**: For scrollable content, stitch segmented screenshots vertically with 10px overlap validation. Mark areas beyond the audit scope as `out-of-scope` rather than stretching.

### Color & Anti-Aliasing
- **Color space normalization**: Convert both images to sRGB before comparison to prevent P3/sRGB mismatch false positives.
- **Anti-aliasing tolerance**: Allow 1-2px semi-transparent variance on text edges caused by anti-aliasing. Use SSIM (structural similarity) + pixel difference dual metrics instead of pure pixel comparison.
- **Global offset detection**: Run cross-correlation first to detect any overall translation between design and implementation before per-block comparison.

## Stability Rules

- Keep output language in Simplified Chinese unless the user explicitly asks for another language.
- Do not rename files.
- Do not add, remove, or reorder report sections.
- Do not change the HTML layout direction, card order, or CSS variable names in the template.
- Do not vary label colors or annotation styles run to run.
- Keep issue IDs deterministic: `ISSUE-001`, `ISSUE-002`, and so on after deduplication and sorting.
- Keep optional spotlight IDs deterministic when used: `SPOT-001`, `SPOT-002`, and so on after spotlight sorting.
- Keep severity vocabulary fixed to `P0`, `P1`, and `P2`.
- Keep comparison properties fixed to `text`, `icon`, `color`, `typography`, `position`, `size`, `spacing`, `radius`, `border`, `shadow`, and `pixel-diff`.
- Prefer exact numeric deltas such as `y -7px`, `radius +2px`, or `#FAFAFA -> #F7F8FA`.
- Prefer node-level precision for `missing/extra`, `position`, `size`, `spacing`, `radius`, `border`, `shadow`, and typography sub-properties such as font size, line height, and letter spacing when structured snapshots are available.
- For browser capture, require two consecutive stable screenshots before accepting the final baseline when feasible.
- Prefer numeric markers on the annotation image and put full wording in the markdown, HTML, and fix document instead of drawing long text labels inside the screenshot.
- Keep annotation markers large enough to be readable on mobile screenshots. Use a deterministic size rule based on image size, reserve neutral outer padding for marker placement, and do not let the visible badge radius fall below `44px`.
- Prefer marker lanes outside the business image area. Keep `issue-annotated.png` as a pure business-image annotation with outer-gutter markers; do not append a large prose side panel into the PNG itself.
- When the source frame is visually narrow, prefer exporting the final annotation image at `2x` so teammates can still read the markers on mobile devices.
- Prefer a standalone HTML report with embedded preview images when feasible so teammates can open one file and see the full compare board.
- Keep the overlay preview readable: preserve the design image in original color, then recolor the full implementation frame into a red monochrome layer at a maximum effective opacity of 60%. Preserve implementation text, fills, images, and edges so the overlay reads like a true red-tinted restoration layer, not a diff mask.
- Keep user-visible tables spotlight-first. Raw `issues[]` may stay in machine files, but teammate-facing markdown and HTML should primarily present grouped `spotlights[]`.
- Keep spotlight ordering business-first: sort visible fixes by severity and human impact before pure geometric leftovers, and merge obviously repeated sibling spacing findings into one teammate-facing spotlight when they belong to the same row or group.
- When there are already enough structured `P0` and `P1` spotlights, suppress low-signal `pixel-diff` spotlights from teammate-facing output so the visible result stays focused on actionable fixes rather than scan noise.
- In focused module audits, suppress residual `pixel-diff` spotlights whenever structured findings already explain the visible defects.
- Keep side-panel wording short and human-readable. Prefer concise repair language such as `文案有误，且说明文字块位置或高度不对` instead of dumping every raw delta into the teammate-facing annotation image.
- When a spacing spotlight spans a wide group, keep its red fill lighter than node-level spotlights so it does not drown out the more important element-level defects underneath.
- For context-only spacing spotlights, prefer edge-style context markers over tinted area fills whenever that keeps the business content clearer.

## Ignore Policy

Always ignore the following if they are system or app chrome rather than business content:
- iOS status bar
- iOS home indicator area
- Android status bar
- Android bottom navigation or gesture bar
- WeChat top navigation bar
- Taobao top navigation bar
- Alipay top navigation bar
- Figma mobile or web viewer chrome such as top bars, bottom sign-up or login prompts, and floating viewer handles when the audit target is the embedded business screenshot rather than the viewer itself

When those chrome areas also include business content, ignore only the chrome sub-region and keep the business content in scope.
When the app is edge-to-edge, derive ignore masks from safe-area or window-inset information when available instead of hardcoded pixel heights.

## Team-Safe Defaults

Optimize for many internal users:
- Prefer one command or one audit entrypoint, not a multi-step manual ritual.
- For screenshot-only audits, prefer OCR-assisted line snapshots when the OCR density and confidence stay stable enough; otherwise fall back to raw pixel residuals with a warning.
- Prefer ASCII filenames even if visible titles are Chinese.
- Prefer defaults over optional flags. Only expose manual overrides for crop, ignore masks, or DPR when auto-detection is unsafe.
- Record warnings instead of silently degrading precision.
- If a codebase already uses Code Connect, variables, or design tokens, consume them instead of falling back to screenshot-only reasoning.
- When sharing the result, prefer one standalone `summary-report.html` plus the four companion files rather than requiring teammates to reconstruct paths manually.

## Common Edge Cases

- **Large Figma pages**: use `get_metadata` first, then fetch only the nodes that matter with `get_design_context`.
- **Edge-to-edge Android screens**: system bars may be transparent or translucent, so do not treat the top or bottom bar area as fixed-height content by default.
- **iOS safe-area layouts**: treat status bar and home indicator regions as safe-area exclusions unless real business content is confirmed there.
- **Dynamic web content**: hide animations, blinking carets, live timers, toasts, and ads before capturing screenshots.
- **Screenshot stability for web**: require two consecutive stable screenshots before accepting the final baseline. Wait for any lazy-loading or transition animations to settle.
- **Native automation available**: prefer element-linked ignore regions for nav bars, toasts, and transient chrome instead of raw pixel rectangles.
- **Figma access denied**: fall back only to an exported real design screenshot. Do not rebuild a synthetic design preview from structured nodes or tokens and still call it a pixel-accurate baseline.
- **Viewer screenshots from mobile web**: ignore browser chrome, Figma header bars, and bottom promotional prompts before counting issues.
- **Designer-provided annotation examples**: keep their numeric intent and exact expected values when converting them into spotlights or repair notes.
- **Structured-node snapshots from Figma and the implementation**: use them to detect radius, spacing, size, typography, and position issues that screenshot-only diff would miss.
- **Color space mismatch**: when one image is P3 and another is sRGB, normalize both to sRGB before comparison to prevent false color deltas.
- **DPR-only screenshots**: if the design team only provides 1× screenshots but the implementation is captured at 2× or 3×, warn in the report that comparison precision is degraded and recommend exporting at the correct DPR.
- **Infinite scroll / dynamic lists**: limit audit scope to the initially rendered items (e.g., first 3 screens). Mark subsequent unloaded content as `out-of-scope` rather than reporting missing elements.
- **Font fallback and font-weight rendering**: design uses `PingFang SC` but Windows falls back to `Microsoft YaHei`, producing different glyph shapes and spacing. `font-weight: 500` is visible on macOS but nearly invisible on Windows. Fix: force inject the specified font file, or use structured text comparison (content + font-size + line-height) instead of pixel-level comparison for text regions.
- **Text truncation and overflow**: `text-overflow: ellipsis` or `overflow: hidden` in implementation truncates complete text from the design. This is a functional defect but pixel comparison will flag large red areas. Fix: prioritize OCR content extraction for text regions; treat pixel differences as a secondary signal.
- **Sub-pixel rounding**: design specifies 14.5px but browser renders 15px; a 3-column layout at 33.33% each produces ±1px distribution differences in actual pixel allocation. Fix: allow ±1px tolerance for size-related properties, or compare based on structured data (e.g., Figma nodes) instead of pure pixels.
- **Web font loading timing (FOIT/FOUT)**: screenshot captures system fallback font because web font has not finished loading. Fix: force-wait for `document.fonts.ready` before capture, or inject `font-display: block` to ensure font loading completes.
- **Scrollbar occupancy differences**: Windows scrollbars occupy 17px by default while macOS does not. This causes overall layout shift in scrollable containers. Fix: uniformly hide scrollbars with `::-webkit-scrollbar { width: 0 }` before screenshot, or note scrollbar state in the report.
- **Viewport dynamic changes**: on mobile, keyboard popup changes `vh` units; PWA address bar hide/show changes viewport height. Fix: capture at fixed viewport dimensions, disable virtual keyboard (use mock input), and explicitly record `window.innerWidth/Height`.
- **Skeleton screen vs real content**: screenshot happens to capture skeleton screen instead of real content during page loading. Fix: wait for specific elements to appear (e.g., data list rendered) before capturing, rather than only waiting for `load` event.
- **Dark mode / theme switching**: system or browser dark mode causes page to auto-adapt, creating huge differences from light-mode design. Fix: force `prefers-color-scheme: light` or inject fixed theme CSS variables before capture.
- **GPU rendering differences (WebGL/Canvas)**: `<canvas>`, WebGL, and video frames render differently on different GPUs, causing pixel-level comparison to flag large red areas. Fix: use content hash or screenshot similarity threshold (SSIM > 0.95 passes) for Canvas/WebGL regions instead of pure pixel comparison.
- **Third-party iframes / components**: embedded maps, ads, or chat widgets are dynamic content that differs every screenshot. Fix: support iframe/specific class ignore regions in ignore masks, or replace third-party content with fixed stubs.
- **Input method / cursor state**: screenshot captures a blinking cursor or IME candidate box because an input field is focused. Fix: execute `document.activeElement.blur()` before capture to ensure no focus state.
- **Cache and CDN differences**: images loaded from CDN may return different versions due to A/B testing or caching causing old images. Fix: disable cache for screenshots (Playwright `bypassCSP` + `setExtraHTTPHeaders`), or uniformly use local mock images.
- **Timezone and localization**: date formats, currency symbols, and number separators differ by timezone/language settings. Fix: fix `Intl` locale and timezone (e.g., `zh-CN`, `Asia/Shanghai`), normalize displayed text before comparison.
- **Hover / Active pseudo-states**: screenshot happens to capture a button with mouse hover or an element in `:active` state. Fix: use Playwright `page.mouse.move(-1, -1)` to move mouse out of viewport, resetting all hover states.
- **Skeleton screen / loading state timing window**: API request takes 200ms; if screenshot happens within this 200ms, loading state is captured. Fix: define explicit wait conditions (specific API return, specific element appearance, loading element disappearance).

## When to Escalate

Pause and ask the user only when one of these blocks the audit:
- the design baseline and implementation screenshot do not represent the same state or page
- the width or height difference between design and implementation exceeds 20% after DPR normalization (likely not the same page or incorrect capture)
- ignored chrome cannot be separated from business content
- the screenshot is too compressed, clipped, or stretched to support pixel-level claims
- Figma access is required for structured comparison but unavailable and no exported baseline exists
- the DPR mismatch is so large that 1× vs 3× comparison would produce unreliable geometric deltas
