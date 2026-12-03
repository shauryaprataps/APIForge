import { useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Globe,
  Info,
  KeyRound,
  Layers,
  Lightbulb,
  Sparkles,
} from 'lucide-react';

const METHOD_BADGE_COLORS = {
  GET: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  POST: 'border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300',
  PUT: 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  PATCH: 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  DELETE: 'border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300',
  HEAD: 'border-borderSubtle bg-surface text-inkSecondary',
  OPTIONS: 'border-borderSubtle bg-surface text-inkSecondary',
};

const FORMAT_LABELS = {
  openapi_json: 'OpenAPI JSON',
  openapi_yaml: 'OpenAPI YAML',
  swagger_json: 'Swagger 2.0 JSON',
  swagger_yaml: 'Swagger 2.0 YAML',
  html: 'HTML Documentation',
};

function MethodBadge({ method }) {
  const colorClass =
    METHOD_BADGE_COLORS[method] ||
    'border-zinc-700 bg-zinc-800 text-zinc-300';
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wide ${colorClass}`}
    >
      {method}
    </span>
  );
}

export default function DocumentationAnalysisResults({ analysis }) {
  const [showAllEndpoints, setShowAllEndpoints] = useState(false);

  if (!analysis) {
    return null;
  }

  const endpoints = analysis.endpoints || [];
  const recommended = analysis.recommended_endpoints || [];
  const authentication = analysis.authentication || [];
  const baseUrls = analysis.base_urls || [];
  const warnings = analysis.extraction_warnings || [];
  const considerations = analysis.integration_considerations || [];
  const visibleEndpoints = showAllEndpoints ? endpoints : endpoints.slice(0, 12);

  return (
    <section
      aria-label="API documentation analysis results"
      className="space-y-5 rounded-xl border border-borderSubtle bg-surface p-6 shadow-sm dark:shadow-none"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-borderSubtle pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <BookOpen className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
            <h3 className="text-base font-semibold text-ink">
              {analysis.api_title}
            </h3>
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:border-emerald-500/25 dark:text-emerald-300">
              <CheckCircle2 className="h-3 w-3" />
              <span>{analysis.analysis_status}</span>
            </span>
          </div>

          <a
            href={analysis.documentation_url}
            target="_blank"
            rel="noreferrer"
            className="mt-1 inline-flex items-center gap-1 font-mono text-xs text-inkSecondary hover:text-indigo-600 dark:hover:text-indigo-300"
          >
            <span>{analysis.documentation_url}</span>
            <ExternalLink className="h-3 w-3" />
          </a>

          {analysis.api_description && (
            <p className="mt-2 max-w-3xl text-xs leading-relaxed text-inkSecondary">
              {analysis.api_description}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs text-inkSecondary">
            Format:{' '}
            <span className="font-mono font-medium text-indigo-700 dark:text-indigo-300">
              {FORMAT_LABELS[analysis.documentation_format] ||
                analysis.documentation_format}
            </span>
          </span>
          <span className="rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs text-inkSecondary">
            Version:{' '}
            <span className="font-mono font-medium text-ink">
              {analysis.api_version}
            </span>
          </span>
          <span className="rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs text-inkSecondary">
            Endpoints:{' '}
            <span className="font-mono font-medium text-indigo-700 dark:text-indigo-300">
              {endpoints.length}
            </span>
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2.5 flex items-center gap-2 text-xs font-medium text-inkSecondary">
            <Globe className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Base URLs</span>
          </div>
          {baseUrls.length > 0 ? (
            <ul className="space-y-1.5">
              {baseUrls.map((url) => (
                <li
                  key={url}
                  className="break-all font-mono text-xs text-ink"
                >
                  {url}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">
              No explicit server base URLs extracted.
            </p>
          )}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2.5 flex items-center gap-2 text-xs font-medium text-inkSecondary">
            <KeyRound className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Authentication Requirements</span>
          </div>
          {authentication.length > 0 ? (
            <div className="space-y-2">
              {authentication.map((auth) => (
                <div
                  key={`${auth.name}-${auth.scheme_type}`}
                  className="rounded border border-borderSubtle bg-surface px-3 py-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-medium text-ink">
                      {auth.name}
                    </span>
                    <span className="font-mono text-[11px] text-indigo-700 dark:text-indigo-300">
                      {auth.scheme_type}
                      {auth.location ? ` (${auth.location})` : ''}
                    </span>
                  </div>
                  {auth.description && (
                    <p className="mt-1 text-[11px] leading-relaxed text-inkSecondary">
                      {auth.description}
                    </p>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-inkMuted">
              No authentication scheme required or documented.
            </p>
          )}
        </div>
      </div>

      <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
        <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
          <Sparkles className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
          <span>Integration Requirements Analysis</span>
        </div>
        <p className="whitespace-pre-line text-sm leading-relaxed text-inkSecondary">
          {analysis.integration_requirements_analysis}
        </p>
      </div>

      <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-medium text-ink">
            <Layers className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Recommended Endpoints ({recommended.length})</span>
          </div>
        </div>

        {recommended.length > 0 ? (
          <div className="space-y-3">
            {recommended.map((rec, index) => (
              <div
                key={`${rec.method}-${rec.path}-${index}`}
                className="rounded-lg border border-indigo-500/30 bg-surface p-3.5 dark:border-indigo-500/25"
              >
                <div className="flex flex-wrap items-center gap-2.5">
                  <MethodBadge method={rec.method} />
                  <span className="font-mono text-xs font-medium text-ink">
                    {rec.path}
                  </span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-inkSecondary">
                  {rec.reason}
                </p>

                {(rec.required_parameters?.length > 0 ||
                  rec.relevant_response_fields?.length > 0) && (
                  <div className="mt-2.5 grid grid-cols-1 gap-2 border-t border-borderSubtle pt-2.5 sm:grid-cols-2">
                    <div>
                      <span className="text-[11px] font-medium text-inkSecondary">
                        Required Parameters:{' '}
                      </span>
                      <span className="font-mono text-[11px] text-ink">
                        {rec.required_parameters?.length > 0
                          ? rec.required_parameters.join(', ')
                          : 'None'}
                      </span>
                    </div>
                    <div>
                      <span className="text-[11px] font-medium text-inkSecondary">
                        Relevant Response Fields:{' '}
                      </span>
                      <span className="font-mono text-[11px] text-ink">
                        {rec.relevant_response_fields?.length > 0
                          ? rec.relevant_response_fields.join(', ')
                          : 'See schema'}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-inkMuted">
            No documented endpoints matched the integration requirement.
          </p>
        )}
      </div>

      {endpoints.length > 0 && (
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-ink">
              <Info className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
              <span>Discovered Endpoints ({endpoints.length})</span>
            </div>

            {endpoints.length > 12 && (
              <button
                type="button"
                onClick={() => setShowAllEndpoints((prev) => !prev)}
                className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-400 dark:hover:text-indigo-300"
              >
                <span>
                  {showAllEndpoints
                    ? 'Show fewer'
                    : `Show all ${endpoints.length}`}
                </span>
                {showAllEndpoints ? (
                  <ChevronUp className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
              </button>
            )}
          </div>

          <div className="space-y-2.5">
            {visibleEndpoints.map((ep, idx) => (
              <div
                key={`${ep.method}-${ep.path}-${idx}`}
                className="rounded-lg border border-borderSubtle bg-surface p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <MethodBadge method={ep.method} />
                    <span className="font-mono text-xs text-ink">
                      {ep.path}
                    </span>
                  </div>
                  <span className="rounded border border-borderSubtle bg-canvas px-2 py-0.5 text-[10px] text-inkSecondary">
                    confidence: {ep.extraction_confidence}
                  </span>
                </div>

                {(ep.summary || ep.description) && (
                  <p className="mt-1.5 text-xs text-inkSecondary">
                    {ep.summary || ep.description}
                  </p>
                )}

                {ep.parameters?.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {ep.parameters.map((p) => (
                      <span
                        key={`${p.location}-${p.name}`}
                        className="rounded border border-borderSubtle bg-canvas px-2 py-0.5 font-mono text-[10px] text-inkSecondary"
                      >
                        {p.location}:{p.name}
                        {p.required ? '*' : ''} ({p.schema_type})
                      </span>
                    ))}
                  </div>
                )}

                {(ep.request_body || ep.responses?.length > 0) && (
                  <div className="mt-2 space-y-1 border-t border-borderSubtle pt-2 text-[11px] text-inkSecondary">
                    {ep.request_body && (
                      <div>
                        <span className="font-medium text-ink">
                          Request Body:
                        </span>{' '}
                        <span className="font-mono">
                          {ep.request_body.schema_summary ||
                            ep.request_body.content_types.join(', ') ||
                            'documented'}
                        </span>
                      </div>
                    )}
                    {ep.responses?.length > 0 && (
                      <div>
                        <span className="font-medium text-ink">
                          Responses:
                        </span>{' '}
                        {ep.responses
                          .slice(0, 4)
                          .map(
                            (r) =>
                              `${r.status_code}${
                                r.schema_summary
                                  ? ` (${r.schema_summary.slice(0, 80)})`
                                  : r.description
                                    ? ` (${r.description.slice(0, 60)})`
                                    : ''
                              }`
                          )
                          .join(' • ')}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <Lightbulb className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Integration Considerations</span>
          </div>
          {considerations.length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-inkSecondary">
              {considerations.map((note, idx) => (
                <li key={idx}>{note}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">
              No additional integration caveats reported.
            </p>
          )}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <AlertTriangle className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" />
            <span>Extraction Warnings</span>
          </div>
          {warnings.length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-amber-800 dark:text-amber-200/80">
              {warnings.map((warn, idx) => (
                <li key={idx}>{warn}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">
              No extraction warnings reported.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
