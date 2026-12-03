import { ArrowLeft } from 'lucide-react';

export default function PlaceholderPage({
  title,
  description,
  icon: Icon,
  onBackToOverview,
}) {
  return (
    <div className="mx-auto max-w-3xl">
      <div className="rounded-xl border border-borderSubtle bg-surface p-8 text-center shadow-sm dark:shadow-none">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-lg border border-borderSubtle bg-canvas text-indigo-600 dark:text-indigo-400">
          <Icon className="h-5 w-5" />
        </div>
        <h2 className="mt-4 text-lg font-semibold text-ink">{title}</h2>
        <p className="mx-auto mt-1.5 max-w-md text-sm text-inkSecondary">
          {description}
        </p>
        <p className="mt-3 text-xs text-inkMuted">
          This section is not yet enabled in this deployment.
        </p>

        <button
          type="button"
          onClick={onBackToOverview}
          className="mt-6 inline-flex items-center gap-2 rounded-lg border border-borderSubtle bg-canvas px-4 py-2 text-xs font-medium text-inkSecondary transition-colors hover:bg-surfaceHover hover:text-ink"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Back to Overview</span>
        </button>
      </div>
    </div>
  );
}
