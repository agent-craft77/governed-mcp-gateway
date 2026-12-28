import { useState } from 'react';
import type {
  AggMetric,
  AggregateResult,
  ChartPoint,
  ChartType,
  ColumnProfile,
} from '../types';
import { CHART_COLORS, formatNumber, truncateLabel } from './format';

interface ChartPanelProps {
  columns: ColumnProfile[];
  chart: AggregateResult | null;
  chartType: ChartType;
  groupBy: string;
  metric: AggMetric;
  valueField: string;
  loading: boolean;
  onChangeChartType: (t: ChartType) => void;
  onChangeGroupBy: (field: string) => void;
  onChangeMetric: (m: AggMetric) => void;
  onChangeValueField: (field: string) => void;
}

interface TooltipState {
  x: number;
  y: number;
  point: ChartPoint;
  metricLabel: string;
}

export function ChartPanel({
  columns,
  chart,
  chartType,
  groupBy,
  metric,
  valueField,
  loading,
  onChangeChartType,
  onChangeGroupBy,
  onChangeMetric,
  onChangeValueField,
}: ChartPanelProps) {
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);
  const numericColumns = columns.filter((c) => c.type === 'number');
  const points = chart?.points ?? [];
  const maxVal = points.reduce((m, p) => Math.max(m, Math.abs(p.value)), 0) || 1;
  const sumVal = points.reduce((s, p) => s + Math.max(0, p.value), 0) || 1;

  const metricLabel =
    metric === 'count' ? 'Count' : `${metric.toUpperCase()}(${valueField || '?'})`;

  const handleEnter = (e: React.MouseEvent, point: ChartPoint) => {
    setTooltip({ x: e.clientX, y: e.clientY, point, metricLabel });
  };
  const handleMove = (e: React.MouseEvent) => {
    setTooltip((prev) => (prev ? { ...prev, x: e.clientX, y: e.clientY } : null));
  };
  const handleLeave = () => setTooltip(null);

  return (
    <section className="card">
      <div className="card-header">
        <div className="card-title">
          <span>Visualization</span>
          {chart && (
            <span className="badge">
              {chart.totalGroups} {chart.totalGroups === 1 ? 'group' : 'groups'}
              {chart.totalGroups > points.length ? ` (top ${points.length})` : ''}
            </span>
          )}
          {loading && <span className="badge badge-info">updating…</span>}
        </div>
        <div className="chart-controls">
          <div className="segmented" role="tablist" aria-label="Chart type">
            {(
              [
                ['bar', 'Bar'],
                ['hbar', 'H-Bar'],
                ['line', 'Line'],
                ['donut', 'Donut'],
              ] as Array<[ChartType, string]>
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={chartType === id ? 'active' : ''}
                onClick={() => onChangeChartType(id)}
              >
                {label}
              </button>
            ))}
          </div>

          <select
            className="select"
            aria-label="Group by column"
            value={groupBy}
            onChange={(e) => onChangeGroupBy(e.target.value)}
          >
            {columns.map((c) => (
              <option key={c.name} value={c.name}>
                Group: {c.name}
              </option>
            ))}
          </select>

          <select
            className="select"
            aria-label="Metric"
            value={metric}
            onChange={(e) => onChangeMetric(e.target.value as AggMetric)}
          >
            <option value="count">Count rows</option>
            <option value="sum" disabled={numericColumns.length === 0}>
              Sum
            </option>
            <option value="avg" disabled={numericColumns.length === 0}>
              Average
            </option>
            <option value="min" disabled={numericColumns.length === 0}>
              Min
            </option>
            <option value="max" disabled={numericColumns.length === 0}>
              Max
            </option>
          </select>

          {metric !== 'count' && numericColumns.length > 0 && (
            <select
              className="select"
              aria-label="Value field"
              value={valueField}
              onChange={(e) => onChangeValueField(e.target.value)}
            >
              {numericColumns.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.name}
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      <div className="card-body">
        {points.length === 0 ? (
          <div className="empty-state">No data points match the current filters.</div>
        ) : chartType === 'bar' ? (
          <BarChart
            points={points}
            maxVal={maxVal}
            onEnter={handleEnter}
            onMove={handleMove}
            onLeave={handleLeave}
          />
        ) : chartType === 'hbar' ? (
          <HorizontalBarChart
            points={points}
            maxVal={maxVal}
            onEnter={handleEnter}
            onMove={handleMove}
            onLeave={handleLeave}
          />
        ) : chartType === 'line' ? (
          <LineChart
            points={points}
            maxVal={maxVal}
            onEnter={handleEnter}
            onMove={handleMove}
            onLeave={handleLeave}
          />
        ) : (
          <DonutChart
            points={points}
            sumVal={sumVal}
            onEnter={handleEnter}
            onMove={handleMove}
            onLeave={handleLeave}
          />
        )}
      </div>

      {tooltip && (
        <div
          className="chart-tooltip"
          style={{
            left: Math.min(tooltip.x + 14, window.innerWidth - 200),
            top: Math.max(8, tooltip.y - 46),
          }}
        >
          <div style={{ fontWeight: 650 }}>{tooltip.point.label}</div>
          <div>
            {tooltip.metricLabel}: <strong>{formatNumber(tooltip.point.value)}</strong>
          </div>
          <div style={{ opacity: 0.78 }}>{tooltip.point.count} rows</div>
        </div>
      )}
    </section>
  );
}

interface SubChartProps {
  points: ChartPoint[];
  maxVal: number;
  onEnter: (e: React.MouseEvent, p: ChartPoint) => void;
  onMove: (e: React.MouseEvent) => void;
  onLeave: () => void;
}

function BarChart({ points, maxVal, onEnter, onMove, onLeave }: SubChartProps) {
  const width = 760;
  const height = 250;
  const pad = { top: 16, right: 16, bottom: 52, left: 56 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const slot = plotW / Math.max(points.length, 1);
  const barW = Math.max(10, Math.min(54, slot * 0.64));
  const ticks = [0, 0.25, 0.5, 0.75, 1];

  return (
    <div className="chart-wrap">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', maxHeight: 280, display: 'block' }}
        role="img"
        aria-label="Bar chart"
      >
        {ticks.map((t) => {
          const y = pad.top + plotH * (1 - t);
          return (
            <g key={t}>
              <line
                x1={pad.left}
                x2={width - pad.right}
                y1={y}
                y2={y}
                stroke="var(--border-secondary)"
                strokeWidth="1"
              />
              <text
                x={pad.left - 8}
                y={y + 4}
                textAnchor="end"
                fontSize="10.5"
                fill="var(--text-tertiary)"
              >
                {formatNumber(maxVal * t)}
              </text>
            </g>
          );
        })}

        {points.map((p, i) => {
          const barH = Math.max(2, (Math.max(0, p.value) / maxVal) * plotH);
          const x = pad.left + i * slot + (slot - barW) / 2;
          const y = pad.top + plotH - barH;
          const color = CHART_COLORS[i % CHART_COLORS.length];
          return (
            <g
              key={p.label}
              onMouseEnter={(e) => onEnter(e, p)}
              onMouseMove={onMove}
              onMouseLeave={onLeave}
              style={{ cursor: 'pointer' }}
            >
              <rect
                x={x}
                y={y}
                width={barW}
                height={barH}
                rx={4}
                fill={color}
                opacity={0.9}
              />
              <text
                x={x + barW / 2}
                y={height - pad.bottom + 16}
                textAnchor="middle"
                fontSize="10.5"
                fill="var(--text-secondary)"
              >
                {truncateLabel(p.label, points.length > 8 ? 9 : 13)}
              </text>
              {points.length <= 10 && (
                <text
                  x={x + barW / 2}
                  y={Math.max(pad.top + 10, y - 5)}
                  textAnchor="middle"
                  fontSize="10"
                  fontWeight="600"
                  fill="var(--text-secondary)"
                >
                  {formatNumber(p.value)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function HorizontalBarChart({ points, maxVal, onEnter, onMove, onLeave }: SubChartProps) {
  const rowH = 28;
  const width = 760;
  const labelW = 150;
  const valW = 68;
  const barArea = width - labelW - valW - 16;
  const height = Math.max(120, points.length * rowH + 20);

  return (
    <div className="chart-wrap">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label="Horizontal bar chart"
      >
        {points.map((p, i) => {
          const y = 10 + i * rowH;
          const w = Math.max(3, (Math.max(0, p.value) / maxVal) * barArea);
          const color = CHART_COLORS[i % CHART_COLORS.length];
          return (
            <g
              key={p.label}
              onMouseEnter={(e) => onEnter(e, p)}
              onMouseMove={onMove}
              onMouseLeave={onLeave}
              style={{ cursor: 'pointer' }}
            >
              <text
                x={labelW - 10}
                y={y + 17}
                textAnchor="end"
                fontSize="11"
                fill="var(--text-primary)"
              >
                {truncateLabel(p.label, 20)}
              </text>
              <rect
                x={labelW}
                y={y + 4}
                width={barArea}
                height={18}
                rx={4}
                fill="var(--bg-secondary)"
              />
              <rect
                x={labelW}
                y={y + 4}
                width={w}
                height={18}
                rx={4}
                fill={color}
                opacity={0.92}
              />
              <text
                x={labelW + barArea + 8}
                y={y + 17}
                fontSize="11"
                fontWeight="600"
                fill="var(--text-secondary)"
              >
                {formatNumber(p.value)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function LineChart({ points, maxVal, onEnter, onMove, onLeave }: SubChartProps) {
  const width = 760;
  const height = 250;
  const pad = { top: 20, right: 24, bottom: 50, left: 56 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const ticks = [0, 0.25, 0.5, 0.75, 1];

  const coords = points.map((p, i) => {
    const x =
      points.length === 1
        ? pad.left + plotW / 2
        : pad.left + (i / (points.length - 1)) * plotW;
    const y = pad.top + plotH * (1 - Math.max(0, p.value) / maxVal);
    return { x, y, point: p };
  });

  const linePath = coords
    .map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(' ');
  const areaPath =
    coords.length > 0
      ? `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${(pad.top + plotH).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(pad.top + plotH).toFixed(1)} Z`
      : '';

  return (
    <div className="chart-wrap">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', maxHeight: 280, display: 'block' }}
        role="img"
        aria-label="Line chart"
      >
        <defs>
          <linearGradient id="deAreaFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#3b82f6" stopOpacity="0.28" />
            <stop offset="100%" stopColor="#3b82f6" stopOpacity="0.02" />
          </linearGradient>
        </defs>

        {ticks.map((t) => {
          const y = pad.top + plotH * (1 - t);
          return (
            <g key={t}>
              <line
                x1={pad.left}
                x2={width - pad.right}
                y1={y}
                y2={y}
                stroke="var(--border-secondary)"
                strokeWidth="1"
              />
              <text
                x={pad.left - 8}
                y={y + 4}
                textAnchor="end"
                fontSize="10.5"
                fill="var(--text-tertiary)"
              >
                {formatNumber(maxVal * t)}
              </text>
            </g>
          );
        })}

        {areaPath && <path d={areaPath} fill="url(#deAreaFill)" />}
        {linePath && (
          <path
            d={linePath}
            fill="none"
            stroke="#3b82f6"
            strokeWidth="2.5"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        )}

        {coords.map((c) => (
          <g
            key={c.point.label}
            onMouseEnter={(e) => onEnter(e, c.point)}
            onMouseMove={onMove}
            onMouseLeave={onLeave}
            style={{ cursor: 'pointer' }}
          >
            <circle cx={c.x} cy={c.y} r={10} fill="transparent" />
            <circle
              cx={c.x}
              cy={c.y}
              r={4.2}
              fill="var(--bg-primary)"
              stroke="#3b82f6"
              strokeWidth="2.4"
            />
            <text
              x={c.x}
              y={height - pad.bottom + 18}
              textAnchor="middle"
              fontSize="10.5"
              fill="var(--text-secondary)"
            >
              {truncateLabel(c.point.label, coords.length > 8 ? 10 : 12)}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

function DonutChart({
  points,
  sumVal,
  onEnter,
  onMove,
  onLeave,
}: Omit<SubChartProps, 'maxVal'> & { sumVal: number }) {
  const size = 210;
  const cx = size / 2;
  const cy = size / 2;
  const radius = 78;
  const circumference = 2 * Math.PI * radius;

  let cumulative = 0;
  const slices = points.map((p, i) => {
    const val = Math.max(0, p.value);
    const frac = val / sumVal;
    const dash = frac * circumference;
    const offset = -cumulative * circumference;
    cumulative += frac;
    return {
      point: p,
      color: CHART_COLORS[i % CHART_COLORS.length],
      dash,
      offset,
      pct: frac * 100,
    };
  });

  return (
    <div className="donut-layout">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label="Donut chart">
        <g transform={`rotate(-90 ${cx} ${cy})`}>
          <circle
            cx={cx}
            cy={cy}
            r={radius}
            fill="none"
            stroke="var(--bg-tertiary)"
            strokeWidth={28}
          />
          {slices.map((s) => (
            <circle
              key={s.point.label}
              cx={cx}
              cy={cy}
              r={radius}
              fill="none"
              stroke={s.color}
              strokeWidth={28}
              strokeDasharray={`${s.dash} ${circumference}`}
              strokeDashoffset={s.offset}
              style={{ cursor: 'pointer', transition: 'opacity 120ms ease' }}
              onMouseEnter={(e) => onEnter(e, s.point)}
              onMouseMove={onMove}
              onMouseLeave={onLeave}
            />
          ))}
        </g>
        <text
          x={cx}
          y={cy - 4}
          textAnchor="middle"
          fontSize="11"
          fill="var(--text-tertiary)"
        >
          Total
        </text>
        <text
          x={cx}
          y={cy + 15}
          textAnchor="middle"
          fontSize="16"
          fontWeight="700"
          fill="var(--text-primary)"
        >
          {formatNumber(sumVal)}
        </text>
      </svg>

      <div className="donut-legend">
        {slices.map((s) => (
          <div
            key={s.point.label}
            className="legend-item"
            onMouseEnter={(e) => onEnter(e, s.point)}
            onMouseMove={onMove}
            onMouseLeave={onLeave}
            style={{ cursor: 'pointer' }}
          >
            <span className="legend-label">
              <span className="legend-dot" style={{ background: s.color }} />
              <span>{truncateLabel(s.point.label, 22)}</span>
            </span>
            <span style={{ color: 'var(--text-secondary)', fontVariantNumeric: 'tabular-nums' }}>
              {s.pct.toFixed(1)}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
