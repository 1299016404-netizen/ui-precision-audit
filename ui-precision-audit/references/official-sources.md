# Official Sources

Use this file as the rationale layer behind the skill. Prefer these sources over ad hoc blog posts.

## Figma MCP

- Figma MCP tools:
  - `get_design_context` returns design context for a layer or selection
  - `get_variable_defs` returns variables and styles such as colors, spacing, and typography
  - `get_screenshot` preserves layout fidelity
  - `get_metadata` returns a sparse outline and is useful when `get_design_context` would be too large
  Source: Figma Developer Docs, "Tools and prompts"
  Link: https://developers.figma.com/docs/figma-mcp-server/tools-and-prompts/

- Code Connect improves consistency by including real implementation details from the codebase.
  Source: Figma Developer Docs, "Code Connect integration"
  Link: https://developers.figma.com/docs/figma-mcp-server/code-connect-integration/

- Figma recommends components, Code Connect, variables, semantic names, and Auto Layout for better consistency.
  Source: Figma Developer Docs, "Structure your Figma file for better code"
  Link: https://developers.figma.com/docs/figma-mcp-server/structure-figma-file/

- Figma skill guidance recommends reusable instruction sets, templates, and documented edge cases for consistency.
  Source: Figma Developer Docs, "Create skills for the Figma MCP server"
  Link: https://developers.figma.com/docs/figma-mcp-server/create-skills/

## Playwright Screenshot Stability

- `page.screenshot` supports `animations`, `mask`, `maskColor`, `scale`, and `style`.
- `style` can hide unstable elements and pierces Shadow DOM and inner frames.
- `scale: "device"` preserves device pixels for high-DPI screenshots.
  Source: Playwright API docs for `page.screenshot`
  Link: https://playwright.dev/docs/api/class-page

- Playwright documents element-level screenshots via `locator.screenshot()`, which clips capture to the element box and is preferable when the audit target is a single module rather than the full page.
  Source: Playwright docs, "Screenshots"
  Link: https://playwright.dev/docs/screenshots

- Playwright also documents that locator-based screenshots are preferred over older element-handle screenshots, and that locator tooling prioritizes robust locators such as role, text, and test id instead of brittle DOM chains.
  Sources:
  - Playwright docs, "ElementHandle"
    Link: https://playwright.dev/docs/next/api/class-elementhandle
  - Playwright docs, "Test generator"
    Link: https://playwright.dev/docs/codegen

- `toHaveScreenshot()` waits until two consecutive page screenshots are stable before comparing.
- `stylePath`, `mask`, `maxDiffPixels`, `maxDiffPixelRatio`, and `threshold` are available in screenshot assertions.
  Source: Playwright API docs for `PageAssertions`
  Link: https://playwright.dev/docs/api/class-pageassertions

## Match Levels and Dynamic Regions

- Applitools documents region-level match modes so different parts of the same screen can use different comparison methods.
- A practical example in the docs is keeping the page at `STRICT` while downgrading a noisy region to `LAYOUT` instead of ignoring it completely.
  Source: Applitools Help Center, "Match Regions"
  Link: https://help.applitools.com/hc/en-us/articles/360007188151-Match-Regions

- Applitools documents floating regions for content that is valid but allowed to move within a tolerance box.
- The docs explicitly note that floating regions are useful for shifting content and that they are separate from `LAYOUT` comparisons.
  Sources:
  - Applitools Help Center, "Testing of floating UI elements"
    Link: https://help.applitools.com/hc/en-us/articles/360006915292-Testing-of-floating-UI-elements
  - Applitools Help Center, "Dealing with shifting content"
    Link: https://help.applitools.com/hc/en-us/articles/360006915372-Dealing-with-shifting-content

- Applitools documents scoped region checks for scrollable elements instead of relying only on full-page captures.
  Source: Applitools Help Center, "CheckRegion in scrollable elements"
  Link: https://help.applitools.com/hc/en-us/articles/360006915032-CheckRegion-in-scrollable-elements

- BrowserStack Percy documents region rules such as `Ignore all`, `Layout`, `Intelli Ignore`, and `Standard (Pixel-based)`, and warns that linked element regions adapt better across browsers and widths than fixed coordinates.
  Source: BrowserStack Docs, "Define regions"
  Link: https://www.browserstack.com/docs/percy/set-regions/define-regions

- Percy also documents defining regions in code, including element-linked regions, pixel thresholds, and automated handling for ads, banners, and carousels.
  Source: BrowserStack Docs, "Define regions via code"
  Link: https://www.browserstack.com/docs/percy/set-regions/regions-examples

- Percy documents scoped element screenshots, where `scope` captures only the target element instead of the full page. This is useful when the audit target is a dense business module and full-page chrome would dilute precision.
  Source: BrowserStack Docs, "Screenshot a single element with scope"
  Link: https://www.browserstack.com/docs/percy/percy-snapshot-config/screenshot-single-element

- Percy documents snapshot configuration such as `device-pixel-ratio`, `ignore-regions`, `consider-regions`, and custom Percy CSS, which supports a more deterministic capture baseline than ad hoc screenshots.
  Source: BrowserStack Docs, "Percy configuration options"
  Link: https://www.browserstack.com/docs/percy/references/config-options

- Percy documents screenshot stabilization as a first-class concern, including freezing animations, handling dynamic data, sticky elements, lazy loading, videos, and responsive widths.
  Sources:
  - BrowserStack Docs, "Stabilize screenshots"
    Link: https://www.browserstack.com/docs/percy/stabilize-screenshots/overview
  - BrowserStack Docs, "Handle dynamic data"
    Link: https://www.browserstack.com/docs/percy/stabilize-screenshots/dynamic-data
  - BrowserStack Docs, "Responsive Visual Testing"
    Link: https://www.browserstack.com/docs/percy/visual-testing-workflows/view-percy-build-results/responsive-testing

- BrowserStack also documents that native-app stabilization does not magically remove dynamic content and instead recommends explicit ignore regions or Appium-level stabilization for moving zones.
  Source: BrowserStack Docs, "Screenshot Stabilization for Native apps"
  Link: https://www.browserstack.com/docs/app-percy/stabilize-screenshots/ss-native-apps

- BrowserStack documents ignore regions for native Appium screenshots via XPath, accessibility id, element handles, and custom pixel boxes. This supports more stable exclusion of nav bars, toasts, and transient native chrome than hardcoded screenshot math alone.
  Source: BrowserStack Docs, "Ignoring Dynamic Elements"
  Link: https://www.browserstack.com/docs/app-percy/stabilize-screenshots/ignore-dynamic-elements

- The Appium WebDriver reference exposes commands such as page source, element rect, and element screenshot. Those APIs are a stronger basis for native audit structure and module-scoped capture than blind full-screen raster comparison alone.
  Source: Appium Docs, "WebDriver API Reference"
  Link: https://appium.io/docs/en/latest/reference/api/webdriver/

## Pixel Diff

- `pixelmatch` defaults:
  - `threshold: 0.1`
  - `includeAA: false`
  - `diffMask` is available for transparent diff masks
- `includeAA: false` means anti-aliased pixels are ignored by default.
  Source: mapbox/pixelmatch README
  Link: https://github.com/mapbox/pixelmatch

## OCR and Layout Detection

- Tesseract documentation emphasizes that OCR quality depends heavily on preprocessing such as rescaling, binarization, noise removal, dilation or erosion, deskewing, borders, and choosing the correct page segmentation mode.
- The docs also explicitly recommend different segmentation modes when OCR is being applied to small regions instead of full pages.
  Source: Tesseract User Manual, "Improving the quality of the output"
  Link: https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html

- PaddleOCR documents layout detection as a dedicated module and shows direct integration of layout-area detection into projects, which is relevant when screenshot-only audits need pseudo-structure before OCR or per-region comparison.
  Source: PaddleOCR Documentation, "Layout Detection"
  Link: https://www.paddleocr.ai/main/en/version3.x/module_usage/layout_detection.html

- RapidOCR documents a lightweight OCR path built on ONNXRuntime and position-aware text results, which is useful when screenshot-only audits need line boxes but the environment does not have a system Tesseract executable configured.
  Source: RapidOCR Docs, "Install" and "Usage"
  Links:
  - https://rapidai.github.io/RapidOCRDocs/install_usage/rapidocr/install/
  - https://rapidai.github.io/RapidOCRDocs/v2.1.0/install_usage/rapidocr/usage/

## System Bar and Safe Area Guidance

- Android 15 edge-to-edge:
  - status bar is transparent
  - gesture navigation bar is transparent
  - three-button navigation bar is translucent unless contrast enforcement is disabled
  Source: Android Developers, "Android system bars" and "About system bar protection"
  Links:
  - https://developer.android.com/design/ui/mobile/guides/foundations/system-bars
  - https://developer.android.com/develop/ui/compose/layouts/system-bars

- Android window insets:
  - content can draw behind system bars
  - system bars are part of window insets and should not be assumed to be fixed content areas
  Source: Android Developers, "Lay out your app within window insets"
  Link: https://developer.android.com/develop/ui/views/layout/insets

- Apple safe areas:
  - `safeAreaInsets` reflects the area not covered by status bar, navigation bars, tab bars, toolbars, or other ancestors
  - the root view safe area accounts for the status bar and other visible bars
  Source: Apple Developer Documentation, `UIView.safeAreaInsets`
  Link: https://developer.apple.com/documentation/uikit/uiview/safeareainsets

- Apple status bar guidance:
  - a status bar appears at the upper edge of the screen and shows time, cellular, Wi-Fi, and battery
  - do not imply that content beneath it is interactive
  Source: Apple Human Interface Guidelines, "Status bars"
  Link: https://developer.apple.com/design/human-interface-guidelines/status-bars

## How To Apply These Sources

- Use Figma structured data before raster-only reasoning.
- Use Code Connect when available to reduce component guessing.
- For web capture, prefer Playwright with stable screenshot settings rather than generic browser screenshots.
- For pixel diff, keep anti-alias handling explicit and keep the diff output mask separate from the user-facing annotation.
- For mobile chrome, derive ignore regions from safe-area or inset information when available, especially on edge-to-edge screens.
- Use region match modes instead of one global diff strategy:
  - `strict` for text, icons, typography, radius, borders, shadows, and color-critical business UI
  - `layout` for wide spacing groups, moving blocks, and regions where shape or flow matters more than exact pixels
  - `exact` or pixel-level residual review for tiny high-risk visual leftovers only
- Prefer element-linked or structured regions over raw coordinates whenever possible.
- Prefer explicit capture configuration such as DPR, ignore regions, consider regions, and stable CSS over informal manual screenshots when the page can be automated.
- When the audit target is one dense module, prefer scoped or element-level capture over full-page capture so chrome and unrelated sections do not dilute the compare signal.
- For native app screenshots, prefer element-linked ignore regions or accessibility-id based ignore rules over raw pixel rectangles whenever automation access exists.
- For native app audits under automation, prefer exporting Appium page source plus element rects, and capture element screenshots when the target is a single card or module.
- Convert Appium page source into the same deterministic snapshot schema consumed by the compare engine so web and native audits share one issue model and one rendering pipeline.
- When screenshot-only input is unavoidable, add OCR and layout detection before falling back to pure raster reasoning.
