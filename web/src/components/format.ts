import type { ColumnType } from '../types';

export const CHART_COLORS = [
  '#3b82f6',
  '#10b981',
  '#f59e0b',
  '#8b5cf6',
  '#ef4444',
  '#06b6d4',
  '#ec4899',
  '#6366f1',
  '#14b8a6',
  '#f97316',
];

export function formatNumber(val: number): string {
  if (!Number.isFinite(val)) return '—';
  const abs = Math.abs(val);
  if (abs >= 1_000_000) return `${(val / 1_000_000).toFixed(2)}M`;
  if (abs >= 10_000) return `${(val / 1_000).toFixed(1)}K`;
  if (Number.isInteger(val)) return val.toLocaleString();
  if (abs >= 100) return val.toLocaleString(undefined, { maximumFractionDigits: 1 });
  return val.toLocaleString(undefined, { maximumFractionDigits: 3 });
}

export function formatCell(val: unknown): string {
  if (val === null || val === undefined || val === '') return '';
  if (typeof val === 'boolean') return val ? 'true' : 'false';
  if (typeof val === 'number') return Number.isInteger(val) ? val.toLocaleString() : val.toLocaleString(undefined, { maximumFractionDigits: 4 });
  if (typeof val === 'object') return JSON.stringify(val);
  return String(val);
}

export function typeBadgeClass(type: ColumnType): string {
  switch (type) {
    case 'number':
      return 'badge badge-num';
    case 'string':
      return 'badge badge-str';
    case 'date':
      return 'badge badge-date';
    case 'boolean':
      return 'badge badge-bool';
    case 'json':
      return 'badge badge-json';
    default:
      return 'badge';
  }
}

export function truncateLabel(label: string, maxLen = 14): string {
  if (label.length <= maxLen) return label;
  return `${label.slice(0, maxLen - 1)}…`;
}
