import { useMemo } from 'react';
import * as Lucide from 'lucide-react';
import type { IconBadgeElement, ThemeTokens } from '@lib/instagram/types';
import { resolveAccent } from '@lib/instagram/design-system';

interface Props {
  el: IconBadgeElement;
  theme: ThemeTokens;
}

const FALLBACK = 'Square';

export default function IconBadgeEl({ el, theme }: Props) {
  const IconComp = useMemo(() => {
    const name = normalizeIconName(el.icon);
    const entry = (Lucide as unknown as Record<string, React.ComponentType<{ size?: number; color?: string; strokeWidth?: number; fill?: string }>>)[name];
    if (entry) return entry;
    return (Lucide as unknown as Record<string, React.ComponentType<{ size?: number; color?: string; strokeWidth?: number; fill?: string }>>)[FALLBACK];
  }, [el.icon]);

  const bg = resolveAccent(el.bg, theme);
  const showBg = el.bg !== 'transparent';

  // Icon sized to ~60% of badge size so there's padding.
  const iconSize = Math.round(el.size * 0.58);

  // Filled vs outline vs duotone: lucide is line-based, so we approximate
  // "filled" with a solid accent fill via CSS.
  let iconColor = theme.palette.textPrimary;
  let fill = 'none';
  if (el.style === 'filled') {
    iconColor = theme.palette.textPrimary;
    fill = bg === 'transparent' ? theme.palette.accent[0] : theme.palette.bg;
  } else if (el.style === 'duotone') {
    iconColor = theme.palette.accent[0];
    fill = 'none';
  }

  return (
    <div
      style={{
        position: 'absolute',
        left: el.x,
        top: el.y,
        width: el.size,
        height: el.size,
        background: showBg ? bg : 'transparent',
        borderRadius: theme.mood.cornerRadius >= 9999 ? '50%' : theme.mood.cornerRadius,
        border: showBg ? 'none' : `2px solid ${theme.palette.textSecondary}`,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {IconComp ? (
        <IconComp size={iconSize} color={iconColor} strokeWidth={2.25} fill={fill} />
      ) : null}
    </div>
  );
}

// Accepts "star", "Star", "arrow-right", "ArrowRight" etc.
function normalizeIconName(name: string): string {
  if (!name) return FALLBACK;
  // Already PascalCase?
  if (/^[A-Z][A-Za-z0-9]*$/.test(name)) return name;
  return name
    .split(/[-_\s]+/)
    .map((s) => s.charAt(0).toUpperCase() + s.slice(1).toLowerCase())
    .join('');
}
