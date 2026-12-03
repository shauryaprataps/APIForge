import { BookOpen, Terminal, X } from 'lucide-react';
import { API_BASE_URL } from '../../services/api';

export default function DocumentationModal({ isOpen, onClose, apiStatus }) {
  if (!isOpen) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm dark:bg-black/70"
      role="dialog"
      aria-modal="true"
      aria-labelledby="docs-modal-title"
    >
      <div className="w-full max-w-xl rounded-xl border border-borderSubtle bg-surface shadow-2xl">
        <div className="flex items-center justify-between border-b border-borderSubtle px-5 py-4">
          <div className="flex items-center gap-2.5">
            <BookOpen className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
            <h2
              id="docs-modal-title"
              className="text-sm font-semibold text-ink"
            >
              APIForge AI — Platform Documentation
            </h2>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-inkSecondary hover:bg-surfaceHover hover:text-ink"
            aria-label="Close documentation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 px-5 py-4 text-sm text-inkSecondary">
          <p className="leading-relaxed">
            APIForge AI is an autonomous API architecture and integration planning assistant powered by LangGraph and Google Gemini. Generated files and unified diffs remain read-only for developer review.
          </p>

          <div className="rounded-lg border border-borderSubtle bg-canvas p-3.5">
            <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
              <Terminal className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
              <span>Connected Backend API</span>
            </div>
            <div className="space-y-1.5 font-mono text-xs text-inkSecondary">
              <div>
                <span className="text-indigo-600 dark:text-indigo-400">GET</span> {API_BASE_URL || '(not configured)'}/health
              </div>
              <div>
                <span className="text-indigo-600 dark:text-indigo-400">GET</span> {API_BASE_URL || '(not configured)'}/api/status
              </div>
              <div>
                <span className="text-indigo-600 dark:text-indigo-400">POST</span> {API_BASE_URL || '(not configured)'}/api/workflow/run
              </div>
            </div>
          </div>

          {apiStatus && (
            <div className="rounded-lg border border-borderSubtle bg-canvas p-3.5">
              <p className="mb-2 text-xs font-medium text-ink">
                Live Subsystem Status (/api/status)
              </p>
              <div className="grid grid-cols-2 gap-2 font-mono text-xs">
                <div className="text-inkMuted">backend:</div>
                <div className="text-emerald-700 dark:text-emerald-400">{apiStatus.backend}</div>
                <div className="text-inkMuted">ai_engine:</div>
                <div className="text-ink">{apiStatus.ai_engine}</div>
                <div className="text-inkMuted">workflow:</div>
                <div className="text-ink">{apiStatus.workflow}</div>
              </div>
            </div>
          )}

          <div>
            <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-inkSecondary">
              Active Pipeline Stages
            </h3>
            <ul className="list-inside list-disc space-y-1 text-xs text-inkSecondary">
              <li>Shallow GitHub cloning and secret-sanitized repository scanning</li>
              <li>SSRF-safe OpenAPI, Swagger, and HTML documentation extraction</li>
              <li>Grounded integration planning, complete source generation, and unified diffs</li>
            </ul>
          </div>
        </div>

        <div className="flex justify-end border-t border-borderSubtle px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-borderSubtle bg-canvas px-3.5 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-surfaceHover"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
