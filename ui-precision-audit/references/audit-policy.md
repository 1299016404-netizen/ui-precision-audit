# Audit Policy

Use this policy to keep issue counting, ignore masks, and precision judgments stable across runs.

Before shipping an updated skill, cross-check the current compare path against `references/requirements-checklist.md` so precision improvements do not accidentally break output stability or teammate readability.

## Evidence Priority

Use evidence in this order:

1. Figma structured node data, exported CSS, or design tokens
2. designer-provided annotation images or accepted issue notes when available
3. DOM or native view structure when available
4. OCR or extracted text
5. Raster diff after alignment

If Figma is available, compare these properties from structured data before relying on screenshots:
- text
- icon
- font size
- font weight
- line height
- letter spacing
- color
- fill and stroke
- position
- size
- spacing
- radius
- shadow

Preferred Figma pull order:
- `get_metadata` first for large pages or multi-section frames
- `get_design_context` for the target nodes only
- `get_variable_defs` for token names and values
- `get_screenshot` for final visual confirmation
- `get_code_connect_map` when Code Connect exists and a framework label is known

Important precision rule:
- structured node data and tokens can explain issues, but they cannot replace a real screenshot baseline for pixel-level auditing
- if the design-side screenshot cannot be fetched or exported, stop the pixel-accurate audit and request an exported design screenshot instead of rebuilding a synthetic preview from structure

Use raster diff to confirm what the user will actually see, not as the only source of truth.

## Ignore Presets

Ignore these regions before alignment, OCR, and issue counting:

### iOS
- top status bar area: time, signal, Wi-Fi, battery, notch, Dynamic Island
- bottom home indicator safe area

### Android
- top status bar area: system icons, carrier, clock
- bottom system navigation or gesture area

### App Chrome Presets
- WeChat top navigation chrome
- Taobao top navigation chrome
- Alipay top navigation chrome
- Figma mobile or web viewer chrome

Default behavior:
- ignore only chrome, not business modules
- if a business card starts below the nav bar, keep the card in scope
- never emit issues from ignored regions
- never draw annotation labels inside ignored regions unless there is no safe alternative
- when safe-area or window-inset data is available, derive ignore regions from it instead of hardcoded bar heights
- when the screenshot comes from a shared design viewer, ignore viewer headers, bottom promotional prompts, and floating viewer handles unless the user explicitly wants to audit the viewer itself
- when Appium or another native automation layer can target real elements, prefer element-linked ignore regions over raw screenshot pixel rectangles

Important mobile nuance:
- Android 15 edge-to-edge makes the status bar and gesture navigation bar transparent by default, while three-button navigation is translucent
- iOS safe areas account for the status bar and other visible bars
- therefore, do not assume the top and bottom chrome can be handled with one fixed pixel constant across devices

## Browser Capture Stability

When the implementation baseline comes from a live page, prefer Playwright screenshot capture over ad hoc manual screenshots.
When the audit target is a single dense business module, prefer scoped or per-element capture over full-page capture if the automation stack supports it.
Prefer stable locators such as test ids, roles, or robust text anchors when using element-level capture. Avoid brittle long CSS or XPath chains when a stable locator exists.
When structured snapshots exist, prefer a focus key or module key for one-card audits so alignment, diffing, and teammate-facing outputs stay centered on the business target instead of unrelated surrounding content.

Recommended settings:
- `animations: "disabled"`
- `scale: "device"`
- `mask` for ignored chrome and unstable widgets
- `style` or `stylePath` to hide timers, cursors, blinking carets, ads, and transient overlays
- `png` output only

If Playwright test runner is available, prefer screenshot assertions that wait for two consecutive stable screenshots before comparing.
If Playwright test runner is not available, emulate the same idea: take repeated screenshots and accept the baseline only after two consecutive captures are identical or differ only within the approved noise threshold.

## Native App Capture Stability

When the implementation baseline comes from a native app under automation, prefer Appium structure and element-targeted capture over blind full-screen screenshots.
When the audit target is one dense card or one business block, prefer element screenshots over whole-screen captures if the automation stack supports it.
Prefer stable accessibility ids or test ids when targeting native elements.

Recommended inputs when Appium is available:
- `getPageSource` or an equivalent exported native tree for actual-side structure
- element rects for precise position and size claims
- element screenshots for module-scoped compare baselines
- linked ignore regions for nav bars, toasts, and transient native chrome

Practical team path:
- bootstrap a starter mapping file from Appium XML instead of hand-writing every resource id or accessibility id
- convert Appium XML into the shared `snapshot.json` schema before compare so the same deterministic compare engine can be reused across web and native
- preserve stable keys with a mapping file when resource ids or accessibility ids differ from design-side keys

## Pixel Precision Rules

### Screenshot Quality
- Prefer 2x or 3x captures.
- Allow 1x captures only with an explicit warning in the report.
- Reject visibly compressed, blurred, or stretched screenshots for pixel-level claims.
- Reject synthetic or reconstructed design previews as pixel baselines, even when they were derived from Figma structure or variables.

### Alignment
- Normalize both sides to the same DPR before diffing.
- Align using translation first.
- Add scaling only when the source evidence shows the screenshots were captured at different DPRs or viewport scales.

### Comparison Granularity

Compare at node level whenever possible. One issue should correspond to one node-property pair after deduplication.

Track these properties:
- `text`
- `icon`
- `color`
- `typography`
- `position`
- `size`
- `spacing`
- `radius`
- `border`
- `shadow`
- `pixel-diff`

### Pixel Diff Engine

If `pixelmatch` is used, keep these defaults explicit:
- `threshold: 0.1`
- `includeAA: false`
- `diffMask: true` for machine diff masks

Do not use raw full-frame red overlays as a user-facing deliverable. Keep the user-facing annotation separate from the machine diff mask.
When structured node mapping is available, suppress residual components that mostly stay inside already-mapped nodes unless they remain large enough to indicate a real unmodeled visual defect.
When screenshot-only input is unavoidable, try OCR or extracted text first so screenshot audits can at least recover line-level text structure before falling back to pure raster residuals.

## Severity Rules

### `P0`

Use `P0` for:
- wrong text, wrong number, wrong label, wrong icon meaning
- missing or extra business element
- wrong state causing a misleading business conclusion

### `P1`

Use `P1` for clearly visible UI defects, including:
- line wrap, truncation, or line-count changes
- wrong icon asset when the meaning is unchanged but the visual is incorrect
- wrong font weight, font size, or typography style that is clearly visible
- position, spacing, or size drift of `>= 3px`
- visible color mismatch
- visible radius mismatch of `>= 2px`
- wrong border thickness or missing border
- repeated `1px` drift across a component group when it changes the visual rhythm
- clearly wrong safe-area padding or inset handling that changes visible layout

### `P2`

Use `P2` for low-risk but real deviations, including:
- reproducible `1px` to `2px` size, position, spacing, or radius differences
- small residual raster differences after structured checks
- low-risk edge noise that should be reviewed but not block acceptance by itself

Do not convert ignored chrome differences into `P2`.

## Deduplication Rules

- Merge duplicate boxes produced by the same underlying node and property.
- Keep separate issues when one node has separate defects in different properties.
- Prefer one node-level spotlight for the same element's text, position, size, radius, border, shadow, or typography drift instead of scattering them across multiple user-facing labels.
- If a copy error causes line-wrap change, keep:
  - one `P0` text issue for the semantic mismatch
  - one `P1` layout issue only when the wrap change remains visually important after the text is corrected
- After raw deduplication, you may build a smaller user-facing spotlight set for reporting and annotation when several raw issues describe one obvious human-readable defect. Keep the raw issues in `issues[]` and put grouped findings in `spotlights[]`.
- If a designer annotation or issue note already groups several raw mismatches into one named problem, preserve that grouped wording in `spotlights[]` instead of re-splitting it into awkward user-facing labels.

## Stable Sorting

After deduplication, sort:

1. raw `issues[]`: by top edge `y`, then left edge `x`, then property priority
2. user-facing `spotlights[]`: by severity, then business impact, then layout order

Property priority is fixed:

1. `text`
2. `icon`
3. `color`
4. `typography`
5. `position`
6. `size`
7. `spacing`
8. `radius`
9. `border`
10. `shadow`
11. `pixel-diff`

For user-facing `spotlights[]`, business impact priority is fixed:

1. `text` or `icon`, including missing or extra business elements
2. `typography`, `color`, `border`, `shadow`, `radius`
3. `position`, `size`
4. `spacing`
5. `pixel-diff`

If structured `P0` or `P1` spotlights already fill the visible shortlist, drop low-signal `pixel-diff` spotlights from teammate-facing output before truncating the list.
In focused module audits, keep at most one residual `pixel-diff` spotlight once the main structured defects are already visible, so the teammate-facing result stays concise.

## Match Mode Policy

Use a region-level match mode for user-facing `spotlights[]` and machine-readable summaries:

- `strict`
  - default for `text`, `icon`, `typography`, `color`, `radius`, `border`, and `shadow`
  - use when the business meaning or visual token itself is wrong
- `layout`
  - default for wide spacing groups and layout-only spotlights such as `position` or `size`
  - use when the main risk is flow, rhythm, or alignment rather than exact pixels
- `exact`
  - reserve for `pixel-diff` and tiny residual regions that still matter after structured checks

Do not apply one global mode to the whole page when structure is available. Prefer mixing `strict`, `layout`, and `exact` by region.
When a region is expected to shift within a tolerance window, prefer a layout-style or floating-region interpretation over downgrading the whole page.

## Fix Suggestion Rules

- Prefer concrete CSS or native-property suggestions when the mapping is clear.
- If the implementation technology is unknown, keep suggestions generic but actionable.
- Include measured deltas in every fix note.
- If the cause is uncertain, write `疑似原因：待确认` instead of guessing.
- If a designer annotation provides an exact target such as `72px`, `#FFE033`, `Bold`, or a replacement asset URL, preserve that exact value in the spotlight summary and fix suggestion.

## Operational Defaults

Optimize for many internal users:
- required inputs should be only `design_source`, `actual_source`, and `platform`
- keep `ignore_system_ui=auto`, `dpr=auto`, and `output_dir=deliverables/` as defaults
- accept `annotation_source` as an optional but high-value input
- expose manual overrides only for crop, ignore masks, viewport mismatch, and DPR mismatch
- keep output filenames in ASCII for cross-platform safety
- keep teammate-facing spotlight count small enough to review in one screen while still preserving the highest-value fixes

## Fallback Policy

If Figma access fails:
- prefer an exported design screenshot that matches the implementation state
- lower confidence for color, radius, and spacing claims that depend on structured design data
- record the limitation in both markdown and HTML reports
- if Code Connect or token mappings are unavailable, record that the comparison fell back to screenshot and OCR evidence
