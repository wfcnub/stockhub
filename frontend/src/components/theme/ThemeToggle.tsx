'use client';

import { useEffect, useRef, useSyncExternalStore } from 'react';
import { useTheme } from 'next-themes';
import { Moon, Sun } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';

const THEME_SLIDE_DURATION_MS = 420;

type ThemeTransitionDirection = 'ltr' | 'rtl';

type ViewTransitionCapableDocument = Document & {
  startViewTransition?: (updateCallback: () => void | Promise<void>) => {
    finished: Promise<void>;
  };
};

const subscribeNever = () => () => {};

/** False during SSR and hydration, true once mounted in the browser (no setState-in-effect needed). */
function useIsMounted(): boolean {
  return useSyncExternalStore(
    subscribeNever,
    () => true,
    () => false,
  );
}

export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const mounted = useIsMounted();
  const transitionCleanupRef = useRef<number | null>(null);

  const clearThemeTransitionMarker = () => {
    if (transitionCleanupRef.current !== null) {
      window.clearTimeout(transitionCleanupRef.current);
      transitionCleanupRef.current = null;
    }

    document.documentElement.removeAttribute('data-theme-transition');
  };

  useEffect(() => {
    return () => {
      clearThemeTransitionMarker();
    };
  }, []);

  // Dark is the default theme, so assume it until the stored choice is known.
  const isDark = !mounted || resolvedTheme !== 'light';
  const nextTheme: 'light' | 'dark' = isDark ? 'light' : 'dark';
  const label = mounted ? `Switch to ${nextTheme} theme` : 'Toggle color theme';

  const handleToggleTheme = () => {
    if (!mounted) return;

    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      clearThemeTransitionMarker();
      setTheme(nextTheme);
      return;
    }

    const direction: ThemeTransitionDirection = nextTheme === 'dark' ? 'ltr' : 'rtl';
    const rootElement = document.documentElement;
    clearThemeTransitionMarker();
    rootElement.setAttribute('data-theme-transition', direction);

    const transitionDocument = document as ViewTransitionCapableDocument;

    if (!transitionDocument.startViewTransition) {
      setTheme(nextTheme);
      transitionCleanupRef.current = window.setTimeout(() => {
        clearThemeTransitionMarker();
      }, THEME_SLIDE_DURATION_MS + 40);
      return;
    }

    const transition = transitionDocument.startViewTransition(() => {
      setTheme(nextTheme);
    });

    transition.finished.finally(() => {
      clearThemeTransitionMarker();
    });
  };

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="max-md:size-11"
          onClick={handleToggleTheme}
          aria-label={label}
          aria-pressed={mounted ? isDark : undefined}
        >
          {isDark ? <Moon /> : <Sun />}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}
