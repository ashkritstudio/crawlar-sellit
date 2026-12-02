export function KpiCard({ title, value, subtitle, icon: Icon, tone = 'slate' }) {
  const toneStyles = {
    slate: 'bg-slate-100 text-slate-700',
    indigo: 'bg-indigo-50 text-indigo-600',
    emerald: 'bg-emerald-50 text-emerald-600',
    rose: 'bg-rose-50 text-rose-600',
    amber: 'bg-amber-50 text-amber-600',
    sky: 'bg-sky-50 text-sky-600',
  };

  return (
    <div className="card p-4 sm:p-5 flex flex-col justify-between gap-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
            {title}
          </p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-slate-900 truncate">
            {value}
          </p>
        </div>
        {Icon && (
          <div className={`rounded-lg p-2.5 shrink-0 ${toneStyles[tone] || toneStyles.slate}`}>
            <Icon className="h-5 w-5" />
          </div>
        )}
      </div>
      {subtitle && <p className="text-xs text-slate-500 truncate">{subtitle}</p>}
    </div>
  );
}
