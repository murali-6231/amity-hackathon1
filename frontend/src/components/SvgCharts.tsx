import React from "react";
import { TOKENS } from "../tokens";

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

const DEFAULT_PALETTE = [
  TOKENS.accent,
  TOKENS.inkSecondary,
  TOKENS.confirmed,
  TOKENS.review,
  TOKENS.contradiction,
  TOKENS.borderControl,
];

const EmptyChartState: React.FC<{ message: string }> = ({ message }) => (
  <div className="rounded-control border border-border bg-canvas px-3 py-3 text-cw-13 text-ink-secondary">
    {message}
  </div>
);

export const ForensicBarChart: React.FC<{
  data: ChartDatum[];
  emptyMessage?: string;
  unit?: string;
  formatValue?: (v: number) => string;
}> = ({ data, emptyMessage = "No breakdown recorded yet.", unit = "", formatValue }) => {
  const valid = data.filter(
    (d): d is { label: string; value: number; color?: string } =>
      typeof d.value === "number" && Number.isFinite(d.value)
  );
  const total = valid.reduce((acc, d) => acc + Math.max(0, d.value), 0);
  if (!valid.length || total <= 0) {
    return <EmptyChartState message={emptyMessage} />;
  }
  const maxVal = Math.max(1, ...valid.map((d) => Math.max(0, d.value)));

  return (
    <div className="space-y-3" role="img" aria-label="Horizontal bar chart breakdown">
      {valid.map((item, idx) => {
        const safeVal = Math.max(0, item.value);
        const pct = Math.max(safeVal > 0 ? 2 : 0, (safeVal / maxVal) * 100);
        const barColor = item.color || DEFAULT_PALETTE[idx % DEFAULT_PALETTE.length];
        const formatted = formatValue ? formatValue(safeVal) : `${safeVal}${unit}`;
        return (
          <div key={item.label} className="space-y-1">
            <div className="flex items-center justify-between gap-2 text-cw-13">
              <span className="text-ink-secondary truncate" title={item.label}>
                {item.label}
              </span>
              <span className="text-ink font-medium tabular-nums shrink-0">{formatted}</span>
            </div>
            <svg
              viewBox="0 0 100 8"
              preserveAspectRatio="none"
              className="w-full h-2 rounded-sm bg-canvas border border-border overflow-hidden block"
              aria-hidden="true"
            >
              <rect x="0" y="0" width={pct} height="8" fill={barColor} />
            </svg>
          </div>
        );
      })}
    </div>
  );
};

export const ForensicLineChart: React.FC<{
  points: LineChartPoint[];
  emptyMessage?: string;
  primaryLabel?: string;
  secondaryLabel?: string;
  yMaxHint?: number;
}> = ({
  points,
  emptyMessage = "No trend data recorded yet.",
  primaryLabel = "Primary",
  secondaryLabel,
  yMaxHint = 1,
}) => {
  const validPrimary = points
    .map((p, idx) => ({ ...p, idx }))
    .filter(
      (p): p is { label: string; value: number; secondary?: number | null; idx: number } =>
        typeof p.value === "number" && Number.isFinite(p.value)
    );

  if (!validPrimary.length) {
    return <EmptyChartState message={emptyMessage} />;
  }

  const allNums = [
    ...validPrimary.map((p) => p.value),
    ...points.map((p) => (typeof p.secondary === "number" && Number.isFinite(p.secondary) ? p.secondary : 0)),
  ];
  const maxY = Math.max(yMaxHint, ...allNums, 0.5);
  const w = 440;
  const h = 140;
  const padL = 38;
  const padR = 16;
  const padT = 18;
  const padB = 26;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const xFor = (i: number) =>
    points.length === 1 ? padL + plotW / 2 : padL + (i / Math.max(1, points.length - 1)) * plotW;
  const yFor = (v: number) => padT + plotH - (Math.max(0, v) / maxY) * plotH;

  const primaryLine = validPrimary.map((p) => `${xFor(p.idx).toFixed(1)},${yFor(p.value).toFixed(1)}`).join(" ");
  const validSec = points
    .map((p, idx) => ({ ...p, idx }))
    .filter(
      (p): p is { label: string; value: number | null | undefined; secondary: number; idx: number } =>
        typeof p.secondary === "number" && Number.isFinite(p.secondary)
    );
  const secLine = validSec.map((p) => `${xFor(p.idx).toFixed(1)},${yFor(p.secondary).toFixed(1)}`).join(" ");

  return (
    <div className="space-y-2">
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="w-full h-36 rounded-control bg-canvas border border-border"
        role="img"
        aria-label={primaryLabel}
      >
        {[0, 0.5, 1].map((frac) => {
          const y = padT + plotH * (1 - frac);
          return (
            <g key={frac}>
              <line
                x1={padL}
                y1={y}
                x2={w - padR}
                y2={y}
                stroke={TOKENS.border}
                strokeWidth="1"
                strokeDasharray={frac === 0 ? undefined : "3 3"}
              />
              <text
                x={padL - 6}
                y={y + 3}
                textAnchor="end"
                fontSize="10"
                fill={TOKENS.inkSecondary}
                fontFamily={TOKENS.fontSans}
              >
                {(maxY * frac).toFixed(1)}
              </text>
            </g>
          );
        })}
        {validSec.length >= 2 && (
          <polyline
            fill="none"
            stroke={TOKENS.inkSecondary}
            strokeWidth="1.6"
            strokeDasharray="4 3"
            points={secLine}
          />
        )}
        {validPrimary.length >= 2 && (
          <polyline fill="none" stroke={TOKENS.accent} strokeWidth="2" points={primaryLine} />
        )}
        {validPrimary.map((p) => {
          const cx = xFor(p.idx);
          const cy = yFor(p.value);
          return (
            <g key={`${p.label}-${p.idx}`}>
              <circle cx={cx} cy={cy} r="3.5" fill={TOKENS.accent} stroke={TOKENS.surface} strokeWidth="1.5" />
              <text
                x={cx}
                y={Math.max(11, cy - 7)}
                textAnchor="middle"
                fontSize="10"
                fill={TOKENS.ink}
                fontFamily={TOKENS.fontSans}
              >
                {p.value.toFixed(2)}
              </text>
              <text
                x={cx}
                y={h - 8}
                textAnchor="middle"
                fontSize="10"
                fill={TOKENS.inkSecondary}
                fontFamily={TOKENS.fontSans}
              >
                {p.label}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="flex flex-wrap items-center gap-4 text-cw-13 text-ink-secondary">
        <span className="inline-flex items-center gap-2">
          <span className="w-3 h-0.5 bg-accent inline-block" aria-hidden="true" />
          {primaryLabel}
        </span>
        {secondaryLabel && validSec.length > 0 && (
          <span className="inline-flex items-center gap-2">
            <span className="w-3 h-0 border-t-2 border-dashed border-ink-secondary inline-block" aria-hidden="true" />
            {secondaryLabel}
          </span>
        )}
      </div>
    </div>
  );
};

export const ForensicDonutChart: React.FC<{
  data: ChartDatum[];
  centerLabel?: string;
  emptyMessage?: string;
}> = ({ data, centerLabel = "Total", emptyMessage = "No distribution data yet." }) => {
  const valid = data.filter(
    (d): d is { label: string; value: number; color?: string } => typeof d.value === "number" && d.value > 0
  );
  const total = valid.reduce((acc, d) => acc + d.value, 0);
  if (!valid.length || total <= 0) {
    return <EmptyChartState message={emptyMessage} />;
  }

  const r = 34;
  const c = 2 * Math.PI * r;
  let offset = 0;

  return (
    <div className="flex flex-wrap items-center gap-4">
      <svg width="96" height="96" viewBox="0 0 96 96" className="shrink-0" role="img" aria-label={centerLabel}>
        <circle cx="48" cy="48" r={r} fill="none" stroke={TOKENS.surfaceAlt} strokeWidth="10" />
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
        <text
          x="48"
          y="46"
          textAnchor="middle"
          fontSize="15"
          fontWeight="600"
          fill={TOKENS.ink}
          fontFamily={TOKENS.fontSans}
        >
          {total}
        </text>
        <text
          x="48"
          y="60"
          textAnchor="middle"
          fontSize="10"
          fill={TOKENS.inkSecondary}
          fontFamily={TOKENS.fontSans}
        >
          {centerLabel}
        </text>
      </svg>
      <div className="flex-1 min-w-[120px] space-y-1.5 text-cw-13">
        {valid.map((item, idx) => (
          <div key={item.label} className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-2 text-ink-secondary truncate">
              <svg width="10" height="10" viewBox="0 0 10 10" className="shrink-0" aria-hidden="true">
                <rect
                  width="10"
                  height="10"
                  rx="2"
                  fill={item.color || DEFAULT_PALETTE[idx % DEFAULT_PALETTE.length]}
                />
              </svg>
              {item.label}
            </span>
            <span className="text-ink font-medium tabular-nums shrink-0">
              {item.value} ({((item.value / total) * 100).toFixed(0)}%)
            </span>
          </div>
        ))}
      </div>
    </div>
  );
};
