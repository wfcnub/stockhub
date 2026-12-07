import type { ChartDataPoint, DivergenceEvent, TriangleEvent } from '@/types';
import { withAlpha } from '@/lib/chartTheme';
import type { ChartThemeColors } from '@/lib/chartTheme';

/**
 * Pure helpers for the ticker chart: signal colours, overlay geometry and which divergences are shown.
 * They hold no DOM or chart state, so they are unit-tested in chartOverlays.test.ts.
 */

type ThemeColors = ChartThemeColors;

export function getMAColor(period: number, themeColors: ThemeColors): string {
  return themeColors.ma[period] ?? themeColors.macd;
}

export function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

export function timestampToChartDate(timestamp: number): string {
  return new Date(timestamp * 1000).toISOString().slice(0, 10);
}

export function dateStringToUnixSeconds(value: string): number {
  return Math.floor(new Date(`${value}T00:00:00Z`).getTime() / 1000);
}

// Threshold for considering a divergence "historical" (60 trading bars old)
export const MAX_LOOKBACK_BARS = 60;

export function isHistoricalDivergence(event: DivergenceEvent, data: ChartDataPoint[]): boolean {
  if (data.length === 0) return false;

  const signalTimestamp = event.signal_timestamp;
  let signalIndex = -1;

  for (let i = 0; i < data.length; i++) {
    if (dateStringToUnixSeconds(data[i].date) === signalTimestamp) {
      signalIndex = i;
      break;
    }
  }

  if (signalIndex === -1) return false;

  const barsAgo = data.length - 1 - signalIndex;
  return barsAgo >= MAX_LOOKBACK_BARS;
}

/** Overlay colour per divergence strategy (the --signal-* tokens). */
export function getDivergenceColor(event: DivergenceEvent, themeColors: ThemeColors): string {
  if (event.strategy_type === 'BULLISH_AGGRESSIVE') {
    return themeColors.signalAggressive;
  }

  if (event.strategy_type === 'BULLISH_EMERGING') {
    return themeColors.signalPending;
  }

  // BULLISH_CONFIRMED (default)
  return themeColors.signalConfirmed;
}

/** Potential triangles use the pending signal colour; breakouts use the up/down colours. */
export function getTriangleColor(event: TriangleEvent, themeColors: ThemeColors): string {
  if (event.state === 'potential') {
    return themeColors.signalPending;
  }

  if (event.breakout_direction === 'bearish') {
    return themeColors.negative;
  }

  return themeColors.positive;
}

export function getTriangleLineWidth(confidenceLevel: TriangleEvent['confidence_level']): number {
  if (confidenceLevel === 'high') {
    return 3;
  }

  if (confidenceLevel === 'medium') {
    return 2.4;
  }

  return 2;
}

export function getTriangleSignalPrice(event: TriangleEvent): number {
  if (event.state === 'breakout') {
    if (event.breakout_direction === 'bullish') {
      return event.upper_line.end_price;
    }
    if (event.breakout_direction === 'bearish') {
      return event.lower_line.end_price;
    }
  }

  return (event.upper_line.end_price + event.lower_line.end_price) / 2;
}

const CLIP_LEFT = 1;
const CLIP_RIGHT = 2;
const CLIP_BOTTOM = 4;
const CLIP_TOP = 8;

export interface ClippedLineSegment {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

function getClipOutCode(x: number, y: number, minX: number, minY: number, maxX: number, maxY: number): number {
  let code = 0;

  if (x < minX) {
    code |= CLIP_LEFT;
  } else if (x > maxX) {
    code |= CLIP_RIGHT;
  }

  if (y < minY) {
    code |= CLIP_TOP;
  } else if (y > maxY) {
    code |= CLIP_BOTTOM;
  }

  return code;
}

export function clipLineToRect(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  minX: number,
  minY: number,
  maxX: number,
  maxY: number,
): ClippedLineSegment | null {
  let currentX1 = x1;
  let currentY1 = y1;
  let currentX2 = x2;
  let currentY2 = y2;

  let outCode1 = getClipOutCode(currentX1, currentY1, minX, minY, maxX, maxY);
  let outCode2 = getClipOutCode(currentX2, currentY2, minX, minY, maxX, maxY);

  while (true) {
    if (!(outCode1 | outCode2)) {
      return {
        x1: currentX1,
        y1: currentY1,
        x2: currentX2,
        y2: currentY2,
      };
    }

    if (outCode1 & outCode2) {
      return null;
    }

    const outCodeOut = outCode1 || outCode2;
    let nextX = 0;
    let nextY = 0;

    if (outCodeOut & CLIP_TOP) {
      if (currentY2 === currentY1) {
        return null;
      }

      nextX = currentX1 + ((currentX2 - currentX1) * (minY - currentY1)) / (currentY2 - currentY1);
      nextY = minY;
    } else if (outCodeOut & CLIP_BOTTOM) {
      if (currentY2 === currentY1) {
        return null;
      }

      nextX = currentX1 + ((currentX2 - currentX1) * (maxY - currentY1)) / (currentY2 - currentY1);
      nextY = maxY;
    } else if (outCodeOut & CLIP_RIGHT) {
      if (currentX2 === currentX1) {
        return null;
      }

      nextY = currentY1 + ((currentY2 - currentY1) * (maxX - currentX1)) / (currentX2 - currentX1);
      nextX = maxX;
    } else {
      if (currentX2 === currentX1) {
        return null;
      }

      nextY = currentY1 + ((currentY2 - currentY1) * (minX - currentX1)) / (currentX2 - currentX1);
      nextX = minX;
    }

    if (outCodeOut === outCode1) {
      currentX1 = nextX;
      currentY1 = nextY;
      outCode1 = getClipOutCode(currentX1, currentY1, minX, minY, maxX, maxY);
    } else {
      currentX2 = nextX;
      currentY2 = nextY;
      outCode2 = getClipOutCode(currentX2, currentY2, minX, minY, maxX, maxY);
    }
  }
}

export interface DivergenceVisibility {
  showInvalidated: boolean;
  showHistorical: boolean;
  showEmerging: boolean;
}

/** Whether a divergence is drawn, given the three overlay toggles. */
export function isDivergenceShown(
  event: DivergenceEvent,
  isHistorical: boolean,
  visibility: DivergenceVisibility,
): boolean {
  if (event.is_invalidated === true && !visibility.showInvalidated) return false;
  if (isHistorical && !visibility.showHistorical) return false;
  if (event.strategy_type === 'BULLISH_EMERGING' && !visibility.showEmerging) return false;
  return true;
}

export interface DivergenceStyle {
  /** Colour of the connecting line (and the RSI line in the bullish view). */
  lineColor: string;
  /** Colour of the box around the two lows. */
  boxColor: string;
  backgroundOpacity: number;
  borderOpacity: number;
}

/** Colours and opacities for a divergence: invalidated ones fade, historical ones turn grey. */
export function getDivergenceStyle(
  event: DivergenceEvent,
  isHistorical: boolean,
  themeColors: ThemeColors,
): DivergenceStyle {
  const signalColor = getDivergenceColor(event, themeColors);
  const isInvalidated = event.is_invalidated === true;

  let lineColor = signalColor;
  if (isInvalidated) {
    lineColor = withAlpha(signalColor, 0.55);
  } else if (isHistorical) {
    lineColor = withAlpha(themeColors.muted, 0.5);
  }

  let backgroundOpacity = event.grade === 'oversold' ? 0.2 : 0.1;
  let borderOpacity = 0.5;
  if (isInvalidated) {
    backgroundOpacity = 0.06;
    borderOpacity = 0.35;
  } else if (isHistorical) {
    backgroundOpacity = 0.04;
    borderOpacity = 0.25;
  }

  return { lineColor, boxColor: isHistorical ? themeColors.muted : signalColor, backgroundOpacity, borderOpacity };
}

export interface OverlayBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** The box around two lows, padded 8px vertically and clipped to the overlay; null when nothing is visible. */
export function getDivergenceBox(
  x1: number,
  x2: number,
  y1: number,
  y2: number,
  overlayWidth: number,
  overlayHeight: number,
): OverlayBox | null {
  const left = Math.max(Math.min(x1, x2), 0);
  const right = Math.min(Math.max(x1, x2), overlayWidth);
  const top = Math.max(Math.min(y1, y2) - 8, 0);
  const bottom = Math.min(Math.max(y1, y2) + 8, overlayHeight);

  if (right <= left || bottom <= top) {
    return null;
  }

  return { left, top, width: right - left, height: bottom - top };
}

export interface OverlayLineGeometry {
  left: number;
  top: number;
  length: number;
  /** Rotation in degrees around the line start. */
  angle: number;
}

/** A line clipped to the overlay and expressed as position, length and angle; null when it is not visible. */
export function getOverlayLineGeometry(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  maxX: number,
  maxY: number,
): OverlayLineGeometry | null {
  if (maxX <= 0 || maxY <= 0) {
    return null;
  }

  const clipped = clipLineToRect(x1, y1, x2, y2, 0, 0, maxX, maxY);
  if (!clipped) {
    return null;
  }

  const length = Math.hypot(clipped.x2 - clipped.x1, clipped.y2 - clipped.y1);
  if (length <= 0) {
    return null;
  }

  const angle = Math.atan2(clipped.y2 - clipped.y1, clipped.x2 - clipped.x1) * (180 / Math.PI);
  return { left: clipped.x1, top: clipped.y1, length, angle };
}

/** Line opacity for a triangle, higher for more confident ones. */
export function getTriangleOpacity(confidenceLevel: TriangleEvent['confidence_level']): number {
  if (confidenceLevel === 'high') return 0.95;
  if (confidenceLevel === 'medium') return 0.82;
  return 0.7;
}

export function getTriangleMarkerSize(confidenceLevel: TriangleEvent['confidence_level']): number {
  return confidenceLevel === 'high' ? 10 : 8;
}
