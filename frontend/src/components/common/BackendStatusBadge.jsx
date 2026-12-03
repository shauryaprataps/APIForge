import { RefreshCw } from 'lucide-react';

export default function BackendStatusBadge({ status, isChecking, onRefresh }) {
  const isConnected = status === 'connected';
  const isDisconnected = status === 'disconnected';

  const dotClass = isConnected
    ? 'bg-emerald-500 dark:bg-emerald-400'
    : isDisconnected
      ? 'bg-rose-500 dark:bg-rose-400'
      : 'bg-amber-500 dark:bg-amber-400';

  const label = isConnected
    ? 'Backend connected'
    : isDisconnected
      ? 'Backend disconnected'
      : 'Checking backend';

  const pillClass = isConnected
    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:border-emerald-500/20 dark:text-emerald-300'
    : isDisconnected
      ? 'border-rose-500/30 bg-rose-500/10 text-rose-700 dark:border-rose-500/20 dark:text-rose-300'
      : 'border-borderSubtle bg-surface text-inkSecondary';

  return (
    <div
      className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-xs font-medium ${pillClass}`}
      role="status"
      aria-live="polite"
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} />
      <span className="hidden xs:inline sm:inline">{label}</span>
      <button
        type="button"
        onClick={onRefresh}
        disabled={isChecking}
        title="Recheck backend connection"
        aria-label="Recheck backend connection"
        className="ml-0.5 rounded p-0.5 text-current/70 transition-colors hover:bg-black/5 hover:text-current disabled:opacity-50 dark:hover:bg-white/10"
      >
        <RefreshCw className={`h-3 w-3 ${isChecking ? 'animate-spin' : ''}`} />
      </button>
    </div>
  );
}
