import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react';
import { formatInr } from '../utils/formatters';

export function PriceChangeIndicator({ delta, direction }) {
  if (delta === null || delta === undefined || direction === null) {
    return <span className="text-xs text-slate-400">—</span>;
  }

  if (delta > 0 || direction === 'UP') {
    return (
      <span className="inline-flex items-center gap-0.5 rounded-md bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700">
        <ArrowUpRight className="h-3.5 w-3.5" />+{formatInr(delta)}
      </span>
    );
  }

  if (delta < 0 || direction === 'DOWN') {
    return (
      <span className="inline-flex items-center gap-0.5 rounded-md bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-700">
        <ArrowDownRight className="h-3.5 w-3.5" />-{formatInr(Math.abs(delta))}
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
      <Minus className="h-3 w-3" />
      No change
    </span>
  );
}
