# Module-First Alignment Reference

Use this reference when screenshot-only audits need to align a dense business module, especially when the design and implementation screenshots have different heights, safe-area offsets, or extra/missing vertical coverage.

## Core Rule

Prefer the business main container or requested module over full-screen top-left alignment. The stable comparison target is the largest common business area, not the outer screenshot bounds.

## When To Apply

Apply this mode when any of these are true:

- The user asks for `模块最大公共区域`, `业务主容器`, `模块优先`, or similar wording.
- The screenshots are the same width but have different heights.
- System chrome, safe-area, top bars, or bottom capture edges could dominate full-frame alignment.
- A major image asset differs, so image pixels would pull alignment away from matching text and containers.
- The user wants the actual/development layer to be allowed to extend outside the design screenshot in the overlay.

Do not apply strong pixel conclusions if the design and actual screenshots appear to be different pages, different states, or scaled captures.

## Alignment Priority

Apply ignore masks before alignment. Then rank anchors in this order:

1. Same OCR or visible text lines in the business module, such as city, dates, card titles, section titles, or button labels.
2. Main business container edges, large rounded cards, search capsules, button rows, and repeated card grids.
3. Similar text lines or repeated layout blocks.
4. Image frame geometry.
5. Image content pixels, only as weak supporting evidence.

Treat known mismatched business values, such as `1人` versus `2人`, as issue candidates rather than strong alignment anchors.

## Maximum Common Region

Search translations using the module area rather than the full screen. Prefer the candidate that maximizes:

- Continuous overlap area inside the business module.
- Matching text baselines.
- Container and card edge correlation.
- Local structural similarity after ignored areas are removed.
- Effective non-ignored pixel coverage.

If close candidates tie, choose the larger overlap. If still tied, choose the candidate with better main-container top and title alignment.

## Union Canvas Overlay

Never crop the actual layer to the design bounds. Build the aligned canvas as the union of design and actual:

```text
canvas_left = min(0, actual_dx)
canvas_top = min(0, actual_dy)
canvas_right = max(design_width, actual_dx + actual_width)
canvas_bottom = max(design_height, actual_dy + actual_height)
```

Keep the design layer in original color. Recolor the actual layer as red monochrome, preserving luminance, text, fills, images, and edges. The default maximum effective actual opacity remains `60%`, unless the user requests a different value. If a different value is used, record it in the report, for example `sources.overlay_actual_max_opacity = "50%"`.

Classify areas after alignment:

- `overlap`: compare normally.
- `design-only`: design exists but actual does not cover it.
- `actual-only`: actual extends beyond the design.
- `ignored`: system or platform chrome, not business content.

## Reporting Requirements

Record these fields in `internal/report.json` whenever this mode is used:

- `sources.alignment_method = "module-first-maximum-common-region"`
- `sources.alignment_dx`
- `sources.alignment_dy`
- `sources.alignment_confidence`
- `sources.alignment_focus = "business-module"` or a more specific focus key
- `sources.alignment_anchors`
- `sources.overlap_bbox`
- `sources.union_canvas_bbox`
- `sources.overlay_actual_max_opacity` when the overlay opacity differs from the default

Mention the alignment method, offset, confidence, key anchors, and any `design-only` or `actual-only` coverage in the Markdown and HTML reports.

## Scope Boundary

Stable defaults belong here. Page-specific choices belong in the task spec or user request, including:

- Exact module focus wording.
- Manual anchor coordinates.
- Overlay opacity below the default.
- Annotation mask strength.
- Whether low-signal background texture should be reported.
