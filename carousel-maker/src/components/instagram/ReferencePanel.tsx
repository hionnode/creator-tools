import { useEffect, useState } from 'react';
import type { ThemeTokens } from '@lib/instagram/types';

interface Props {
  themeSlug: string;
  theme: ThemeTokens;
}

interface Ref {
  file: string;
  url: string;
}

export default function ReferencePanel({ themeSlug, theme }: Props) {
  const [refs, setRefs] = useState<Ref[]>([]);

  useEffect(() => {
    let cancelled = false;
    fetch(`/api/instagram/references/${themeSlug}`)
      .then((r) => (r.ok ? r.json() : []))
      .then((data) => {
        if (!cancelled) setRefs(data);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [themeSlug]);

  if (refs.length === 0) return null;

  return (
    <div
      className="rounded-xl border p-4"
      style={{
        background: theme.palette.surface,
        borderColor: `${theme.palette.textSecondary}33`,
      }}
    >
      <div
        className="text-[10px] tracking-[0.2em] uppercase mb-3"
        style={{ color: theme.palette.textSecondary }}
      >
        References ({refs.length})
      </div>
      <div className="grid grid-cols-3 gap-2">
        {refs.map((r) => (
          <a
            key={r.file}
            href={r.url}
            target="_blank"
            rel="noreferrer"
            className="block aspect-square rounded-md overflow-hidden"
            style={{ background: theme.palette.bg }}
          >
            <img
              src={r.url}
              alt={r.file}
              className="w-full h-full object-cover hover:scale-105 transition-transform"
            />
          </a>
        ))}
      </div>
    </div>
  );
}
