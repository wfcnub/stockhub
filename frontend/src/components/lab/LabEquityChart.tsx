import { formatDate } from '@/lib/format';
import { formatSignedPct } from '@/lib/signalAudit';
import type { LabBenchmark, LabEquityPoint } from '@/types';

const W = 800;
const EQ_H = 200;
const DD_H = 70;
const GAP = 12;
const PAD = 4;

function scale(values: number[], top: number, height: number, min: number, max: number) {
  const span = max - min || 1;
  return values.map((v) => top + PAD + (1 - (v - min) / span) * (height - PAD * 2));
}

/**
 * Realised equity (start 100) with its drawdown below. Plain SVG: the lab needs no crosshair, and the
 * curve only moves on exit dates, so a step-free polyline is honest enough.
 */
export function LabEquityChart({
  points,
  label,
  benchmark = null,
}: {
  points: LabEquityPoint[];
  label: string;
  /** Index buy-and-hold over the same dates (#272), drawn as a second line when present. */
  benchmark?: LabBenchmark | null;
}) {
  if (points.length === 0) {
    return <p className="text-sm text-muted-foreground">No closed trades, so there is no equity curve.</p>;
  }
  const series = [{ date: points[0].date, equity: 100, drawdown_pct: 0 }, ...points];
  const xs = series.map((_, i) => (series.length > 1 ? (i / (series.length - 1)) * W : W / 2));
  const equities = series.map((p) => p.equity);
  // The benchmark is reported on the portfolio's equity dates; the start point is 100 for both.
  const benchByDate = new Map((benchmark?.equity ?? []).map((p) => [p.date, p.equity]));
  const bench = benchmark ? series.map((p, i) => (i === 0 ? 100 : (benchByDate.get(p.date) ?? null))) : [];
  const benchValues = bench.filter((v): v is number => v !== null);
  const eqMin = Math.min(100, ...equities, ...benchValues);
  const eqMax = Math.max(100, ...equities, ...benchValues);
  const eqY = scale(equities, 0, EQ_H, eqMin, eqMax);
  const baseY = scale([100], 0, EQ_H, eqMin, eqMax)[0];
  const worst = Math.min(0, ...series.map((p) => p.drawdown_pct));
  // At least a 10% band, so a shallow drawdown does not fill the whole strip.
  const ddMin = Math.min(-10, worst);
  const ddY = scale(
    series.map((p) => p.drawdown_pct),
    EQ_H + GAP,
    DD_H,
    ddMin,
    0,
  );
  const ddTop = EQ_H + GAP + PAD;
  const line = (ys: number[]) => ys.map((y, i) => `${xs[i].toFixed(1)},${y.toFixed(1)}`).join(' ');
  const ddArea = `0,${ddTop} ${line(ddY)} ${W},${ddTop}`;
  const last = series[series.length - 1];
  const benchPoints = bench
    .map((v, i) => (v === null ? null : `${xs[i].toFixed(1)},${scale([v], 0, EQ_H, eqMin, eqMax)[0].toFixed(1)}`))
    .filter((v): v is string => v !== null)
    .join(' ');

  return (
    <figure className="space-y-2">
      <svg
        role="img"
        aria-label={label}
        viewBox={`0 0 ${W} ${EQ_H + GAP + DD_H}`}
        preserveAspectRatio="none"
        className="h-72 w-full"
        data-testid="lab-equity-chart"
      >
        <line
          x1={0}
          x2={W}
          y1={baseY}
          y2={baseY}
          className="stroke-muted-foreground/40"
          strokeDasharray="4 4"
          vectorEffect="non-scaling-stroke"
        />
        {benchPoints ? (
          <polyline
            points={benchPoints}
            fill="none"
            className="stroke-muted-foreground"
            strokeWidth={1.5}
            strokeDasharray="6 3"
            vectorEffect="non-scaling-stroke"
            data-testid="lab-benchmark-line"
          />
        ) : null}
        <polyline
          points={line(eqY)}
          fill="none"
          className="stroke-primary"
          strokeWidth={2}
          vectorEffect="non-scaling-stroke"
        />
        <polygon points={ddArea} className="fill-red-500/20 stroke-red-500/60" vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className="flex flex-wrap justify-between gap-2 text-xs text-muted-foreground">
        <span>
          {formatDate(series[0].date)} to {formatDate(last.date)}
        </span>
        <span>
          Equity from 100 (dotted line) to {last.equity.toFixed(1)}
          {benchmark ? ` · grey dashes: ${benchmark.index_code} buy and hold` : ''} · lower band: realised drawdown,
          worst {formatSignedPct(worst, 1)}
        </span>
      </figcaption>
    </figure>
  );
}
