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
    render(<EdgeStatusBadge status="edge" scope={{ kind: 'all' }} />);
    expect(screen.getByText('Beats random entry · all markets')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Pooled across all markets \(IDX and US ETFs\)/ })).toBeInTheDocument();
    expect(document.querySelector('[data-edge-scope="all"]')).not.toBeNull();
  });

  it('keeps the label short for a home-index row and says the scope in the description', () => {
    render(<EdgeStatusBadge status="unproven" scope={{ kind: 'index', code: null }} />);
    expect(screen.getByText('Unproven')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /this ticker's home index/ })).toBeInTheDocument();
  });
});

describe('EdgeStatusBadge market ratings (#351)', () => {
  it('renders green "Beats random and profitable" with net/excess ranges and signal count only when 20-bar actionable', () => {
    render(
      <EdgeStatusBadge
        rating={{
          market_edge_status: 'edge',
          profit_status: 'profitable',
          actionable: true,
          info_only: false,
          rating_market: 'IDX',
          rating_market_label: 'IDX',
          block_count: 71,
          block_unit: 'month',
          market_avg_net_return_pct: 4.27,
          net_ci_low: 1.86,
          net_ci_high: 6.69,
          market_avg_excess_return_pct: 2.83,
          market_excess_ci_low: 0.12,
          market_excess_ci_high: 5.53,
          market_sample_count: 8055,
        }}
      />,
    );
    const badge = document.querySelector('[data-actionable="true"]');
    expect(badge).not.toBeNull();
    expect(badge).toHaveAttribute('data-rating-tone', 'positive');
    expect(badge).toHaveTextContent('Beats random and profitable');
    expect(screen.getByTestId('actionable-rating-summary')).toHaveTextContent(
      '+4.3% after costs (range +1.9% to +6.7%), +2.8% vs random entries (range +0.1% to +5.5%), 8,055 signals',
    );
  });

  it('renders neutral "Loses less than random" and stock average move for bearish edge + losing signals', () => {
    render(
      <EdgeStatusBadge
        direction="bearish"
        rating={{
          market_edge_status: 'edge',
          profit_status: 'losing',
          actionable: false,
          info_only: false,
          rating_market: 'US_EQ',
          rating_market_label: 'US stocks',
          stock_avg_return_pct: 0.77,
        }}
      />,
    );
    const badge = document.querySelector('[data-actionable="false"]');
    expect(badge).not.toBeNull();
    expect(badge).toHaveAttribute('data-rating-tone', 'neutral');
    expect(badge).toHaveTextContent('Loses less than random');
    expect(screen.getByTestId('stock-avg-move')).toHaveTextContent('stock avg +0.77%');
  });

  it('renders neutral "Beats random entries, profit not proven" for edge + unproven', () => {
    render(
      <EdgeStatusBadge
        rating={{
          market_edge_status: 'edge',
          profit_status: 'unproven',
          actionable: false,
          info_only: false,
          rating_market: 'IDX',
          rating_market_label: 'IDX',
        }}
      />,
    );
    const badge = document.querySelector('[data-actionable="false"]');
    expect(badge).toHaveAttribute('data-rating-tone', 'neutral');
    expect(badge).toHaveTextContent('Beats random entries, profit not proven');
  });

  it('never renders a green positive badge for 60-bar info-only ratings', () => {
    render(
      <EdgeStatusBadge
        rating={{
          market_edge_status: 'edge',
          profit_status: 'profitable',
          actionable: true,
          info_only: true,
          rating_market: 'IDX',
          rating_market_label: 'IDX',
        }}
      />,
    );
    const badge = document.querySelector('[data-info-only="true"]');
    expect(badge).not.toBeNull();
    expect(badge).toHaveAttribute('data-actionable', 'false');
    expect(badge).toHaveAttribute('data-rating-tone', 'neutral');
  });

  it('falls back to legacy status when rating_market is null, and keeps legacy edge neutral (never green)', () => {
    const { rerender } = render(
      <EdgeStatusBadge
        status="no_edge"
        rating={{
          rating_market: null,
          market_edge_status: 'unproven',
          profit_status: 'unproven',
          actionable: false,
          info_only: false,
        }}
      />,
    );
    expect(screen.getByText('No edge')).toBeInTheDocument();
    expect(screen.queryByText('Unproven')).not.toBeInTheDocument();

    rerender(
      <EdgeStatusBadge
        status="edge"
        rating={{
          rating_market: null,
          market_edge_status: 'unproven',
          profit_status: 'unproven',
          actionable: false,
          info_only: false,
        }}
      />,
    );
    const badge = document.querySelector('[data-edge-status="edge"]');
    expect(badge).not.toBeNull();
    expect(badge).toHaveTextContent('Beats random entry');
    expect(badge?.className).toContain('text-muted-foreground');
    expect(badge?.className).not.toContain('text-positive');
    expect(badge?.className).not.toContain('border-positive');
    expect(badge?.className).not.toContain('text-teal-800');
  });
});
