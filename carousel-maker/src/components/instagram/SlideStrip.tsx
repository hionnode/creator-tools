import type { InstagramCarouselData, ThemeTokens } from '@lib/instagram/types';
import { INSTAGRAM_SIZE } from '@lib/instagram/design-system';
import InstagramSlideCanvas from './InstagramSlideCanvas';

interface Props {
  data: InstagramCarouselData;
  theme: ThemeTokens;
  activeIndex: number;
  onSelect: (idx: number) => void;
}

export default function SlideStrip({ data, theme, activeIndex, onSelect }: Props) {
  const dims = INSTAGRAM_SIZE[data.format];
  const THUMB_W = 90;
  const scale = THUMB_W / dims.width;

  return (
    <div
      className="flex gap-2 overflow-x-auto pb-2 px-1 scrollbar-thin"
      style={{ scrollbarColor: `${theme.palette.textSecondary}66 transparent` }}
    >
      {data.slides.map((slide, idx) => {
        const active = idx === activeIndex;
        return (
          <button
            key={slide.slideNumber}
            onClick={() => onSelect(idx)}
            className="relative flex-shrink-0 rounded-md transition-all cursor-pointer overflow-hidden"
            style={{
              outline: active ? `2px solid ${theme.palette.accent[0]}` : '2px solid transparent',
              outlineOffset: 2,
              width: THUMB_W,
              height: THUMB_W * (dims.height / dims.width),
            }}
            aria-label={`Slide ${slide.slideNumber}`}
          >
            <InstagramSlideCanvas
              slide={slide}
              theme={theme}
              themeSlug={data.themeSlug}
              format={data.format}
              scale={scale}
            />
            <div
              className="absolute top-1 left-1 text-[9px] font-mono tracking-wider px-1 rounded"
              style={{
                background: active ? theme.palette.accent[0] : `${theme.palette.bg}cc`,
                color: active ? theme.palette.bg : theme.palette.textPrimary,
              }}
            >
              {String(slide.slideNumber).padStart(2, '0')}
            </div>
          </button>
        );
      })}
    </div>
  );
}
