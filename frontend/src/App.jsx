import { useCallback, useEffect, useState } from 'react';
import { History, Settings } from 'lucide-react';
import Sidebar from './components/layout/Sidebar';
import TopBar from './components/layout/TopBar';
import OverviewPage from './pages/OverviewPage';
import NewIntegrationPage from './pages/NewIntegrationPage';
import PlaceholderPage from './pages/PlaceholderPage';
import { checkBackendHealth, getPlatformStatus } from './services/api';

const THEME_STORAGE_KEY = 'apiforge-theme';

function getInitialTheme() {
  if (typeof document !== 'undefined') {
    if (document.documentElement.classList.contains('dark')) {
      return 'dark';
    }
    if (document.documentElement.dataset.theme === 'light') {
      return 'light';
    }
  }
  return 'dark';
}

function applyThemeToDocument(nextTheme) {
  if (typeof document === 'undefined') {
    return;
  }
  const root = document.documentElement;
  if (nextTheme === 'dark') {
    root.classList.add('dark');
  } else {
    root.classList.remove('dark');
  }
  root.dataset.theme = nextTheme;
  root.style.colorScheme = nextTheme;
}

const PAGE_META = {
  overview: {
    title: 'Overview',
    subtitle: 'Your AI-powered API integration workspace.',
  },
  'new-integration': {
    title: 'New Integration',
    subtitle: 'Configure repository, documentation, and integration goals.',
  },
  history: {
    title: 'Integration History',
    subtitle: 'Past integration runs and generated reports.',
  },
  settings: {
    title: 'Settings',
    subtitle: 'Workspace and environment configuration.',
  },
};

export default function App() {
  const [activePage, setActivePage] = useState('overview');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [backendStatus, setBackendStatus] = useState('checking');
  const [isCheckingBackend, setIsCheckingBackend] = useState(false);
  const [apiStatus, setApiStatus] = useState(null);
  const [theme, setTheme] = useState(getInitialTheme);

  useEffect(() => {
    applyThemeToDocument(theme);
  }, [theme]);

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) {
      return undefined;
    }
    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');
    const handleSystemChange = (event) => {
      try {
        const stored = localStorage.getItem(THEME_STORAGE_KEY);
        if (stored !== 'light' && stored !== 'dark') {
          setTheme(event.matches ? 'dark' : 'light');
        }
      } catch {
        setTheme(event.matches ? 'dark' : 'light');
      }
    };
    mediaQuery.addEventListener('change', handleSystemChange);
    return () => mediaQuery.removeEventListener('change', handleSystemChange);
  }, []);

  const handleToggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === 'dark' ? 'light' : 'dark';
      try {
        localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch {
        // Ignore storage errors in restricted environments
      }
      return next;
    });
  }, []);

  const verifyBackendConnection = useCallback(async () => {
    setIsCheckingBackend(true);
    const health = await checkBackendHealth();

    if (health.connected) {
      setBackendStatus('connected');
      const statusResult = await getPlatformStatus();
      if (statusResult.ok) {
        setApiStatus(statusResult.data);
      }
    } else {
      setBackendStatus('disconnected');
      setApiStatus(null);
    }

    setIsCheckingBackend(false);
  }, []);

  useEffect(() => {
    verifyBackendConnection();
  }, [verifyBackendConnection]);

  const currentMeta = PAGE_META[activePage] || PAGE_META.overview;

  return (
    <div className="flex h-screen overflow-hidden bg-canvas text-ink transition-colors duration-150">
      <Sidebar
        activePage={activePage}
        onNavigate={setActivePage}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          title={currentMeta.title}
          subtitle={currentMeta.subtitle}
          backendStatus={backendStatus}
          isCheckingBackend={isCheckingBackend}
          onRefreshHealth={verifyBackendConnection}
          onOpenMobileNav={() => setMobileNavOpen(true)}
          theme={theme}
          onToggleTheme={handleToggleTheme}
        />

        <main className="flex-1 overflow-y-auto px-4 py-6 sm:px-6 lg:px-8">
          {activePage === 'overview' && (
            <OverviewPage
              onStartIntegration={() => setActivePage('new-integration')}
              apiStatus={apiStatus}
            />
          )}

          {/* Keep NewIntegrationPage mounted across tab switches so in-memory session state is preserved. */}
          <div
            className={activePage === 'new-integration' ? 'block' : 'hidden'}
            hidden={activePage !== 'new-integration'}
            aria-hidden={activePage !== 'new-integration'}
          >
            <NewIntegrationPage />
          </div>

          {activePage === 'history' && (
            <PlaceholderPage
              title="Integration History"
              description="Completed API integrations, validation logs, and diff reports will appear here once the execution workflow is enabled."
              icon={History}
              onBackToOverview={() => setActivePage('overview')}
            />
          )}

          {activePage === 'settings' && (
            <PlaceholderPage
              title="Settings"
              description="Environment, model provider, and workspace preferences will be managed here in an upcoming release."
              icon={Settings}
              onBackToOverview={() => setActivePage('overview')}
            />
          )}
        </main>
      </div>
    </div>
  );
}
