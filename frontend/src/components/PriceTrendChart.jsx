import { useState } from 'react';
import { formatInr, formatIstShort } from '../utils/formatters';

export function PriceTrendChart({ points = [] }) {
  const [hoverIdx, setHoverIdx] = useState(null);

  const ordered = [...points]
    .filter((p) => typeof p.uptoPrice === 'number')
    .sort((a, b) => new Date(a.checkedAt) - new Date(b.checkedAt));

  if (ordered.length === 0) {
    return (
      <div className="flex h-52 items-center justify-center rounded-lg border border-dashed border-slate-200 text-sm text-slate-500">
        Select a specific phone variant or adjust filters to visualize price trends.
      </div>
    );
  }

  const width = 760;
  const height = 220;
  const padX = 56;
  const padY = 24;
  const prices = ordered.map((p) => p.uptoPrice);
  const minP = Math.min(...prices);
  const maxP = Math.max(...prices);
  const span = Math.max(1000, maxP - minP);
  const yMin = Math.max(0, minP - span * 0.15);
  const yMax = maxP + span * 0.15;

  const coords = ordered.map((p, idx) => {
    const x =
      ordered.length === 1
        ? width / 2
        : padX + (idx / (ordered.length - 1)) * (width - padX * 2);
    const y =
      height -
      padY -
      ((p.uptoPrice - yMin) / (yMax - yMin || 1)) * (height - padY * 2);
    return { x, y, point: p };
  });

  const linePath = coords
    .map((c, idx) => `${idx === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(' ');

  const areaPath = `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${(
    height - padY
  ).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(height - padY).toFixed(1)} Z`;

  const activeCoord = hoverIdx !== null ? coords[hoverIdx] : coords[coords.length - 1];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
        <span>
          Showing <strong>{ordered.length}</strong> recorded price points
        </span>
        {activeCoord && (
          <span className="rounded-md bg-slate-100 px-2.5 py-1 font-medium text-slate-800">
            {activeCoord.point.brand} {activeCoord.point.model} ({activeCoord.point.storage}):{' '}
            <strong className="text-indigo-700">{formatInr(activeCoord.point.uptoPrice)}</strong>{' '}
            on {formatIstShort(activeCoord.point.checkedAt)}
          </span>
        )}
      </div>

      <div className="w-full overflow-x-auto">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="w-full h-56 min-w-[460px]"
          role="img"
          aria-label="Price history chart"
        >
          <defs>
            <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#4f46e5" stopOpacity="0.20" />
              <stop offset="100%" stopColor="#4f46e5" stopOpacity="0.01" />
            </linearGradient>
          </defs>

          {[0, 0.5, 1].map((t) => {
            const y = padY + t * (height - padY * 2);
            const labelVal = Math.round(yMax - t * (yMax - yMin));
            return (
              <g key={t}>
                <line
                  x1={padX}
                  y1={y}
                  x2={width - padX}
                  y2={y}
                  stroke="#e2e8f0"
                  strokeDasharray="4 4"
                />
                <text x={4} y={y + 4} fontSize="11" fill="#64748b">
                  {formatInr(labelVal)}
                </text>
              </g>
            );
          })}

          {coords.length > 1 && <path d={areaPath} fill="url(#priceFill)" />}
          {coords.length > 1 && (
            <path d={linePath} fill="none" stroke="#4f46e5" strokeWidth="2.5" />
          )}

          {coords.map((c, idx) => (
            <circle
              key={c.point._id || idx}
              cx={c.x}
              cy={c.y}
              r={hoverIdx === idx ? 6 : 4}
              fill={hoverIdx === idx ? '#312e81' : '#4f46e5'}
              stroke="#ffffff"
              strokeWidth="2"
              className="cursor-pointer"
              onMouseEnter={() => setHoverIdx(idx)}
              onMouseLeave={() => setHoverIdx(null)}
            />
          ))}
        </svg>
      </div>
    </div>
  );
}
