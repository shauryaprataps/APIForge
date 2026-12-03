import { useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Code2,
  Copy,
  FileDiff,
  HelpCircle,
  Info,
  PackagePlus,
  ShieldCheck,
} from 'lucide-react';

const ACTION_BADGE = {
  create: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  modify: 'border-indigo-500/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-300',
};

const TOKEN_RE =
  /(\/\/[^\n]*|\/\*[\s\S]*?\*\/|#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b(?:import|from|export|default|const|let|var|function|return|async|await|try|catch|finally|if|else|for|while|switch|case|break|throw|new|class|extends|def|elif|with|as|pass|raise|None|True|False|true|false|null|undefined)\b|\b\d+(?:\.\d+)?\b)/g;

function highlightLine(line) {
  if (!line) {
    return ' ';
  }

  const parts = [];
  let lastIndex = 0;
  TOKEN_RE.lastIndex = 0;

  let match;
  while ((match = TOKEN_RE.exec(line)) !== null) {
    if (match.index > lastIndex) {
      parts.push(line.slice(lastIndex, match.index));
    }

    const token = match[0];
    let className = 'text-ink';
    if (
      token.startsWith('//') ||
      token.startsWith('/*') ||
      token.startsWith('#')
    ) {
      className = 'text-inkMuted italic';
    } else if (
      token.startsWith('"') ||
      token.startsWith("'") ||
      token.startsWith('`')
    ) {
      className = 'text-emerald-700 dark:text-emerald-300';
    } else if (/^\d/.test(token)) {
      className = 'text-amber-700 dark:text-amber-300';
    } else {
      className = 'text-indigo-700 dark:text-indigo-300 font-medium';
    }

    parts.push(
      <span key={`${match.index}-${token}`} className={className}>
        {token}
      </span>
    );
    lastIndex = match.index + token.length;
  }

  if (lastIndex < line.length) {
    parts.push(line.slice(lastIndex));
  }
  return parts;
}

function CodeViewer({ content }) {
  const lines = content.split('\n');
  return (
    <div className="max-h-96 overflow-auto rounded-lg border border-borderSubtle bg-codeSurface p-3 font-mono text-xs leading-relaxed">
      <table className="w-full border-collapse">
        <tbody>
          {lines.map((line, idx) => (
            <tr key={idx} className="hover:bg-black/[0.02] dark:hover:bg-white/[0.02]">
              <td className="w-10 select-none pr-3 text-right text-[11px] text-inkMuted">
                {idx + 1}
              </td>
              <td className="whitespace-pre text-ink">
                {highlightLine(line)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function UnifiedDiffViewer({ diffText }) {
  const lines = diffText.split('\n');
  return (
    <div className="max-h-80 overflow-auto rounded-lg border border-borderSubtle bg-codeSurface p-3 font-mono text-xs leading-relaxed">
      {lines.map((line, idx) => {
        let lineClass = 'text-inkSecondary';
        if (line.startsWith('+++') || line.startsWith('---')) {
          lineClass = 'text-ink font-semibold';
        } else if (line.startsWith('@@')) {
          lineClass = 'bg-indigo-500/10 text-indigo-700 dark:text-indigo-300';
        } else if (line.startsWith('+')) {
          lineClass = 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300';
        } else if (line.startsWith('-')) {
          lineClass = 'bg-rose-500/10 text-rose-700 dark:text-rose-300';
        }

        return (
          <div key={idx} className={`whitespace-pre px-2 py-0.5 ${lineClass}`}>
            {line || ' '}
          </div>
        );
      })}
    </div>
  );
}

function GeneratedFileCard({ file }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(file.content);
      } else {
        const textarea = document.createElement('textarea');
        textarea.value = file.content;
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
      }
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const actionClass =
    ACTION_BADGE[file.action] ||
    'border-borderSubtle bg-surface text-inkSecondary';

  return (
    <div className="space-y-3 rounded-xl border border-borderSubtle bg-canvas p-4">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-borderSubtle pb-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-semibold text-ink">
              {file.file_path}
            </span>
            <span
              className={`rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${actionClass}`}
            >
              {file.action}
            </span>
            <span className="rounded border border-borderSubtle bg-surface px-2 py-0.5 font-mono text-[10px] text-inkSecondary">
              {file.language}
            </span>
          </div>
          <p className="text-xs text-inkSecondary">{file.purpose}</p>
        </div>

        <button
          type="button"
          onClick={handleCopy}
          aria-label={`Copy code for ${file.file_path}`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-borderSubtle bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-surfaceHover"
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              <span className="text-emerald-700 dark:text-emerald-300">Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5 text-inkSecondary" />
              <span>Copy Code</span>
            </>
          )}
        </button>
      </div>

      <p className="text-xs leading-relaxed text-inkSecondary">
        {file.explanation}
      </p>

      <div>
        <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium text-inkSecondary">
          <Code2 className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
          <span>Generated Source Code</span>
        </div>
        <CodeViewer content={file.content} />
      </div>

      {file.action === 'modify' && (
        <div>
          <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium text-inkSecondary">
            <FileDiff className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Unified Diff</span>
          </div>
          {file.unified_diff ? (
            <UnifiedDiffViewer diffText={file.unified_diff} />
          ) : (
            <p className="rounded-lg border border-borderSubtle bg-surface px-3 py-2 text-xs text-inkMuted">
              Unified diff unavailable (original file content was not available in the workspace or had no changes).
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export default function CodeGenerationResults({ codegen }) {
  if (!codegen) {
    return null;
  }

  const files = codegen.generated_files || [];
  const dependencies = codegen.dependencies_to_install || [];
  const notes = codegen.implementation_notes || [];
  const warnings = codegen.warnings || [];
  const assumptions = codegen.assumptions || [];

  return (
    <section
      aria-label="Code generation results"
      className="space-y-5 rounded-xl border border-emerald-500/30 bg-surface p-6 shadow-sm dark:border-emerald-500/25 dark:shadow-none"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-borderSubtle pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <Code2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
            <h3 className="text-base font-semibold text-ink">
              Generated Integration Code
            </h3>
            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:border-emerald-500/25 dark:text-emerald-300">
              <CheckCircle2 className="h-3 w-3" />
              <span>{codegen.success ? 'generated' : 'failed'}</span>
            </span>
          </div>

          <p className="mt-2 max-w-3xl text-sm leading-relaxed text-inkSecondary">
            {codegen.generation_summary}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-xs font-medium text-amber-800 dark:text-amber-200">
            <ShieldCheck className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" />
            <span>Generated code — not applied to repository</span>
          </span>
          <span className="rounded-lg border border-borderSubtle bg-canvas px-3 py-1.5 text-xs text-inkSecondary">
            Files:{' '}
            <span className="font-mono font-medium text-indigo-700 dark:text-indigo-300">
              {files.length}
            </span>
          </span>
        </div>
      </div>

      <div className="space-y-4">
        {files.map((file) => (
          <GeneratedFileCard key={file.file_path} file={file} />
        ))}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <PackagePlus className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Dependencies to Install ({dependencies.length})</span>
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
              No additional packages need to be installed.
            </p>
          )}
        </div>

        <div className="rounded-lg border border-borderSubtle bg-canvas p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink">
            <Info className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Implementation Notes</span>
          </div>
          {notes.length > 0 ? (
            <ul className="list-inside list-disc space-y-1 text-xs leading-relaxed text-inkSecondary">
              {notes.map((note, idx) => (
                <li key={idx}>{note}</li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-inkMuted">
              No additional implementation notes provided.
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
