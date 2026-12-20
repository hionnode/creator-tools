import type { ImageElement, ThemeTokens } from '@lib/instagram/types';

interface Props {
  el: ImageElement;
  theme: ThemeTokens;
  themeSlug: string;
}

export default function ImageEl({ el, theme, themeSlug }: Props) {
  const src = resolveSrc(el.src, themeSlug);

  const maskStyles: React.CSSProperties = {};
  if (el.mask === 'circle') {
    maskStyles.borderRadius = '50%';
  } else if (el.mask === 'rounded') {
    maskStyles.borderRadius = Math.max(theme.mood.cornerRadius, 16);
  } else if (el.mask === 'blob') {
    maskStyles.borderRadius = '60% 40% 55% 45% / 50% 60% 40% 50%';
  }

  const filterStyles: React.CSSProperties = {};
  if (el.treatment === 'grayscale') filterStyles.filter = 'grayscale(100%)';
  else if (el.treatment === 'grain') filterStyles.filter = 'contrast(1.05) saturate(0.9)';

  // Duotone via mix-blend-mode layered compositing.
  if (el.treatment === 'duotone') {
    return (
      <div
        style={{
          position: 'absolute',
          left: el.x,
          top: el.y,
          width: el.width,
          height: el.height,
          overflow: 'hidden',
          background: theme.palette.bg,
          ...maskStyles,
        }}
      >
        <img
          src={src}
          alt=""
          style={{
            width: '100%',
            height: '100%',
            objectFit: el.fit ?? 'cover',
            filter: 'grayscale(100%) contrast(1.2)',
            mixBlendMode: 'luminosity',
          }}
        />
        <div
          style={{
            position: 'absolute',
            inset: 0,
            background: theme.palette.accent[0],
            mixBlendMode: 'multiply',
          }}
        />
      </div>
    );
  }

  return (
    <div
      style={{
        position: 'absolute',
        left: el.x,
        top: el.y,
        width: el.width,
        height: el.height,
        overflow: 'hidden',
        ...maskStyles,
      }}
    >
      <img
        src={src}
        alt=""
        style={{
          width: '100%',
          height: '100%',
          objectFit: el.fit ?? 'cover',
          ...filterStyles,
        }}
      />
    </div>
  );
}

function resolveSrc(raw: string, themeSlug: string): string {
  if (raw.startsWith('http') || raw.startsWith('/')) return raw;
  return `/api/instagram/references/${themeSlug}/${encodeURIComponent(raw)}`;
}
