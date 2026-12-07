'use client';

import { HeroSection, SyncSection, FeatureBoxes } from '@/components/landing';
import { ControlShell } from '@/components/layout/ControlShell';

export default function Home() {
  return (
    <ControlShell
      activeSection="dashboard"
      title="Dashboard"
      subtitle="What StockHub covers, and the latest data sync."
    >
      <HeroSection />

      <FeatureBoxes />

      <SyncSection />
    </ControlShell>
  );
}
