const STYLES = {
  SUCCESS: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  COMPLETED: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  ACTIVE: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  INFO: 'bg-sky-50 text-sky-700 ring-sky-600/20',
  RUNNING: 'bg-indigo-50 text-indigo-700 ring-indigo-600/20',
  PENDING: 'bg-slate-100 text-slate-700 ring-slate-500/20',
  PAUSED: 'bg-amber-50 text-amber-700 ring-amber-600/20',
  EXTRA_QUESTION_STOPPED: 'bg-amber-50 text-amber-800 ring-amber-600/20',
  WARN: 'bg-amber-50 text-amber-800 ring-amber-600/20',
  UNAVAILABLE: 'bg-slate-100 text-slate-600 ring-slate-500/20',
  CANCELLED: 'bg-slate-100 text-slate-600 ring-slate-500/20',
  INACTIVE: 'bg-slate-100 text-slate-600 ring-slate-500/20',
  FAILED: 'bg-rose-50 text-rose-700 ring-rose-600/20',
  ERROR: 'bg-rose-50 text-rose-700 ring-rose-600/20',
  ABORTED_BLOCKED: 'bg-rose-50 text-rose-700 ring-rose-600/20',
};

const LABELS = {
  SUCCESS: 'Success',
  EXTRA_QUESTION_STOPPED: 'Extra Question Stopped',
  FAILED: 'Failed',
  UNAVAILABLE: 'Unavailable',
  PENDING: 'Pending',
  RUNNING: 'Running',
  PAUSED: 'Paused',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
  ABORTED_BLOCKED: 'Blocked / Aborted',
};

export function StatusBadge({ status }) {
  const key = String(status || '').toUpperCase();
  const style = STYLES[key] || 'bg-slate-100 text-slate-700 ring-slate-500/20';
  const label = LABELS[key] || status || 'Unknown';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${style}`}
    >
      {key === 'RUNNING' && (
        <span className="h-1.5 w-1.5 rounded-full bg-indigo-600 animate-pulse" />
      )}
      {label}
    </span>
  );
}
