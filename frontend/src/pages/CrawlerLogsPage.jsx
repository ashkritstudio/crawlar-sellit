import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { RefreshCw, RotateCcw } from 'lucide-react';
import { crawlerApi } from '../services/endpoints';
import { getPollIntervalMs } from '../services/apiClient';
import { usePolling } from '../hooks/usePolling';
import { StatusBadge } from '../components/StatusBadge';
import { Pagination } from '../components/Pagination';
import { AlertBanner } from '../components/AlertBanner';
import { formatIstDateTime } from '../utils/formatters';

export function CrawlerLogsPage() {
  const [searchParams] = useSearchParams();
  const [items, setItems] = useState([]);
  const [pagination, setPagination] = useState({ page: 1, limit: 50, total: 0, totalPages: 1 });
  const [loading, setLoading] = useState(true);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [error, setError] = useState('');

  const [filters, setFilters] = useState({
    crawlJobId: searchParams.get('crawlJobId') || '',
    level: '',
    scanStatus: '',
    brand: '',
    page: 1,
    limit: 50,
  });

  const loadLogs = useCallback(async () => {
    setError('');
    try {
      const data = await crawlerApi.logs({
        crawlJobId: filters.crawlJobId.trim() || undefined,
        level: filters.level || undefined,
        scanStatus: filters.scanStatus || undefined,
        brand: filters.brand.trim() || undefined,
        page: filters.page,
        limit: filters.limit,
      });
      setItems(data.items || []);
      setPagination(data.pagination || { page: 1, limit: 50, total: 0, totalPages: 1 });
    } catch (err) {
      setError(err.message || 'Failed to fetch crawler logs.');
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  usePolling(loadLogs, getPollIntervalMs(), autoRefresh);

  return (
    <div className="space-y-5">
      <AlertBanner type="error" message={error} onDismiss={() => setError('')} />

      <div className="card p-4 space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <input
            type="text"
            placeholder="Crawl Job ID"
            value={filters.crawlJobId}
            onChange={(e) => setFilters((p) => ({ ...p, crawlJobId: e.target.value, page: 1 }))}
            className="input-field font-mono text-xs"
          />
          <select
            value={filters.level}
            onChange={(e) => setFilters((p) => ({ ...p, level: e.target.value, page: 1 }))}
            className="input-field"
          >
            <option value="">All Levels</option>
            <option value="INFO">INFO</option>
            <option value="WARN">WARN</option>
            <option value="ERROR">ERROR</option>
          </select>
          <select
            value={filters.scanStatus}
            onChange={(e) => setFilters((p) => ({ ...p, scanStatus: e.target.value, page: 1 }))}
            className="input-field"
          >
            <option value="">All Scan Statuses</option>
            <option value="SUCCESS">SUCCESS</option>
            <option value="EXTRA_QUESTION_STOPPED">EXTRA_QUESTION_STOPPED</option>
            <option value="FAILED">FAILED</option>
            <option value="UNAVAILABLE">UNAVAILABLE</option>
          </select>
          <input
            type="text"
            placeholder="Filter Brand (e.g. Apple)"
            value={filters.brand}
            onChange={(e) => setFilters((p) => ({ ...p, brand: e.target.value, page: 1 }))}
            className="input-field"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            Auto-refresh logs
          </label>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() =>
                setFilters({
                  crawlJobId: '',
                  level: '',
                  scanStatus: '',
                  brand: '',
                  page: 1,
                  limit: 50,
                })
              }
              className="btn-secondary text-xs"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
            <button type="button" onClick={loadLogs} className="btn-secondary text-xs">
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Now
            </button>
          </div>
        </div>
      </div>

      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3">Time (IST)</th>
                <th className="px-4 py-3">Level</th>
                <th className="px-4 py-3">Device / Status</th>
                <th className="px-4 py-3">Message</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-slate-500">
                    Loading logs...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-slate-500">
                    No logs match the selected filters.
                  </td>
                </tr>
              ) : (
                items.map((log) => (
                  <tr key={log._id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 text-xs text-slate-500 whitespace-nowrap">
                      {formatIstDateTime(log.createdAt)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={log.level} />
                    </td>
                    <td className="px-4 py-3 text-xs">
                      {log.brand || log.model ? (
                        <div className="font-medium text-slate-800">
                          {log.brand} {log.model} {log.storage ? `(${log.storage})` : ''}
                        </div>
                      ) : (
                        <span className="text-slate-400">{log.competitor}</span>
                      )}
                      {log.scanStatus && (
                        <div className="mt-1">
                          <StatusBadge status={log.scanStatus} />
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-700 text-xs sm:text-sm">
                      <div>{log.message}</div>
                      {log.metadata?.sourceUrl && (
                        <a
                          href={log.metadata.sourceUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="text-xs text-indigo-600 hover:underline break-all"
                        >
                          {log.metadata.sourceUrl}
                        </a>
                      )}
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
