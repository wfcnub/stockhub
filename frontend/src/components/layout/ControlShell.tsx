'use client';

import Link from 'next/link';
import { useState, type ReactNode } from 'react';
import {
  Bookmark,
  ChartCandlestick,
  FlaskConical,
  GitCompareArrows,
  Trophy,
  Layers,
  LayoutDashboard,
  ListFilter,
  NotebookPen,
  Settings,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Separator } from '@/components/ui/separator';
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarTrigger,
} from '@/components/ui/sidebar';
import { ThemeToggle } from '@/components/theme/ThemeToggle';
import { SettingsDialog } from './SettingsDialog';

type SectionKey =
  | 'dashboard'
  | 'tickers'
  | 'screener'
  | 'confluence'
  | 'versions'
  | 'live'
  | 'watchlists'
  | 'journal'
  | 'lab'
  | 'analysis';

interface ControlShellProps {
  activeSection: SectionKey;
  title: string;
  subtitle: string;
  actionLabel?: string;
  actionHref?: string;
  children: ReactNode;
}

const navItems: Array<{ key: SectionKey; label: string; href: string; icon: ReactNode }> = [
  { key: 'dashboard', label: 'Dashboard', href: '/', icon: <LayoutDashboard /> },
  { key: 'tickers', label: 'Tickers', href: '/tickers', icon: <ChartCandlestick /> },
  { key: 'screener', label: 'Screener', href: '/screener', icon: <ListFilter /> },
  { key: 'confluence', label: 'Confluence', href: '/confluence', icon: <Layers /> },
  { key: 'versions', label: 'Versions', href: '/detectors/compare', icon: <GitCompareArrows /> },
  { key: 'live', label: 'Live', href: '/detectors/live', icon: <Trophy /> },
  { key: 'watchlists', label: 'Watchlists', href: '/watchlists', icon: <Bookmark /> },
  { key: 'journal', label: 'Journal', href: '/journal', icon: <NotebookPen /> },
  { key: 'lab', label: 'Lab', href: '/lab', icon: <FlaskConical /> },
];

/** The StockHub mark: three rising bars in a rounded square. */
export function BrandMark({ className = '' }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground ${className}`}
    >
      <svg viewBox="0 0 20 20" className="size-4" fill="currentColor">
        <rect x="3" y="10" width="3.2" height="7" rx="1" />
        <rect x="8.4" y="6.5" width="3.2" height="10.5" rx="1" />
        <rect x="13.8" y="3" width="3.2" height="14" rx="1" />
      </svg>
    </span>
  );
}

function AppSidebar({ activeSection, onOpenSettings }: { activeSection: SectionKey; onOpenSettings: () => void }) {
  // The ticker detail page belongs to the Tickers section.
  const current = activeSection === 'analysis' ? 'tickers' : activeSection;

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="px-3 pt-4 pb-2">
        <Link
          href="/"
          className="flex items-center gap-2.5 rounded-lg px-1 py-1 outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring group-data-[collapsible=icon]:px-0"
        >
          <BrandMark />
          <span className="text-base font-bold tracking-tight group-data-[collapsible=icon]:hidden">StockHub</span>
        </Link>
      </SidebarHeader>

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Browse</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {navItems.map((item) => {
                const isActive = item.key === current;
                return (
                  <SidebarMenuItem key={item.key}>
                    <SidebarMenuButton
                      asChild
                      isActive={isActive}
                      tooltip={item.label}
                      size="lg"
                      className="h-10 font-semibold text-muted-foreground hover:text-foreground data-active:text-foreground data-active:[&_svg]:text-primary"
                    >
                      <Link href={item.href} aria-current={isActive ? 'page' : undefined}>
                        {item.icon}
                        <span>{item.label}</span>
                      </Link>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                );
              })}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className="pb-4">
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              tooltip="Settings"
              size="lg"
              onClick={onOpenSettings}
              className="h-10 font-semibold text-muted-foreground hover:text-foreground"
            >
              <Settings />
              <span>Settings</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}

export function ControlShell({ activeSection, title, subtitle, actionLabel, actionHref, children }: ControlShellProps) {
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);

  return (
    <SidebarProvider>
      <a
        href="#main-content"
        className="sr-only z-50 rounded-full bg-primary px-4 py-2 font-semibold text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>
      <AppSidebar activeSection={activeSection} onOpenSettings={() => setIsSettingsOpen(true)} />

      <SidebarInset className="min-w-0">
        <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/70">
          <div className="mx-auto flex w-full max-w-[1400px] items-center gap-3 px-4 py-3 md:px-8">
            <SidebarTrigger className="-ml-1 max-md:size-11" />
            <Separator orientation="vertical" className="h-5" />
            <div className="min-w-0 flex-1">
              <h1 className="truncate text-lg font-bold tracking-tight md:text-xl">{title}</h1>
              <p className="hidden truncate text-sm text-muted-foreground sm:block">{subtitle}</p>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {actionLabel && actionHref ? (
                <Button asChild variant="outline" size="sm" className="hidden sm:inline-flex">
                  <Link href={actionHref}>{actionLabel}</Link>
                </Button>
              ) : null}
              <ThemeToggle />
            </div>
          </div>
        </header>

        <div id="main-content" className="mx-auto w-full max-w-[1400px] space-y-6 px-4 py-6 md:px-8 md:py-8">
          {children}
        </div>
      </SidebarInset>

      <SettingsDialog open={isSettingsOpen} onOpenChange={setIsSettingsOpen} />
    </SidebarProvider>
  );
}
