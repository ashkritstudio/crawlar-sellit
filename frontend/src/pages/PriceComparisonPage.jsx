import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowUpDown,
  Download,
  ExternalLink,
  FileSpreadsheet,
  History,
  RotateCcw,
  Search,
} from 'lucide-react';
import { crawlerApi, dashboardApi, exportApi, pricesApi } from '../services/endpoints';
import { getPollIntervalMs } from '../services/apiClient';
import { usePolling } from '../hooks/usePolling';
import { CrawlerProgressBanner } from '../components/CrawlerProgressBanner';
import { StatusBadge } from '../components/StatusBadge';
import { PriceChangeIndicator } from '../components/PriceChangeIndicator';
import { Pagination } from '../components/Pagination';
import { AlertBanner } from '../components/AlertBanner';
import {
  dateInputToEndIso,
  dateInputToStartIso,
  formatInr,
  formatIstDateTime,
} from '../utils/formatters';

export function PriceComparisonPage() {
  const [items, setItems] = useState([]);
  const [pagination, setPagination] = useState({ page: 1, limit: 25, total: 0, totalPages: 1 });
  const [filterMeta, setFilterMeta] = useState({ competitors: [], storages: [] });
  const [crawlerStatus, setCrawlerStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [feedback, setFeedback] = useState({ type: 'success', message: '' });

  const [filters, setFilters] = useState({
    brandSearch: '',
    modelSearch: '',
    storage: '',
    competitor: '',
    status: '',
    fromDate: '',
    toDate: '',
    sortBy: 'checkedAt',
    sortOrder: 'desc',
    page: 1,
    limit: 25,
  });

  const buildApiParams = useCallback((f) => {
    return {
      brandSearch: f.brandSearch.trim() || undefined,
      modelSearch: f.modelSearch.trim() || undefined,
      storage: f.storage || undefined,
      competitor: f.competitor || undefined,
      status: f.status || undefined,
      from: dateInputToStartIso(f.fromDate),
      to: dateInputToEndIso(f.toDate),
      sortBy: f.sortBy,
      sortOrder: f.sortOrder,
      page: f.page,
      limit: f.limit,
    };
  }, []);

  const loadPrices = useCallback(async () => {
    setLoading(true);
    try {
      const data = await pricesApi.list(buildApiParams(filters));
      setItems(data.items || []);
      setPagination(data.pagination || { page: 1, limit: 25, total: 0, totalPages: 1 });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to load prices.' });
    } finally {
      setLoading(false);
    }
  }, [filters, buildApiParams]);

  const loadStatusAndMeta = useCallback(async () => {
    try {
      const [statusData, sumData] = await Promise.all([
        crawlerApi.status({ limit: 3 }),
        dashboardApi.getSummary(),
      ]);
      setCrawlerStatus(statusData);
      setFilterMeta({
        competitors: sumData?.filters?.competitors || [],
        storages: sumData?.filters?.storages || [],
      });
    } catch {
      // non-fatal metadata load
    }
  }, []);

  useEffect(() => {
    loadPrices();
  }, [loadPrices]);

  useEffect(() => {
    loadStatusAndMeta();
  }, [loadStatusAndMeta]);

  usePolling(
    () => {
      loadStatusAndMeta();
      if (crawlerStatus?.isRunning) {
        loadPrices();
      }
    },
    getPollIntervalMs(),
    true
  );

  const updateFilter = (key, value) => {
    setFilters((prev) => ({ ...prev, [key]: value, page: 1 }));
  };

  const toggleSort = (field) => {
    setFilters((prev) => ({
      ...prev,
      sortBy: field,
      sortOrder: prev.sortBy === field && prev.sortOrder === 'desc' ? 'asc' : 'desc',
      page: 1,
    }));
  };

  const resetFilters = () => {
    setFilters({
      brandSearch: '',
      modelSearch: '',
      storage: '',
      competitor: '',
      status: '',
      fromDate: '',
      toDate: '',
      sortBy: 'checkedAt',
      sortOrder: 'desc',
      page: 1,
      limit: 25,
    });
  };

  const handleExport = async (kind) => {
    setActionLoading(true);
    try {
      const params = buildApiParams(filters);
      delete params.page;
      delete params.limit;
      delete params.sortBy;
      delete params.sortOrder;

      const filename =
        kind === 'excel'
          ? await exportApi.downloadExcel(params)
          : await exportApi.downloadCsv(params);
      setFeedback({ type: 'success', message: `Downloaded ${filename}` });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Export failed.' });
    } finally {
      setActionLoading(false);
    }
  };

  const handleCrawlerAction = async (fn, msg) => {
    setActionLoading(true);
    try {
      await fn();
      setFeedback({ type: 'success', message: msg });
      await loadStatusAndMeta();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Crawler action failed.' });
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <AlertBanner
        type={feedback.type}
        message={feedback.message}
        onDismiss={() => setFeedback({ type: 'success', message: '' })}
      />

      <CrawlerProgressBanner
        statusData={crawlerStatus}
        actionLoading={actionLoading}
        onRefresh={() => {
          loadStatusAndMeta();
          loadPrices();
        }}
        onRun={() =>
          handleCrawlerAction(
            () => crawlerApi.run({ competitor: filters.competitor || 'Cashify' }),
            'Manual crawl job queued.'
          )
        }
        onPause={(jobId) =>
          handleCrawlerAction(() => crawlerApi.pause({ jobId }), 'Pause signal sent.')
        }
        onResume={(jobId) =>
          handleCrawlerAction(() => crawlerApi.resume({ jobId }), 'Resume signal sent.')
        }
        onCancel={(jobId) =>
          handleCrawlerAction(() => crawlerApi.cancel({ jobId }), 'Cancellation signal sent.')
        }
      />

      {/* Search, Filters & Actions */}
      <div className="card p-4 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Search Brand</label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input
                type="text"
                value={filters.brandSearch}
                onChange={(e) => updateFilter('brandSearch', e.target.value)}
                placeholder="e.g. Apple, Samsung"
                className="input-field pl-9"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Search Model</label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
              <input
                type="text"
                value={filters.modelSearch}
                onChange={(e) => updateFilter('modelSearch', e.target.value)}
                placeholder="e.g. iPhone 16, Galaxy S23"
                className="input-field pl-9"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Storage</label>
            <select
              value={filters.storage}
              onChange={(e) => updateFilter('storage', e.target.value)}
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
            <label className="block text-xs font-medium text-slate-600 mb-1">Competitor</label>
            <select
              value={filters.competitor}
              onChange={(e) => updateFilter('competitor', e.target.value)}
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
            <label className="block text-xs font-medium text-slate-600 mb-1">Status</label>
            <select
              value={filters.status}
              onChange={(e) => updateFilter('status', e.target.value)}
              className="input-field"
            >
              <option value="">All Statuses</option>
              <option value="SUCCESS">Success</option>
              <option value="EXTRA_QUESTION_STOPPED">Extra Question Stopped</option>
              <option value="FAILED">Failed</option>
              <option value="UNAVAILABLE">Unavailable</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Checked From</label>
            <input
              type="date"
              value={filters.fromDate}
              onChange={(e) => updateFilter('fromDate', e.target.value)}
              className="input-field"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Checked To</label>
            <input
              type="date"
              value={filters.toDate}
              onChange={(e) => updateFilter('toDate', e.target.value)}
              className="input-field"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Sort By</label>
            <select
              value={`${filters.sortBy}:${filters.sortOrder}`}
              onChange={(e) => {
                const [sortBy, sortOrder] = e.target.value.split(':');
                setFilters((prev) => ({ ...prev, sortBy, sortOrder, page: 1 }));
              }}
              className="input-field"
            >
              <option value="checkedAt:desc">Last Checked (Newest)</option>
              <option value="uptoPrice:desc">Price (High to Low)</option>
              <option value="uptoPrice:asc">Price (Low to High)</option>
              <option value="brand:asc">Brand (A–Z)</option>
              <option value="model:asc">Model (A–Z)</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-100">
          <button type="button" onClick={resetFilters} className="btn-secondary text-xs">
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Filters
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleExport('csv')}
              disabled={actionLoading}
              className="btn-secondary text-xs"
            >
              <Download className="h-3.5 w-3.5" />
              Export Filtered CSV
            </button>
            <button
              type="button"
              onClick={() => handleExport('excel')}
              disabled={actionLoading}
              className="btn-primary text-xs"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" />
              Export Filtered Excel (.xlsx)
            </button>
          </div>
        </div>
      </div>

      {/* Price Comparison Table */}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3.5">Brand</th>
                <th className="px-4 py-3.5">Model</th>
                <th className="px-4 py-3.5">Storage</th>
                <th className="px-4 py-3.5">
                  <button
                    type="button"
                    onClick={() => toggleSort('uptoPrice')}
                    className="inline-flex items-center gap-1 hover:text-slate-900"
                  >
                    Cashify Up To
                    <ArrowUpDown className="h-3.5 w-3.5" />
                  </button>
                </th>
                <th className="px-4 py-3.5">Previous Price</th>
                <th className="px-4 py-3.5">Change</th>
                <th className="px-4 py-3.5">
                  <button
                    type="button"
                    onClick={() => toggleSort('checkedAt')}
                    className="inline-flex items-center gap-1 hover:text-slate-900"
                  >
                    Last Checked
                    <ArrowUpDown className="h-3.5 w-3.5" />
                  </button>
                </th>
                <th className="px-4 py-3.5">Status</th>
                <th className="px-4 py-3.5 text-right">Links</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-sm text-slate-500">
                    Loading competitor prices...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-sm text-slate-500">
                    No matching price records found. Adjust your filters or run a crawl.
                  </td>
                </tr>
              ) : (
                items.map((row) => (
                  <tr key={row._id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-medium text-slate-900">{row.brand}</td>
                    <td className="px-4 py-3 text-slate-800">{row.model}</td>
                    <td className="px-4 py-3 text-slate-600">{row.storage}</td>
                    <td className="px-4 py-3 font-semibold text-slate-900">
                      {formatInr(row.uptoPrice)}
                      {row.competitorName && row.competitorName !== 'Cashify' && (
                        <span className="ml-1.5 text-[11px] font-normal text-slate-500">
                          ({row.competitorName})
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-600">{formatInr(row.previousPrice)}</td>
                    <td className="px-4 py-3">
                      <PriceChangeIndicator
                        delta={row.priceDelta}
                        direction={row.priceDirection}
                      />
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600 whitespace-nowrap">
                      {formatIstDateTime(row.checkedAt)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={row.status} />
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-2">
                        <Link
                          to={`/history?brand=${encodeURIComponent(row.brand)}&model=${encodeURIComponent(row.model)}&storage=${encodeURIComponent(row.storage)}`}
                          className="rounded p-1.5 text-slate-500 hover:bg-slate-100 hover:text-indigo-600"
                          title="View price history"
                        >
                          <History className="h-4 w-4" />
                        </Link>
                        {row.sourceUrl ? (
                          <a
                            href={row.sourceUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                          >
                            Source
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        ) : (
                          <span className="text-xs text-slate-300">—</span>
                        )}
                      </div>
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
          onPageChange={(nextPage) => setFilters((prev) => ({ ...prev, page: nextPage }))}
        />
      </div>
    </div>
  );
}
