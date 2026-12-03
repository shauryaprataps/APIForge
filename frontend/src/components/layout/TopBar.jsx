import { Menu, Moon, Sun } from 'lucide-react';
import BackendStatusBadge from '../common/BackendStatusBadge';

export default function TopBar({
  title,
  subtitle,
  backendStatus,
  isCheckingBackend,
  onRefreshHealth,
  onOpenMobileNav,
  theme = 'dark',
  onToggleTheme,
}) {
  const isDark = theme === 'dark';

  return (
    <header className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-borderSubtle bg-canvas/95 px-4 backdrop-blur-sm sm:px-6 lg:px-8">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileNav}
          className="rounded-md border border-borderSubtle bg-surface p-1.5 text-inkSecondary transition-colors hover:bg-surfaceHover hover:text-ink lg:hidden"
          aria-label="Open navigation"
        >
          <Menu className="h-4 w-4" />
        </button>

        <div className="min-w-0">
          <h1 className="truncate text-base font-semibold tracking-tight text-ink">
            {title}
          </h1>
          <p className="hidden truncate text-xs text-inkSecondary sm:block">
            {subtitle}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2.5 sm:gap-3">
        <BackendStatusBadge
          status={backendStatus}
          isChecking={isCheckingBackend}
          onRefresh={onRefreshHealth}
        />

        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
          aria-pressed={!isDark}
          title={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-borderSubtle bg-surface px-2.5 text-xs font-medium text-inkSecondary shadow-sm transition-colors hover:bg-surfaceHover hover:text-ink focus:outline-none focus:ring-2 focus:ring-indigo-500/50 dark:shadow-none"
        >
          {isDark ? (
            <Sun className="h-3.5 w-3.5 text-amber-400" />
          ) : (
            <Moon className="h-3.5 w-3.5 text-indigo-600" />
          )}
          <span className="hidden sm:inline">{isDark ? 'Light' : 'Dark'}</span>
        </button>

        <div
          className="hidden h-8 w-8 items-center justify-center rounded-full border border-indigo-500/30 bg-indigo-500/15 text-xs font-semibold text-indigo-700 dark:text-indigo-300 sm:flex"
          title="APIForge AI Workspace"
        >
          AI
        </div>
      </div>
    </header>
  );
}
