import { useState } from 'react';
import {
  Activity,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  FolderGit2,
  Layers,
} from 'lucide-react';
import MetricCard from '../components/overview/MetricCard';
import DocumentationModal from '../components/overview/DocumentationModal';

export default function OverviewPage({ onStartIntegration, apiStatus }) {
  const [docsOpen, setDocsOpen] = useState(false);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <section className="rounded-xl border border-borderSubtle bg-surface p-6 shadow-sm dark:shadow-none">
        <div className="max-w-2xl">
          <div className="mb-3 inline-flex items-center gap-2 rounded-md border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-1 text-xs font-medium text-indigo-700 dark:border-indigo-500/25 dark:text-indigo-300">
            <span>Autonomous Architecture & Integration</span>
          </div>

          <h2 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
            Build integrations, not boilerplate.
          </h2>

          <p className="mt-2 text-sm leading-relaxed text-inkSecondary">
            Analyze unfamiliar GitHub repositories and API specifications, generate grounded integration roadmaps, and review complete unified diffs before writing code to disk.
          </p>

          <div className="mt-5 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={onStartIntegration}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/60"
            >
              <span>Start New Integration</span>
              <ArrowRight className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => setDocsOpen(true)}
              className="inline-flex items-center gap-2 rounded-lg border border-borderSubtle bg-canvas px-4 py-2 text-sm font-medium text-inkSecondary transition-colors hover:bg-surfaceHover hover:text-ink focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
            >
              <BookOpen className="h-4 w-4 text-inkMuted" />
              <span>View Documentation</span>
            </button>
          </div>
        </div>
      </section>

      <section aria-label="Workspace baseline metrics">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <MetricCard
            label="Pipeline Stages"
            value={4}
            icon={Layers}
            note="LangGraph workflow"
          />
          <MetricCard
            label="Execution Mode"
            value="Read-Only"
            icon={CheckCircle2}
            note="Unified diff review"
          />
          <MetricCard
            label="AI Engine"
            value={apiStatus?.ai_engine === 'configured' ? 'Ready' : 'Offline'}
            icon={FolderGit2}
            note="Google Gemini"
          />
        </div>
      </section>

      <section className="rounded-xl border border-borderSubtle bg-surface shadow-sm dark:shadow-none">
        <div className="flex items-center justify-between border-b border-borderSubtle px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-inkMuted" />
            <h3 className="text-sm font-medium text-ink">
              Recent Activity
            </h3>
          </div>
          <span className="text-xs text-inkMuted">Session memory</span>
        </div>

        <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-borderSubtle bg-canvas text-inkMuted">
            <Activity className="h-5 w-5" />
          </div>
          <p className="mt-4 text-sm font-medium text-ink">
            No saved integration history yet.
          </p>
          <p className="mt-1 max-w-sm text-xs text-inkSecondary">
            Launch a repository & API integration workflow to inspect plans, generated source files, and unified diffs.
          </p>
          <button
            type="button"
            onClick={onStartIntegration}
            className="mt-5 inline-flex items-center gap-2 rounded-lg border border-indigo-500/30 bg-indigo-500/12 px-3.5 py-2 text-xs font-medium text-indigo-700 transition-colors hover:bg-indigo-500/20 dark:bg-indigo-500/15 dark:text-indigo-300"
          >
            <span>Start New Integration</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </section>

      <DocumentationModal
        isOpen={docsOpen}
        onClose={() => setDocsOpen(false)}
        apiStatus={apiStatus}
      />
    </div>
  );
}
