import { useState } from 'react';
import {
  Boxes,
  CheckCircle2,
  Code2,
  ExternalLink,
  FileCode2,
  FolderGit2,
  GitBranch,
  Info,
  Lightbulb,
  Package,
  Sparkles,
} from 'lucide-react';

export default function RepositoryAnalysisResults({ analysis }) {
  const [showAllDeps, setShowAllDeps] = useState(false);

  if (!analysis) {
    return null;
  }

  const dependencies = analysis.dependencies || [];
  const visibleDeps = showAllDeps ? dependencies : dependencies.slice(0, 18);

  return (
    <section
      aria-label="Repository analysis results"
      className="space-y-5 rounded-xl border border-borderSubtle bg-surface p-6 shadow-sm dark:shadow-none"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-borderSubtle pb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <FolderGit2 className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
            <h3 className="text-base font-semibold text-ink">
              {analysis.repository_name}
            </h3>
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:border-emerald-500/25 dark:text-emerald-300">
              <CheckCircle2 className="h-3 w-3" />
              <span>{analysis.analysis_status}</span>
            </span>
          </div>

          <a
            href={analysis.repository_url}
            target="_blank"
            rel="noreferrer"
            className="mt-1 inline-flex items-center gap-1 font-mono text-xs text-inkSecondary hover:text-indigo-600 dark:hover:text-indigo-300"
          >
            <span>{analysis.repository_url}</span>
            <ExternalLink className="h-3 w-3" />
          </a>
        </div>

        <div className="flex items-center gap-2 rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs text-inkSecondary">
          <Package className="h-3.5 w-3.5 text-inkMuted" />
          <span>Package manager:</span>
          <span className="font-mono font-medium text-indigo-700 dark:text-indigo-300">
            {analysis.package_manager}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2.5 flex items-center gap-2 text-xs font-medium text-inkSecondary">
            <Code2 className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Languages</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {(analysis.languages || []).length > 0 ? (
              analysis.languages.map((lang) => (
                <span
                  key={lang}
                  className="rounded-md border border-borderSubtle bg-surface px-2.5 py-1 text-xs font-medium text-ink"
                >
                  {lang}
                </span>
              ))
            ) : (
              <span className="text-xs text-inkMuted">None detected</span>
            )}
          </div>
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2.5 flex items-center gap-2 text-xs font-medium text-inkSecondary">
            <Boxes className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Frameworks & Libraries</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {(analysis.frameworks || []).length > 0 ? (
              analysis.frameworks.map((fw) => (
                <span
                  key={fw}
                  className="rounded-md border border-indigo-500/30 bg-indigo-500/10 px-2.5 py-1 text-xs font-medium text-indigo-700 dark:border-indigo-500/25 dark:text-indigo-300"
                >
                  {fw}
                </span>
              ))
            ) : (
              <span className="text-xs text-inkMuted">None detected</span>
            )}
          </div>
        </div>
      </div>

      <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
        <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
          <Sparkles className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
          <span>Architecture Summary</span>
        </div>
        <p className="whitespace-pre-line text-sm leading-relaxed text-inkSecondary">
          {analysis.architecture_summary}
        </p>
      </div>

      {dependencies.length > 0 && (
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2.5 flex items-center justify-between">
            <span className="text-xs font-medium text-ink">
              Dependencies ({dependencies.length})
            </span>
            {dependencies.length > 18 && (
              <button
                type="button"
                onClick={() => setShowAllDeps((prev) => !prev)}
                className="text-xs font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-400 dark:hover:text-indigo-300"
              >
                {showAllDeps ? 'Show fewer' : `Show all ${dependencies.length}`}
              </button>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {visibleDeps.map((dep) => (
              <span
                key={dep}
                className="rounded border border-borderSubtle bg-surface px-2 py-0.5 font-mono text-[11px] text-inkSecondary"
              >
                {dep}
              </span>
            ))}
          </div>
        </div>
      )}

      {(analysis.important_files || []).length > 0 && (
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-3 flex items-center gap-2 text-xs font-medium text-ink">
            <FileCode2 className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Important Files</span>
          </div>
          <div className="divide-y divide-borderSubtle">
            {analysis.important_files.map((file) => (
              <div
                key={file.path}
                className="flex flex-col gap-1 py-2.5 first:pt-0 last:pb-0 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4"
              >
                <span className="shrink-0 font-mono text-xs text-indigo-700 dark:text-indigo-300">
                  {file.path}
                </span>
                <span className="text-xs text-inkSecondary">{file.purpose}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {(analysis.recommended_integration_files || []).length > 0 && (
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-3 flex items-center gap-2 text-xs font-medium text-ink">
            <GitBranch className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Recommended Integration Files</span>
          </div>
          <div className="space-y-3">
            {analysis.recommended_integration_files.map((item, index) => (
              <div
                key={`${item.path}-${index}`}
                className="rounded-lg border border-borderSubtle bg-surface p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-xs font-medium text-ink">
                    {item.path}
                  </span>
                  <span
                    className={`rounded px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
                      item.action === 'create'
                        ? 'border border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:border-emerald-500/25 dark:text-emerald-300'
                        : 'border border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:border-indigo-500/25 dark:text-indigo-300'
                    }`}
                  >
                    {item.action}
                  </span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-inkSecondary">
                  {item.reason}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <Info className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Existing API Patterns</span>
          </div>
          {(analysis.existing_api_patterns || []).length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-inkSecondary">
              {analysis.existing_api_patterns.map((pattern, idx) => (
                <li key={idx}>{pattern}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">
              No existing external API integration patterns detected.
            </p>
          )}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <Lightbulb className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Integration Considerations</span>
          </div>
          {(analysis.integration_considerations || []).length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-inkSecondary">
              {analysis.integration_considerations.map((note, idx) => (
                <li key={idx}>{note}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">
              No special integration caveats reported.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
