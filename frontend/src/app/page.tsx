'use client';

import { DataHealthCard, FeatureBoxes, HeroSection, SyncSection } from '@/components/landing';
import { ControlShell } from '@/components/layout/ControlShell';

export default function Home() {
  return (
    <ControlShell
      activeSection="dashboard"
      title="Dashboard"
      subtitle="What StockHub covers, the latest data sync and data health."
    >
      <HeroSection />

      <FeatureBoxes />

      <div className="grid gap-6 xl:grid-cols-2 xl:items-start">
        <SyncSection />
        <DataHealthCard />
      </div>
    </ControlShell>
  );
}
