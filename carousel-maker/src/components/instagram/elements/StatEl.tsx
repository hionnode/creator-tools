import { TrendingUp, TrendingDown } from 'lucide-react';
import type { StatElement, ThemeTokens } from '@lib/instagram/types';
import {
  sizeForRole,
  fontForRole,
  lineHeightForRole,
  letterSpacingForRole,
  isUppercaseRole,
} from '@lib/instagram/design-system';

interface Props {
  el: StatElement;
  theme: ThemeTokens;
}

export default function StatEl({ el, theme }: Props) {
  const numberSize = sizeForRole('stat-number', theme.typography.scale);
  const labelSize = sizeForRole('stat-label', theme.typography.scale);
  const numFont = fontForRole('stat-number', theme);
  const labelFont = fontForRole('stat-label', theme);
  const numLs = letterSpacingForRole('stat-number', theme.typography.letterSpacing);
  const labelLs = letterSpacingForRole('stat-label', theme.typography.letterSpacing);
  const labelUpper = isUppercaseRole('stat-label', theme.typography.textTransform);
  const numLh = lineHeightForRole('stat-number');
  const labelLh = lineHeightForRole('stat-label');

  const align = el.align ?? 'left';
  const trendColor = el.trend?.direction === 'up' ? theme.palette.accent[0] : theme.palette.accent[1];
  const TrendIcon = el.trend?.direction === 'up' ? TrendingUp : TrendingDown;

  return (
    <div
      style={{
        position: 'absolute',
        left: el.x,
        top: el.y,
        width: el.width,
        textAlign: align,
        display: 'flex',
        flexDirection: 'column',
        alignItems: align === 'center' ? 'center' : 'flex-start',
      }}
    >
      <div
        style={{
          fontFamily: `'${numFont.family}', system-ui, sans-serif`,
          fontWeight: numFont.weight,
          fontSize: numberSize,
          lineHeight: numLh,
          letterSpacing: numLs,
          color: theme.palette.textPrimary,
          display: 'flex',
          alignItems: 'baseline',
          gap: 20,
        }}
      >
        <span>{el.value}</span>
        {el.trend ? (
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              fontSize: Math.round(numberSize * 0.24),
              color: trendColor,
              fontFamily: `'${labelFont.family}', system-ui, sans-serif`,
              fontWeight: theme.typography.displayWeight,
            }}
          >
            <TrendIcon size={Math.round(numberSize * 0.24)} color={trendColor} />
            {el.trend.delta}
          </span>
        ) : null}
      </div>
      <div
        style={{
          marginTop: 12,
          fontFamily: `'${labelFont.family}', system-ui, sans-serif`,
          fontWeight: labelFont.weight,
          fontSize: labelSize,
          lineHeight: labelLh,
          letterSpacing: labelLs,
          textTransform: labelUpper ? 'uppercase' : 'none',
          color: theme.palette.textSecondary,
        }}
      >
        {el.label}
      </div>
    </div>
  );
}
