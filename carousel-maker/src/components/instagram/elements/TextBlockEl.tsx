import type { TextBlockElement } from '@lib/instagram/types';
import type { ThemeTokens } from '@lib/instagram/types';
import {
  sizeForRole,
  fontForRole,
  lineHeightForRole,
  letterSpacingForRole,
  isUppercaseRole,
  resolveAccent,
} from '@lib/instagram/design-system';

interface Props {
  el: TextBlockElement;
  theme: ThemeTokens;
}

export default function TextBlockEl({ el, theme }: Props) {
  const size = sizeForRole(el.role, theme.typography.scale);
  const { family, weight } = fontForRole(el.role, theme);
  const lh = lineHeightForRole(el.role);
  const ls = letterSpacingForRole(el.role, theme.typography.letterSpacing);
  const uppercase = isUppercaseRole(el.role, theme.typography.textTransform);

  // Color: eyebrow/stat-label are secondary, others are primary.
  const color =
    el.role === 'eyebrow' || el.role === 'stat-label' || el.role === 'caption'
      ? theme.palette.textSecondary
      : theme.palette.textPrimary;

  const content = applyEmphasis(el.content, el.emphasis ?? [], theme);

  const clamp: React.CSSProperties = el.maxLines
    ? {
        display: '-webkit-box',
        WebkitLineClamp: el.maxLines,
        WebkitBoxOrient: 'vertical',
        overflow: 'hidden',
      }
    : {};

  return (
    <div
      style={{
        position: 'absolute',
        left: el.x,
        top: el.y,
        width: el.width,
        fontFamily: `'${family}', system-ui, sans-serif`,
        fontWeight: weight,
        fontSize: size,
        lineHeight: lh,
        letterSpacing: ls,
        textTransform: uppercase ? 'uppercase' : 'none',
        textAlign: el.align ?? 'left',
        color,
        ...clamp,
      }}
    >
      {content}
    </div>
  );
}

function applyEmphasis(
  content: string,
  emphasis: NonNullable<TextBlockElement['emphasis']>,
  theme: ThemeTokens,
): React.ReactNode {
  if (emphasis.length === 0) return content;

  // Split content by each emphasis word, wrap matches. Naive but good enough for
  // the small copy volumes Instagram slides contain.
  let parts: Array<string | React.ReactNode> = [content];
  emphasis.forEach((em, i) => {
    const color = resolveAccent(em.color, theme);
    parts = parts.flatMap((part, pi) => {
      if (typeof part !== 'string') return [part];
      const segments = part.split(new RegExp(`(${escapeRegExp(em.word)})`, 'gi'));
      return segments.map((seg, si) => {
        if (seg.toLowerCase() !== em.word.toLowerCase()) return seg;
        const key = `em-${i}-${pi}-${si}`;
        if (em.style === 'highlight') {
          return (
            <span
              key={key}
              style={{
                background: color,
                color: theme.palette.bg,
                padding: '0 0.2em',
                borderRadius: theme.mood.cornerRadius > 0 ? 6 : 0,
                boxDecorationBreak: 'clone',
                WebkitBoxDecorationBreak: 'clone',
              }}
            >
              {seg}
            </span>
          );
        }
        if (em.style === 'underline') {
          return (
            <span
              key={key}
              style={{
                textDecoration: `underline ${color} 0.12em`,
                textUnderlineOffset: '0.15em',
              }}
            >
              {seg}
            </span>
          );
        }
        if (em.style === 'strike') {
          return (
            <span
              key={key}
              style={{ textDecoration: `line-through ${color} 0.08em` }}
            >
              {seg}
            </span>
          );
        }
        return seg;
      });
    });
  });

  return <>{parts}</>;
}

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}
