import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CalendarClock, Play, RefreshCw } from 'lucide-react';
import { crawlerApi } from '../services/endpoints';
import { getPollIntervalMs } from '../services/apiClient';
import { usePolling } from '../hooks/usePolling';
import { CrawlerProgressBanner } from '../components/CrawlerProgressBanner';
import { StatusBadge } from '../components/StatusBadge';
import { AlertBanner } from '../components/AlertBanner';
import { formatIstDateTime, formatIstShort } from '../utils/formatters';

export function CrawlerJobsPage() {
  const [statusData, setStatusData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [brandScope, setBrandScope] = useState('');
  const [competitor, setCompetitor] = useState('Cashify');
  const [feedback, setFeedback] = useState({ type: 'success', message: '' });

  const loadStatus = useCallback(async () => {
    try {
      const data = await crawlerApi.status({ limit: 25 });
      setStatusData(data);
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to load crawler jobs.' });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  usePolling(loadStatus, getPollIntervalMs(), true);

  const runAction = async (fn, msg) => {
    setActionLoading(true);
    try {
      await fn();
      setFeedback({ type: 'success', message: msg });
      await loadStatus();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Action failed.' });
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <AlertBanner
        type={feedback.type}
        message={feedback.message}
        onDismiss={() => setFeedback({ type: 'success', message: '' })}
      />

      <CrawlerProgressBanner
        statusData={statusData}
        actionLoading={actionLoading}
        onRefresh={loadStatus}
        onRun={() =>
          runAction(
            () =>
              crawlerApi.run({
                competitor,
                brand: brandScope.trim() || null,
              }),
            'Manual crawl job queued.'
          )
        }
        onPause={(jobId) =>
          runAction(() => crawlerApi.pause({ jobId, competitor }), 'Pause requested.')
        }
        onResume={(jobId) =>
          runAction(() => crawlerApi.resume({ jobId, competitor }), 'Resume requested.')
        }
        onCancel={(jobId) =>
          runAction(
            () => crawlerApi.cancel({ jobId, competitor }),
            'Safe cancellation requested.'
          )
        }
      />

      {/* Manual Run Launcher + Twice-Daily IST Schedule */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="card p-5 space-y-4">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Start Manual Crawl</h2>
            <p className="text-xs text-slate-500">
              Queues a job in MongoDB Atlas for the persistent worker. Overlapping runs are prevented.
            </p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <input
              type="text"
              value={competitor}
              onChange={(e) => setCompetitor(e.target.value)}
              placeholder="Competitor"
              className="input-field"
            />
            <input
              type="text"
              value={brandScope}
              onChange={(e) => setBrandScope(e.target.value)}
              placeholder="Optional Brand (e.g. Apple)"
              className="input-field"
            />
            <button
              type="button"
              disabled={actionLoading || statusData?.isRunning || statusData?.isPaused}
              onClick={() =>
                runAction(
                  () =>
                    crawlerApi.run({
                      competitor: competitor.trim() || 'Cashify',
                      brand: brandScope.trim() || null,
                    }),
                  'Manual crawl job queued.'
                )
              }
              className="btn-indigo"
            >
              <Play className="h-4 w-4" />
              Run Crawler
            </button>
          </div>
        </div>

        <div className="card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <CalendarClock className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-900">
                Twice-Daily Schedule (Asia/Kolkata)
              </h2>
            </div>
            <button type="button" onClick={loadStatus} className="btn-secondary py-1 px-2.5 text-xs">
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          </div>
          <p className="text-xs text-slate-600">
            Automated APScheduler worker runs every day at <strong>9:00 AM IST</strong> and{' '}
            <strong>9:00 PM IST</strong>.
          </p>
          <div className="grid grid-cols-2 gap-2">
            {(statusData?.schedule?.nextRuns || []).slice(0, 4).map((run, idx) => (
              <div
                key={idx}
                className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700"
              >
                {formatIstShort(run.ist)} IST
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Jobs History Table */}
      <div className="card overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200">
          <h2 className="text-sm font-semibold text-slate-900">Crawl Job History</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Competitor & Trigger</th>
                <th className="px-4 py-3">Progress</th>
                <th className="px-4 py-3">Results</th>
                <th className="px-4 py-3">Started (IST)</th>
                <th className="px-4 py-3">Completed (IST)</th>
                <th className="px-4 py-3 text-right">Logs</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                    Loading crawl jobs...
                  </td>
                </tr>
              ) : (statusData?.recentJobs || []).length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                    No crawl jobs recorded yet.
                  </td>
                </tr>
              ) : (
                statusData.recentJobs.map((job) => (
                  <tr key={job._id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <StatusBadge status={job.status} />
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{job.competitor}</div>
                      <div className="text-xs text-slate-500">
                        {job.triggerType}
                        {job.brandFilter ? ` • Brand: ${job.brandFilter}` : ''}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-700">
                      {job.processedPhones ?? 0} / {job.totalPhones ?? 0} (
                      {job.progressPercent ?? 0}%)
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      <span className="text-emerald-700 font-medium">{job.successful || 0} ok</span>
                      {' • '}
                      <span className="text-rose-700 font-medium">{job.failed || 0} err</span>
                      {' • '}
                      <span className="text-amber-700 font-medium">
                        {job.extraQuestionStopped || 0} stopped
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {formatIstDateTime(job.startedAt || job.createdAt)}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {formatIstDateTime(job.completedAt || job.cancelledAt || job.pausedAt)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        to={`/crawler-logs?crawlJobId=${job._id}`}
                        className="text-xs font-medium text-indigo-600 hover:underline"
                      >
                        View Logs →
                      </Link>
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
