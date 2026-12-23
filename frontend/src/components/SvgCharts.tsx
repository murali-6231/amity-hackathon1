import React from "react";

export interface ChartDatum {
  label: string;
  value: number | null | undefined;
  color?: string;
}

export interface LineChartPoint {
  label: string;
  value: number | null | undefined;
  secondary?: number | null | undefined;
}

const DEFAULT_PALETTE = ["#22d3ee", "#3b82f6", "#14b8a6", "#f59e0b", "#a78bfa", "#fb7185"];

const EmptyChartState: React.FC<{ message: string; heightClass?: string }> = ({
  message,
  heightClass = "h-32",
}) => (
  <div
    className={`${heightClass} rounded-lg border border-dashed border-[#2d415f] bg-[#090f1a]/70 flex items-center justify-center px-4 text-center text-[11px] text-slate-400`}
  >
    {message}
  </div>
);

/** Restrained horizontal bar breakdown strictly driven by real numeric counts. */
export const ForensicBarChart: React.FC<{
  data: ChartDatum[];
  emptyMessage?: string;
  unit?: string;
  formatValue?: (v: number) => string;
}> = ({ data, emptyMessage = "No persisted breakdown recorded yet.", unit = "", formatValue }) => {
  const valid = data.filter((d): d is { label: string; value: number; color?: string } => typeof d.value === "number" && Number.isFinite(d.value));
  const total = valid.reduce((acc, d) => acc + Math.max(0, d.value), 0);
  if (!valid.length || total <= 0) {
    return <EmptyChartState message={emptyMessage} heightClass="h-28" />;
  }
  const maxVal = Math.max(1, ...valid.map((d) => Math.max(0, d.value)));

  return (
    <div className="space-y-2.5" role="img" aria-label="Horizontal bar chart breakdown">
      {valid.map((item, idx) => {
        const safeVal = Math.max(0, item.value);
        const pct = Math.max(safeVal > 0 ? 2 : 0, (safeVal / maxVal) * 100);
        const barColor = item.color || DEFAULT_PALETTE[idx % DEFAULT_PALETTE.length];
        const formatted = formatValue ? formatValue(safeVal) : `${safeVal}${unit}`;
        return (
          <div key={item.label} className="space-y-1">
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <span className="text-slate-300 truncate">{item.label}</span>
              <span className="font-mono text-slate-200 shrink-0">{formatted}</span>
            </div>
            <div className="h-2 rounded-full bg-[#090f1a] border border-[#1f2f47] overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-300"
                style={{ width: `${pct}%`, backgroundColor: barColor }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
};

/** Compact dark-theme SVG trend line chart supporting missing/null points safely. */
export const ForensicLineChart: React.FC<{
  points: LineChartPoint[];
  emptyMessage?: string;
  primaryLabel?: string;
  secondaryLabel?: string;
  yMaxHint?: number;
}> = ({
  points,
  emptyMessage = "No chronological telemetry recorded yet.",
  primaryLabel = "Primary",
  secondaryLabel,
  yMaxHint = 1,
}) => {
  const validPrimary = points
    .map((p, idx) => ({ ...p, idx }))
    .filter((p): p is { label: string; value: number; secondary?: number | null; idx: number } => typeof p.value === "number" && Number.isFinite(p.value));

  if (!validPrimary.length) {
    return <EmptyChartState message={emptyMessage} heightClass="h-32" />;
  }

  const allNums = [
    ...validPrimary.map((p) => p.value),
    ...points.map((p) => (typeof p.secondary === "number" && Number.isFinite(p.secondary) ? p.secondary : 0)),
  ];
  const maxY = Math.max(yMaxHint, ...allNums, 0.5);
  const w = 440;
  const h = 136;
  const padL = 38;
  const padR = 16;
  const padT = 18;
  const padB = 26;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const xFor = (i: number) => (points.length === 1 ? padL + plotW / 2 : padL + (i / Math.max(1, points.length - 1)) * plotW);
  const yFor = (v: number) => padT + plotH - (Math.max(0, v) / maxY) * plotH;

  const primaryLine = validPrimary.map((p) => `${xFor(p.idx).toFixed(1)},${yFor(p.value).toFixed(1)}`).join(" ");
  const validSec = points
    .map((p, idx) => ({ ...p, idx }))
    .filter((p): p is { label: string; value: number | null | undefined; secondary: number; idx: number } => typeof p.secondary === "number" && Number.isFinite(p.secondary));
  const secLine = validSec.map((p) => `${xFor(p.idx).toFixed(1)},${yFor(p.secondary).toFixed(1)}`).join(" ");

  return (
    <div className="space-y-1.5">
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-36 rounded-lg bg-[#090f1a] border border-[#1f2f47]" role="img" aria-label={primaryLabel}>
        {/* Subtle horizontal guides */}
        {[0, 0.5, 1].map((frac) => {
          const y = padT + plotH * (1 - frac);
          return (
            <g key={frac}>
              <line x1={padL} y1={y} x2={w - padR} y2={y} stroke="#1f2f47" strokeWidth="1" strokeDasharray={frac === 0 ? undefined : "3 3"} />
              <text x={padL - 6} y={y + 3} textAnchor="end" fontSize="9" fill="#64748b" fontFamily="monospace">
                {(maxY * frac).toFixed(1)}
              </text>
            </g>
          );
        })}
        {validSec.length >= 2 && (
          <polyline fill="none" stroke="#14b8a6" strokeWidth="1.8" strokeDasharray="4 3" points={secLine} />
        )}
        {validPrimary.length >= 2 && (
          <polyline fill="none" stroke="#22d3ee" strokeWidth="2.2" points={primaryLine} />
        )}
        {validPrimary.map((p) => {
          const cx = xFor(p.idx);
          const cy = yFor(p.value);
          return (
            <g key={`${p.label}-${p.idx}`}>
              <circle cx={cx} cy={cy} r="4" fill="#22d3ee" stroke="#090f1a" strokeWidth="1.5" />
              <text x={cx} y={Math.max(11, cy - 7)} textAnchor="middle" fontSize="8.5" fill="#e2e8f0" fontFamily="monospace">
                {p.value.toFixed(2)}
              </text>
              <text x={cx} y={h - 8} textAnchor="middle" fontSize="8.5" fill="#7c8ea6" fontFamily="monospace">
                {p.label}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="flex flex-wrap items-center gap-4 text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-0.5 bg-cyan-400 inline-block" />
          {primaryLabel}
        </span>
        {secondaryLabel && validSec.length > 0 && (
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-0.5 bg-teal-400 inline-block border-b border-dashed border-teal-400" />
            {secondaryLabel}
          </span>
        )}
      </div>
    </div>
  );
};

/** Compact proportional ring chart that explicitly renders empty state on zero/null total. */
export const ForensicDonutChart: React.FC<{
  data: ChartDatum[];
  centerLabel?: string;
  emptyMessage?: string;
}> = ({ data, centerLabel = "Total", emptyMessage = "No distribution data yet." }) => {
  const valid = data.filter((d): d is { label: string; value: number; color?: string } => typeof d.value === "number" && d.value > 0);
  const total = valid.reduce((acc, d) => acc + d.value, 0);
  if (!valid.length || total <= 0) {
    return <EmptyChartState message={emptyMessage} heightClass="h-28" />;
  }

  const r = 34;
  const c = 2 * Math.PI * r;
  let offset = 0;

  return (
    <div className="flex flex-wrap items-center gap-4">
      <svg width="96" height="96" viewBox="0 0 96 96" className="shrink-0" role="img" aria-label={centerLabel}>
        <circle cx="48" cy="48" r={r} fill="none" stroke="#1f2f47" strokeWidth="10" />
        {valid.map((item, idx) => {
          const seg = (item.value / total) * c;
          const dashArray = `${seg} ${c - seg}`;
          const curOffset = -offset;
          offset += seg;
          return (
            <circle
              key={item.label}
              cx="48"
              cy="48"
              r={r}
              fill="none"
              stroke={item.color || DEFAULT_PALETTE[idx % DEFAULT_PALETTE.length]}
              strokeWidth="10"
              strokeDasharray={dashArray}
              strokeDashoffset={curOffset}
              transform="rotate(-90 48 48)"
            />
          );
        })}
        <text x="48" y="46" textAnchor="middle" fontSize="15" fontWeight="700" fill="#e2e8f0" fontFamily="monospace">
          {total}
        </text>
        <text x="48" y="59" textAnchor="middle" fontSize="8.5" fill="#7c8ea6">
          {centerLabel}
        </text>
      </svg>
      <div className="flex-1 min-w-[120px] space-y-1.5 text-[11px]">
        {valid.map((item, idx) => (
          <div key={item.label} className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-slate-300 truncate">
              <span
                className="w-2 h-2 rounded-full shrink-0"
                style={{ backgroundColor: item.color || DEFAULT_PALETTE[idx % DEFAULT_PALETTE.length] }}
              />
              {item.label}
            </span>
            <span className="font-mono text-slate-200 shrink-0">
              {item.value} ({((item.value / total) * 100).toFixed(0)}%)
            </span>
          </div>
        ))}
      </div>
    </div>
  );
};
