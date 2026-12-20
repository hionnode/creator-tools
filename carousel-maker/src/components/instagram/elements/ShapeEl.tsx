import type { ShapeElement, ThemeTokens } from '@lib/instagram/types';
import { resolveAccent } from '@lib/instagram/design-system';

interface Props {
  el: ShapeElement;
  theme: ThemeTokens;
}

export default function ShapeEl({ el, theme }: Props) {
  const fill = resolveAccent(el.fill, theme);
  const rotation = el.rotation ?? 0;

  const common: React.CSSProperties = {
    position: 'absolute',
    left: el.x,
    top: el.y,
    width: el.width,
    height: el.height,
    transform: rotation ? `rotate(${rotation}deg)` : undefined,
    transformOrigin: 'center',
  };

  if (el.variant === 'rect') {
    return (
      <div
        style={{
          ...common,
          background: fill,
          borderRadius: theme.mood.cornerRadius,
        }}
      />
    );
  }

  if (el.variant === 'circle') {
    return (
      <div
        style={{
          ...common,
          background: fill,
          borderRadius: '50%',
        }}
      />
    );
  }

  if (el.variant === 'blob') {
    // Organic blob via clip-path; corners vary for organic feel.
    return (
      <div
        style={{
          ...common,
          background: fill,
          borderRadius: '60% 40% 55% 45% / 50% 60% 40% 50%',
        }}
      />
    );
  }

  if (el.variant === 'sticker') {
    // Rounded rect with subtle offset shadow
    return (
      <div
        style={{
          ...common,
          background: fill,
          borderRadius: Math.max(theme.mood.cornerRadius * 1.5, 16),
          boxShadow:
            theme.mood.shadows === 'hard'
              ? `6px 6px 0 0 ${theme.palette.textPrimary}`
              : theme.mood.shadows === 'soft'
                ? '0 20px 40px rgba(0,0,0,0.25)'
                : 'none',
        }}
      />
    );
  }

  if (el.variant === 'ticket') {
    // Ticket-like shape: rectangle with notches. Achieved with radial gradients
    // clipping half-circles on the sides.
    const notch = 24;
    return (
      <div
        style={{
          ...common,
          background: fill,
          borderRadius: theme.mood.cornerRadius,
          WebkitMask:
            `radial-gradient(circle ${notch}px at 0 50%, transparent 98%, black 100%),` +
            `radial-gradient(circle ${notch}px at 100% 50%, transparent 98%, black 100%)`,
          WebkitMaskComposite: 'source-in',
        }}
      />
    );
  }

  return null;
}
