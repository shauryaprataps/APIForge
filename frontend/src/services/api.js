import axios from 'axios';

const RAW_API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '')
  .trim()
  .replace(/\/+$/, '');
const API_BASE_URL =
  RAW_API_BASE_URL || (import.meta.env.DEV ? 'http://localhost:8000' : '');

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 5000,
  headers: {
    Accept: 'application/json',
    'Content-Type': 'application/json',
  },
});

function missingBaseUrlError() {
  return 'Frontend API base URL is not configured (set VITE_API_BASE_URL).';
}

/**
 * Retrieve backend health from FastAPI /health endpoint.
 * Never throws so the UI remains stable if the backend is offline.
 */
export async function checkBackendHealth() {
  if (!API_BASE_URL) {
    return {
      connected: false,
      data: null,
      error: missingBaseUrlError(),
    };
  }
  try {
    const response = await apiClient.get('/health');
    const isHealthy = response.data?.status === 'healthy';
    return {
      connected: isHealthy,
      data: response.data,
      error: null,
    };
  } catch (err) {
    return {
      connected: false,
      data: null,
      error: err?.message || 'Unable to reach backend service',
    };
  }
}

/**
 * Retrieve detailed platform subsystem status from /api/status.
 */
export async function getPlatformStatus() {
  if (!API_BASE_URL) {
    return { ok: false, data: null, error: missingBaseUrlError() };
  }
  try {
    const response = await apiClient.get('/api/status');
    return {
      ok: true,
      data: response.data,
      error: null,
    };
  } catch (err) {
    return {
      ok: false,
      data: null,
      error: err?.message || 'Unable to retrieve platform status',
    };
  }
}

/**
 * Request architectural analysis for a public GitHub repository.
 */
export async function analyzeRepository(githubUrl) {
  try {
    const response = await apiClient.post(
      '/api/repository/analyze',
      { github_url: githubUrl },
      { timeout: 120000 }
    );
    return {
      ok: true,
      data: response.data,
      error: null,
    };
  } catch (err) {
    const detail = err?.response?.data?.detail;
    return {
      ok: false,
      data: null,
      error:
        detail ||
        err?.message ||
        'Unable to analyze the repository. Verify the URL and backend status.',
    };
  }
}

/**
 * Request API documentation analysis for a given documentation URL and requirement.
 */
export async function analyzeDocumentation(
  documentationUrl,
  integrationRequirement
) {
  try {
    const response = await apiClient.post(
      '/api/documentation/analyze',
      {
        documentation_url: documentationUrl,
        integration_requirement: integrationRequirement,
      },
      { timeout: 120000 }
    );
    return {
      ok: true,
      data: response.data,
      error: null,
    };
  } catch (err) {
    const detail = err?.response?.data?.detail;
    return {
      ok: false,
      data: null,
      error:
        detail ||
        err?.message ||
        'Unable to analyze the API documentation. Verify the URL and backend status.',
    };
  }
}

/**
 * Generate a grounded implementation plan from repository and documentation analyses.
 */
export async function generateIntegrationPlan(
  repositoryAnalysis,
  documentationAnalysis,
  integrationRequirement
) {
  try {
    const response = await apiClient.post(
      '/api/integration/plan',
      {
        repository_analysis: repositoryAnalysis,
        documentation_analysis: documentationAnalysis,
        integration_requirement: integrationRequirement,
      },
      { timeout: 120000 }
    );
    return {
      ok: true,
      data: response.data,
      error: null,
    };
  } catch (err) {
    const detail = err?.response?.data?.detail;
    return {
      ok: false,
      data: null,
      error:
        detail ||
        err?.message ||
        'Unable to generate the integration plan. Verify both analyses and backend status.',
    };
  }
}

/**
 * Execute the coordinated LangGraph workflow across all three agents.
 */
export async function runWorkflow(
  repositoryUrl,
  documentationUrl,
  integrationRequirement
) {
  try {
    const response = await apiClient.post(
      '/api/workflow/run',
      {
        repository_url: repositoryUrl,
        documentation_url: documentationUrl,
        integration_requirement: integrationRequirement,
      },
      { timeout: 180000 }
    );
    return {
      ok: true,
      data: response.data,
      error: null,
    };
  } catch (err) {
    const detail = err?.response?.data?.detail;
    return {
      ok: false,
      data: null,
      error:
        detail ||
        err?.message ||
        'Unable to execute the integration workflow. Verify inputs and backend status.',
    };
  }
}

/**
 * Generate grounded source files and unified diffs from existing analyses and plan.
 */
export async function generateCode(
  repositoryAnalysis,
  documentationAnalysis,
  integrationPlan,
  integrationRequirement
) {
  try {
    const response = await apiClient.post(
      '/api/code-generation/generate',
      {
        repository_analysis: repositoryAnalysis,
        documentation_analysis: documentationAnalysis,
        integration_plan: integrationPlan,
        integration_requirement: integrationRequirement,
      },
      { timeout: 180000 }
    );
    return {
      ok: true,
      data: response.data,
      error: null,
    };
  } catch (err) {
    const detail = err?.response?.data?.detail;
    return {
      ok: false,
      data: null,
      error:
        detail ||
        err?.message ||
        'Unable to generate code. Verify the plan and backend status.',
    };
  }
}

export { API_BASE_URL };
export default apiClient;
