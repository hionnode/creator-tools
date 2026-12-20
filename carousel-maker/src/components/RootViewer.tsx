import { useEffect, useState } from 'react';
import CarouselViewer from './CarouselViewer';
import InstagramViewer from './instagram/InstagramViewer';

type Mode = 'linkedin' | 'instagram';

const STORAGE_KEY = 'carousel-maker:mode';

export default function RootViewer() {
  const [mode, setMode] = useState<Mode>('linkedin');

  useEffect(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY) as Mode | null;
      if (saved === 'linkedin' || saved === 'instagram') setMode(saved);
    } catch {
      // ignore
    }
  }, []);

  const switchMode = (next: Mode) => {
    setMode(next);
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // ignore
    }
  };

  return (
    <div className="relative min-h-screen">
      <ModeSwitcher mode={mode} onChange={switchMode} />
      {mode === 'linkedin' ? <CarouselViewer /> : <InstagramViewer />}
    </div>
  );
}

function ModeSwitcher({ mode, onChange }: { mode: Mode; onChange: (m: Mode) => void }) {
  return (
    <div className="fixed top-3 left-1/2 -translate-x-1/2 z-50 flex items-center rounded-full border border-white/10 bg-black/60 backdrop-blur px-1 py-1 text-xs">
      <button
        onClick={() => onChange('linkedin')}
        className={`px-3 py-1.5 rounded-full cursor-pointer transition-colors ${
          mode === 'linkedin'
            ? 'bg-white text-black font-semibold'
            : 'text-white/70 hover:text-white'
        }`}
      >
        LinkedIn
      </button>
      <button
        onClick={() => onChange('instagram')}
        className={`px-3 py-1.5 rounded-full cursor-pointer transition-colors ${
          mode === 'instagram'
            ? 'bg-white text-black font-semibold'
            : 'text-white/70 hover:text-white'
        }`}
      >
        Instagram
      </button>
    </div>
  );
}
