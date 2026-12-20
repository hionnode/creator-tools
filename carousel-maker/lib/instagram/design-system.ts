// Instagram design system: dimensions, safe zones, role-based type sizing,
// theme-driven chart defaults. Parallel to lib/design-system.ts (LinkedIn/rough.js)
// but shares only dimensional constants in spirit.

import type { ThemeTokens, TextRole, AccentRef } from './types';

// === DIMENSIONS ===
export const INSTAGRAM_SIZE = {
  portrait: { width: 1080, height: 1350 },
  square: { width: 1080, height: 1080 },
} as const;

// === SAFE ZONE ===
// Instagram crops ~24px during feed rendering; we keep 64px on all sides.
export const INSTAGRAM_SAFE = {
  top: 64,
  right: 64,
  bottom: 64,
  left: 64,
} as const;

// === 8PX GRID ===
export const INSTAGRAM_GRID = 8;

// === ROLE → SIZE (multiplied by theme scale) ===
// Base sizes, then scaled by typography.scale.
const ROLE_BASE_SIZE: Record<TextRole, number> = {
  eyebrow: 28,
  headline: 96,
  subhead: 56,
  body: 36,
  caption: 28,
  'stat-number': 240,
  'stat-label': 32,
};

const SCALE_MULTIPLIER = {
  compact: 0.88,
  balanced: 1.0,
  dramatic: 1.15,
} as const;

export function sizeForRole(role: TextRole, scale: ThemeTokens['typography']['scale']): number {
  return Math.round(ROLE_BASE_SIZE[role] * SCALE_MULTIPLIER[scale]);
}

const ROLE_WEIGHT: Record<TextRole, 'display' | 'body'> = {
  eyebrow: 'body',
  headline: 'display',
  subhead: 'display',
  body: 'body',
  caption: 'body',
  'stat-number': 'display',
  'stat-label': 'body',
};

export function fontForRole(role: TextRole, theme: ThemeTokens): { family: string; weight: number } {
  const which = ROLE_WEIGHT[role];
  if (which === 'display') return { family: theme.typography.display, weight: theme.typography.displayWeight };
  return { family: theme.typography.body, weight: theme.typography.bodyWeight };
}

const ROLE_LINE_HEIGHT: Record<TextRole, number> = {
  eyebrow: 1.2,
  headline: 1.05,
  subhead: 1.15,
  body: 1.4,
  caption: 1.4,
  'stat-number': 0.95,
  'stat-label': 1.3,
};

export function lineHeightForRole(role: TextRole): number {
  return ROLE_LINE_HEIGHT[role];
}

const ROLE_LETTER_SPACING: Record<TextRole, { tight: string; normal: string; wide: string }> = {
  eyebrow: { tight: '0.02em', normal: '0.12em', wide: '0.24em' },
  headline: { tight: '-0.03em', normal: '-0.01em', wide: '0.01em' },
  subhead: { tight: '-0.02em', normal: '0em', wide: '0.02em' },
  body: { tight: '-0.01em', normal: '0em', wide: '0.01em' },
  caption: { tight: '0em', normal: '0.02em', wide: '0.06em' },
  'stat-number': { tight: '-0.04em', normal: '-0.02em', wide: '0em' },
  'stat-label': { tight: '0.01em', normal: '0.06em', wide: '0.16em' },
};

export function letterSpacingForRole(
  role: TextRole,
  letterSpacing: ThemeTokens['typography']['letterSpacing'],
): string {
  return ROLE_LETTER_SPACING[role][letterSpacing];
}

// Roles that should render in uppercase when the theme demands it.
const UPPERCASE_ROLES: TextRole[] = ['eyebrow', 'stat-label'];
export function isUppercaseRole(role: TextRole, textTransform: ThemeTokens['typography']['textTransform']): boolean {
  if (textTransform === 'uppercase') return true;
  return UPPERCASE_ROLES.includes(role);
}

// === ACCENT RESOLUTION ===
export function resolveAccent(ref: AccentRef, theme: ThemeTokens): string {
  if (ref === 'transparent') return 'transparent';
  if (ref === 'surface') return theme.palette.surface;
  const idx = parseInt(ref.split('-')[1] ?? '1', 10) - 1;
  return theme.palette.accent[idx] ?? theme.palette.accent[0];
}

// === CHART DEFAULTS ===
// Theme-driven. Returns an ApexOptions object that callers merge their chart-
// specific options OVER. Intent: callers rarely need to override these.

export function chartDefaultsForTheme(theme: ThemeTokens): Record<string, unknown> {
  const p = theme.composition.chartPersonality;
  const c = theme.mood.contrast;

  const gridColor =
    c === 'high' ? theme.palette.textSecondary : theme.palette.surface;
  const labelColor = theme.palette.textSecondary;

  const strokeWidth = p === 'line-elegant' ? 4 : p === 'bold-filled' ? 0 : 2;
  const fillOpacity =
    p === 'flat-minimal' ? 1 : p === 'neon-glow' ? 0.35 : p === 'organic' ? 0.85 : 1;

  return {
    chart: {
      fontFamily: theme.typography.body,
      foreColor: labelColor,
      background: 'transparent',
      toolbar: { show: false },
      zoom: { enabled: false },
      animations: { enabled: false },
    },
    colors: theme.palette.chartSeries,
    dataLabels: {
      enabled: p === 'bold-filled' || p === 'neon-glow',
      style: {
        fontFamily: theme.typography.display,
        fontWeight: theme.typography.displayWeight,
        fontSize: '20px',
        colors: [theme.palette.textPrimary],
      },
    },
    stroke: {
      width: strokeWidth,
      curve: p === 'organic' ? 'smooth' : 'straight',
      lineCap: p === 'line-elegant' ? 'round' : 'butt',
    },
    fill: {
      opacity: fillOpacity,
      type: p === 'neon-glow' ? 'gradient' : 'solid',
      gradient: {
        shade: 'dark',
        type: 'vertical',
        opacityFrom: 0.7,
        opacityTo: 0.05,
      },
    },
    grid: {
      borderColor: gridColor,
      strokeDashArray: c === 'low' ? 0 : 4,
      xaxis: { lines: { show: p !== 'flat-minimal' } },
      yaxis: { lines: { show: true } },
    },
    xaxis: {
      labels: {
        style: {
          fontFamily: theme.typography.body,
          fontSize: '22px',
          colors: labelColor,
        },
      },
      axisBorder: { color: gridColor },
      axisTicks: { color: gridColor },
    },
    yaxis: {
      labels: {
        style: {
          fontFamily: theme.typography.body,
          fontSize: '22px',
          colors: labelColor,
        },
      },
    },
    legend: {
      fontFamily: theme.typography.body,
      fontSize: '22px',
      labels: { colors: theme.palette.textPrimary },
      markers: { width: 14, height: 14 },
    },
    tooltip: { enabled: false },
    plotOptions: {
      bar: {
        borderRadius: theme.mood.cornerRadius >= 16 ? 8 : theme.mood.cornerRadius >= 8 ? 4 : 0,
        columnWidth: theme.mood.density === 'airy' ? '45%' : '60%',
      },
      pie: {
        donut: {
          size: '62%',
          labels: {
            show: true,
            name: {
              fontFamily: theme.typography.body,
              fontSize: '22px',
              color: labelColor,
            },
            value: {
              fontFamily: theme.typography.display,
              fontSize: '56px',
              fontWeight: theme.typography.displayWeight,
              color: theme.palette.textPrimary,
            },
            total: { show: false },
          },
        },
      },
      radialBar: {
        hollow: { size: '58%' },
        track: { background: gridColor, strokeWidth: '100%' },
        dataLabels: {
          name: {
            fontFamily: theme.typography.body,
            fontSize: '22px',
            color: labelColor,
          },
          value: {
            fontFamily: theme.typography.display,
            fontSize: '72px',
            fontWeight: theme.typography.displayWeight,
            color: theme.palette.textPrimary,
          },
        },
      },
    },
  };
}

// === GOOGLE FONTS WHITELIST ===
// These are the fonts the extractor is instructed to pick from. The renderer
// injects their <link> tags at load time.
export const INSTAGRAM_GOOGLE_FONTS = [
  'Inter',
  'Space Grotesk',
  'Fraunces',
  'DM Sans',
  'Archivo',
  'Crimson Pro',
  'JetBrains Mono',
  'Playfair Display',
  'Bricolage Grotesque',
  'Instrument Serif',
  'Syne',
  'IBM Plex Mono',
] as const;

export function googleFontsHref(fonts: string[]): string {
  const families = Array.from(new Set(fonts))
    .map((f) => `family=${encodeURIComponent(f)}:wght@300;400;500;600;700;800;900`)
    .join('&');
  return `https://fonts.googleapis.com/css2?${families}&display=swap`;
}
