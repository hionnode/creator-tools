# Instagram Carousel Generation Prompt

Claude Code reads this when asked to generate an **Instagram** carousel. This is the counterpart to `CAROUSEL-PROMPT.md` (LinkedIn) but for a very different visual medium: **data-driven infographics** with ApexCharts, driven by a **theme extracted from reference images**.

---

**The words come from the person.** If they gave no text or points, ask for them first. Don't add advice, numbers or claims they
didn't give you, unless they asked for a draft.

## Inputs Required

Before generating, confirm the user has provided:

1. **Topic** — the subject (e.g., "how creators are monetizing in 2026", "5 habits of deep-focus engineers").
2. **Reference images** — 1–5 images in `instagram/references/{topic-slug}/`. If missing, ASK the user to drop them in before proceeding. Do not silently fall back to a built-in theme.
3. **Audience/tone** — optional (creator, founder, technical, wellness, finance). Shapes copywriting register.
4. **Format** — `portrait` (1080×1350, default) or `square` (1080×1080).

---

## Workflow

1. **Extract theme** from references → write `instagram/themes/{topic-slug}.json`
2. **Generate carousel JSON** → write `instagram/carousels/{topic-slug}.json`
3. **Validate** with `pnpm validate:instagram {topic-slug}` (renders each slide to `instagram/previews/{topic-slug}/slide-NN.png` via headless browser)
4. **Critique** rendered PNGs with a critique agent — check contrast, overflow, chart readability, theme coherence, fabricated-data smell
5. **Fix** issues and re-validate
6. The web app polls `instagram/carousels/` every 2 seconds and auto-loads changes

---

## Phase 1 — Extract Theme from Reference Images

Analyze EACH reference image with your vision capability. Produce a `ThemeTokens` JSON and save to `instagram/themes/{topic-slug}.json`:

```json
{
  "palette": {
    "bg": "#hex",
    "surface": "#hex",
    "textPrimary": "#hex",
    "textSecondary": "#hex",
    "accent": ["#hex", "#hex", "#hex", "#hex", "#hex"],
    "chartSeries": ["#hex", "#hex", "#hex", "#hex", "#hex"]
  },
  "typography": {
    "display": "Google Font name",
    "displayWeight": 700,
    "body": "Google Font name",
    "bodyWeight": 500,
    "scale": "compact" | "balanced" | "dramatic",
    "letterSpacing": "tight" | "normal" | "wide",
    "textTransform": "none" | "uppercase"
  },
  "mood": {
    "density": "airy" | "balanced" | "dense",
    "contrast": "low" | "medium" | "high",
    "cornerRadius": 0 | 8 | 16 | 24 | 9999,
    "shadows": "none" | "soft" | "hard",
    "grain": true,
    "era": "editorial" | "brutalist" | "swiss" | "y2k" | "organic" | "techno"
  },
  "composition": {
    "gridFeel": "magazine" | "poster" | "card" | "minimal",
    "accentGraphics": ["blob", "grid", "halftone", "ascii", "noise", "none"],
    "chartPersonality": "flat-minimal" | "bold-filled" | "line-elegant" | "neon-glow" | "organic"
  },
  "sourceNotes": "1–3 sentences explaining what you saw in the references and why these tokens match."
}
```

### Extraction rules

- **Colors**: sample *dominant brand colors* from image regions — don't average. Pick 5 accents that feel distinct at small sizes. Chart series should be ordinally readable (first = strongest, fifth = subtlest).
- **Fonts**: identify font *class*, not exact name, then map to one of these Google Fonts (so we can load them reliably): `Inter`, `Space Grotesk`, `Fraunces`, `DM Sans`, `Archivo`, `Crimson Pro`, `JetBrains Mono`, `Playfair Display`, `Bricolage Grotesque`, `Instrument Serif`, `Syne`, `IBM Plex Mono`.
- **Mood**: infer from white-space ratio, corner treatment, image grain, saturation.
- **Contrast check**: verify bg ↔ textPrimary clears 4.5:1. If a reference has low contrast, bump textPrimary toward white/black to stay legible.
- **Confidence**: if fewer than 3 references, explicitly mark extrapolated tokens in `sourceNotes` so the user can review.

---

## Phase 2 — Generate Carousel JSON

Output matches `InstagramCarouselData`. Save to `instagram/carousels/{topic-slug}.json`.

```jsonc
{
  "topic": "string",
  "format": "portrait" | "square",
  "themeSlug": "{topic-slug}",
  "slides": [ /* InstagramSlide */ ],
  "caption": "Instagram caption (150–300 chars, hook first line, one question, 3–5 hashtags)",
  "hashtags": ["string"],
  "metadata": {
    "slideCount": 7,
    "generatedAt": "ISO-8601",
    "model": "claude-code",
    "referenceCount": 3
  }
}
```

### Canvas

- **Portrait** (default): 1080×1350
- **Square**: 1080×1080
- **Safe zone**: 64px on all sides (Instagram crops ~24px; leave breathing room)
- **Grid**: 8px

### Slide Structure (7–10 slides)

1. **Slide 1** — `vizType: "cover"`. Big hook. High contrast. One hero number OR one provocative statement. No charts.
2. **Slide 2** — `vizType: "stat-hero"` or `"quote"`. Pattern interrupt.
3. **Slides 3 to N-2** — mix of chart + infographic slides. **Never repeat a `vizType` back-to-back.**
4. **Slide N-1** — `vizType: "takeaway"`. 3–5 bullet summary.
5. **Slide N** — `vizType: "cta"`. Follow/save/share prompt. Visual rhythm matches the cover so the loop feels closed.

### Visualization Types

| vizType | Typical layout | Key elements |
|---|---|---|
| `cover` | Full-bleed headline, optional shape | 1 textBlock (headline), 0–2 shapes, 0–1 image |
| `stat-hero` | Giant number centered, small context | 1 stat, 1–2 textBlocks |
| `quote` | Oversized pull quote, small attribution | 1 textBlock (italic), 1 textBlock (caption) |
| `chart-feature` | One chart dominates (~70% of slide) | 1 chart, 2 textBlocks |
| `chart-split` | Two charts side by side, OR chart + narrative | 2 charts OR 1 chart + 2–3 textBlocks |
| `infographic-grid` | 2×2 or 2×3 grid of stats/icons | 4–6 stat/iconBadge, 1 headline |
| `feature-list` | 3–5 item vertical list, icon+title+one-liner | 1 headline, 3–5 (iconBadge + textBlock) pairs |
| `process` | Numbered steps, vertical or horizontal | 1 headline, 3–6 step groups |
| `takeaway` | "What to remember" with 3–5 bullets | 1 eyebrow, 1 headline, 3–5 textBlocks |
| `cta` | Follow/save prompt matching cover | 1 headline, 1 subhead, optional iconBadge row |

---

## Element Types

All elements share: `{ id, type, x, y }` where coordinates are top-left of the element's bounding box. IDs follow `s{slideNum}-{kind}{n}` (e.g., `s3-chart1`).

### `chart`
```ts
{
  id, type: "chart",
  x, y, width, height,
  chartType: "bar" | "column" | "donut" | "pie" | "line" | "area" | "radialBar" | "heatmap" | "treemap" | "polarArea",
  series: ApexCharts.ApexAxisChartSeries | number[],  // pass-through to ApexCharts
  categories?: string[],
  options?: Partial<ApexOptions>,                      // merged OVER theme defaults
  caption?: string,                                    // rendered below chart
  source?: string                                      // small-print attribution
}
```
The renderer injects theme-aware defaults (colors from `palette.chartSeries`, strokes/fills from `composition.chartPersonality`, grid/axis styling from `mood.contrast`). **Trust the theme** — only override `options` for genuinely chart-specific needs (e.g., stacked bars).

### `textBlock`
```ts
{ id, type: "textBlock", x, y, width,
  content: string,
  role: "eyebrow" | "headline" | "subhead" | "body" | "caption" | "stat-number" | "stat-label",
  align?: "left" | "center" | "right",
  maxLines?: number,
  emphasis?: { word: string, color: "accent-1" | "accent-2" | "accent-3" | "accent-4" | "accent-5", style: "underline" | "highlight" | "strike" }[]
}
```
Size comes from `role` + theme's `typography.scale`. **Never set pixel sizes directly** — if you want bigger, change role.

### `image`
```ts
{ id, type: "image",
  x, y, width, height,
  src: string,                       // path relative to instagram/references/{slug}/
  fit?: "cover" | "contain",
  treatment?: "duotone" | "grayscale" | "grain" | "cutout" | "none",
  mask?: "none" | "circle" | "rounded" | "blob"
}
```
Duotone automatically uses `palette.accent[0]` + `palette.bg`.

### `shape`
```ts
{ id, type: "shape",
  x, y, width, height,
  variant: "rect" | "circle" | "blob" | "sticker" | "ticket",
  fill: "accent-1" | "accent-2" | "accent-3" | "accent-4" | "accent-5" | "surface",
  rotation?: number
}
```
Decorative only. Theme's `composition.accentGraphics` constrains which variants feel coherent.

### `iconBadge`
```ts
{ id, type: "iconBadge",
  x, y, size,                       // size in px (typ. 48–96)
  icon: LucideIconName,             // lucide-react set
  bg: "accent-1" | "accent-2" | "accent-3" | "accent-4" | "accent-5" | "surface" | "transparent",
  style: "filled" | "outline" | "duotone"
}
```
Instagram uses **lucide-react icons**, NOT the rough.js DevOps icon set. Clean line icons suit infographic aesthetics.

### `stat`
```ts
{ id, type: "stat",
  x, y, width,
  value: string,                    // "94%", "3.2×", "12k"
  label: string,
  trend?: { direction: "up" | "down", delta: string },
  align?: "left" | "center"
}
```
Auto-sizes `value` to fill width. Hero stats on `stat-hero` slides occupy ~60% of slide height.

---

## Copywriting Rules

- **Cover headline**: ≤10 words. Prefer numbers, specifics, tension.
- **Body text**: ≤25 words per slide.
- **Stat labels**: ≤6 words. Unit tiny, number huge.
- **Voice**: declarative, concrete. Avoid hedges ("maybe", "could"). Avoid LinkedIn-isms ("swipe through", "here's why"). Instagram rewards blunt + specific.
- **Caption** (150–300 chars): first line is the hook, include ONE question to drive comments, end with 3–5 hashtags.

---

## Chart Data Quality

- **Never fabricate statistics.** If the user didn't provide data, ASK for a source or use a document/URL they shared. If neither is available, label the chart with `source: "illustrative — not real data"` so viewers aren't misled.
- **Bar/column**: 4–7 categories (readable at mobile size).
- **Donut/pie**: max 5 slices — combine small slices into "Other".
- **Line/area**: max 12 points unless the long trend is the point.
- Always include `caption` (what the chart shows) and `source` (where the data came from).

---

## Accessibility & Legibility

- Contrast: body text vs bg ≥ 4.5:1; large text (>32pt) ≥ 3:1. If the theme violates, prompt the user to pick a different reference.
- Min font size: body 24pt, captions 28pt (Instagram downsamples aggressively).
- No text narrower than 64px from slide edges.
- Never place text directly over image regions without a scrim/mask.

---

## Example Slide

```json
{
  "slideNumber": 3,
  "vizType": "chart-feature",
  "elements": [
    { "id": "s3-eye1", "type": "textBlock",
      "x": 64, "y": 96,  "width": 952,
      "role": "eyebrow", "content": "REVENUE MIX" },

    { "id": "s3-head1", "type": "textBlock",
      "x": 64, "y": 144, "width": 952,
      "role": "headline",
      "content": "Subscriptions doubled in 18 months",
      "emphasis": [{ "word": "doubled", "color": "accent-1", "style": "highlight" }] },

    { "id": "s3-chart1", "type": "chart",
      "x": 64, "y": 360, "width": 952, "height": 720,
      "chartType": "donut",
      "series": [42, 23, 18, 11, 6],
      "categories": ["Subscriptions", "Sponsorships", "Products", "Affiliates", "Other"],
      "caption": "% of revenue",
      "source": "illustrative — not real data" },

    { "id": "s3-body1", "type": "textBlock",
      "x": 64, "y": 1120, "width": 952,
      "role": "body", "align": "center",
      "content": "Direct-to-fan is eating the rest." }
  ]
}
```

---

## Caption Template

```
{hook line — specific, punchy, under 100 chars}

{1–2 sentences of context or a counterintuitive takeaway}

{question to drive comments — make it answerable in <15 words}

.
.
.
{3–5 hashtags, mix of broad + niche}
```

The blank-dot block forces Instagram to collapse the hashtags under "See more" — keeps the caption feeling editorial, not spammy.
