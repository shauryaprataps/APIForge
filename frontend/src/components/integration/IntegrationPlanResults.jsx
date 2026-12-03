import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  FileEdit,
  FilePlus2,
  GitBranch,
  HelpCircle,
  ListChecks,
  PackagePlus,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';

const COMPLEXITY_BADGE = {
  low: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  medium: 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  high: 'border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300',
};

const ACTION_BADGE = {
  create: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  modify: 'border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300',
  configure: 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  validate: 'border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300',
};

const METHOD_BADGE = {
  GET: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  POST: 'border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300',
  PUT: 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  PATCH: 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  DELETE: 'border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300',
  HEAD: 'border-borderSubtle bg-surface text-inkSecondary',
  OPTIONS: 'border-borderSubtle bg-surface text-inkSecondary',
};

export default function IntegrationPlanResults({ plan }) {
  if (!plan) {
    return null;
  }

  const selectedEndpoints = plan.selected_endpoints || [];
  const steps = plan.implementation_steps || [];
  const filesToCreate = plan.files_to_create || [];
  const filesToModify = plan.files_to_modify || [];
  const dependencies = plan.dependencies_to_install || [];
  const validationCriteria = plan.validation_criteria || [];
  const securityConsiderations = plan.security_considerations || [];
  const assumptions = plan.assumptions || [];
  const warnings = plan.warnings || [];

  const complexityClass =
    COMPLEXITY_BADGE[plan.estimated_complexity] || COMPLEXITY_BADGE.medium;

  return (
    <section
      aria-label="Integration plan results"
      className="space-y-5 rounded-xl border border-indigo-500/30 bg-surface p-6 shadow-sm dark:border-indigo-500/25 dark:shadow-none"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-borderSubtle pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <Sparkles className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
            <h3 className="text-base font-semibold text-ink">
              Integration Implementation Plan
            </h3>
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:border-emerald-500/25 dark:text-emerald-300">
              <CheckCircle2 className="h-3 w-3" />
              <span>{plan.success ? 'ready' : 'incomplete'}</span>
            </span>
          </div>
          <p className="mt-2 max-w-3xl text-sm leading-relaxed text-inkSecondary">
            {plan.integration_summary}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium capitalize ${complexityClass}`}
          >
            Complexity: {plan.estimated_complexity}
          </span>
        </div>
      </div>

      <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
        <div className="mb-3 flex items-center gap-2 text-xs font-medium text-ink">
          <GitBranch className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
          <span>Selected API Endpoints ({selectedEndpoints.length})</span>
        </div>
        {selectedEndpoints.length > 0 ? (
          <div className="space-y-3">
            {selectedEndpoints.map((ep, idx) => (
              <div
                key={`${ep.method}-${ep.path}-${idx}`}
                className="rounded-lg border border-borderSubtle bg-surface p-3.5"
              >
                <div className="flex flex-wrap items-center gap-2.5">
                  <span
                    className={`inline-flex items-center rounded border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                      METHOD_BADGE[ep.method] ||
                      'border-borderSubtle bg-canvas text-inkSecondary'
                    }`}
                  >
                    {ep.method}
                  </span>
                  <span className="font-mono text-xs font-medium text-ink">
                    {ep.path}
                  </span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-inkSecondary">
                  {ep.purpose}
                </p>
                <div className="mt-2.5 grid grid-cols-1 gap-2 border-t border-borderSubtle pt-2.5 sm:grid-cols-2">
                  <div>
                    <span className="text-[11px] font-medium text-inkSecondary">
                      Parameters:{' '}
                    </span>
                    <span className="font-mono text-[11px] text-ink">
                      {ep.parameters?.length > 0
                        ? ep.parameters.join(', ')
                        : 'None'}
                    </span>
                  </div>
                  <div>
                    <span className="text-[11px] font-medium text-inkSecondary">
                      Expected Response Fields:{' '}
                    </span>
                    <span className="font-mono text-[11px] text-ink">
                      {ep.response_fields?.length > 0
                        ? ep.response_fields.join(', ')
                        : 'Not specified in extracted schema'}
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-inkMuted">
            No verified endpoints were selected from the extracted documentation.
          </p>
        )}
      </div>

      <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
        <div className="mb-3 flex items-center gap-2 text-xs font-medium text-ink">
          <ListChecks className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
          <span>Implementation Roadmap ({steps.length} steps)</span>
        </div>

        <div className="space-y-3">
          {steps.map((step) => {
            const actionClass =
              ACTION_BADGE[step.action] ||
              'border-borderSubtle bg-canvas text-inkSecondary';
            return (
              <div
                key={`${step.step_number}-${step.title}`}
                className="rounded-lg border border-borderSubtle bg-surface p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full border border-indigo-500/30 bg-indigo-500/15 font-mono text-xs font-semibold text-indigo-700 dark:text-indigo-300">
                      {step.step_number}
                    </span>
                    <h4 className="text-sm font-semibold text-ink">
                      {step.title}
                    </h4>
                  </div>

                  <span
                    className={`rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${actionClass}`}
                  >
                    {step.action}
                  </span>
                </div>

                {step.file_path && (
                  <p className="mt-2 font-mono text-xs text-indigo-700 dark:text-indigo-300">
                    {step.file_path}
                  </p>
                )}

                <p className="mt-2 text-xs leading-relaxed text-inkSecondary">
                  {step.description}
                </p>

                <div className="mt-3 grid grid-cols-1 gap-2 border-t border-borderSubtle pt-2.5 sm:grid-cols-2">
                  <div>
                    <p className="text-[11px] font-medium text-inkMuted">
                      Purpose
                    </p>
                    <p className="mt-0.5 text-xs text-inkSecondary">
                      {step.purpose}
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] font-medium text-inkMuted">
                      Rationale
                    </p>
                    <p className="mt-0.5 text-xs text-inkSecondary">
                      {step.rationale}
                    </p>
                  </div>
                </div>

                {step.implementation_details?.length > 0 && (
                  <div className="mt-3 border-t border-borderSubtle pt-2.5">
                    <p className="mb-1 text-[11px] font-medium text-inkMuted">
                      Implementation Details
                    </p>
                    <ul className="list-inside list-disc space-y-1 text-xs text-inkSecondary">
                      {step.implementation_details.map((detail, dIdx) => (
                        <li key={dIdx}>{detail}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {step.dependencies?.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] text-inkMuted">
                      Dependencies:
                    </span>
                    {step.dependencies.map((dep) => (
                      <span
                        key={dep}
                        className="rounded border border-borderSubtle bg-canvas px-2 py-0.5 font-mono text-[10px] text-inkSecondary"
                      >
                        {dep}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2.5 flex items-center gap-2 text-xs font-medium text-ink">
            <FilePlus2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
            <span>Files to Create ({filesToCreate.length})</span>
          </div>
          {filesToCreate.length > 0 ? (
            <ul className="space-y-1.5 font-mono text-xs text-emerald-700 dark:text-emerald-300">
              {filesToCreate.map((file) => (
                <li key={file} className="break-all">
                  {file}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">No new files proposed.</p>
          )}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2.5 flex items-center gap-2 text-xs font-medium text-ink">
            <FileEdit className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Files to Modify ({filesToModify.length})</span>
          </div>
          {filesToModify.length > 0 ? (
            <ul className="space-y-1.5 font-mono text-xs text-indigo-700 dark:text-indigo-300">
              {filesToModify.map((file) => (
                <li key={file} className="break-all">
                  {file}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">No existing files marked.</p>
          )}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2.5 flex items-center gap-2 text-xs font-medium text-ink">
            <PackagePlus className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Dependencies ({dependencies.length})</span>
          </div>
          {dependencies.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {dependencies.map((dep) => (
                <span
                  key={dep}
                  className="rounded border border-borderSubtle bg-surface px-2 py-0.5 font-mono text-xs text-ink"
                >
                  {dep}
                </span>
              ))}
            </div>
          ) : (
            <p className="text-xs text-inkMuted">
              No new dependencies required.
            </p>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <ClipboardCheck className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
            <span>Validation Criteria</span>
          </div>
          {validationCriteria.length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-inkSecondary">
              {validationCriteria.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">
              No validation criteria specified.
            </p>
          )}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <ShieldAlert className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Security Considerations</span>
          </div>
          {securityConsiderations.length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-inkSecondary">
              {securityConsiderations.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">
              No specific security considerations reported.
            </p>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <HelpCircle className="h-3.5 w-3.5 text-inkMuted" />
            <span>Assumptions</span>
          </div>
          {assumptions.length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-inkSecondary">
              {assumptions.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">No assumptions listed.</p>
          )}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <AlertTriangle className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" />
            <span>Warnings</span>
          </div>
          {warnings.length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-amber-800 dark:text-amber-200/80">
              {warnings.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">No warnings reported.</p>
          )}
        </div>
      </div>
    </section>
  );
}
