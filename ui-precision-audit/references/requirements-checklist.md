# Requirement Checklist

Use this checklist to verify whether the skill still matches the user's stated intent before shipping an updated version.

## Stable Team Deliverables

- Always output exactly five teammate-facing files:
  - `summary-report.md`
  - `issue-annotated.png`
  - `overlay-preview.png`
  - `dev-fix.md`
  - `summary-report.html`
- Keep filenames, report section order, HTML panel order, and base annotation colors stable across runs.
- Prefer one standalone `summary-report.html` plus the four companion files so teammates can open one file and immediately review the audit.

## Precision Goals

- Prioritize structured comparison over screenshot-only comparison whenever Figma node data, implementation node snapshots, CSS, or design tokens are available.
- For any audit that claims pixel accuracy, require a real design-side screenshot or direct Figma screenshot. Do not synthesize or rebuild a design preview from structured nodes and still treat it as a pixel baseline.
- When capture can be automated, prefer stable module-level capture with robust locators over manual full-page screenshots.
- When the implementation is a native app under automation, prefer Appium page source, element rects, and element screenshots over blind full-screen raster-only capture.
- Prefer one OCR-assisted screenshot entrypoint so teammates can bootstrap screenshot-only audits without hand-stitching OCR and compare commands.
- Provide a deterministic way to bootstrap Appium mappings so teammates do not need to hand-write every native key from raw XML.
- When the native actual side starts from Appium XML, convert it into the shared snapshot schema before compare instead of hand-writing `actual_snapshot.json`.
- Prefer one native entrypoint that can bootstrap mapping, convert XML, and run compare without requiring teammates to stitch multiple commands together.
- When the user only cares about one business block, prefer a module focus key so the compare scope collapses to that target instead of the whole page.
- Keep teammate-facing findings focused on actionable properties:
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
- Treat screenshot residuals as confirmation, not the primary source of truth, when structured evidence exists.
- When only screenshots are available, warn that spacing, radius, and tiny geometry claims have lower confidence.

## Ignore Rules

- Never report system chrome as a business defect.
- Ignore:
  - iOS status bar
  - iOS home indicator area
  - Android status bar
  - Android bottom gesture or navigation area
  - WeChat top navigation chrome
  - Taobao top navigation chrome
  - Alipay top navigation chrome
  - Figma mobile or web viewer chrome, including top bars, floating handles, and bottom sign-up or login prompts
- When safe-area or window-inset information exists, derive ignore regions from that structure instead of using fixed bar heights.

## Annotation Readability

- Keep numeric markers readable on mobile screenshots.
- Prefer outer gutters and a pure annotation image over drawing long text inside the screenshot.
- Keep the visible badge radius at or above `44px` in source-space before any optional `2x` export scaling.
- Export narrow source frames at `2x` so teammates can still read the output on phones.
- Use lighter context highlights for wide spacing-group findings so they do not drown out node-level defects, and prefer edge-only context markers over tinted fills when possible.
- Keep detailed prose out of `issue-annotated.png`; put the full explanation in markdown, HTML, and the fix document instead.

## Overlay Rules

- Keep the design layer in original color.
- Recolor the full implementation layer into red monochrome only.
- Keep implementation text, fills, images, and contour lines visible after recoloring.
- Cap the effective implementation overlay opacity at `60%`.
- Avoid turning the whole preview into a pink background wash.

## Teammate-Facing Output

- Keep visible spotlights business-first and human-readable.
- Merge sibling title, description, icon, and local layout issues into one spotlight when they obviously belong to the same component.
- Merge repeated same-row spacing findings into one container-level spotlight.
- Suppress low-signal `pixel-diff` spotlights when structured `P0` and `P1` findings already explain the real problems.
- In focused module audits, keep residual pixel spotlights extremely sparse so the visible result still reads like a repair list.
- Keep the annotation side panel short: one repair-oriented sentence per spotlight.

## Team-Safe Operation

- Prefer one deterministic entrypoint and fixed defaults.
- Record warnings instead of silently degrading.
- Run `scripts/quick_validate.py` before packaging or sharing the skill.
- Prefer a repeatable regression smoke such as `scripts/regression_smoke.py` before calling the skill “ready”.
- Prefer a release script that validates source, runs smoke, refreshes the installed skill copy, validates the installed copy, and only then exports the zip.
- Keep a regression expectation baseline so teammate-facing spotlight titles and counts do not drift silently between releases.
- Re-run a regression sample after changing compare or rendering logic.
- Sync the installed skill copy and the exported zip after every meaningful update.
