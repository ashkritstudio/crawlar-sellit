import { useCallback, useEffect, useState } from 'react';
import { ExternalLink, Plus } from 'lucide-react';
import { competitorsApi } from '../services/endpoints';
import { StatusBadge } from '../components/StatusBadge';
import { AlertBanner } from '../components/AlertBanner';
import { formatIstShort } from '../utils/formatters';

export function CompetitorsPage() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState({ type: 'success', message: '' });

  const [form, setForm] = useState({
    name: '',
    homepage: '',
    crawlerType: 'playwright_ui',
  });

  const loadCompetitors = useCallback(async () => {
    setLoading(true);
    try {
      const data = await competitorsApi.list({ limit: 50 });
      setItems(data.items || []);
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to load competitors.' });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadCompetitors();
  }, [loadCompetitors]);

  const handleAdd = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await competitorsApi.create({
        name: form.name.trim(),
        homepage: form.homepage.trim(),
        crawlerType: form.crawlerType,
        active: true,
      });
      setForm({ name: '', homepage: '', crawlerType: 'playwright_ui' });
      setFeedback({ type: 'success', message: 'Competitor registered.' });
      await loadCompetitors();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to create competitor.' });
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggle = async (comp) => {
    try {
      await competitorsApi.update(comp._id, { active: !comp.active });
      setFeedback({
        type: 'success',
        message: `${comp.name} is now ${!comp.active ? 'active' : 'inactive'}.`,
      });
      await loadCompetitors();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to update competitor.' });
    }
  };

  return (
    <div className="space-y-6">
      <AlertBanner
        type={feedback.type}
        message={feedback.message}
        onDismiss={() => setFeedback({ type: 'success', message: '' })}
      />

      <div className="card p-5">
        <h2 className="text-sm font-semibold text-slate-900 mb-3">Register Competitor</h2>
        <form onSubmit={handleAdd} className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <input
            type="text"
            required
            placeholder="Name (e.g. Cashify)"
            value={form.name}
            onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
            className="input-field"
          />
          <input
            type="url"
            required
            placeholder="https://www.cashify.in/"
            value={form.homepage}
            onChange={(e) => setForm((p) => ({ ...p, homepage: e.target.value }))}
            className="input-field"
          />
          <select
            value={form.crawlerType}
            onChange={(e) => setForm((p) => ({ ...p, crawlerType: e.target.value }))}
            className="input-field"
          >
            <option value="playwright_ui">Playwright UI</option>
            <option value="api">API</option>
            <option value="manual">Manual</option>
          </select>
          <button type="submit" disabled={submitting} className="btn-primary">
            <Plus className="h-4 w-4" />
            {submitting ? 'Saving...' : 'Add Competitor'}
          </button>
        </form>
      </div>

      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3">Competitor</th>
                <th className="px-4 py-3">Homepage</th>
                <th className="px-4 py-3">Adapter Type</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Registered</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    Loading competitors...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    No competitors registered yet.
                  </td>
                </tr>
              ) : (
                items.map((comp) => (
                  <tr key={comp._id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-semibold text-slate-900">{comp.name}</td>
                    <td className="px-4 py-3">
                      <a
                        href={comp.homepage}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-indigo-600 hover:underline"
                      >
                        {comp.homepage}
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {comp.crawlerType === 'playwright_ui'
                        ? 'Browser UI (Playwright)'
                        : comp.crawlerType === 'api'
                          ? 'REST API'
                          : 'Manual'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={comp.active ? 'ACTIVE' : 'INACTIVE'} />
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {formatIstShort(comp.createdAt)} IST
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => handleToggle(comp)}
                        className="btn-secondary py-1 px-2.5 text-xs"
                      >
                        {comp.active ? 'Deactivate' : 'Activate'}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
