// Types for Instagram carousels. Distinct from LinkedIn (lib/types.ts) because
// the rendering medium (ApexCharts infographics) and element vocabulary barely overlap.

export type InstagramFormat = 'portrait' | 'square';

export type AccentRef =
  | 'accent-1'
  | 'accent-2'
  | 'accent-3'
  | 'accent-4'
  | 'accent-5'
  | 'surface'
  | 'transparent';

export type TextRole =
  | 'eyebrow'
  | 'headline'
  | 'subhead'
  | 'body'
  | 'caption'
  | 'stat-number'
  | 'stat-label';

export type EmphasisStyle = 'underline' | 'highlight' | 'strike';

export interface Emphasis {
  word: string;
  color: Exclude<AccentRef, 'surface' | 'transparent'>;
  style: EmphasisStyle;
}

// ===== THEME TOKENS =====
// Extracted from reference images via Claude Code vision, saved to
// instagram/themes/{slug}.json, loaded by the renderer.

export interface ThemeTokens {
  palette: {
    bg: string;
    surface: string;
    textPrimary: string;
    textSecondary: string;
    accent: [string, string, string, string, string];
    chartSeries: [string, string, string, string, string];
  };
  typography: {
    display: string;
    displayWeight: number;
    body: string;
    bodyWeight: number;
    scale: 'compact' | 'balanced' | 'dramatic';
    letterSpacing: 'tight' | 'normal' | 'wide';
    textTransform: 'none' | 'uppercase';
  };
  mood: {
    density: 'airy' | 'balanced' | 'dense';
    contrast: 'low' | 'medium' | 'high';
    cornerRadius: number;
    shadows: 'none' | 'soft' | 'hard';
    grain: boolean;
    era: 'editorial' | 'brutalist' | 'swiss' | 'y2k' | 'organic' | 'techno';
  };
  composition: {
    gridFeel: 'magazine' | 'poster' | 'card' | 'minimal';
    accentGraphics: Array<'blob' | 'grid' | 'halftone' | 'ascii' | 'noise' | 'none'>;
    chartPersonality:
      | 'flat-minimal'
      | 'bold-filled'
      | 'line-elegant'
      | 'neon-glow'
      | 'organic';
  };
  sourceNotes: string;
}

// ===== ELEMENTS =====

export interface BaseInstagramElement {
  id: string;
  x: number;
  y: number;
}

export type ChartType =
  | 'bar'
  | 'column'
  | 'donut'
  | 'pie'
  | 'line'
  | 'area'
  | 'radialBar'
  | 'heatmap'
  | 'treemap'
  | 'polarArea';

// ApexOptions is huge — keep it loose at the type layer; the renderer validates.
export type ApexOptionsLoose = Record<string, unknown>;

export interface ChartElement extends BaseInstagramElement {
  type: 'chart';
  width: number;
  height: number;
  chartType: ChartType;
  series: unknown; // ApexCharts series (axis chart: [{name, data}], pie/donut: number[])
  categories?: string[];
  options?: ApexOptionsLoose;
  caption?: string;
  source?: string;
}

export interface TextBlockElement extends BaseInstagramElement {
  type: 'textBlock';
  width: number;
  content: string;
  role: TextRole;
  align?: 'left' | 'center' | 'right';
  maxLines?: number;
  emphasis?: Emphasis[];
}

export interface ImageElement extends BaseInstagramElement {
  type: 'image';
  width: number;
  height: number;
  src: string;
  fit?: 'cover' | 'contain';
  treatment?: 'duotone' | 'grayscale' | 'grain' | 'cutout' | 'none';
  mask?: 'none' | 'circle' | 'rounded' | 'blob';
}

export interface ShapeElement extends BaseInstagramElement {
  type: 'shape';
  width: number;
  height: number;
  variant: 'rect' | 'circle' | 'blob' | 'sticker' | 'ticket';
  fill: AccentRef;
  rotation?: number;
}

// Lucide icon names — kept as string since the registry is huge; the renderer
// falls back gracefully if an unknown name is passed.
export type LucideIconName = string;

export interface IconBadgeElement extends BaseInstagramElement {
  type: 'iconBadge';
  size: number;
  icon: LucideIconName;
  bg: AccentRef;
  style: 'filled' | 'outline' | 'duotone';
}

export interface StatElement extends BaseInstagramElement {
  type: 'stat';
  width: number;
  value: string;
  label: string;
  trend?: { direction: 'up' | 'down'; delta: string };
  align?: 'left' | 'center';
}

export type InstagramElement =
  | ChartElement
  | TextBlockElement
  | ImageElement
  | ShapeElement
  | IconBadgeElement
  | StatElement;

// ===== SLIDE =====

export type InstagramVizType =
  | 'cover'
  | 'stat-hero'
  | 'quote'
  | 'chart-feature'
  | 'chart-split'
  | 'infographic-grid'
  | 'feature-list'
  | 'process'
  | 'takeaway'
  | 'cta';

export interface InstagramSlide {
  slideNumber: number;
  vizType: InstagramVizType;
  title?: string;
  elements: InstagramElement[];
  bgVariant?: 'default' | 'inverted' | 'accent';
}

// ===== FULL CAROUSEL =====

export interface InstagramCarouselData {
  topic: string;
  format: InstagramFormat;
  themeSlug: string;
  slides: InstagramSlide[];
  caption: string;
  hashtags: string[];
  metadata: {
    slideCount: number;
    generatedAt: string;
    model: string;
    referenceCount: number;
  };
}
