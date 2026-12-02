import { useCallback, useEffect, useState } from 'react';
import { Plus, Search } from 'lucide-react';
import { phonesApi } from '../services/endpoints';
import { StatusBadge } from '../components/StatusBadge';
import { Pagination } from '../components/Pagination';
import { AlertBanner } from '../components/AlertBanner';
import { formatIstShort } from '../utils/formatters';

export function PhoneCataloguePage() {
  const [items, setItems] = useState([]);
  const [pagination, setPagination] = useState({ page: 1, limit: 25, total: 0, totalPages: 1 });
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState({ type: 'success', message: '' });

  const [filters, setFilters] = useState({
    search: '',
    active: '',
    source: 'all',
    page: 1,
    limit: 25,
  });

  const [form, setForm] = useState({ brand: '', model: '', storage: '' });

  const loadPhones = useCallback(async () => {
    setLoading(true);
    try {
      const data = await phonesApi.list({
        search: filters.search.trim() || undefined,
        active: filters.active || undefined,
        source: filters.source,
        page: filters.page,
        limit: filters.limit,
      });
      setItems(data.items || []);
      setPagination(data.pagination || { page: 1, limit: 25, total: 0, totalPages: 1 });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to load catalogue.' });
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    loadPhones();
  }, [loadPhones]);

  const handleAddPhone = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await phonesApi.create({
        brand: form.brand.trim(),
        model: form.model.trim(),
        storage: form.storage.trim(),
        active: true,
      });
      setForm({ brand: '', model: '', storage: '' });
      setFeedback({ type: 'success', message: 'Phone variant added to catalogue.' });
      await loadPhones();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Could not add phone.' });
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleActive = async (item) => {
    try {
      await phonesApi.update(item._id, { active: !item.active });
      setFeedback({
        type: 'success',
        message: `${item.brand} ${item.model} (${item.storage}) marked ${
          !item.active ? 'active' : 'inactive'
        }.`,
      });
      await loadPhones();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to update status.' });
    }
  };

  return (
    <div className="space-y-6">
      <AlertBanner
        type={feedback.type}
        message={feedback.message}
        onDismiss={() => setFeedback({ type: 'success', message: '' })}
      />

      {/* Add Phone Variant Form */}
      <div className="card p-5">
        <h2 className="text-sm font-semibold text-slate-900 mb-3">Add Phone Variant</h2>
        <form onSubmit={handleAddPhone} className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <input
            type="text"
            required
            placeholder="Brand (e.g. Apple)"
            value={form.brand}
            onChange={(e) => setForm((p) => ({ ...p, brand: e.target.value }))}
            className="input-field"
          />
          <input
            type="text"
            required
            placeholder="Model (e.g. iPhone 16)"
            value={form.model}
            onChange={(e) => setForm((p) => ({ ...p, model: e.target.value }))}
            className="input-field"
          />
          <input
            type="text"
            required
            placeholder="Storage (e.g. 256GB)"
            value={form.storage}
            onChange={(e) => setForm((p) => ({ ...p, storage: e.target.value }))}
            className="input-field"
          />
          <button type="submit" disabled={submitting} className="btn-primary">
            <Plus className="h-4 w-4" />
            {submitting ? 'Adding...' : 'Add Variant'}
          </button>
        </form>
      </div>

      {/* Filters & Catalogue Table */}
      <div className="card overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="relative flex-1 max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              placeholder="Search brand, model, or storage..."
              value={filters.search}
              onChange={(e) => setFilters((p) => ({ ...p, search: e.target.value, page: 1 }))}
              className="input-field pl-9"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={filters.source}
              onChange={(e) => setFilters((p) => ({ ...p, source: e.target.value, page: 1 }))}
              className="input-field w-auto"
            >
              <option value="all">All Sources</option>
              <option value="catalogue">Discovered Cashify Catalogue</option>
              <option value="manual">Manual Catalogue</option>
            </select>

            <select
              value={filters.active}
              onChange={(e) => setFilters((p) => ({ ...p, active: e.target.value, page: 1 }))}
              className="input-field w-auto"
            >
              <option value="">All Status</option>
              <option value="true">Active Only</option>
              <option value="false">Inactive Only</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3">Brand</th>
                <th className="px-4 py-3">Model</th>
                <th className="px-4 py-3">RAM / Storage</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Updated</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                    Loading catalogue...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                    No phone variants found. Add a variant above or run Cashify discovery.
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr key={item._id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-medium text-slate-900">{item.brand}</td>
                    <td className="px-4 py-3 text-slate-800">{item.model}</td>
                    <td className="px-4 py-3 text-slate-600">
                      {item.ram ? `${item.ram} / ${item.storage}` : item.storage}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500 capitalize">
                      {item.source || 'discovered'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={item.active !== false ? 'ACTIVE' : 'INACTIVE'} />
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {formatIstShort(item.lastDiscoveredAt || item.createdAt)} IST
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => handleToggleActive(item)}
                        className="btn-secondary py-1 px-2.5 text-xs"
                      >
                        {item.active !== false ? 'Disable' : 'Enable'}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <Pagination
          page={pagination.page}
          totalPages={pagination.totalPages}
          total={pagination.total}
          onPageChange={(nextPage) => setFilters((p) => ({ ...p, page: nextPage }))}
        />
      </div>
    </div>
  );
}
