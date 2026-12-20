# Carousel Maker

CLI-first carousel generator with two modes:

- **LinkedIn mode** — hand-drawn Excalidraw-style slides, rough.js rendering, Caveat font. Prompt: `CAROUSEL-PROMPT.md`.
- **Instagram mode** — reference-image-themed infographics, ApexCharts data viz. Prompt: `INSTAGRAM-PROMPT.md`.

Claude Code generates the JSON, the web app renders and exports it. The web UI has a top-center toggle to switch modes.

## Workflow

1. User brings their text or points: "make a LinkedIn carousel from these notes"
2. Claude Code reads `CAROUSEL-PROMPT.md` for the schema/rules, generates JSON, saves to `carousels/{topic-slug}.json`
3. Web app (`pnpm dev`) auto-loads the latest JSON and renders Excalidraw-style slides
4. User requests changes via CLI: "change slide 3 to a comparison layout" → Claude Code edits the JSON → web auto-refreshes
5. User exports PDF/PNGs from the web UI

## Generating a Carousel

**Their content, your layout.** If they give a topic and no points, ask for the points before anything else. Keep their words and
examples; shorten, order and lay out. Write the content yourself only if they ask for a draft, and tell them it's a draft.
The same goes for the post text and hashtags. Ask before running `pnpm install`.

When asked to generate a carousel:
1. Read `CAROUSEL-PROMPT.md` for the full schema, element types, icons, viz types, and rules
2. Generate a complete `CarouselData` JSON object
3. Save to `carousels/{topic-slug}.json`
4. Run `pnpm validate` to render all slides server-side and check for layout issues
5. **Critique step**: Read the rendered PNGs from `previews/slide-*.png` and launch a critique agent to review ALL slides for:
   - Text overlapping other text/elements
   - Content crammed in top half (not using full 1350px height)
   - Elements outside safe zone (x: 60-1020, y: 80-1250)
   - Title text too long for title bar
   - Empty/broken slides (rendering failed)
   - Poor visual balance or spacing
   - Arrow/line endpoints misaligned with boxes/icons
6. Fix any issues found by the critique agent
7. Re-run `pnpm validate` to confirm fixes
8. The web app polls `carousels/` every 2 seconds and auto-loads changes

## Generating an Instagram Carousel

When asked to generate an Instagram carousel (their points first, as above):

1. Check `instagram/references/{topic-slug}/` for reference images. If empty, **ask the user to drop 1–5 aesthetic references there** before proceeding. Do not silently fall back to the default theme.
2. Read `INSTAGRAM-PROMPT.md` for the full schema, element types, chart options, and rules.
3. **Phase 1 — Extract theme**: analyze each reference image with vision. Produce `ThemeTokens` JSON and save to `instagram/themes/{topic-slug}.json`. Typography picks must come from the Google Fonts whitelist in `lib/instagram/design-system.ts` (`INSTAGRAM_GOOGLE_FONTS`).
4. **Phase 2 — Generate carousel**: produce `InstagramCarouselData` JSON and save to `instagram/carousels/{topic-slug}.json`. 7–10 slides, cover → stat-hero/quote → mixed charts + infographics → takeaway → CTA.
5. **Never fabricate statistics**. If the user didn't provide data, ask for a source — or label charts with `source: "illustrative — not real data"`.
6. Critique step: visually review the rendered slides in the web app (or the PNGs once `pnpm validate:instagram` is wired up) for:
   - Contrast violations (body text ≥ 4.5:1 vs bg)
   - Text clipping or overflow
   - Chart labels/legends cut off
   - Outlier slides that break theme coherence
   - Data that smells fabricated — flag for user confirmation
7. Fix issues. The web app polls `instagram/carousels/` every 2 seconds.

## Tech Stack

- **Framework:** Astro 7 with React islands + @astrojs/node adapter
- **LinkedIn rendering:** rough.js on HTML canvas, Caveat font (hand-drawn aesthetic)
- **Instagram rendering:** HTML/CSS + ApexCharts (react-apexcharts), theme-driven Google Fonts, lucide-react icons
- **Styling:** Tailwind CSS v4 via @tailwindcss/vite
- **Export:** jsPDF for PDF, jszip for PNG zip (via canvas.toDataURL)
- **Package Manager:** pnpm
- **No API key needed** — generation happens via Claude Code in-conversation

## Architecture

```
CAROUSEL-PROMPT.md               — LinkedIn generation prompt
INSTAGRAM-PROMPT.md              — Instagram generation prompt (theme + charts)
carousels/                       — Generated LinkedIn carousel JSON files
instagram/
  carousels/{slug}.json          — Generated Instagram carousel JSON
  themes/{slug}.json             — Theme tokens (palette, type, mood) per carousel
  themes/_default.json           — Fallback theme when no references provided
  references/{slug}/*            — Reference images that drive theme extraction

src/
  pages/
    index.astro                  — Main page (loads RootViewer)
    api/carousels/...            — LinkedIn list/load routes
    api/instagram/
      carousels/index.ts, [slug].ts        — List/load IG carousel JSON
      themes/[slug].ts                     — Load theme tokens (falls back to _default)
      references/[slug]/index.ts, [file].ts — List/serve reference images
  components/
    RootViewer.tsx               — Top-level mode switcher (LinkedIn ↔ Instagram)
    CarouselViewer.tsx           — LinkedIn viewer (rough.js)
    SlideCanvas.tsx              — LinkedIn slide renderer (canvas)
    SlidePreview.tsx              — LinkedIn navigation + thumbnails
    PostPreview.tsx              — LinkedIn post text + copy
    ExportControls.tsx           — PDF/PNG export buttons
    instagram/
      InstagramViewer.tsx        — Instagram section (themed, auto-polls)
      InstagramSlideCanvas.tsx   — Renders one IG slide via HTML/CSS + charts
      SlideStrip.tsx             — Thumbnail strip
      ThemePanel.tsx             — Shows extracted palette/type/mood tokens
      ReferencePanel.tsx         — Shows source reference images
      elements/                  — One component per element type (text, chart, shape, etc.)
lib/
  types.ts                       — LinkedIn types
  design-system.ts               — LinkedIn design tokens + rough.js config
  renderer.ts, render/primitives.ts — LinkedIn rendering pipeline
  icons.ts, icon-renderer.ts     — LinkedIn hand-drawn icons
  export.ts                      — Shared canvas → PDF/PNG export
  instagram/
    types.ts                     — Instagram types (ThemeTokens, ChartElement, etc.)
    design-system.ts             — Role-based type sizing + theme-aware chart defaults
```

## Design System

- **Slide:** 1080 x 1350px portrait (4:5), 8px grid
- **Safe zone:** 60px left/right, 80px top, 100px bottom
- **Palette:** Dark navy (#1a1a2e) bg, 7 accents (teal, orange, purple, green, pink, yellow, blue)
- **Font:** Caveat at 96/64/48/40/32/28/24px
- **rough.js:** roughness=0.8, bowing=1, seed=42
- **Fills:** solid (primary), hachure (secondary), cross-hatch, dots, none
- **Icons:** 38 DevOps/Cloud/AI icons as simplified SVG paths

## 13 LinkedIn Visualization Types

title, flow, architecture, sequence, comparison, hierarchy, timeline, list, metrics, conceptMap, layers, matrix, cta

## 10 Instagram Visualization Types

cover, stat-hero, quote, chart-feature, chart-split, infographic-grid, feature-list, process, takeaway, cta

## Commands

```bash
pnpm dev          # Start Astro dev server (lightweight viewer)
pnpm build        # Production build
pnpm preview      # Preview production build
pnpm validate     # Render all slides to previews/, run layout checks
```
