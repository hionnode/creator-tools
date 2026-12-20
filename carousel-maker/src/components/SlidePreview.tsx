import { useCallback, useEffect, useRef, useState } from 'react';
import type { Slide } from '@lib/types';
import SlideCanvas from './SlideCanvas';
import { SLIDE } from '@lib/design-system';
import { loadFonts } from '@lib/fonts';
import { renderSlide } from '@lib/renderer';

interface SlidePreviewProps {
  slides: Slide[];
  onCanvasesReady?: (canvases: HTMLCanvasElement[]) => void;
}

export default function SlidePreview({ slides, onCanvasesReady }: SlidePreviewProps) {
  const [currentSlide, setCurrentSlide] = useState(0);
  const canvasesRef = useRef<(HTMLCanvasElement | null)[]>([]);
  const thumbnailCanvasesRef = useRef<(HTMLCanvasElement | null)[]>([]);
  const slidesLenRef = useRef(slides.length);
  slidesLenRef.current = slides.length;
  const currentSlideRef = useRef(currentSlide);
  currentSlideRef.current = currentSlide;

  // Only update the thumbnail when SlideCanvas renders — do NOT touch canvasesRef
  // (canvasesRef holds offscreen canvases for export, one per slide)
  const stableOnCanvasReady = useCallback(
    (canvas: HTMLCanvasElement) => {
      const idx = currentSlideRef.current;
      const thumb = thumbnailCanvasesRef.current[idx];
      if (thumb) {
        const thumbCtx = thumb.getContext('2d');
        if (thumbCtx) {
          thumbCtx.clearRect(0, 0, thumb.width, thumb.height);
          thumbCtx.drawImage(canvas, 0, 0, thumb.width, thumb.height);
        }
      }
    },
    [],
  );

  // Render all offscreen canvases once when slides change
  useEffect(() => {
    canvasesRef.current = new Array(slides.length).fill(null);
    loadFonts()
      .then(() => {
        slides.forEach((slide, idx) => {
          try {
            const offscreen = document.createElement('canvas');
            offscreen.width = SLIDE.width;
            offscreen.height = SLIDE.height;
            renderSlide(slide, offscreen, slides.length);
            canvasesRef.current[idx] = offscreen;

            const thumb = thumbnailCanvasesRef.current[idx];
            if (thumb) {
              const thumbCtx = thumb.getContext('2d');
              if (thumbCtx) {
                thumbCtx.clearRect(0, 0, thumb.width, thumb.height);
                thumbCtx.drawImage(offscreen, 0, 0, thumb.width, thumb.height);
              }
            }
          } catch (err) {
            console.error(`Failed to render slide ${idx + 1}:`, err);
          }
        });
        if (onCanvasesReady) {
          onCanvasesReady(canvasesRef.current.filter(Boolean) as HTMLCanvasElement[]);
        }
      })
      .catch((err) => console.error('Font loading failed in SlidePreview:', err));
  }, [slides, onCanvasesReady]);

  // Keyboard navigation
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowLeft') setCurrentSlide((p) => Math.max(0, p - 1));
      else if (e.key === 'ArrowRight') setCurrentSlide((p) => Math.min(slidesLenRef.current - 1, p + 1));
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, []);

  // Reset to slide 0 when slides change
  useEffect(() => {
    setCurrentSlide(0);
  }, [slides]);

  if (slides.length === 0) return null;

  return (
    <div className="flex flex-col gap-4">
      <div className="relative rounded-lg overflow-hidden border border-gray-800 bg-gray-900">
        <SlideCanvas
          slide={slides[currentSlide]}
          totalSlides={slides.length}
          onCanvasReady={stableOnCanvasReady}
        />
        {currentSlide > 0 && (
          <button onClick={() => setCurrentSlide((p) => p - 1)} className="absolute left-3 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-black/60 hover:bg-black/80 flex items-center justify-center text-white transition-colors cursor-pointer">
            <svg width="20" height="20" viewBox="0 0 20 20" fill="none"><path d="M12 4L6 10L12 16" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/></svg>
          </button>
        )}
        {currentSlide < slides.length - 1 && (
          <button onClick={() => setCurrentSlide((p) => p + 1)} className="absolute right-3 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-black/60 hover:bg-black/80 flex items-center justify-center text-white transition-colors cursor-pointer">
            <svg width="20" height="20" viewBox="0 0 20 20" fill="none"><path d="M8 4L14 10L8 16" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/></svg>
          </button>
        )}
      </div>
      <div className="text-center text-sm text-gray-400">{currentSlide + 1} / {slides.length}</div>
      <div className="flex gap-2 overflow-x-auto pb-2 justify-center">
        {slides.map((_, idx) => (
          <button
            key={idx}
            onClick={() => setCurrentSlide(idx)}
            className={`flex-shrink-0 rounded border-2 transition-colors overflow-hidden cursor-pointer ${idx === currentSlide ? 'border-cyan-400' : 'border-gray-700 hover:border-gray-500'}`}
          >
            <canvas ref={(el) => { thumbnailCanvasesRef.current[idx] = el; }} width={80} height={100} style={{ width: 80, height: 100 }} className="bg-gray-900" />
          </button>
        ))}
      </div>
    </div>
  );
}
