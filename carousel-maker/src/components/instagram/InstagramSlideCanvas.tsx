import { useEffect } from 'react';
import type {
  InstagramSlide,
  InstagramFormat,
  ThemeTokens,
  InstagramElement,
} from '@lib/instagram/types';
import { INSTAGRAM_SIZE, googleFontsHref } from '@lib/instagram/design-system';
import TextBlockEl from './elements/TextBlockEl';
import ShapeEl from './elements/ShapeEl';
import IconBadgeEl from './elements/IconBadgeEl';
import StatEl from './elements/StatEl';
import ImageEl from './elements/ImageEl';
import ChartEl from './elements/ChartEl';

interface Props {
  slide: InstagramSlide;
  theme: ThemeTokens;
  themeSlug: string;
  format: InstagramFormat;
  /** If set, rendered at scale (CSS transform). 1 = true 1080×1350. */
  scale?: number;
}

export default function InstagramSlideCanvas({
  slide,
  theme,
  themeSlug,
  format,
  scale = 1,
}: Props) {
  const { width, height } = INSTAGRAM_SIZE[format];

  // Load theme fonts from Google Fonts.
  useEffect(() => {
    const id = `ig-fonts-${theme.typography.display}-${theme.typography.body}`;
    if (document.getElementById(id)) return;
    const link = document.createElement('link');
    link.id = id;
    link.rel = 'stylesheet';
    link.href = googleFontsHref([theme.typography.display, theme.typography.body]);
    document.head.appendChild(link);
  }, [theme.typography.display, theme.typography.body]);

  const bg =
    slide.bgVariant === 'inverted'
      ? theme.palette.textPrimary
      : slide.bgVariant === 'accent'
        ? theme.palette.accent[0]
        : theme.palette.bg;

  return (
    <div
      style={{
        width: width * scale,
        height: height * scale,
        flexShrink: 0,
      }}
    >
      <div
        style={{
          width,
          height,
          position: 'relative',
          background: bg,
          overflow: 'hidden',
          transform: `scale(${scale})`,
          transformOrigin: 'top left',
          fontFamily: `'${theme.typography.body}', system-ui`,
        }}
      >
        {theme.mood.grain && <GrainOverlay />}
        {theme.composition.accentGraphics.includes('grid') && (
          <GridOverlay color={theme.palette.textSecondary} />
        )}
        {theme.composition.accentGraphics.includes('halftone') && <HalftoneOverlay />}

        {slide.elements.map((el) => renderElement(el, theme, themeSlug))}
      </div>
    </div>
  );
}

function renderElement(
  el: InstagramElement,
  theme: ThemeTokens,
  themeSlug: string,
): React.ReactNode {
  switch (el.type) {
    case 'textBlock':
      return <TextBlockEl key={el.id} el={el} theme={theme} />;
    case 'shape':
      return <ShapeEl key={el.id} el={el} theme={theme} />;
    case 'iconBadge':
      return <IconBadgeEl key={el.id} el={el} theme={theme} />;
    case 'stat':
      return <StatEl key={el.id} el={el} theme={theme} />;
    case 'image':
      return <ImageEl key={el.id} el={el} theme={theme} themeSlug={themeSlug} />;
    case 'chart':
      return <ChartEl key={el.id} el={el} theme={theme} />;
    default:
      return null;
  }
}

function GrainOverlay() {
  return (
    <svg
      style={{
        position: 'absolute',
        inset: 0,
        width: '100%',
        height: '100%',
        opacity: 0.08,
        mixBlendMode: 'overlay',
        pointerEvents: 'none',
      }}
    >
      <filter id="ig-grain">
        <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" />
        <feColorMatrix type="saturate" values="0" />
      </filter>
      <rect width="100%" height="100%" filter="url(#ig-grain)" />
    </svg>
  );
}

function GridOverlay({ color }: { color: string }) {
  const size = 80;
  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        backgroundImage: `linear-gradient(to right, ${color}14 1px, transparent 1px), linear-gradient(to bottom, ${color}14 1px, transparent 1px)`,
        backgroundSize: `${size}px ${size}px`,
        pointerEvents: 'none',
      }}
    />
  );
}

function HalftoneOverlay() {
  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        backgroundImage:
          'radial-gradient(circle at center, rgba(255,255,255,0.08) 2px, transparent 2px)',
        backgroundSize: '24px 24px',
        pointerEvents: 'none',
        mixBlendMode: 'soft-light',
      }}
    />
  );
}
