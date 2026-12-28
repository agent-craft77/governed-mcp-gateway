import type { AuditEventItem, GovernanceStatus } from '../types';

interface AuditPanelProps {
  status: GovernanceStatus | null;
  events: AuditEventItem[];
  onRefresh: () => void;
}

export function AuditPanel({ status, events, onRefresh }: AuditPanelProps) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <section className="card">
        <div className="card-header">
          <div className="card-title">
            <span>Active Policy &amp; Identity</span>
            {status && <span className="badge badge-info">v{status.policyVersion}</span>}
          </div>
          <button type="button" className="btn btn-sm" onClick={onRefresh}>
            Refresh
          </button>
        </div>
        <div className="card-body">
          {status ? (
            <div className="schema-grid">
              <div className="schema-card">
                <div className="schema-card-head">
                  <span>Principal</span>
                  <span className="badge">{status.authMode}</span>
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                  <div>Role: <strong>{status.principal.role}</strong></div>
                  <div>Tenant: <strong>{status.principal.tenantId}</strong></div>
                  <div>Demo switcher: {status.canSwitchDemoRole ? 'enabled (local)' : 'locked (JWT)'}</div>
                </div>
              </div>
              {status.roles.map((r) => (
                <div
                  key={r.id}
                  className="schema-card"
                  style={
                    r.id === status.principal.role
                      ? { borderColor: 'var(--accent)', background: 'var(--accent-soft)' }
                      : undefined
                  }
                >
                  <div className="schema-card-head">
                    <span>{r.id}</span>
                    <span className="badge">{r.tenantScope}</span>
                  </div>
                  <div style={{ fontSize: 11.5, color: 'var(--text-secondary)' }}>
                    <div>Purpose: {r.allowedPurposes.join(', ')}</div>
                    <div>Max rows: {r.maxRows}</div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-state">No governance status loaded.</div>
          )}
        </div>
      </section>

      <section className="card">
        <div className="card-header">
          <div className="card-title">
            <span>Audit Log (PII-free)</span>
            <span className="badge">{events.length} recent</span>
          </div>
          <span style={{ fontSize: 11.5, color: 'var(--text-tertiary)' }}>
            Structured metadata only · zero raw values logged
          </span>
        </div>
        {events.length === 0 ? (
          <div className="empty-state">No audit events recorded yet.</div>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Decision</th>
                  <th>Tool</th>
                  <th>Role / Tenant</th>
                  <th>Purpose</th>
                  <th>Dataset</th>
                  <th>Redacted</th>
                  <th>Rows</th>
                  <th>Latency</th>
                  <th>Trace ID</th>
                </tr>
              </thead>
              <tbody>
                {events.map((ev) => (
                  <tr key={ev.request_id}>
                    <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>
                      {ev.timestamp.slice(11, 23)}
                    </td>
                    <td>
                      <span
                        className={
                          ev.decision === 'ALLOW' ? 'badge badge-str' : 'badge'
                        }
                        style={
                          ev.decision === 'DENY'
                            ? { background: 'var(--bg-danger)', color: 'var(--text-danger)' }
                            : undefined
                        }
                      >
                        {ev.decision}
                      </span>
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{ev.tool_name}</td>
                    <td>
                      {ev.role} / {ev.tenant_id}
                    </td>
                    <td>{ev.purpose}</td>
                    <td>{ev.dataset_id ?? '—'}</td>
                    <td title={ev.redacted_fields.join(', ')}>
                      {ev.redacted_fields.length > 0 ? ev.redacted_fields.join(', ') : '—'}
                    </td>
                    <td className="cell-num">{ev.rows_returned}</td>
                    <td className="cell-num">{ev.latency_ms.toFixed(1)}ms</td>
                    <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>
                      {ev.trace_id.slice(0, 10)}…
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
