import { useState } from 'react';
import type { ColumnProfile } from '../types';
import { formatNumber, typeBadgeClass } from './format';

interface JsonInspectorProps {
  columns: ColumnProfile[];
  rows: Array<Record<string, unknown>>;
}

export function JsonInspector({ columns, rows }: JsonInspectorProps) {
  const [copied, setCopied] = useState(false);
  const text = JSON.stringify(rows, null, 2);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard may be restricted in sandboxed iframe; ignore gracefully.
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <section className="card">
        <div className="card-header">
          <div className="card-title">
            <span>Schema Profile</span>
            <span className="badge">{columns.length} fields</span>
          </div>
        </div>
        <div className="card-body">
          <div className="schema-grid">
            {columns.map((c) => (
              <div key={c.name} className="schema-card">
                <div className="schema-card-head">
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {c.name}
                  </span>
                  <span className={typeBadgeClass(c.type)}>{c.type}</span>
                </div>
                <div className="schema-stats">
                  <span>Unique: {c.uniqueCount}</span>
                  <span>Nulls: {c.nullCount}</span>
                  {c.min !== undefined && <span>Min: {formatNumber(c.min)}</span>}
                  {c.max !== undefined && <span>Max: {formatNumber(c.max)}</span>}
                  {c.mean !== undefined && <span>Avg: {formatNumber(c.mean)}</span>}
                  {c.sum !== undefined && <span>Sum: {formatNumber(c.sum)}</span>}
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="card">
        <div className="card-header">
          <div className="card-title">
            <span>Raw JSON</span>
            <span className="badge">{rows.length} rows on current page</span>
          </div>
          <button type="button" className="btn btn-sm" onClick={handleCopy}>
            {copied ? 'Copied!' : 'Copy JSON'}
          </button>
        </div>
        <div className="card-body">
          <pre className="json-pre">{text}</pre>
        </div>
      </section>
    </div>
  );
}
