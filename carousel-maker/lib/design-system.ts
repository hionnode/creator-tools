import type { AccentColor } from './types';

// === SLIDE DIMENSIONS ===
export const SLIDE = {
  width: 1080,
  height: 1350,
} as const;

// === SAFE ZONES ===
export const SAFE_ZONE = {
  top: 80,
  bottom: 100,
  left: 60,
  right: 60,
  contentWidth: 1080 - 60 - 60,   // 960
  contentHeight: 1350 - 80 - 100,  // 1170
} as const;

// === GRID SYSTEM ===
export const GRID = {
  unit: 8,
  gutter: 24,
  containerPad: 16,
} as const;

// === COLOR PALETTE ===
export const COLORS = {
  bg: {
    primary: '#1a1a2e',
    secondary: '#16213e',
    tertiary: '#0f3460',
  },
  accent: {
    teal: '#00d9ff',
    orange: '#ff6b35',
    purple: '#a855f7',
    green: '#22c55e',
    pink: '#ec4899',
    yellow: '#fbbf24',
    blue: '#3b82f6',
  } satisfies Record<AccentColor, string>,
  fill: {
    teal: '#0e4d64',
    orange: '#5c2d0e',
    purple: '#3b1d6e',
    green: '#14532d',
    pink: '#5c1341',
    yellow: '#5c4813',
    blue: '#1e3a5f',
  } satisfies Record<AccentColor, string>,
  semantic: {
    success: '#22c55e',
    error: '#ef4444',
    warning: '#f59e0b',
    info: '#3b82f6',
  },
  text: {
    primary: '#ffffff',
    secondary: '#a0aec0',
    muted: '#64748b',
  },
  slideNumber: '#64748b',
  progressDot: '#4a5568',
  progressDotActive: '#00d9ff',
} as const;

// === ACCENT ROTATION ===
export const ACCENT_SEQUENCE: AccentColor[] = [
  'teal',
  'orange',
  'purple',
  'green',
  'pink',
  'yellow',
  'blue',
];

// === TYPOGRAPHY ===
export const TYPOGRAPHY = {
  fontFamily: {
    handDrawn: 'Caveat, cursive',
    mono: '"JetBrains Mono", "Fira Code", monospace',
  },
  size: {
    heroTitle: 96,
    slideTitle: 64,
    subtitle: 48,
    body: 40,
    caption: 32,
    small: 28,
    iconLabel: 24,
  },
  weight: {
    regular: '400',
    semibold: '600',
    bold: '700',
  },
  lineHeight: {
    tight: 1.1,
    normal: 1.4,
    relaxed: 1.6,
  },
} as const;

// === ROUGH.JS DEFAULTS ===
export const ROUGH = {
  roughness: 0.8,
  bowing: 1,
  seed: 42,
  strokeWidth: {
    subtle: 0.5,
    default: 1.5,
    emphasis: 2.5,
    major: 3.5,
  },
  fillStyle: {
    primary: 'solid' as const,
    secondary: 'hachure' as const,
    tertiary: 'cross-hatch' as const,
    dots: 'dots' as const,
  },
  fillWeight: 1.5,
  hachureAngle: -41,
  hachureGap: 6,
} as const;

// === ARROW STYLES ===
export const ARROW = {
  headLength: 16,
  headAngle: Math.PI / 6,
  strokeWidth: 2.5,
} as const;

// === ICON SIZING ===
export const ICON = {
  small: 40,
  medium: 60,
  large: 80,
  strokeWidth: 2.5,
  roughness: 0.6,
} as const;

// === SLIDE FURNITURE ===
export const FURNITURE = {
  slideNumber: {
    x: SLIDE.width - SAFE_ZONE.right,
    y: 50,
    fontSize: TYPOGRAPHY.size.small,
  },
  progressDots: {
    y: SLIDE.height - 50,
    dotRadius: 6,
    dotGap: 20,
  },
  titleBar: {
    y: SAFE_ZONE.top + 10,
    underlineGap: 8,
    underlineWidth: 120,
  },
} as const;

// === PREVIEW ===
export const PREVIEW = {
  thumbnailScale: 0.15,
  previewMaxHeight: 600,
} as const;
