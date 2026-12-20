import type { ThemeTokens } from '@lib/instagram/types';

interface Props {
  theme: ThemeTokens;
  source: 'explicit' | 'default';
  themeSlug: string;
}

export default function ThemePanel({ theme, source, themeSlug }: Props) {
  return (
    <div
      className="rounded-xl border p-4 text-[13px]"
      style={{
        background: theme.palette.surface,
        borderColor: `${theme.palette.textSecondary}33`,
        color: theme.palette.textPrimary,
        fontFamily: `'${theme.typography.body}', system-ui`,
      }}
    >
      <div className="flex items-baseline justify-between mb-3">
        <span
          className="text-[10px] tracking-[0.2em] uppercase"
          style={{ color: theme.palette.textSecondary }}
        >
          Theme · {themeSlug}
        </span>
        <span
          className="text-[10px] rounded-full px-2 py-0.5"
          style={{
            background: source === 'explicit' ? theme.palette.accent[0] : `${theme.palette.textSecondary}22`,
            color: source === 'explicit' ? theme.palette.bg : theme.palette.textSecondary,
          }}
        >
          {source === 'explicit' ? 'from references' : 'default'}
        </span>
      </div>

      {/* Palette swatches */}
      <div className="flex gap-1 mb-3">
        {theme.palette.accent.map((c, i) => (
          <div
            key={i}
            className="h-10 flex-1 rounded"
            style={{ background: c }}
            title={c}
          />
        ))}
      </div>

      {/* Typography sample */}
      <div className="mb-3">
        <div
          style={{
            fontFamily: `'${theme.typography.display}', system-ui`,
            fontWeight: theme.typography.displayWeight,
            fontSize: 28,
            lineHeight: 1.05,
            letterSpacing: '-0.02em',
          }}
        >
          Display · {theme.typography.display}
        </div>
        <div
          className="mt-1"
          style={{
            fontFamily: `'${theme.typography.body}', system-ui`,
            fontWeight: theme.typography.bodyWeight,
            fontSize: 13,
            color: theme.palette.textSecondary,
          }}
        >
          Body · {theme.typography.body} · {theme.typography.bodyWeight}
        </div>
      </div>

      {/* Mood chips */}
      <div className="flex flex-wrap gap-1 mb-3">
        {[
          theme.mood.era,
          theme.mood.density,
          `${theme.mood.contrast} contrast`,
          theme.composition.chartPersonality,
        ].map((tag) => (
          <span
            key={tag}
            className="text-[10px] px-2 py-0.5 rounded-full uppercase tracking-wider"
            style={{
              background: `${theme.palette.textSecondary}1a`,
              color: theme.palette.textSecondary,
            }}
          >
            {tag}
          </span>
        ))}
      </div>

      <p
        className="text-[11px] leading-relaxed italic"
        style={{ color: theme.palette.textSecondary }}
      >
        {theme.sourceNotes}
      </p>
    </div>
  );
}
