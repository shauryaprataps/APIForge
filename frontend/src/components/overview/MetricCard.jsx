export default function MetricCard({ label, value, icon: Icon, note }) {
  return (
    <div className="rounded-xl border border-borderSubtle bg-surface p-4 shadow-sm dark:shadow-none">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-inkSecondary">{label}</span>
        {Icon && (
          <div className="rounded-md border border-borderSubtle bg-canvas p-1.5 text-inkSecondary">
            <Icon className="h-3.5 w-3.5" />
          </div>
        )}
      </div>

      <div className="mt-3 flex items-baseline justify-between gap-2">
        <span className="text-2xl font-semibold tracking-tight text-ink">
          {value}
        </span>
        {note && <span className="text-[11px] text-inkMuted">{note}</span>}
      </div>
    </div>
  );
}
