import Link from 'next/link';
import { ArrowRight, ChartCandlestick, ListFilter } from 'lucide-react';
import { Card } from '@/components/ui/card';

const features = [
  {
    title: 'Ticker charts',
    description: 'Search any listed symbol, then read its candles with moving averages, RSI and MACD.',
    href: '/tickers',
    cta: 'Browse tickers',
    icon: ChartCandlestick,
    tags: ['MA 10 to 200', 'RSI 14', 'MACD'],
  },
  {
    title: 'Signal screener',
    description: 'Find fresh bullish RSI divergences and triangle breakouts across an index in one list.',
    href: '/screener',
    cta: 'Open the screener',
    icon: ListFilter,
    tags: ['Divergences', 'Triangles', '1 to 30 days'],
  },
] as const;

export function FeatureBoxes() {
  return (
    <section aria-label="Features" className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {features.map((feature) => {
        const Icon = feature.icon;
        return (
          <Link
            key={feature.title}
            href={feature.href}
            className="group rounded-xl outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <Card className="h-full gap-4 px-6 py-6 transition-[transform,background-color] duration-200 ease-out group-hover:-translate-y-0.5 group-hover:bg-accent motion-reduce:transform-none">
              <span className="inline-flex size-10 items-center justify-center rounded-lg bg-secondary text-foreground">
                <Icon className="size-5" aria-hidden="true" />
              </span>
              <div>
                <h3 className="text-lg font-bold">{feature.title}</h3>
                <p className="mt-1 text-sm text-muted-foreground">{feature.description}</p>
              </div>
              <ul className="flex flex-wrap gap-1.5" aria-label={`${feature.title} includes`}>
                {feature.tags.map((tag) => (
                  <li
                    key={tag}
                    className="rounded-full bg-secondary px-2.5 py-0.5 text-xs font-medium text-muted-foreground"
                  >
                    {tag}
                  </li>
                ))}
              </ul>
              <span className="mt-auto inline-flex items-center gap-1 text-sm font-semibold">
                <span className="bg-linear-to-r from-foreground to-foreground bg-[length:0%_1px] bg-left-bottom bg-no-repeat pb-0.5 transition-[background-size] duration-300 group-hover:bg-[length:100%_1px]">
                  {feature.cta}
                </span>
                <ArrowRight
                  className="size-4 transition-transform duration-200 group-hover:translate-x-0.5 motion-reduce:transform-none"
                  aria-hidden="true"
                />
              </span>
            </Card>
          </Link>
        );
      })}
    </section>
  );
}
