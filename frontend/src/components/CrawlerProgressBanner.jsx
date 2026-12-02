import { Pause, Play, RefreshCw, Square } from 'lucide-react';
import { StatusBadge } from './StatusBadge';
import { formatIstShort } from '../utils/formatters';

export function CrawlerProgressBanner({
  statusData,
  onRun,
  onPause,
  onResume,
  onCancel,
  onRefresh,
  actionLoading = false,
  compact = false,
}) {
  const activeJob = statusData?.activeJob;
  const progress = statusData?.activeProgress;

  if (!activeJob && compact) {
    return null;
  }

  if (!activeJob) {
    const nextRun = statusData?.schedule?.nextRuns?.[0]?.ist;
    return (
      <div className="card p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-white">
        <div className="flex items-center gap-3">
          <span className="h-2.5 w-2.5 rounded-full bg-emerald-500 shrink-0" />
          <div>
            <p className="text-sm font-medium text-slate-900">
              Crawler is idle — Scheduled at 9:00 AM & 9:00 PM IST
            </p>
            <p className="text-xs text-slate-500">
              Next scheduled run: {nextRun ? formatIstShort(nextRun) + ' IST' : '09:00 AM / 09:00 PM IST'}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {onRefresh && (
            <button type="button" onClick={onRefresh} className="btn-secondary">
              <RefreshCw className="h-4 w-4" />
              Refresh
            </button>
          )}
          {onRun && (
            <button
              type="button"
              onClick={onRun}
              disabled={actionLoading}
              className="btn-indigo"
            >
              <Play className="h-4 w-4" />
              Run Crawler
            </button>
          )}
        </div>
      </div>
    );
  }

  const total = progress?.totalPhones || activeJob.totalPhones || 0;
  const processed = progress?.processedPhones ?? activeJob.processedPhones ?? 0;
  const pct =
    progress?.progressPercent ??
    (total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : 0);

  const isRunning = activeJob.status === 'RUNNING';
  const isPaused = activeJob.status === 'PAUSED';
  const isPending = activeJob.status === 'PENDING';
  const currentItem = progress?.currentItem || activeJob.currentItem;

  return (
    <div className="card p-4 sm:p-5 border-indigo-200 bg-indigo-50/30">
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={activeJob.status} />
            <span className="text-sm font-semibold text-slate-900">
              {activeJob.competitor} Crawl ({activeJob.triggerType === 'SCHEDULED' ? 'Scheduled IST' : 'Manual'})
            </span>
            {activeJob.controlSignal && activeJob.controlSignal !== 'NONE' && (
              <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">
                {activeJob.controlSignal === 'PAUSE'
                  ? 'Pausing after current phone…'
                  : activeJob.controlSignal === 'CANCEL'
                    ? 'Cancelling safely…'
                    : activeJob.controlSignal === 'RESUME'
                      ? 'Resuming…'
                      : activeJob.controlSignal}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-600">
            {currentItem?.model
              ? `Scanning: ${currentItem.brand} ${currentItem.model} (${currentItem.storage})`
              : isPending
                ? 'Queued — waiting for persistent worker to claim job...'
                : 'Preparing catalogue scan...'}
            {total > 0 && ` • ${processed} of ${total} variants (${pct}%)`}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(isRunning || isPending) && onPause && (
            <button
              type="button"
              onClick={() => onPause(activeJob._id)}
              disabled={actionLoading}
              className="btn-secondary"
            >
              <Pause className="h-4 w-4" />
              Pause
            </button>
          )}
          {isPaused && onResume && (
            <button
              type="button"
              onClick={() => onResume(activeJob._id)}
              disabled={actionLoading}
              className="btn-indigo"
            >
              <Play className="h-4 w-4" />
              Resume
            </button>
          )}
          {onCancel && (
            <button
              type="button"
              onClick={() => onCancel(activeJob._id)}
              disabled={actionLoading}
              className="btn-secondary text-rose-700 hover:bg-rose-50 border-rose-200"
            >
              <Square className="h-3.5 w-3.5" />
              Cancel Safely
            </button>
          )}
        </div>
      </div>

      <div className="mt-3">
        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
          <div
            className={`h-full rounded-full transition-all duration-500 ${
              isPaused ? 'bg-amber-500' : 'bg-indigo-600'
            }`}
            style={{ width: `${Math.max(isPending ? 5 : pct, 3)}%` }}
          />
        </div>
        <div className="mt-2 flex flex-wrap gap-4 text-xs text-slate-600">
          <span>Success: <strong className="text-emerald-700">{activeJob.successful || 0}</strong></span>
          <span>Failed: <strong className="text-rose-700">{activeJob.failed || 0}</strong></span>
          <span>Extra-Q Stopped: <strong className="text-amber-700">{activeJob.extraQuestionStopped || 0}</strong></span>
          <span>Unavailable: <strong>{activeJob.unavailable || 0}</strong></span>
        </div>
      </div>
    </div>
  );
}
