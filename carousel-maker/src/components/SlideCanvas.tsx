import { useEffect, useRef } from 'react';
import type { Slide } from '@lib/types';
import { renderSlide } from '@lib/renderer';
import { SLIDE } from '@lib/design-system';
import { loadFonts } from '@lib/fonts';

interface SlideCanvasProps {
  slide: Slide;
  totalSlides: number;
  className?: string;
  onCanvasReady?: (canvas: HTMLCanvasElement) => void;
}

export default function SlideCanvas({
  slide,
  totalSlides,
  className = '',
  onCanvasReady,
}: SlideCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    loadFonts()
      .then(() => {
        try {
          renderSlide(slide, canvas, totalSlides);
          onCanvasReady?.(canvas);
        } catch (err) {
          console.error('SlideCanvas render failed:', err);
          const ctx = canvas.getContext('2d');
          if (ctx) {
            ctx.fillStyle = '#1a1a2e';
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            ctx.fillStyle = '#ef4444';
            ctx.font = '32px sans-serif';
            ctx.fillText('Render error — check console', 60, 100);
          }
        }
      })
      .catch((err) => console.error('Font loading failed:', err));
  }, [slide, totalSlides, onCanvasReady]);

  return (
    <canvas
      ref={canvasRef}
      width={SLIDE.width}
      height={SLIDE.height}
      className={className}
      style={{
        width: '100%',
        height: 'auto',
        aspectRatio: `${SLIDE.width} / ${SLIDE.height}`,
      }}
    />
  );
}
