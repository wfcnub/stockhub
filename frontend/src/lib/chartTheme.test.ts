import { afterEach, describe, expect, it } from 'vitest';
import { getChartThemeColors, withAlpha } from './chartTheme';

afterEach(() => {
  document.documentElement.removeAttribute('style');
});

describe('getChartThemeColors', () => {
  it('falls back to the dark theme when no CSS variables are defined', () => {
    const colors = getChartThemeColors();

    expect(colors.positive).toBe('rgb(38, 166, 154)');
    expect(colors.negative).toBe('rgb(239, 83, 80)');
    expect(colors.ma[10]).toBe('rgb(253, 230, 138)');
  });

  it('reads the shadcn and chart variables so charts follow the active theme', () => {
    const root = document.documentElement;
    root.style.setProperty('--positive', '#010203');
    root.style.setProperty('--border', '#0a141e');
    root.style.setProperty('--chart-text', '#040506');
    root.style.setProperty('--ma-200', '#abc');

    const colors = getChartThemeColors();

    expect(colors.positive).toBe('rgb(1, 2, 3)');
    expect(colors.volumeUp).toBe('rgba(1, 2, 3, 0.45)');
    expect(colors.borderColor).toBe('rgb(10, 20, 30)');
    expect(colors.textColor).toBe('rgb(4, 5, 6)');
    expect(colors.ma[200]).toBe('rgb(170, 187, 204)');
  });

  it('keeps up/down colours apart from the brand green', () => {
    document.documentElement.style.setProperty('--primary', '#1db954');

    const colors = getChartThemeColors();

    expect(Object.values(colors)).not.toContain('rgb(29, 185, 84)');
    expect(Object.values(colors.ma)).not.toContain('rgb(29, 185, 84)');
  });

  it('returns every key the charts read', () => {
    expect(Object.keys(getChartThemeColors()).sort()).toEqual(
      [
        'background',
        'borderColor',
        'crosshair',
        'gridColor',
        'ma',
        'macd',
        'macdSignal',
        'muted',
        'negative',
        'positive',
        'rsi',
        'signalAggressive',
        'signalConfirmed',
        'signalPending',
        'textColor',
        'volumeDown',
        'volumeUp',
      ].sort(),
    );
  });
});

describe('withAlpha', () => {
  it('adds alpha to hex and rgb colours and leaves other formats alone', () => {
    expect(withAlpha('#ff0000', 0.5)).toBe('rgba(255, 0, 0, 0.5)');
    expect(withAlpha('#f00', 0.2)).toBe('rgba(255, 0, 0, 0.2)');
    expect(withAlpha('rgb(1, 2, 3)', 0.1)).toBe('rgba(1, 2, 3, 0.1)');
    expect(withAlpha('oklch(0.7 0.1 150)', 0.5)).toBe('oklch(0.7 0.1 150)');
  });
});
