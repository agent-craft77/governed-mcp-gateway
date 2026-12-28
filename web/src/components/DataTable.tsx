import type { ColumnProfile } from '../types';
import { formatCell, typeBadgeClass } from './format';

interface DataTableProps {
  columns: ColumnProfile[];
  rows: Array<Record<string, unknown>>;
  totalRows: number;
  filteredRows: number;
  offset: number;
  limit: number;
  sortBy: string;
  sortDir: 'asc' | 'desc';
  selectedIndex: number | null;
  onSort: (field: string) => void;
  onPageChange: (newOffset: number) => void;
  onSelectRow: (row: Record<string, unknown>, idx: number) => void;
}

export function DataTable({
  columns,
  rows,
  totalRows,
  filteredRows,
  offset,
  limit,
  sortBy,
  sortDir,
  selectedIndex,
  onSort,
  onPageChange,
  onSelectRow,
}: DataTableProps) {
  const start = filteredRows === 0 ? 0 : offset + 1;
  const end = Math.min(offset + rows.length, filteredRows);
  const canPrev = offset > 0;
  const canNext = offset + limit < filteredRows;

  return (
    <section className="card">
      <div className="card-header">
        <div className="card-title">
          <span>Records</span>
          <span className="badge">
            {filteredRows.toLocaleString()}
            {filteredRows !== totalRows ? ` / ${totalRows.toLocaleString()}` : ''} rows
          </span>
        </div>
        <span style={{ fontSize: 11.5, color: 'var(--text-tertiary)' }}>
          Click column header to sort · click a row to inspect JSON
        </span>
      </div>

      {rows.length === 0 ? (
        <div className="empty-state">No records match the current search or filters.</div>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                {columns.map((col) => {
                  const isSorted = sortBy === col.name;
                  return (
                    <th key={col.name} onClick={() => onSort(col.name)}>
                      <span className="th-inner">
                        <span>{col.name}</span>
                        <span className={typeBadgeClass(col.type)}>{col.type}</span>
                        {col.maskRule && (
                          <span className="badge badge-bool" title={`Masked: ${col.maskRule}`}>
                            {col.maskRule}
                          </span>
                        )}
                        {isSorted && <span>{sortDir === 'asc' ? '▲' : '▼'}</span>}
                      </span>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, idx) => (
                <tr
                  key={offset + idx}
                  className={selectedIndex === idx ? 'selected' : ''}
                  onClick={() => onSelectRow(row, idx)}
                >
                  {columns.map((col) => {
                    const val = row[col.name];
                    const isNull = val === null || val === undefined || val === '';
                    const isNum = typeof val === 'number';
                    return (
                      <td
                        key={col.name}
                        className={isNum ? 'cell-num' : isNull ? 'cell-null' : ''}
                        title={isNull ? 'null' : formatCell(val)}
                      >
                        {isNull ? (
                          'null'
                        ) : typeof val === 'boolean' ? (
                          <span className={val ? 'badge badge-str' : 'badge'}>
                            {String(val)}
                          </span>
                        ) : (
                          formatCell(val)
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="table-footer">
        <span>
          Showing <strong>{start}</strong>–<strong>{end}</strong> of{' '}
          <strong>{filteredRows.toLocaleString()}</strong>
        </span>
        <div style={{ display: 'flex', gap: 6 }}>
          <button
            type="button"
            className="btn btn-sm"
            disabled={!canPrev}
            onClick={() => onPageChange(Math.max(0, offset - limit))}
          >
            Previous
          </button>
          <button
            type="button"
            className="btn btn-sm"
            disabled={!canNext}
            onClick={() => onPageChange(offset + limit)}
          >
            Next
          </button>
        </div>
      </div>
    </section>
  );
}
