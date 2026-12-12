import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { EdgeStatusBadge } from './EdgeStatusBadge';

describe('EdgeStatusBadge (#302)', () => {
  it('labels the edge status "Beats random entry" and shows the absolute expectancy next to it', () => {
    render(<EdgeStatusBadge status="edge" expectancyPct={0.84} />);
    expect(screen.getByRole('button', { name: /^Beats random entry\. Beat a random entry/ })).toBeInTheDocument();
    expect(screen.getByTestId('edge-expectancy')).toHaveTextContent('avg +0.84%');
  });

  it('shows a negative expectancy as it is, even next to a passing gate', () => {
    render(<EdgeStatusBadge status="edge" expectancyPct={-0.12} interactive={false} />);
    expect(screen.getByText('Beats random entry')).toBeInTheDocument();
    expect(screen.getByTestId('edge-expectancy')).toHaveTextContent('avg -0.12%');
  });

  it('leaves the expectancy out when it is unknown, and renders nothing without a status', () => {
    const { container, rerender } = render(<EdgeStatusBadge status="unproven" expectancyPct={null} />);
    expect(screen.getByText('Unproven')).toBeInTheDocument();
    expect(screen.queryByTestId('edge-expectancy')).not.toBeInTheDocument();
    rerender(<EdgeStatusBadge status={null} expectancyPct={1} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('labels a pooled detector status "all markets" in the badge and its description', () => {
    render(<EdgeStatusBadge status="edge" allMarkets />);
    expect(screen.getByText('Beats random entry · all markets')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Pooled across all markets \(IDX and US ETFs\)/ })).toBeInTheDocument();
    expect(document.querySelector('[data-edge-scope="all"]')).not.toBeNull();
  });
});
