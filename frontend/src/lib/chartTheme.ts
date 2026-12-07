/**
 * Chart colours for Lightweight Charts, resolved from the CSS variables in `app/globals.css`
 * (`:root` for light, `.dark` for dark). Canvas charts cannot read CSS variables themselves, so every
 * chart effect calls `getChartThemeColors()` when it (re)builds, after the theme class has settled.
 *
 * Chart-facing variables hold hex colours (`#26a69a`). `withAlpha()` turns them into `rgba()` for
 * fills and faded lines. Data colours never use the brand green (`--primary`): up/down is
 * `--positive` / `--negative`, overlays use `--signal-*`.
 */
export const MA_PERIODS = [10, 15, 20, 50, 100, 200] as const;

export interface ChartThemeColors {
  background: string;
  textColor: string;
  gridColor: string;
  borderColor: string;
  crosshair: string;
  positive: string;
  negative: string;
  muted: string;
  volumeUp: string;
  volumeDown: string;
  rsi: string;
  macd: string;
  macdSignal: string;
  signalConfirmed: string;
  signalAggressive: string;
  signalPending: string;
  ma: Record<number, string>;
}

// Dark-theme values (the default theme), used during SSR and when a variable is missing.
const FALLBACKS = {
  '--chart-text': '#b3b3b3',
  '--chart-grid': '#222222',
  '--border': '#2a2a2a',
  '--subtle-foreground': '#868686',
  '--positive': '#26a69a',
  '--negative': '#ef5350',
  '--chart-rsi': '#b3b3b3',
  '--chart-1': '#4c9aff',
  '--chart-2': '#f5a524',
  '--signal-confirmed': '#f472b6',
  '--signal-aggressive': '#facc15',
  '--signal-pending': '#22d3ee',
  '--ma-10': '#fde68a',
  '--ma-15': '#fbbf24',
  '--ma-20': '#f97316',
  '--ma-50': '#bfdbfe',
  '--ma-100': '#60a5fa',
  '--ma-200': '#2563eb',
} as const;

type ChartVariable = keyof typeof FALLBACKS;

function readVariable(styles: CSSStyleDeclaration | null, name: ChartVariable): string {
  const value = styles?.getPropertyValue(name).trim();
  return value ? value : FALLBACKS[name];
}

function parseHex(color: string): [number, number, number] | null {
  const match = color.trim().match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!match) {
    return null;
  }

  const hex =
    match[1].length === 3
      ? match[1]
          .split('')
          .map((char) => char + char)
          .join('')
      : match[1];

  return [0, 2, 4].map((offset) => parseInt(hex.slice(offset, offset + 2), 16)) as [number, number, number];
}

/**
 * `#26a69a` + 0.5 → `rgba(38, 166, 154, 0.5)`; `rgb(38, 166, 154)` works too. Comma syntax on purpose:
 * Lightweight Charts parses colour strings itself, and legacy rgba() is the format every browser it
 * supports understands. Any other format is returned unchanged.
 */
export function withAlpha(color: string, alpha: number): string {
  const rgbMatch = color.trim().match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
  const channels = rgbMatch ? [rgbMatch[1], rgbMatch[2], rgbMatch[3]].map(Number) : parseHex(color);
  if (!channels) {
    return color;
  }

  return `rgba(${channels.join(', ')}, ${alpha})`;
}

/** `#26a69a` → `rgb(38, 166, 154)`; other formats unchanged. */
function toRgb(color: string): string {
  const channels = parseHex(color);
  return channels ? `rgb(${channels.join(', ')})` : color;
}

export function getChartThemeColors(): ChartThemeColors {
  const styles = typeof window === 'undefined' ? null : window.getComputedStyle(document.documentElement);
  const read = (name: ChartVariable) => readVariable(styles, name);

  const positive = read('--positive');
  const negative = read('--negative');

  return {
    background: 'rgba(0, 0, 0, 0)', // let the surrounding card background show through
    textColor: toRgb(read('--chart-text')),
    gridColor: toRgb(read('--chart-grid')),
    borderColor: toRgb(read('--border')),
    crosshair: withAlpha(read('--subtle-foreground'), 0.8),
    positive: toRgb(positive),
    negative: toRgb(negative),
    muted: toRgb(read('--subtle-foreground')),
    volumeUp: withAlpha(positive, 0.45),
    volumeDown: withAlpha(negative, 0.45),
    rsi: toRgb(read('--chart-rsi')),
    macd: toRgb(read('--chart-1')),
    macdSignal: toRgb(read('--chart-2')),
    signalConfirmed: toRgb(read('--signal-confirmed')),
    signalAggressive: toRgb(read('--signal-aggressive')),
    signalPending: toRgb(read('--signal-pending')),
    ma: Object.fromEntries(
      MA_PERIODS.map((period) => [period, toRgb(read(`--ma-${period}` as ChartVariable))]),
    ) as Record<number, string>,
  };
}
