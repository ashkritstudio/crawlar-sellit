import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Clock,
  ExternalLink,
  HardDrive,
  Layers,
  ShieldAlert,
  Smartphone,
  Tag,
} from 'lucide-react';
import { crawlerApi, dashboardApi, pricesApi } from '../services/endpoints';
import { getPollIntervalMs } from '../services/apiClient';
import { usePolling } from '../hooks/usePolling';
import { KpiCard } from '../components/KpiCard';
import { CrawlerProgressBanner } from '../components/CrawlerProgressBanner';
import { StatusBadge } from '../components/StatusBadge';
import { PriceChangeIndicator } from '../components/PriceChangeIndicator';
import { AlertBanner } from '../components/AlertBanner';
import { formatInr, formatIstShort, formatRelativeTime } from '../utils/formatters';

export function DashboardPage() {
  const [summary, setSummary] = useState(null);
  const [crawlerStatus, setCrawlerStatus] = useState(null);
  const [recentPrices, setRecentPrices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [feedback, setFeedback] = useState({ type: 'success', message: '' });

  const loadData = useCallback(async () => {
    try {
      const [sumData, statusData, priceData] = await Promise.all([
        dashboardApi.getSummary(),
        crawlerApi.status({ limit: 5 }),
        pricesApi.list({ limit: 8, sortBy: 'checkedAt', sortOrder: 'desc' }),
      ]);
      setSummary(sumData);
      setCrawlerStatus(statusData);
      setRecentPrices(priceData.items || []);
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to load dashboard.' });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  usePolling(loadData, getPollIntervalMs(), true);

  const handleCrawlerAction = async (fn, successMsg) => {
    setActionLoading(true);
    try {
      await fn();
      setFeedback({ type: 'success', message: successMsg });
      await loadData();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Crawler action failed.' });
    } finally {
      setActionLoading(false);
    }
  };

  const metrics = summary?.metrics || {};

  return (
    <div className="space-y-6">
      <AlertBanner
        type={feedback.type}
        message={feedback.message}
        onDismiss={() => setFeedback({ type: 'success', message: '' })}
      />

      <CrawlerProgressBanner
        statusData={crawlerStatus}
        actionLoading={actionLoading}
        onRefresh={loadData}
        onRun={() =>
          handleCrawlerAction(
            () => crawlerApi.run({ competitor: 'Cashify' }),
            'Manual Cashify crawl job queued.'
          )
        }
        onPause={(jobId) =>
          handleCrawlerAction(
            () => crawlerApi.pause({ jobId, competitor: 'Cashify' }),
            'Pause signal sent to crawler.'
          )
        }
        onResume={(jobId) =>
          handleCrawlerAction(
            () => crawlerApi.resume({ jobId, competitor: 'Cashify' }),
            'Resume signal sent to crawler.'
          )
        }
        onCancel={(jobId) =>
          handleCrawlerAction(
            () => crawlerApi.cancel({ jobId, competitor: 'Cashify' }),
            'Safe cancellation requested.'
          )
        }
      />

      {/* 8 Dashboard KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard
          title="Total Brands"
          value={loading ? '…' : (metrics.totalBrands ?? 0)}
          subtitle="Active mobile brands tracked"
          icon={Tag}
          tone="indigo"
        />
        <KpiCard
          title="Total Models"
          value={loading ? '…' : (metrics.totalModels ?? 0)}
          subtitle="Unique phone models"
          icon={Smartphone}
          tone="slate"
        />
        <KpiCard
          title="Total Storage Variants"
          value={loading ? '…' : (metrics.totalStorageVariants ?? 0)}
          subtitle="Brand + Model + Storage combinations"
          icon={HardDrive}
          tone="sky"
        />
        <KpiCard
          title="Successful Prices"
          value={loading ? '…' : (metrics.successfulPrices ?? 0)}
          subtitle="Verified Up To quotes stored"
          icon={CheckCircle2}
          tone="emerald"
        />
        <KpiCard
          title="Failed Scans"
          value={loading ? '…' : (metrics.failedScans ?? 0)}
          subtitle="Preserves last valid price"
          icon={AlertTriangle}
          tone="rose"
        />
        <KpiCard
          title="Extra-Question Stops"
          value={loading ? '…' : (metrics.extraQuestionStops ?? 0)}
          subtitle="Stopped safely before condition step"
          icon={ShieldAlert}
          tone="amber"
        />
        <KpiCard
          title="Last Successful Scan"
          value={loading ? '…' : formatRelativeTime(metrics.lastSuccessfulScan)}
          subtitle={
            metrics.lastSuccessfulScan
              ? formatIstShort(metrics.lastSuccessfulScan) + ' IST'
              : 'No completed scan yet'
          }
          icon={Clock}
          tone="emerald"
        />
        <KpiCard
          title="Next Scheduled Scan"
          value={loading ? '…' : formatIstShort(metrics.nextScheduledScan)}
          subtitle="Asia/Kolkata • 9:00 AM & 9:00 PM"
          icon={CalendarClock}
          tone="indigo"
        />
      </div>

      {/* Latest Observed Prices & Recent Crawl Runs */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="card xl:col-span-2 overflow-hidden">
          <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Latest Competitor Prices</h2>
              <p className="text-xs text-slate-500">Most recently checked phone variants</p>
            </div>
            <Link to="/prices" className="text-xs font-medium text-indigo-600 hover:text-indigo-700">
              View all prices →
            </Link>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-medium uppercase text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Brand & Model</th>
                  <th className="px-4 py-3">Storage</th>
                  <th className="px-4 py-3">Cashify Up To</th>
                  <th className="px-4 py-3">Change</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {recentPrices.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-sm text-slate-500">
                      No price records found yet. Run the crawler or check MongoDB connection.
                    </td>
                  </tr>
                ) : (
                  recentPrices.map((row) => (
                    <tr key={row._id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-900">
                          {row.brand} {row.model}
                        </div>
                        <div className="text-xs text-slate-500">
                          {formatIstShort(row.checkedAt)} IST
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-700">{row.storage}</td>
                      <td className="px-4 py-3 font-semibold text-slate-900">
                        <div className="flex items-center gap-1.5">
                          {formatInr(row.uptoPrice)}
                          {row.sourceUrl && (
                            <a
                              href={row.sourceUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="text-slate-400 hover:text-indigo-600"
                              title="Open source URL"
                            >
                              <ExternalLink className="h-3.5 w-3.5" />
                            </a>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <PriceChangeIndicator
                          delta={row.priceDelta}
                          direction={row.priceDirection}
                        />
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={row.status} />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card overflow-hidden flex flex-col">
          <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-slate-500" />
              <h2 className="text-sm font-semibold text-slate-900">Recent Crawl Jobs</h2>
            </div>
            <Link
              to="/crawler-jobs"
              className="text-xs font-medium text-indigo-600 hover:text-indigo-700"
            >
              Manage →
            </Link>
          </div>
          <div className="divide-y divide-slate-100 flex-1">
            {(crawlerStatus?.recentJobs || []).length === 0 ? (
              <div className="p-6 text-center text-sm text-slate-500">
                No crawl runs recorded yet.
              </div>
            ) : (
              crawlerStatus.recentJobs.map((job) => (
                <div key={job._id} className="p-4 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <StatusBadge status={job.status} />
                      <span className="text-xs font-medium text-slate-500">
                        {job.triggerType}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-600 truncate">
                      {job.competitor} • {job.successful || 0} ok / {job.failed || 0} failed /{' '}
                      {job.extraQuestionStopped || 0} stopped
                    </p>
                    <p className="text-[11px] text-slate-400">
                      {formatIstShort(job.startedAt || job.createdAt)} IST
                    </p>
                  </div>
                  <Link
                    to={`/crawler-logs?crawlJobId=${job._id}`}
                    className="text-xs font-medium text-indigo-600 hover:underline shrink-0"
                  >
                    Logs
                  </Link>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
