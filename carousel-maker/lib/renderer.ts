import rough from 'roughjs';
import type { Slide } from './types';
import { COLORS, SLIDE, SAFE_ZONE, TYPOGRAPHY, FURNITURE, ROUGH } from './design-system';
import { renderElement } from './render/primitives';

export function renderSlide(
  slide: Slide,
  canvas: HTMLCanvasElement,
  totalSlides: number,
): void {
  canvas.width = SLIDE.width;
  canvas.height = SLIDE.height;

  const ctx = canvas.getContext('2d')!;
  const rc = rough.canvas(canvas);

  // 1. Background
  ctx.fillStyle = COLORS.bg.primary;
  ctx.fillRect(0, 0, SLIDE.width, SLIDE.height);

  // 2. Slide border
  rc.rectangle(12, 12, SLIDE.width - 24, SLIDE.height - 24, {
    stroke: '#2a2a4e',
    strokeWidth: 1.5,
    roughness: 0.4,
    fill: 'none',
    seed: ROUGH.seed,
  });

  // 2. Slide number (top-right, skip on title slide)
  if (slide.vizType !== 'title') {
    drawSlideNumber(ctx, slide.slideNumber, totalSlides);
  }

  // 3. Progress dots (bottom-center, skip on title slide)
  if (slide.vizType !== 'title') {
    drawProgressDots(rc, ctx, slide.slideNumber, totalSlides);
  }

  // 4. Title bar (for content slides, not title/cta)
  if (slide.title && slide.vizType !== 'title' && slide.vizType !== 'cta') {
    drawTitleBar(rc, ctx, slide.title, slide.accentColor || 'teal');
  }

  // 5. Render all elements
  for (const element of slide.elements) {
    renderElement(rc, ctx, element);
  }
}

function drawSlideNumber(
  ctx: CanvasRenderingContext2D,
  current: number,
  total: number,
): void {
  ctx.font = `${TYPOGRAPHY.weight.regular} ${FURNITURE.slideNumber.fontSize}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
  ctx.fillStyle = COLORS.slideNumber;
  ctx.textAlign = 'right';
  ctx.textBaseline = 'top';
  ctx.fillText(
    `${current}/${total}`,
    FURNITURE.slideNumber.x,
    FURNITURE.slideNumber.y,
  );
}

function drawProgressDots(
  rc: ReturnType<typeof rough.canvas>,
  _ctx: CanvasRenderingContext2D,
  current: number,
  total: number,
): void {
  const { y, dotRadius, dotGap } = FURNITURE.progressDots;
  const totalWidth = total * dotRadius * 2 + (total - 1) * dotGap;
  const startX = (SLIDE.width - totalWidth) / 2;

  for (let i = 1; i <= total; i++) {
    const cx = startX + (i - 1) * (dotRadius * 2 + dotGap) + dotRadius;
    const isActive = i === current;
    rc.circle(cx, y, dotRadius * 2, {
      stroke: isActive ? COLORS.progressDotActive : COLORS.progressDot,
      fill: isActive ? COLORS.progressDotActive : COLORS.progressDot,
      fillStyle: 'solid',
      strokeWidth: 1,
      roughness: 0.3,
      seed: ROUGH.seed + i,
    });
  }
}

function drawTitleBar(
  rc: ReturnType<typeof rough.canvas>,
  ctx: CanvasRenderingContext2D,
  title: string,
  accentColor: string,
): void {
  const { y, underlineGap, underlineWidth } = FURNITURE.titleBar;
  const fontSize = TYPOGRAPHY.size.slideTitle;

  ctx.font = `${TYPOGRAPHY.weight.bold} ${fontSize}px ${TYPOGRAPHY.fontFamily.handDrawn}`;
  ctx.fillStyle = COLORS.text.primary;
  ctx.textAlign = 'left';
  ctx.textBaseline = 'top';
  ctx.fillText(title, SAFE_ZONE.left, y);

  // Accent underline
  const stroke = COLORS.accent[(accentColor || 'teal') as keyof typeof COLORS.accent] || COLORS.accent.teal;
  rc.line(
    SAFE_ZONE.left,
    y + fontSize + underlineGap,
    SAFE_ZONE.left + underlineWidth,
    y + fontSize + underlineGap,
    {
      stroke,
      strokeWidth: ROUGH.strokeWidth.major,
      roughness: 0.6,
      seed: ROUGH.seed,
    },
  );
}
