import { useCallback, useEffect, useState } from 'react';
import { Download, FileSpreadsheet } from 'lucide-react';
import { dashboardApi, exportApi, pricesApi } from '../services/endpoints';
import { AlertBanner } from '../components/AlertBanner';
import { dateInputToEndIso, dateInputToStartIso } from '../utils/formatters';

export function ExportPage() {
  const [filterMeta, setFilterMeta] = useState({ competitors: [], storages: [] });
  const [matchingCount, setMatchingCount] = useState(null);
  const [downloading, setDownloading] = useState(false);
  const [feedback, setFeedback] = useState({ type: 'success', message: '' });

  const [filters, setFilters] = useState({
    competitor: '',
    brandSearch: '',
    modelSearch: '',
    storage: '',
    status: '',
    fromDate: '',
    toDate: '',
  });

  const buildParams = useCallback(
    () => ({
      competitor: filters.competitor || undefined,
      brandSearch: filters.brandSearch.trim() || undefined,
      modelSearch: filters.modelSearch.trim() || undefined,
      storage: filters.storage || undefined,
      status: filters.status || undefined,
      from: dateInputToStartIso(filters.fromDate),
      to: dateInputToEndIso(filters.toDate),
    }),
    [filters]
  );

  useEffect(() => {
    dashboardApi
      .getSummary()
      .then((data) => {
        setFilterMeta({
          competitors: data?.filters?.competitors || [],
          storages: data?.filters?.storages || [],
        });
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    let cancelled = false;
    pricesApi
      .list({ ...buildParams(), page: 1, limit: 1 })
      .then((data) => {
        if (!cancelled) setMatchingCount(data?.pagination?.total ?? 0);
      })
      .catch(() => {
        if (!cancelled) setMatchingCount(null);
      });
    return () => {
      cancelled = true;
    };
  }, [buildParams]);

  const handleDownload = async (type) => {
    setDownloading(true);
    try {
      const params = buildParams();
      const filename =
        type === 'excel'
          ? await exportApi.downloadExcel(params)
          : await exportApi.downloadCsv(params);
      setFeedback({ type: 'success', message: `Successfully exported ${filename}` });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Export failed.' });
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <AlertBanner
        type={feedback.type}
        message={feedback.message}
        onDismiss={() => setFeedback({ type: 'success', message: '' })}
      />

      <div className="card p-6 space-y-5">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Export Competitor Prices (.xlsx & .csv)
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            Exports include Competitor, Brand, Model, Storage, Up To Price (INR), Currency,
            Status, Source URL, and Checked At (IST).
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Competitor</label>
            <select
              value={filters.competitor}
              onChange={(e) => setFilters((p) => ({ ...p, competitor: e.target.value }))}
              className="input-field"
            >
              <option value="">All Competitors</option>
              {filterMeta.competitors.map((c) => (
                <option key={c._id} value={c.name}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Brand</label>
            <input
              type="text"
              placeholder="e.g. Apple"
              value={filters.brandSearch}
              onChange={(e) => setFilters((p) => ({ ...p, brandSearch: e.target.value }))}
              className="input-field"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Model</label>
            <input
              type="text"
              placeholder="e.g. iPhone 16"
              value={filters.modelSearch}
              onChange={(e) => setFilters((p) => ({ ...p, modelSearch: e.target.value }))}
              className="input-field"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Storage</label>
            <select
              value={filters.storage}
              onChange={(e) => setFilters((p) => ({ ...p, storage: e.target.value }))}
              className="input-field"
            >
              <option value="">All Storages</option>
              {filterMeta.storages.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Status</label>
            <select
              value={filters.status}
              onChange={(e) => setFilters((p) => ({ ...p, status: e.target.value }))}
              className="input-field"
            >
              <option value="">All Statuses</option>
              <option value="SUCCESS">Success</option>
              <option value="EXTRA_QUESTION_STOPPED">Extra Question Stopped</option>
              <option value="FAILED">Failed</option>
              <option value="UNAVAILABLE">Unavailable</option>
            </select>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">From</label>
              <input
                type="date"
                value={filters.fromDate}
                onChange={(e) => setFilters((p) => ({ ...p, fromDate: e.target.value }))}
                className="input-field"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">To</label>
              <input
                type="date"
                value={filters.toDate}
                onChange={(e) => setFilters((p) => ({ ...p, toDate: e.target.value }))}
                className="input-field"
              />
            </div>
          </div>
        </div>

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pt-4 border-t border-slate-200">
          <p className="text-sm text-slate-600">
            Matching price records:{' '}
            <strong className="text-slate-900">
              {matchingCount === null ? '…' : matchingCount}
            </strong>
          </p>

          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={downloading}
              onClick={() => handleDownload('csv')}
              className="btn-secondary"
            >
              <Download className="h-4 w-4" />
              Download CSV
            </button>
            <button
              type="button"
              disabled={downloading}
              onClick={() => handleDownload('excel')}
              className="btn-primary"
            >
              <FileSpreadsheet className="h-4 w-4" />
              Download Excel (.xlsx)
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
