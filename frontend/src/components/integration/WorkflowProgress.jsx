import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Loader2,
  MinusCircle,
  Workflow,
  XCircle,
} from 'lucide-react';

const STAGE_LABELS = {
  repository_analysis: '1. Repository Analysis',
  documentation_analysis: '2. Documentation Analysis',
  integration_planning: '3. Integration Planning',
  code_generation: '4. Code Generation',
};

const DEFAULT_STAGES = [
  {
    stage_name: 'repository_analysis',
    status: 'pending',
    message: 'Waiting for workflow execution...',
  },
  {
    stage_name: 'documentation_analysis',
    status: 'pending',
    message: 'Waiting for workflow execution...',
  },
  {
    stage_name: 'integration_planning',
    status: 'pending',
    message: 'Waiting for workflow execution...',
  },
  {
    stage_name: 'code_generation',
    status: 'pending',
    message: 'Waiting for workflow execution...',
  },
];

const STATUS_META = {
  pending: {
    label: 'Pending',
    badgeClass: 'border-borderSubtle bg-canvas text-inkSecondary',
    icon: Clock,
    iconClass: 'text-inkMuted',
  },
  running: {
    label: 'Running',
    badgeClass: 'border-indigo-500/30 bg-indigo-500/12 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300',
    icon: Loader2,
    iconClass: 'animate-spin text-indigo-600 dark:text-indigo-400',
  },
  completed: {
    label: 'Completed',
    badgeClass: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
    icon: CheckCircle2,
    iconClass: 'text-emerald-600 dark:text-emerald-400',
  },
  failed: {
    label: 'Failed',
    badgeClass: 'border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300',
    icon: XCircle,
    iconClass: 'text-rose-600 dark:text-rose-400',
  },
  skipped: {
    label: 'Skipped',
    badgeClass: 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300',
    icon: MinusCircle,
    iconClass: 'text-amber-600 dark:text-amber-400',
  },
};

export default function WorkflowProgress({ isRunning, workflowResult }) {
  if (!isRunning && !workflowResult) {
    return null;
  }

  const stages = isRunning
    ? DEFAULT_STAGES.map((stage, index) => ({
        ...stage,
        status: index === 0 ? 'running' : 'pending',
        message:
          index === 0
            ? 'Executing sequential LangGraph workflow...'
            : 'Queued behind upstream stage...',
      }))
    : workflowResult?.stage_status || DEFAULT_STAGES;

  const overallStatus = isRunning
    ? 'running'
    : workflowResult?.workflow_status || 'pending';
  const overallMeta = STATUS_META[overallStatus] || STATUS_META.pending;

  return (
    <section
      aria-label="Workflow progress"
      className="space-y-4 rounded-xl border border-borderSubtle bg-surface p-5 shadow-sm dark:shadow-none"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borderSubtle pb-3.5">
        <div className="flex items-center gap-2.5">
          <Workflow className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
          <h3 className="text-sm font-semibold text-ink">
            LangGraph Workflow Progress
          </h3>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium ${overallMeta.badgeClass}`}
        >
          <overallMeta.icon className={`h-3.5 w-3.5 ${overallMeta.iconClass}`} />
          <span>Workflow: {overallMeta.label}</span>
        </span>
      </div>

      {isRunning && (
        <div
          role="status"
          className="flex items-center gap-2.5 rounded-lg border border-indigo-500/30 bg-indigo-500/10 px-3.5 py-2.5 text-xs text-indigo-800 dark:border-indigo-500/25 dark:text-indigo-200"
        >
          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-600 dark:text-indigo-400" />
          <span>
            Running Repository Analysis, Documentation Analysis, Integration Planning, and Code Generation sequentially. Stage statuses will update once the workflow completes.
          </span>
        </div>
      )}

      {!isRunning && workflowResult?.execution_summary && (
        <p className="text-xs leading-relaxed text-inkSecondary">
          {workflowResult.execution_summary}
        </p>
      )}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {stages.map((stage) => {
          const meta = STATUS_META[stage.status] || STATUS_META.pending;
          const Icon = meta.icon;
          const label = STAGE_LABELS[stage.stage_name] || stage.stage_name;

          return (
            <div
              key={stage.stage_name}
              className="rounded-lg border border-borderSubtle bg-canvas p-3.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-ink">
                  {label}
                </span>
                <span
                  className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${meta.badgeClass}`}
                >
                  <Icon className={`h-3 w-3 ${meta.iconClass}`} />
                  <span>{meta.label}</span>
                </span>
              </div>
              {stage.message && (
                <p className="mt-2 text-[11px] leading-relaxed text-inkSecondary">
                  {stage.message}
                </p>
              )}
            </div>
          );
        })}
      </div>

      {!isRunning && (workflowResult?.errors || []).length > 0 && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3.5 text-xs text-rose-800 dark:text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
          <div className="space-y-1">
            <p className="font-medium text-rose-900 dark:text-rose-100">Workflow execution errors</p>
            <ul className="list-inside list-disc space-y-0.5 text-rose-700 dark:text-rose-200/90">
              {workflowResult.errors.map((err, idx) => (
                <li key={idx}>{err}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}
