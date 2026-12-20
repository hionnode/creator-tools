import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  InstagramCarouselData,
  ThemeTokens,
} from '@lib/instagram/types';
import { INSTAGRAM_SIZE } from '@lib/instagram/design-system';
import InstagramSlideCanvas from './InstagramSlideCanvas';
import SlideStrip from './SlideStrip';
import ThemePanel from './ThemePanel';
import ReferencePanel from './ReferencePanel';

interface CarouselEntry {
  slug: string;
  topic: string;
  themeSlug: string;
  format: 'portrait' | 'square';
  filename: string;
  modifiedAt: string;
}

export default function InstagramViewer() {
  const [entries, setEntries] = useState<CarouselEntry[]>([]);
  const [data, setData] = useState<InstagramCarouselData | null>(null);
  const [theme, setTheme] = useState<ThemeTokens | null>(null);
  const [themeSource, setThemeSource] = useState<'explicit' | 'default'>('default');
  const [activeSlug, setActiveSlug] = useState<string | null>(null);
  const [activeIdx, setActiveIdx] = useState(0);
  const [previewSize, setPreviewSize] = useState({ w: 0, h: 0 });

  const previewRef = useRef<HTMLDivElement>(null);
  const activeSlugRef = useRef<string | null>(null);
  const lastModifiedRef = useRef<string | null>(null);

  const loadCarousel = useCallback(async (slug: string) => {
    try {
      const [carResp, themeResp] = await Promise.all([
        fetch(`/api/instagram/carousels/${slug}`),
        fetch(`/api/instagram/carousels/${slug}`)
          .then((r) => (r.ok ? r.json() : null))
          .then((cd: InstagramCarouselData | null) =>
            cd ? fetch(`/api/instagram/themes/${cd.themeSlug}`) : null,
          ),
      ]);
      if (!carResp.ok) return;
      const carousel: InstagramCarouselData = await carResp.json();
      setData(carousel);
      setActiveSlug(slug);
      activeSlugRef.current = slug;
      setActiveIdx(0);

      if (themeResp && themeResp.ok) {
        const tokens: ThemeTokens = await themeResp.json();
        setTheme(tokens);
        setThemeSource((themeResp.headers.get('X-Theme-Source') as 'explicit' | 'default') ?? 'default');
      }
    } catch (err) {
      console.error('Failed to load instagram carousel:', err);
    }
  }, []);

  // Poll for changes
  useEffect(() => {
    let mounted = true;
    const poll = async () => {
      if (!mounted) return;
      try {
        const res = await fetch('/api/instagram/carousels');
        if (!res.ok || !mounted) return;
        const list: CarouselEntry[] = await res.json();
        if (!mounted) return;

        setEntries((prev) => {
          if (
            prev.length === list.length &&
            prev[0]?.modifiedAt === list[0]?.modifiedAt &&
            prev[0]?.slug === list[0]?.slug
          )
            return prev;
          return list;
        });

        if (list.length === 0) return;
        const latest = list[0];
        if (!activeSlugRef.current || latest.modifiedAt !== lastModifiedRef.current) {
          lastModifiedRef.current = latest.modifiedAt;
          loadCarousel(latest.slug);
        }
      } catch {
        // silent
      }
    };
    poll();
    const id = setInterval(poll, 2000);
    return () => {
      mounted = false;
      clearInterval(id);
    };
  }, [loadCarousel]);

  // Measure preview container to auto-scale the true 1080×1350 canvas into view.
  useEffect(() => {
    const el = previewRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      setPreviewSize({ w: el.clientWidth, h: el.clientHeight });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Keyboard nav
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!data) return;
      if (e.key === 'ArrowLeft') setActiveIdx((p) => Math.max(0, p - 1));
      else if (e.key === 'ArrowRight')
        setActiveIdx((p) => Math.min(data.slides.length - 1, p + 1));
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [data]);

  if (!data || !theme) {
    return (
      <div className="min-h-screen flex items-center justify-center p-8">
        <div className="max-w-md text-center">
          <div
            className="text-[10px] tracking-[0.3em] uppercase text-gray-500 mb-4"
            style={{ fontFamily: 'Inter, system-ui' }}
          >
            INSTAGRAM · REFERENCE-DRIVEN
          </div>
          <h2
            className="text-4xl font-black leading-[1.05] tracking-tight text-gray-100 mb-6"
            style={{ fontFamily: '"Bricolage Grotesque", system-ui' }}
          >
            Drop references,<br />
            generate a deck.
          </h2>
          <p className="text-sm text-gray-400 leading-relaxed">
            Put 1–5 aesthetic reference images into{' '}
            <code className="px-1.5 py-0.5 rounded bg-gray-800 text-gray-300 text-xs">
              instagram/references/&#123;slug&#125;/
            </code>{' '}
            then ask Claude Code:
          </p>
          <p className="text-sm mt-3 text-cyan-400 font-mono">
            "generate an instagram carousel about X"
          </p>
        </div>
      </div>
    );
  }

  const dims = INSTAGRAM_SIZE[data.format];
  const PAD = 32;
  const availW = Math.max(0, previewSize.w - PAD * 2);
  const availH = Math.max(0, previewSize.h - PAD * 2);
  const scale = Math.min(availW / dims.width, availH / dims.height) || 0.5;

  const activeSlide = data.slides[activeIdx];

  return (
    <div
      className="min-h-screen flex flex-col"
      style={{ background: theme.palette.bg, color: theme.palette.textPrimary }}
    >
      {/* Header */}
      <header
        className="border-b px-6 py-4 flex items-center justify-between"
        style={{ borderColor: `${theme.palette.textSecondary}22` }}
      >
        <div>
          <div
            className="text-[10px] tracking-[0.3em] uppercase mb-1"
            style={{ color: theme.palette.textSecondary, fontFamily: `'${theme.typography.body}', system-ui` }}
          >
            Instagram · {data.format}
          </div>
          <h1
            className="text-xl leading-tight"
            style={{
              fontFamily: `'${theme.typography.display}', system-ui`,
              fontWeight: theme.typography.displayWeight,
              letterSpacing: '-0.015em',
            }}
          >
            {data.topic}
          </h1>
        </div>
        {entries.length > 1 && (
          <select
            value={activeSlug || ''}
            onChange={(e) => loadCarousel(e.target.value)}
            className="rounded-lg px-3 py-1.5 text-sm focus:outline-none"
            style={{
              background: theme.palette.surface,
              border: `1px solid ${theme.palette.textSecondary}33`,
              color: theme.palette.textPrimary,
              fontFamily: `'${theme.typography.body}', system-ui`,
            }}
          >
            {entries.map((e) => (
              <option key={e.slug} value={e.slug}>
                {e.topic}
              </option>
            ))}
          </select>
        )}
      </header>

      <main className="flex-1 flex flex-col lg:flex-row gap-6 p-6 min-h-0">
        {/* Sidebar */}
        <aside className="lg:w-80 flex-shrink-0 flex flex-col gap-4 min-h-0">
          <ThemePanel theme={theme} source={themeSource} themeSlug={data.themeSlug} />
          <ReferencePanel themeSlug={data.themeSlug} theme={theme} />
          <CaptionPanel data={data} theme={theme} />
        </aside>

        {/* Preview + strip */}
        <section className="flex-1 flex flex-col gap-4 min-w-0 min-h-0">
          <div
            ref={previewRef}
            className="flex-1 min-h-0 rounded-xl flex items-center justify-center relative"
            style={{ background: `${theme.palette.surface}88` }}
          >
            <div style={{ width: dims.width * scale, height: dims.height * scale }}>
              <InstagramSlideCanvas
                slide={activeSlide}
                theme={theme}
                themeSlug={data.themeSlug}
                format={data.format}
                scale={scale}
              />
            </div>

            {/* Prev / next arrows */}
            {activeIdx > 0 && (
              <NavButton side="left" theme={theme} onClick={() => setActiveIdx((p) => p - 1)} />
            )}
            {activeIdx < data.slides.length - 1 && (
              <NavButton side="right" theme={theme} onClick={() => setActiveIdx((p) => p + 1)} />
            )}
          </div>

          <SlideStrip data={data} theme={theme} activeIndex={activeIdx} onSelect={setActiveIdx} />

          <div
            className="text-center text-[11px] tracking-[0.2em] uppercase"
            style={{ color: theme.palette.textSecondary }}
          >
            {String(activeIdx + 1).padStart(2, '0')} / {String(data.slides.length).padStart(2, '0')}
          </div>
        </section>
      </main>
    </div>
  );
}

function NavButton({
  side,
  theme,
  onClick,
}: {
  side: 'left' | 'right';
  theme: ThemeTokens;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className="absolute top-1/2 -translate-y-1/2 w-11 h-11 rounded-full flex items-center justify-center cursor-pointer transition-transform hover:scale-110"
      style={{
        [side]: 12,
        background: `${theme.palette.bg}dd`,
        color: theme.palette.textPrimary,
        border: `1px solid ${theme.palette.textSecondary}33`,
      }}
      aria-label={side === 'left' ? 'Previous slide' : 'Next slide'}
    >
      <svg width="18" height="18" viewBox="0 0 20 20" fill="none">
        <path
          d={side === 'left' ? 'M12 4L6 10L12 16' : 'M8 4L14 10L8 16'}
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </button>
  );
}

function CaptionPanel({
  data,
  theme,
}: {
  data: InstagramCarouselData;
  theme: ThemeTokens;
}) {
  return (
    <div
      className="rounded-xl border p-4"
      style={{
        background: theme.palette.surface,
        borderColor: `${theme.palette.textSecondary}33`,
      }}
    >
      <div className="flex items-baseline justify-between mb-3">
        <span
          className="text-[10px] tracking-[0.2em] uppercase"
          style={{ color: theme.palette.textSecondary }}
        >
          Caption
        </span>
        <button
          className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded cursor-pointer transition-colors"
          style={{
            background: `${theme.palette.accent[0]}22`,
            color: theme.palette.accent[0],
          }}
          onClick={() => navigator.clipboard.writeText(data.caption)}
        >
          Copy
        </button>
      </div>
      <p
        className="text-[13px] leading-relaxed whitespace-pre-wrap"
        style={{
          color: theme.palette.textPrimary,
          fontFamily: `'${theme.typography.body}', system-ui`,
        }}
      >
        {data.caption}
      </p>
      <div className="flex flex-wrap gap-1 mt-3">
        {data.hashtags.map((h) => (
          <span
            key={h}
            className="text-[11px] px-2 py-0.5 rounded-full"
            style={{
              background: `${theme.palette.textSecondary}1a`,
              color: theme.palette.textSecondary,
            }}
          >
            #{h.replace(/^#/, '')}
          </span>
        ))}
      </div>
    </div>
  );
}
