import { useMemo, useState, useEffect } from 'react';
import type { ComponentType } from 'react';
import type { ChartElement, ThemeTokens } from '@lib/instagram/types';
import { chartDefaultsForTheme } from '@lib/instagram/design-system';

// react-apexcharts is browser-only (uses window). Load lazily so SSR doesn't
// crash.
type ApexChartProps = {
  options: Record<string, unknown>;
  series: unknown;
  type: string;
  width?: number | string;
  height?: number | string;
};
type ApexChartComponent = ComponentType<ApexChartProps>;

interface Props {
  el: ChartElement;
  theme: ThemeTokens;
}

export default function ChartEl({ el, theme }: Props) {
  const [Chart, setChart] = useState<ApexChartComponent | null>(null);

  useEffect(() => {
    let cancelled = false;
    import('react-apexcharts').then((mod) => {
      // the package is CommonJS, so the component can sit one `default` deeper
      const found = mod.default as unknown as ApexChartComponent & { default?: ApexChartComponent };
      if (!cancelled) setChart(() => found.default ?? found);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const options = useMemo(() => {
    const defaults = chartDefaultsForTheme(theme);
    const merged = deepMerge(defaults, el.options ?? {});
    // Categories land in xaxis.categories for axis charts, in labels for pie/donut.
    if (el.categories) {
      if (['pie', 'donut', 'polarArea'].includes(el.chartType)) {
        (merged as Record<string, unknown>).labels = el.categories;
      } else {
        const xaxis = (merged as Record<string, Record<string, unknown>>).xaxis ?? {};
        xaxis.categories = el.categories;
        (merged as Record<string, unknown>).xaxis = xaxis;
      }
    }
    // chartType → chart.type
    const chart = ((merged as Record<string, Record<string, unknown>>).chart ?? {}) as Record<string, unknown>;
    chart.type = apexTypeFor(el.chartType);
    (merged as Record<string, unknown>).chart = chart;

    // Bar vs column: ApexCharts has only "bar"; horizontal flag distinguishes.
    if (el.chartType === 'bar' || el.chartType === 'column') {
      const plot = ((merged as Record<string, Record<string, unknown>>).plotOptions ?? {}) as Record<string, Record<string, unknown>>;
      const bar = (plot.bar ?? {}) as Record<string, unknown>;
      bar.horizontal = el.chartType === 'bar';
      plot.bar = bar;
      (merged as Record<string, unknown>).plotOptions = plot;
    }

    return merged;
  }, [el, theme]);

  return (
    <div
      style={{
        position: 'absolute',
        left: el.x,
        top: el.y,
        width: el.width,
        height: el.height,
        display: 'flex',
        flexDirection: 'column',
      }}
    >
      <div style={{ flex: 1, minHeight: 0 }}>
        {Chart ? (
          <Chart
            options={options}
            series={el.series}
            type={apexTypeFor(el.chartType)}
            width="100%"
            height="100%"
          />
        ) : (
          <div
            style={{
              width: '100%',
              height: '100%',
              background: theme.palette.surface,
              borderRadius: theme.mood.cornerRadius,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: theme.palette.textSecondary,
              fontSize: 20,
              fontFamily: `'${theme.typography.body}', system-ui`,
            }}
          >
            Loading chart…
          </div>
        )}
      </div>
      {(el.caption || el.source) && (
        <div
          style={{
            marginTop: 16,
            fontSize: 22,
            lineHeight: 1.35,
            color: theme.palette.textSecondary,
            fontFamily: `'${theme.typography.body}', system-ui`,
            display: 'flex',
            justifyContent: 'space-between',
            gap: 24,
          }}
        >
          <span>{el.caption}</span>
          {el.source ? <span style={{ opacity: 0.7 }}>{el.source}</span> : null}
        </div>
      )}
    </div>
  );
}

function apexTypeFor(t: ChartElement['chartType']): string {
  if (t === 'column') return 'bar';
  return t;
}

function deepMerge<A extends Record<string, unknown>, B extends Record<string, unknown>>(a: A, b: B): A & B {
  const out: Record<string, unknown> = { ...a };
  for (const k of Object.keys(b)) {
    const av = (a as Record<string, unknown>)[k];
    const bv = (b as Record<string, unknown>)[k];
    if (isPlainObject(av) && isPlainObject(bv)) {
      out[k] = deepMerge(av, bv);
    } else {
      out[k] = bv;
    }
  }
  return out as A & B;
}

function isPlainObject(x: unknown): x is Record<string, unknown> {
  return typeof x === 'object' && x !== null && !Array.isArray(x);
}
