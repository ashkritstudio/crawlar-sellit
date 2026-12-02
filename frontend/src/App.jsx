import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './hooks/useAuth';
import { AdminLayout } from './layouts/AdminLayout';
import { LoginPage } from './pages/LoginPage';
import { DashboardPage } from './pages/DashboardPage';
import { PriceComparisonPage } from './pages/PriceComparisonPage';
import { PhoneCataloguePage } from './pages/PhoneCataloguePage';
import { CompetitorsPage } from './pages/CompetitorsPage';
import { PriceHistoryPage } from './pages/PriceHistoryPage';
import { CrawlerJobsPage } from './pages/CrawlerJobsPage';
import { CrawlerLogsPage } from './pages/CrawlerLogsPage';
import { ExportPage } from './pages/ExportPage';
import { SettingsPage } from './pages/SettingsPage';

function ProtectedRoute({ children }) {
  const { isAuthenticated, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
        Verifying admin session...
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <AdminLayout />
              </ProtectedRoute>
            }
          >
            <Route index element={<DashboardPage />} />
            <Route path="prices" element={<PriceComparisonPage />} />
            <Route path="catalogue" element={<PhoneCataloguePage />} />
            <Route path="competitors" element={<CompetitorsPage />} />
            <Route path="history" element={<PriceHistoryPage />} />
            <Route path="crawler-jobs" element={<CrawlerJobsPage />} />
            <Route path="crawler-logs" element={<CrawlerLogsPage />} />
            <Route path="export" element={<ExportPage />} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
