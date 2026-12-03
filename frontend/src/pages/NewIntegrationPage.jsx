import { useState } from 'react';
import {
  AlertCircle,
  BookText,
  Code2,
  FileCode2,
  GitBranch,
  ListChecks,
  Loader2,
  Play,
  SearchCode,
} from 'lucide-react';
import CodeGenerationResults from '../components/integration/CodeGenerationResults';
import DocumentationAnalysisResults from '../components/integration/DocumentationAnalysisResults';
import IntegrationPlanResults from '../components/integration/IntegrationPlanResults';
import RepositoryAnalysisResults from '../components/integration/RepositoryAnalysisResults';
import WorkflowProgress from '../components/integration/WorkflowProgress';
import {
  analyzeDocumentation,
  analyzeRepository,
  generateCode,
  generateIntegrationPlan,
  runWorkflow,
} from '../services/api';

function validateGitHubRepoUrl(value) {
  const trimmed = value.trim();
  if (!trimmed) {
    return 'GitHub repository URL is required.';
  }

  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    return 'Enter a valid GitHub URL (e.g. https://github.com/username/repository).';
  }

  if (parsed.protocol !== 'https:') {
    return 'Only HTTPS GitHub repository URLs are permitted.';
  }

  if (parsed.hostname.toLowerCase() !== 'github.com') {
    return 'Only public github.com repository URLs are supported.';
  }

  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    return 'Enter a clean GitHub repository URL without credentials, query parameters, or fragments.';
  }

  const segments = parsed.pathname.split('/').filter(Boolean);
  if (segments.length !== 2) {
    return 'Provide the root repository URL (https://github.com/owner/repository).';
  }

  return null;
}

function validateDocumentationUrl(value) {
  const trimmed = value.trim();
  if (!trimmed) {
    return 'API documentation URL is required.';
  }

  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    return 'Enter a valid HTTP or HTTPS documentation URL.';
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return 'Only HTTP and HTTPS documentation URLs are permitted.';
  }

  if (!parsed.hostname) {
    return 'Documentation URL must include a valid host.';
  }

  return null;
}

function createInputSnapshot(data) {
  return {
    repositoryUrl: data.repositoryUrl.trim(),
    documentationUrl: data.documentationUrl.trim(),
    requirements: data.requirements.trim(),
  };
}

function snapshotsMatch(snapshot, currentInputs, keys) {
  if (!snapshot || !currentInputs) {
    return false;
  }
  return keys.every((key) => snapshot[key] === currentInputs[key]);
}

export default function NewIntegrationPage() {
  const [formData, setFormData] = useState({
    repositoryUrl: '',
    documentationUrl: '',
    requirements: '',
  });
  const [errors, setErrors] = useState({});

  const [isAnalyzingRepo, setIsAnalyzingRepo] = useState(false);
  const [repoError, setRepoError] = useState(null);
  const [repoResult, setRepoResult] = useState(null);
  const [repoSnapshot, setRepoSnapshot] = useState(null);

  const [isAnalyzingDocs, setIsAnalyzingDocs] = useState(false);
  const [docsError, setDocsError] = useState(null);
  const [docsResult, setDocsResult] = useState(null);
  const [docsSnapshot, setDocsSnapshot] = useState(null);

  const [isGeneratingPlan, setIsGeneratingPlan] = useState(false);
  const [planError, setPlanError] = useState(null);
  const [planResult, setPlanResult] = useState(null);
  const [planSnapshot, setPlanSnapshot] = useState(null);

  const [isGeneratingCode, setIsGeneratingCode] = useState(false);
  const [codegenError, setCodegenError] = useState(null);
  const [codegenResult, setCodegenResult] = useState(null);
  const [codegenSnapshot, setCodegenSnapshot] = useState(null);

  const [isRunningWorkflow, setIsRunningWorkflow] = useState(false);
  const [workflowError, setWorkflowError] = useState(null);
  const [workflowResult, setWorkflowResult] = useState(null);
  const [workflowSnapshot, setWorkflowSnapshot] = useState(null);

  const isBusy =
    isAnalyzingRepo ||
    isAnalyzingDocs ||
    isGeneratingPlan ||
    isGeneratingCode ||
    isRunningWorkflow;

  const currentInputs = createInputSnapshot(formData);

  const activeRepoResult = snapshotsMatch(
    repoSnapshot,
    currentInputs,
    ['repositoryUrl']
  )
    ? repoResult
    : null;

  const activeDocsResult = snapshotsMatch(
    docsSnapshot,
    currentInputs,
    ['documentationUrl', 'requirements']
  )
    ? docsResult
    : null;

  const isRepoFresh = activeRepoResult?.analysis_status === 'completed';
  const isDocsFresh = activeDocsResult?.analysis_status === 'completed';

  const activePlanResult =
    isRepoFresh &&
    isDocsFresh &&
    snapshotsMatch(planSnapshot, currentInputs, [
      'repositoryUrl',
      'documentationUrl',
      'requirements',
    ])
      ? planResult
      : null;

  const isPlanFresh = Boolean(activePlanResult?.success);

  const activeCodegenResult =
    isPlanFresh &&
    codegenSnapshot?.planRef === activePlanResult &&
    snapshotsMatch(codegenSnapshot, currentInputs, [
      'repositoryUrl',
      'documentationUrl',
      'requirements',
    ])
      ? codegenResult
      : null;

  const activeWorkflowResult = snapshotsMatch(workflowSnapshot, currentInputs, [
    'repositoryUrl',
    'documentationUrl',
    'requirements',
  ])
    ? workflowResult
    : null;

  const canGeneratePlan =
    isRepoFresh &&
    isDocsFresh &&
    Boolean(currentInputs.requirements) &&
    !isBusy;

  const canGenerateCode =
    isRepoFresh &&
    isDocsFresh &&
    isPlanFresh &&
    Boolean(currentInputs.requirements) &&
    !isBusy;

  const invalidatePlanAndCode = () => {
    setPlanResult(null);
    setPlanSnapshot(null);
    setPlanError(null);
    setCodegenResult(null);
    setCodegenSnapshot(null);
    setCodegenError(null);
    setWorkflowResult(null);
    setWorkflowSnapshot(null);
    setWorkflowError(null);
  };

  const handleChange = (field) => (event) => {
    if (isBusy) {
      return;
    }

    const nextValue = event.target.value;
    const prevNormalized = createInputSnapshot(formData)[field];
    const nextNormalized = nextValue.trim();

    setFormData((prev) => ({ ...prev, [field]: nextValue }));

    if (errors[field]) {
      setErrors((prev) => {
        const next = { ...prev };
        delete next[field];
        return next;
      });
    }

    if (nextNormalized === prevNormalized) {
      return;
    }

    if (field === 'repositoryUrl') {
      // Repository analysis, planning, codegen, and full workflow results become stale.
      // Documentation analysis depends only on (documentationUrl, requirements) and is preserved.
      setRepoResult(null);
      setRepoSnapshot(null);
      setRepoError(null);
      invalidatePlanAndCode();
    } else if (field === 'documentationUrl') {
      // Preserve repository analysis for the unchanged repository URL; invalidate docs, plan, and codegen.
      setDocsResult(null);
      setDocsSnapshot(null);
      setDocsError(null);
      invalidatePlanAndCode();
    } else if (field === 'requirements') {
      // Preserve independent repository analysis; invalidate requirement-dependent docs, plan, and codegen.
      setDocsResult(null);
      setDocsSnapshot(null);
      setDocsError(null);
      invalidatePlanAndCode();
    }
  };

  const validateAllInputs = () => {
    const nextErrors = {};
    const repoValidation = validateGitHubRepoUrl(formData.repositoryUrl);
    const docsValidation = validateDocumentationUrl(formData.documentationUrl);
    const reqTrimmed = formData.requirements.trim();

    if (repoValidation) {
      nextErrors.repositoryUrl = repoValidation;
    }
    if (docsValidation) {
      nextErrors.documentationUrl = docsValidation;
    }
    if (!reqTrimmed) {
      nextErrors.requirements = 'Integration requirements are required.';
    }

    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      return false;
    }
    return true;
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (isBusy || !validateAllInputs()) {
      return;
    }

    const submittedInputs = createInputSnapshot(formData);
    setErrors({});
    setRepoError(null);
    setDocsError(null);
    setPlanError(null);
    setCodegenError(null);
    setWorkflowError(null);
    setRepoResult(null);
    setRepoSnapshot(null);
    setDocsResult(null);
    setDocsSnapshot(null);
    setPlanResult(null);
    setPlanSnapshot(null);
    setCodegenResult(null);
    setCodegenSnapshot(null);
    setWorkflowResult(null);
    setWorkflowSnapshot(null);
    setIsAnalyzingRepo(true);
    setIsAnalyzingDocs(true);

    const repoPromise = analyzeRepository(submittedInputs.repositoryUrl).then(
      (res) => {
        setIsAnalyzingRepo(false);
        if (res.ok) {
          setRepoResult(res.data);
          setRepoSnapshot({ repositoryUrl: submittedInputs.repositoryUrl });
        } else {
          setRepoError(res.error);
        }
      }
    );

    const docsPromise = analyzeDocumentation(
      submittedInputs.documentationUrl,
      submittedInputs.requirements
    ).then((res) => {
      setIsAnalyzingDocs(false);
      if (res.ok) {
        setDocsResult(res.data);
        setDocsSnapshot({
          documentationUrl: submittedInputs.documentationUrl,
          requirements: submittedInputs.requirements,
        });
      } else {
        setDocsError(res.error);
      }
    });

    await Promise.all([repoPromise, docsPromise]);
  };

  const handleRunCompleteWorkflow = async () => {
    if (isBusy || !validateAllInputs()) {
      return;
    }

    const submittedInputs = createInputSnapshot(formData);
    setErrors({});
    setRepoError(null);
    setDocsError(null);
    setPlanError(null);
    setCodegenError(null);
    setWorkflowError(null);
    setRepoResult(null);
    setRepoSnapshot(null);
    setDocsResult(null);
    setDocsSnapshot(null);
    setPlanResult(null);
    setPlanSnapshot(null);
    setCodegenResult(null);
    setCodegenSnapshot(null);
    setWorkflowResult(null);
    setWorkflowSnapshot(null);
    setIsRunningWorkflow(true);

    const res = await runWorkflow(
      submittedInputs.repositoryUrl,
      submittedInputs.documentationUrl,
      submittedInputs.requirements
    );
    setIsRunningWorkflow(false);

    if (!res.ok) {
      setWorkflowError(res.error);
      return;
    }

    const wf = res.data;
    setWorkflowResult(wf);
    setWorkflowSnapshot(submittedInputs);

    const wfRepo = wf.repository_analysis || null;
    const wfDocs = wf.documentation_analysis || null;
    const wfPlan = wf.integration_plan || null;
    const wfCodegen = wf.code_generation || null;

    setRepoResult(wfRepo);
    setRepoSnapshot(
      wfRepo ? { repositoryUrl: submittedInputs.repositoryUrl } : null
    );
    setDocsResult(wfDocs);
    setDocsSnapshot(
      wfDocs
        ? {
            documentationUrl: submittedInputs.documentationUrl,
            requirements: submittedInputs.requirements,
          }
        : null
    );
    setPlanResult(wfPlan);
    setPlanSnapshot(wfPlan ? submittedInputs : null);
    setCodegenResult(wfCodegen);
    setCodegenSnapshot(
      wfCodegen ? { ...submittedInputs, planRef: wfPlan } : null
    );
  };

  const handleGeneratePlan = async () => {
    if (!canGeneratePlan || !isRepoFresh || !isDocsFresh) {
      return;
    }

    const submittedInputs = createInputSnapshot(formData);
    const usedRepo = activeRepoResult;
    const usedDocs = activeDocsResult;

    setPlanError(null);
    setCodegenError(null);
    setWorkflowError(null);
    setPlanResult(null);
    setPlanSnapshot(null);
    setCodegenResult(null);
    setCodegenSnapshot(null);
    setWorkflowResult(null);
    setWorkflowSnapshot(null);
    setIsGeneratingPlan(true);

    const res = await generateIntegrationPlan(
      usedRepo,
      usedDocs,
      submittedInputs.requirements
    );
    setIsGeneratingPlan(false);

    if (res.ok) {
      setPlanResult(res.data);
      setPlanSnapshot(submittedInputs);
    } else {
      setPlanError(res.error);
    }
  };

  const handleGenerateCode = async () => {
    if (!canGenerateCode || !isRepoFresh || !isDocsFresh || !isPlanFresh) {
      return;
    }

    const submittedInputs = createInputSnapshot(formData);
    const usedRepo = activeRepoResult;
    const usedDocs = activeDocsResult;
    const usedPlan = activePlanResult;

    setCodegenError(null);
    setWorkflowError(null);
    setCodegenResult(null);
    setCodegenSnapshot(null);
    setWorkflowResult(null);
    setWorkflowSnapshot(null);
    setIsGeneratingCode(true);

    const res = await generateCode(
      usedRepo,
      usedDocs,
      usedPlan,
      submittedInputs.requirements
    );
    setIsGeneratingCode(false);

    if (res.ok) {
      setCodegenResult(res.data);
      setCodegenSnapshot({ ...submittedInputs, planRef: usedPlan });
    } else {
      setCodegenError(res.error);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h2 className="text-xl font-semibold tracking-tight text-ink">
          New API Integration
        </h2>
        <p className="mt-1 text-sm text-inkSecondary">
          Analyze a public GitHub repository and external API documentation, synthesize a grounded plan, and review generated source diffs.
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        noValidate
        className="space-y-5 rounded-xl border border-borderSubtle bg-surface p-6 shadow-sm dark:shadow-none"
      >
        <div>
          <label
            htmlFor="repositoryUrl"
            className="mb-1.5 flex items-center gap-2 text-xs font-medium text-ink"
          >
            <GitBranch className="h-3.5 w-3.5 text-inkSecondary" />
            <span>GitHub Repository URL</span>
          </label>
          <input
            id="repositoryUrl"
            name="repositoryUrl"
            type="url"
            value={formData.repositoryUrl}
            onChange={handleChange('repositoryUrl')}
            disabled={isBusy}
            placeholder="https://github.com/username/repository"
            aria-invalid={Boolean(errors.repositoryUrl)}
            className={`w-full rounded-lg border bg-canvas px-3.5 py-2.5 font-mono text-sm text-ink placeholder:text-inkMuted/70 focus:outline-none focus:ring-2 disabled:opacity-60 ${
              errors.repositoryUrl
                ? 'border-rose-500/60 focus:ring-rose-500/30'
                : 'border-borderSubtle focus:border-indigo-500/60 focus:ring-indigo-500/25'
            }`}
          />
          {errors.repositoryUrl && (
            <p className="mt-1.5 flex items-center gap-1.5 text-xs text-rose-600 dark:text-rose-400">
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              <span>{errors.repositoryUrl}</span>
            </p>
          )}
        </div>

        <div>
          <label
            htmlFor="documentationUrl"
            className="mb-1.5 flex items-center gap-2 text-xs font-medium text-ink"
          >
            <BookText className="h-3.5 w-3.5 text-inkSecondary" />
            <span>API Documentation URL</span>
          </label>
          <input
            id="documentationUrl"
            name="documentationUrl"
            type="url"
            value={formData.documentationUrl}
            onChange={handleChange('documentationUrl')}
            disabled={isBusy}
            placeholder="https://jsonplaceholder.typicode.com/guide/"
            aria-invalid={Boolean(errors.documentationUrl)}
            className={`w-full rounded-lg border bg-canvas px-3.5 py-2.5 font-mono text-sm text-ink placeholder:text-inkMuted/70 focus:outline-none focus:ring-2 disabled:opacity-60 ${
              errors.documentationUrl
                ? 'border-rose-500/60 focus:ring-rose-500/30'
                : 'border-borderSubtle focus:border-indigo-500/60 focus:ring-indigo-500/25'
            }`}
          />
          {errors.documentationUrl && (
            <p className="mt-1.5 flex items-center gap-1.5 text-xs text-rose-600 dark:text-rose-400">
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              <span>{errors.documentationUrl}</span>
            </p>
          )}
        </div>

        <div>
          <label
            htmlFor="requirements"
            className="mb-1.5 flex items-center gap-2 text-xs font-medium text-ink"
          >
            <FileCode2 className="h-3.5 w-3.5 text-inkSecondary" />
            <span>Integration Requirements</span>
          </label>
          <textarea
            id="requirements"
            name="requirements"
            rows={4}
            value={formData.requirements}
            onChange={handleChange('requirements')}
            disabled={isBusy}
            placeholder="Fetch users and display their names, email addresses, and city in a table."
            aria-invalid={Boolean(errors.requirements)}
            className={`w-full resize-y rounded-lg border bg-canvas px-3.5 py-2.5 text-sm leading-relaxed text-ink placeholder:text-inkMuted/70 focus:outline-none focus:ring-2 disabled:opacity-60 ${
              errors.requirements
                ? 'border-rose-500/60 focus:ring-rose-500/30'
                : 'border-borderSubtle focus:border-indigo-500/60 focus:ring-indigo-500/25'
            }`}
          />
          {errors.requirements && (
            <p className="mt-1.5 flex items-center gap-1.5 text-xs text-rose-600 dark:text-rose-400">
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              <span>{errors.requirements}</span>
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-borderSubtle pt-4">
          <p className="text-xs text-inkMuted">
            Run the full LangGraph pipeline or trigger each analysis agent independently.
          </p>
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="submit"
              disabled={isBusy}
              className="inline-flex items-center gap-2 rounded-lg border border-borderSubtle bg-canvas px-4 py-2.5 text-sm font-medium text-ink transition-colors hover:bg-surfaceHover focus:outline-none focus:ring-2 focus:ring-indigo-500/40 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isAnalyzingRepo || isAnalyzingDocs ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Analyzing...</span>
                </>
              ) : (
                <>
                  <SearchCode className="h-4 w-4" />
                  <span>Analyze Integration Inputs</span>
                </>
              )}
            </button>

            <button
              type="button"
              onClick={handleRunCompleteWorkflow}
              disabled={isBusy}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/60 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isRunningWorkflow ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Running Workflow...</span>
                </>
              ) : (
                <>
                  <Play className="h-4 w-4" />
                  <span>Run Complete Workflow</span>
                </>
              )}
            </button>
          </div>
        </div>
      </form>

      {workflowError && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-800 dark:text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
          <div className="space-y-1">
            <p className="font-medium text-rose-900 dark:text-rose-100">Workflow request failed</p>
            <p className="text-xs leading-relaxed text-rose-700 dark:text-rose-200/90">
              {workflowError}
            </p>
          </div>
        </div>
      )}

      <WorkflowProgress
        isRunning={isRunningWorkflow}
        workflowResult={activeWorkflowResult}
      />

      {isAnalyzingRepo && (
        <div
          role="status"
          className="flex items-center gap-3 rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-4 text-sm text-indigo-800 dark:border-indigo-500/25 dark:text-indigo-200"
        >
          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-indigo-600 dark:text-indigo-400" />
          <div>
            <p className="font-medium text-indigo-900 dark:text-indigo-100">
              Repository Analysis Agent running...
            </p>
            <p className="text-xs text-indigo-700 dark:text-indigo-200/80">
              Shallow-cloning repository, filtering files, and generating architectural insights with Gemini.
            </p>
          </div>
        </div>
      )}

      {repoError && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-800 dark:text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
          <div className="space-y-1">
            <p className="font-medium text-rose-900 dark:text-rose-100">Repository analysis failed</p>
            <p className="text-xs leading-relaxed text-rose-700 dark:text-rose-200/90">{repoError}</p>
          </div>
        </div>
      )}

      <RepositoryAnalysisResults analysis={activeRepoResult} />

      {isAnalyzingDocs && (
        <div
          role="status"
          className="flex items-center gap-3 rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-4 text-sm text-indigo-800 dark:border-indigo-500/25 dark:text-indigo-200"
        >
          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-indigo-600 dark:text-indigo-400" />
          <div>
            <p className="font-medium text-indigo-900 dark:text-indigo-100">
              API Documentation Analysis Agent running...
            </p>
            <p className="text-xs text-indigo-700 dark:text-indigo-200/80">
              Fetching documentation safely, parsing endpoints, and matching your requirements with Gemini.
            </p>
          </div>
        </div>
      )}

      {docsError && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-800 dark:text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
          <div className="space-y-1">
            <p className="font-medium text-rose-900 dark:text-rose-100">
              Documentation analysis failed
            </p>
            <p className="text-xs leading-relaxed text-rose-700 dark:text-rose-200/90">{docsError}</p>
          </div>
        </div>
      )}

      <DocumentationAnalysisResults analysis={activeDocsResult} />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-borderSubtle bg-surface p-5 shadow-sm dark:shadow-none">
        <div>
          <h3 className="text-sm font-semibold text-ink">
            Integration Implementation Plan
          </h3>
          <p className="mt-0.5 text-xs text-inkSecondary">
            {canGeneratePlan || activePlanResult
              ? 'Synthesizes the completed repository and documentation analyses into an ordered implementation plan.'
              : 'Complete both Repository and Documentation analyses to enable plan generation.'}
          </p>
        </div>

        <button
          type="button"
          onClick={handleGeneratePlan}
          disabled={!canGeneratePlan}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/60 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isGeneratingPlan ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Generating Integration Plan...</span>
            </>
          ) : (
            <>
              <ListChecks className="h-4 w-4" />
              <span>Generate Integration Plan</span>
            </>
          )}
        </button>
      </div>

      {isGeneratingPlan && (
        <div
          role="status"
          className="flex items-center gap-3 rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-4 text-sm text-indigo-800 dark:border-indigo-500/25 dark:text-indigo-200"
        >
          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-indigo-600 dark:text-indigo-400" />
          <div>
            <p className="font-medium text-indigo-900 dark:text-indigo-100">
              Integration Planning Agent running...
            </p>
            <p className="text-xs text-indigo-700 dark:text-indigo-200/80">
              Synthesizing repository architecture, extracted endpoints, and validation criteria with Gemini.
            </p>
          </div>
        </div>
      )}

      {planError && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-800 dark:text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
          <div className="space-y-1">
            <p className="font-medium text-rose-900 dark:text-rose-100">
              Integration plan generation failed
            </p>
            <p className="text-xs leading-relaxed text-rose-700 dark:text-rose-200/90">{planError}</p>
          </div>
        </div>
      )}

      <IntegrationPlanResults plan={activePlanResult} />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-borderSubtle bg-surface p-5 shadow-sm dark:shadow-none">
        <div>
          <h3 className="text-sm font-semibold text-ink">
            Integration Code Generation
          </h3>
          <p className="mt-0.5 text-xs text-inkSecondary">
            {canGenerateCode || activeCodegenResult
              ? 'Generates complete source files and unified diffs from your approved plan without altering the repository.'
              : 'Complete Repository, Documentation, and Planning stages to enable standalone code generation.'}
          </p>
        </div>

        <button
          type="button"
          onClick={handleGenerateCode}
          disabled={!canGenerateCode}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/60 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isGeneratingCode ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Generating Code...</span>
            </>
          ) : (
            <>
              <Code2 className="h-4 w-4" />
              <span>Generate Code</span>
            </>
          )}
        </button>
      </div>

      {isGeneratingCode && (
        <div
          role="status"
          className="flex items-center gap-3 rounded-xl border border-indigo-500/30 bg-indigo-500/10 p-4 text-sm text-indigo-800 dark:border-indigo-500/25 dark:text-indigo-200"
        >
          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-indigo-600 dark:text-indigo-400" />
          <div>
            <p className="font-medium text-indigo-900 dark:text-indigo-100">
              Code Generation Agent running...
            </p>
            <p className="text-xs text-indigo-700 dark:text-indigo-200/80">
              Generating grounded source files and unified diffs for manual review.
            </p>
          </div>
        </div>
      )}

      {codegenError && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-800 dark:text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
          <div className="space-y-1">
            <p className="font-medium text-rose-900 dark:text-rose-100">
              Code generation failed
            </p>
            <p className="text-xs leading-relaxed text-rose-700 dark:text-rose-200/90">
              {codegenError}
            </p>
          </div>
        </div>
      )}

      <CodeGenerationResults codegen={activeCodegenResult} />
    </div>
  );
}
