import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { RotateCcw } from 'lucide-react';
import { pricesApi } from '../services/endpoints';
import { PriceTrendChart } from '../components/PriceTrendChart';
import { PriceChangeIndicator } from '../components/PriceChangeIndicator';
import { Pagination } from '../components/Pagination';
import { AlertBanner } from '../components/AlertBanner';
import {
  dateInputToEndIso,
  dateInputToStartIso,
  formatInr,
  formatIstDateTime,
} from '../utils/formatters';

export function PriceHistoryPage() {
  const [searchParams] = useSearchParams();
  const [items, setItems] = useState([]);
  const [pagination, setPagination] = useState({ page: 1, limit: 50, total: 0, totalPages: 1 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [filters, setFilters] = useState({
    competitor: searchParams.get('competitor') || '',
    brand: searchParams.get('brand') || '',
    model: searchParams.get('model') || '',
    storage: searchParams.get('storage') || '',
    fromDate: '',
    toDate: '',
    page: 1,
    limit: 50,
  });

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await pricesApi.history({
        competitor: filters.competitor.trim() || undefined,
        brand: filters.brand.trim() || undefined,
        model: filters.model.trim() || undefined,
        storage: filters.storage.trim() || undefined,
        from: dateInputToStartIso(filters.fromDate),
        to: dateInputToEndIso(filters.toDate),
        page: filters.page,
        limit: filters.limit,
      });
      setItems(data.items || []);
      setPagination(data.pagination || { page: 1, limit: 50, total: 0, totalPages: 1 });
    } catch (err) {
      setError(err.message || 'Failed to load price history.');
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const updateFilter = (key, value) => {
    setFilters((prev) => ({ ...prev, [key]: value, page: 1 }));
  };

  return (
    <div className="space-y-6">
      <AlertBanner type="error" message={error} onDismiss={() => setError('')} />

      {/* Filters */}
      <div className="card p-4 space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
          <input
            type="text"
            placeholder="Competitor (e.g. Cashify)"
            value={filters.competitor}
            onChange={(e) => updateFilter('competitor', e.target.value)}
            className="input-field"
          />
          <input
            type="text"
            placeholder="Brand (e.g. Apple)"
            value={filters.brand}
            onChange={(e) => updateFilter('brand', e.target.value)}
            className="input-field"
          />
          <input
            type="text"
            placeholder="Model (e.g. iPhone 16)"
            value={filters.model}
            onChange={(e) => updateFilter('model', e.target.value)}
            className="input-field"
          />
          <input
            type="text"
            placeholder="Storage (e.g. 256GB)"
            value={filters.storage}
            onChange={(e) => updateFilter('storage', e.target.value)}
            className="input-field"
          />
          <input
            type="date"
            value={filters.fromDate}
            onChange={(e) => updateFilter('fromDate', e.target.value)}
            className="input-field"
          />
          <input
            type="date"
            value={filters.toDate}
            onChange={(e) => updateFilter('toDate', e.target.value)}
            className="input-field"
          />
        </div>
        <div className="flex justify-end">
          <button
            type="button"
            onClick={() =>
              setFilters({
                competitor: '',
                brand: '',
                model: '',
                storage: '',
                fromDate: '',
                toDate: '',
                page: 1,
                limit: 50,
              })
            }
            className="btn-secondary text-xs"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Clear Filters
          </button>
        </div>
      </div>

      {/* Price Trend Chart */}
      <div className="card p-5">
        <h2 className="text-sm font-semibold text-slate-900 mb-3">
          Price Movement Trend (Append-Only History)
        </h2>
        <PriceTrendChart points={items} />
      </div>

      {/* History Audit Table */}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3">Competitor</th>
                <th className="px-4 py-3">Device</th>
                <th className="px-4 py-3">Previous Price</th>
                <th className="px-4 py-3">New Up To Price</th>
                <th className="px-4 py-3">Change</th>
                <th className="px-4 py-3">Recorded At (IST)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    Loading price history...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    No price history changes recorded for the current filter.
                  </td>
                </tr>
              ) : (
                items.map((row) => {
                  const delta =
                    typeof row.previousPrice === 'number'
                      ? row.uptoPrice - row.previousPrice
                      : null;
                  const dir =
                    delta === null ? null : delta > 0 ? 'UP' : delta < 0 ? 'DOWN' : 'UNCHANGED';
                  return (
                    <tr key={row._id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3 font-medium text-slate-800">
                        {row.competitorName || row.competitor || 'Cashify'}
                      </td>
                      <td className="px-4 py-3">
                        <span className="font-medium text-slate-900">
                          {row.brand} {row.model}
                        </span>{' '}
                        <span className="text-slate-500">({row.storage})</span>
                      </td>
                      <td className="px-4 py-3 text-slate-600">{formatInr(row.previousPrice)}</td>
                      <td className="px-4 py-3 font-semibold text-slate-900">
                        {formatInr(row.uptoPrice)}
                      </td>
                      <td className="px-4 py-3">
                        <PriceChangeIndicator delta={delta} direction={dir} />
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {formatIstDateTime(row.checkedAt)}
                      </td>
                    </tr>
                  );
                })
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
