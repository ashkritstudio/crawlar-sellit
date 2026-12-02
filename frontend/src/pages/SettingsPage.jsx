import { useEffect, useState } from 'react';
import { CheckCircle2, RefreshCw } from 'lucide-react';
import { healthApi } from '../services/endpoints';
import {
  getApiBaseUrl,
  getPollIntervalMs,
  setPollIntervalMs,
} from '../services/apiClient';
import { useAuth } from '../hooks/useAuth';
import { AlertBanner } from '../components/AlertBanner';

export function SettingsPage() {
  const { user } = useAuth();
  const [health, setHealth] = useState(null);
  const [pollMs, setPollMs] = useState(getPollIntervalMs());
  const [savedMsg, setSavedMsg] = useState('');

  const checkHealth = () => {
    healthApi
      .check()
      .then((data) => setHealth(data))
      .catch(() => setHealth({ status: 'unreachable', database: 'disconnected' }));
  };

  useEffect(() => {
    checkHealth();
  }, []);

  const handleSavePrefs = (e) => {
    e.preventDefault();
    setPollIntervalMs(pollMs);
    setSavedMsg(`Dashboard auto-refresh interval saved (${pollMs / 1000}s).`);
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <AlertBanner
        type="success"
        message={savedMsg}
        onDismiss={() => setSavedMsg('')}
      />

      <div className="card p-6 space-y-4">
        <h2 className="text-base font-semibold text-slate-900">Admin Account</h2>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
          <div>
            <p className="text-xs text-slate-500">Name</p>
            <p className="font-medium text-slate-900">{user?.name || 'Admin'}</p>
          </div>
          <div>
            <p className="text-xs text-slate-500">Email</p>
            <p className="font-medium text-slate-900">{user?.email}</p>
          </div>
          <div>
            <p className="text-xs text-slate-500">Role</p>
            <p className="font-medium text-slate-900 uppercase">{user?.role || 'admin'}</p>
          </div>
        </div>
      </div>

      <div className="card p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">System & API Connectivity</h2>
          <button type="button" onClick={checkHealth} className="btn-secondary py-1.5 px-3 text-xs">
            <RefreshCw className="h-3.5 w-3.5" />
            Re-check Health
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
          <div className="rounded-lg border border-slate-200 p-3.5">
            <p className="text-xs text-slate-500">Backend API Base URL</p>
            <p className="font-mono text-xs text-slate-900 mt-1">{getApiBaseUrl()}</p>
          </div>
          <div className="rounded-lg border border-slate-200 p-3.5">
            <p className="text-xs text-slate-500">MongoDB Atlas Status</p>
            <p className="mt-1 inline-flex items-center gap-1.5 font-medium text-slate-900">
              <CheckCircle2
                className={`h-4 w-4 ${
                  health?.database === 'connected' ? 'text-emerald-600' : 'text-rose-600'
                }`}
              />
              {health ? `${health.status} (${health.database})` : 'Checking...'}
            </p>
          </div>
        </div>
      </div>

      <form onSubmit={handleSavePrefs} className="card p-6 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Dashboard Refresh Settings</h2>
          <p className="text-xs text-slate-500 mt-1">
            Controls how frequently active crawler progress and logs refresh in your browser.
          </p>
        </div>

        <div className="max-w-xs">
          <label className="block text-xs font-medium text-slate-600 mb-1.5">
            Polling Interval
          </label>
          <select
            value={pollMs}
            onChange={(e) => setPollMs(Number(e.target.value))}
            className="input-field"
          >
            <option value={3000}>Every 3 seconds</option>
            <option value={5000}>Every 5 seconds (Default)</option>
            <option value={10000}>Every 10 seconds</option>
            <option value={30000}>Every 30 seconds</option>
          </select>
        </div>

        <button type="submit" className="btn-primary">
          Save Preferences
        </button>
      </form>
    </div>
  );
}
