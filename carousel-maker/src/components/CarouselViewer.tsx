import { useState, useCallback, useEffect, useRef } from 'react';
import type { CarouselData } from '@lib/types';
import SlidePreview from './SlidePreview';
import PostPreview from './PostPreview';
import ExportControls from './ExportControls';

interface CarouselEntry {
  slug: string;
  topic: string;
  filename: string;
  modifiedAt: string;
}

export default function CarouselViewer() {
  const [carouselData, setCarouselData] = useState<CarouselData | null>(null);
  const [carousels, setCarousels] = useState<CarouselEntry[]>([]);
  const [canvases, setCanvases] = useState<HTMLCanvasElement[]>([]);
  const [activeSlug, setActiveSlug] = useState<string | null>(null);
  const activeSlugRef = useRef<string | null>(null);
  const lastModifiedRef = useRef<string | null>(null);

  const loadCarousel = useCallback(async (slug: string) => {
    try {
      const res = await fetch(`/api/carousels/${slug}`);
      if (!res.ok) return;
      const data: CarouselData = await res.json();
      setCarouselData(data);
      setActiveSlug(slug);
      activeSlugRef.current = slug;
      setCanvases([]);
    } catch (err) {
      console.error('Failed to load carousel:', err);
    }
  }, []);

  // Poll for carousel files — uses refs to avoid re-running effect
  useEffect(() => {
    let mounted = true;

    const poll = async () => {
      if (!mounted) return;
      try {
        const res = await fetch('/api/carousels');
        if (!res.ok || !mounted) return;
        const data: CarouselEntry[] = await res.json();
        if (!mounted) return;

        // Only update carousels state if list actually changed
        setCarousels((prev) => {
          if (
            prev.length === data.length &&
            prev[0]?.modifiedAt === data[0]?.modifiedAt &&
            prev[0]?.slug === data[0]?.slug
          ) {
            return prev; // same reference — no re-render
          }
          return data;
        });

        if (data.length === 0) return;
        const latest = data[0];

        // Load if no carousel loaded yet, or file was modified
        if (!activeSlugRef.current || latest.modifiedAt !== lastModifiedRef.current) {
          lastModifiedRef.current = latest.modifiedAt;
          loadCarousel(latest.slug);
        }
      } catch {
        // silent
      }
    };

    poll();
    const interval = setInterval(poll, 2000);
    return () => {
      mounted = false;
      clearInterval(interval);
    };
  }, [loadCarousel]); // only depends on stable loadCarousel

  const handleCanvasesReady = useCallback((c: HTMLCanvasElement[]) => {
    setCanvases(c);
  }, []);

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-gray-800 px-6 py-4 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">LinkedIn Carousel Maker</h1>
          <p className="text-sm text-gray-500 mt-0.5">
            {carouselData ? carouselData.topic : 'Waiting for carousel data...'}
          </p>
        </div>
        {carousels.length > 1 && (
          <select
            value={activeSlug || ''}
            onChange={(e) => loadCarousel(e.target.value)}
            className="bg-gray-900 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-gray-300 focus:outline-none focus:ring-2 focus:ring-cyan-500"
          >
            {carousels.map((c) => (
              <option key={c.slug} value={c.slug}>{c.topic}</option>
            ))}
          </select>
        )}
      </header>

      <main className="flex-1 flex flex-col lg:flex-row gap-6 p-6">
        <div className="lg:w-80 flex-shrink-0 flex flex-col gap-6">
          {carouselData ? (
            <>
              <PostPreview post={carouselData.linkedinPost} hashtags={carouselData.hashtags} />
              <ExportControls canvases={canvases} topic={carouselData.topic} />
            </>
          ) : (
            <div className="text-sm text-gray-500 bg-gray-900 border border-gray-800 rounded-lg px-4 py-6 text-center leading-relaxed">
              <p className="text-gray-300 font-medium mb-2">No carousel yet</p>
              <p>In Claude Code, ask:</p>
              <p className="text-cyan-400 mt-1 font-mono text-xs">"generate a carousel about Kubernetes networking"</p>
              <p className="mt-3 text-gray-600">The preview will auto-load when the JSON is saved.</p>
            </div>
          )}
        </div>

        <div className="flex-1 flex flex-col gap-4 min-w-0">
          {carouselData ? (
            <SlidePreview slides={carouselData.slides} onCanvasesReady={handleCanvasesReady} />
          ) : (
            <div className="flex-1 flex items-center justify-center border border-dashed border-gray-800 rounded-lg min-h-[400px]">
              <div className="text-center text-gray-600">
                <div className="text-4xl mb-4 opacity-30">&#9998;</div>
                <p className="text-lg">Slide preview</p>
                <p className="text-sm mt-1">Will appear here when a carousel is generated</p>
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
