import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useApp, useHostStyles } from '@modelcontextprotocol/ext-apps/react';
import {
  createHttpAdapter,
  isStandaloneMode,
  loadStoredToken,
  saveStoredToken,
  type McpClientAdapter,
} from './transport';
import { AuditPanel } from './components/AuditPanel';
import { ChartPanel } from './components/ChartPanel';
import { DataTable } from './components/DataTable';
import { ImportModal } from './components/ImportModal';
import { JsonInspector } from './components/JsonInspector';
import { formatNumber } from './components/format';
import type {
  AggMetric,
  AggregateResult,
  ChartType,
  DatasetMeta,
  DatasetView,
  ExplorerPayload,
  FilterOp,
  FilterRule,
  GovernanceStatus,
} from './types';

const PAGE_SIZE = 50;

const FILTER_OPS: Array<{ value: FilterOp; label: string }> = [
  { value: 'contains', label: 'contains' },
  { value: 'eq', label: '=' },
  { value: 'neq', label: '!=' },
  { value: 'gt', label: '>' },
  { value: 'gte', label: '>=' },
  { value: 'lt', label: '<' },
  { value: 'lte', label: '<=' },
  { value: 'is_null', label: 'is null' },
  { value: 'not_null', label: 'not null' },
];

type TabMode = 'explore' | 'json' | 'audit';

function parseStructured<T>(result: unknown): T | null {
  if (!result || typeof result !== 'object') return null;
  const r = result as { structuredContent?: T; structured_content?: T; isError?: boolean };
  if (r.isError) return null;
  return (r.structuredContent ?? r.structured_content ?? null) as T | null;
}

function extractError(result: unknown): string | null {
  if (!result || typeof result !== 'object') return null;
  const r = result as { isError?: boolean; content?: Array<{ text?: string }> };
  if (!r.isError) return null;
  return r.content?.[0]?.text || 'Tool call failed.';
}

interface DataExplorerProps {
  adapter: McpClientAdapter | null;
  isConnected: boolean;
  connectError: Error | null;
  canUpdateContext?: boolean;
  onAttachContext?: (summary: string, datasetName: string) => Promise<void>;
  registerHandlers?: (handlers: {
    onToolInput: () => void;
    onToolResult: (result: unknown) => void;
    onToolCancelled: () => void;
  }) => void;
  standaloneBar?: React.ReactNode;
}

export default function App() {
  if (isStandaloneMode()) {
    return <StandaloneApp />;
  }
  return <EmbeddedApp />;
}

function StandaloneApp() {
  const [tokenInput, setTokenInput] = useState<string>(() => loadStoredToken());
  const [activeToken, setActiveToken] = useState<string>(() => loadStoredToken());

  const adapter = useMemo(
    () => (activeToken ? createHttpAdapter(activeToken) : null),
    [activeToken],
  );

  const handleConnect = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = tokenInput.trim();
    saveStoredToken(trimmed);
    setActiveToken(trimmed);
  };

  const handleDisconnect = () => {
    saveStoredToken('');
    setTokenInput('');
    setActiveToken('');
  };

  const standaloneBar = (
    <form
      onSubmit={handleConnect}
      className="gov-strip"
      style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 1, minWidth: 240 }}>
        <span className="badge badge-info">BROWSER MODE</span>
        <input
          type="password"
          className="input"
          style={{ flex: 1, minWidth: 180, fontFamily: 'var(--font-mono)', fontSize: 12 }}
          placeholder="Paste Bearer JWT for POST /mcp/"
          aria-label="Bearer JWT"
          value={tokenInput}
          onChange={(e) => setTokenInput(e.target.value)}
        />
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        <button type="submit" className="btn btn-primary btn-sm" disabled={!tokenInput.trim()}>
          {activeToken ? 'Reconnect' : 'Connect'}
        </button>
        {activeToken && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={handleDisconnect}>
            Disconnect
          </button>
        )}
      </div>
    </form>
  );

  return (
    <DataExplorer
      key={activeToken || 'disconnected'}
      adapter={adapter}
      isConnected={Boolean(adapter)}
      connectError={null}
      standaloneBar={standaloneBar}
    />
  );
}

function EmbeddedApp() {
  const handlersRef = useRef<{
    onToolInput: () => void;
    onToolResult: (result: unknown) => void;
    onToolCancelled: () => void;
  }>({
    onToolInput: () => {},
    onToolResult: () => {},
    onToolCancelled: () => {},
  });

  const { app, isConnected, error: connectError } = useApp({
    appInfo: { name: 'Data Explorer', version: '0.1.0' },
    capabilities: {},
    onAppCreated: (createdApp) => {
      // Register handlers BEFORE connecting so no initial tool result is missed.
      createdApp.ontoolinput = () => handlersRef.current.onToolInput();
      createdApp.ontoolresult = (result) => handlersRef.current.onToolResult(result);
      createdApp.ontoolcancelled = () => handlersRef.current.onToolCancelled();
    },
  });

  useHostStyles(app, app?.getHostContext());

  const adapter = useMemo<McpClientAdapter | null>(
    () =>
      app
        ? {
            mode: 'embedded',
            callServerTool: (req) => app.callServerTool(req),
          }
        : null,
    [app],
  );

  const hostCaps = app?.getHostCapabilities();
  const canUpdateContext = Boolean(hostCaps?.updateModelContext);

  const onAttachContext = useCallback(
    async (summary: string, datasetName: string) => {
      if (!app) return;
      await app.updateModelContext({
        content: [
          {
            type: 'text',
            text: summary,
            _meta: { 'com.google.antigravity/ui': { label: `Data: ${datasetName}` } },
          } as unknown as { type: 'text'; text: string },
        ],
      });
    },
    [app],
  );

  const registerHandlers = useCallback(
    (handlers: {
      onToolInput: () => void;
      onToolResult: (result: unknown) => void;
      onToolCancelled: () => void;
    }) => {
      handlersRef.current = handlers;
    },
    [],
  );

  return (
    <DataExplorer
      adapter={adapter}
      isConnected={isConnected}
      connectError={connectError ?? null}
      canUpdateContext={canUpdateContext}
      onAttachContext={onAttachContext}
      registerHandlers={registerHandlers}
    />
  );
}

function DataExplorer({
  adapter,
  isConnected,
  connectError,
  canUpdateContext = false,
  onAttachContext,
  registerHandlers,
  standaloneBar,
}: DataExplorerProps) {
  const [datasets, setDatasets] = useState<DatasetMeta[]>([]);
  const [activeId, setActiveId] = useState<string>('');
  const [view, setView] = useState<DatasetView | null>(null);
  const [govStatus, setGovStatus] = useState<GovernanceStatus | null>(null);
  const [chart, setChart] = useState<AggregateResult | null>(null);

  const [tab, setTab] = useState<TabMode>('explore');
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [filters, setFilters] = useState<FilterRule[]>([]);
  const [sortBy, setSortBy] = useState('');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');
  const [offset, setOffset] = useState(0);

  const [chartType, setChartType] = useState<ChartType>('bar');
  const [groupBy, setGroupBy] = useState('');
  const [metric, setMetric] = useState<AggMetric>('count');
  const [valueField, setValueField] = useState('');

  const [loading, setLoading] = useState(false);
  const [chartLoading, setChartLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showImport, setShowImport] = useState(false);
  const [selectedRow, setSelectedRow] = useState<{
    idx: number;
    row: Record<string, unknown>;
  } | null>(null);

  const hydratedRef = useRef(false);
  const skipNextQueryRef = useRef(false);
  const skipNextAggRef = useRef(false);

  const applyViewPayload = useCallback((payload: ExplorerPayload) => {
    hydratedRef.current = true;
    skipNextQueryRef.current = true;
    skipNextAggRef.current = true;

    setDatasets(payload.datasets);
    setActiveId(payload.activeDatasetId);
    setView(payload.view);
    if (payload.governanceStatus) {
      setGovStatus(payload.governanceStatus);
    }
    setSearch(payload.initialQuery ?? '');
    setDebouncedSearch(payload.initialQuery ?? '');
    setFilters([]);
    setSortBy('');
    setSortDir('asc');
    setOffset(0);
    setSelectedRow(null);

    const defaults = payload.view.chartDefaults;
    if (defaults) {
      setGroupBy(defaults.groupBy);
      setMetric(defaults.metric);
      setValueField(defaults.valueField);
      setChartType(defaults.chartType);
    }
    setChart(payload.view.initialChart ?? null);
    setError(null);
  }, []);

  useEffect(() => {
    if (!registerHandlers) return;
    registerHandlers({
      onToolInput: () => setError(null),
      onToolResult: (result) => {
        const err = extractError(result);
        if (err) {
          setError(err);
          return;
        }
        const payload = parseStructured<ExplorerPayload>(result);
        if (payload?.view) {
          applyViewPayload(payload);
        }
      },
      onToolCancelled: () => {
        setLoading(false);
        setChartLoading(false);
      },
    });
  }, [registerHandlers, applyViewPayload]);

  // Fallback: if connected and no initial tool result arrived, load catalog.
  useEffect(() => {
    if (!adapter || !isConnected || hydratedRef.current) return;
    const delayMs = adapter.mode === 'standalone' ? 0 : 350;
    const timer = window.setTimeout(async () => {
      if (hydratedRef.current) return;
      try {
        setLoading(true);
        const listRes = await adapter.callServerTool({
          name: 'app_list_datasets',
          arguments: {},
        });
        const listErr = extractError(listRes);
        if (listErr) {
          setError(listErr);
          return;
        }
        const listData = parseStructured<{ datasets: DatasetMeta[] }>(listRes);
        if (listData?.datasets?.length) {
          const firstId = listData.datasets[0].id;
          const viewRes = await adapter.callServerTool({
            name: 'app_get_dataset',
            arguments: { dataset_id: firstId, limit: PAGE_SIZE, include_defaults: true },
          });
          const viewData = parseStructured<DatasetView>(viewRes);
          if (viewData) {
            applyViewPayload({
              datasets: listData.datasets,
              activeDatasetId: firstId,
              view: viewData,
            });
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
      }
    }, delayMs);
    return () => window.clearTimeout(timer);
  }, [adapter, isConnected, applyViewPayload]);

  // Debounce search box.
  useEffect(() => {
    const id = window.setTimeout(() => {
      setDebouncedSearch(search);
      setOffset(0);
    }, 220);
    return () => window.clearTimeout(id);
  }, [search]);

  const serializeFilters = useCallback(
    () =>
      JSON.stringify(
        filters
          .filter(
            (f) =>
              f.field &&
              f.op &&
              (f.op === 'is_null' || f.op === 'not_null' || f.value.trim() !== ''),
          )
          .map(({ field, op, value }) => ({ field, op, value })),
      ),
    [filters],
  );

  // Re-query table rows when search/filters/sort/page change.
  useEffect(() => {
    if (!adapter || !isConnected || !activeId) return;
    if (skipNextQueryRef.current) {
      skipNextQueryRef.current = false;
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        setLoading(true);
        const res = await adapter.callServerTool({
          name: 'app_get_dataset',
          arguments: {
            dataset_id: activeId,
            offset,
            limit: PAGE_SIZE,
            search: debouncedSearch,
            filters_json: serializeFilters(),
            sort_by: sortBy,
            sort_dir: sortDir,
            include_defaults: false,
          },
        });
        if (cancelled) return;
        const err = extractError(res);
        if (err) {
          setError(err);
          return;
        }
        const nextView = parseStructured<DatasetView>(res);
        if (nextView) {
          setView(nextView);
          setSelectedRow(null);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [adapter, isConnected, activeId, offset, debouncedSearch, sortBy, sortDir, serializeFilters]);

  // Re-aggregate chart when chart controls or filters change.
  useEffect(() => {
    if (!adapter || !isConnected || !activeId || !groupBy) return;
    if (skipNextAggRef.current) {
      skipNextAggRef.current = false;
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        setChartLoading(true);
        const res = await adapter.callServerTool({
          name: 'app_aggregate',
          arguments: {
            dataset_id: activeId,
            group_by: groupBy,
            metric,
            value_field: metric === 'count' ? '' : valueField,
            search: debouncedSearch,
            filters_json: serializeFilters(),
            top_n: 12,
          },
        });
        if (cancelled) return;
        const agg = parseStructured<AggregateResult>(res);
        if (agg) setChart(agg);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setChartLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [adapter, isConnected, activeId, groupBy, metric, valueField, debouncedSearch, serializeFilters]);

  const selectDataset = async (id: string) => {
    if (!adapter || id === activeId) return;
    try {
      setLoading(true);
      const res = await adapter.callServerTool({
        name: 'app_get_dataset',
        arguments: {
          dataset_id: id,
          offset: 0,
          limit: PAGE_SIZE,
          include_defaults: true,
        },
      });
      const err = extractError(res);
      if (err) throw new Error(err);
      const nextView = parseStructured<DatasetView>(res);
      if (nextView) {
        applyViewPayload({
          datasets,
          activeDatasetId: id,
          view: nextView,
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleImportText = async (name: string, text: string, ext: string) => {
    if (!adapter) throw new Error('Not connected to MCP server.');
    const res = await adapter.callServerTool({
      name: 'app_import_json',
      arguments: { name, json_text: text, ext },
    });
    const err = extractError(res);
    if (err) throw new Error(err);
    const data = parseStructured<{ dataset: DatasetMeta; datasets: DatasetMeta[]; view: DatasetView }>(res);
    if (data) {
      applyViewPayload({
        datasets: data.datasets,
        activeDatasetId: data.dataset.id,
        view: data.view,
      });
    }
  };

  const handleImportPath = async (filePath: string, name: string) => {
    if (!adapter) throw new Error('Not connected to MCP server.');
    const res = await adapter.callServerTool({
      name: 'app_load_path',
      arguments: { file_path: filePath, name },
    });
    const err = extractError(res);
    if (err) throw new Error(err);
    const data = parseStructured<{ dataset: DatasetMeta; datasets: DatasetMeta[]; view: DatasetView }>(res);
    if (data) {
      applyViewPayload({
        datasets: data.datasets,
        activeDatasetId: data.dataset.id,
        view: data.view,
      });
    }
  };

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    if (!adapter) return;
    try {
      const res = await adapter.callServerTool({
        name: 'app_delete_dataset',
        arguments: { dataset_id: id },
      });
      const err = extractError(res);
      if (err) throw new Error(err);
      const data = parseStructured<{ datasets: DatasetMeta[]; nextDatasetId: string }>(res);
      if (data) {
        setDatasets(data.datasets);
        if (id === activeId && data.nextDatasetId) {
          const viewRes = await adapter.callServerTool({
            name: 'app_get_dataset',
            arguments: {
              dataset_id: data.nextDatasetId,
              offset: 0,
              limit: PAGE_SIZE,
              include_defaults: true,
            },
          });
          const nextView = parseStructured<DatasetView>(viewRes);
          if (nextView) {
            applyViewPayload({
              datasets: data.datasets,
              activeDatasetId: data.nextDatasetId,
              view: nextView,
            });
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleSort = (field: string) => {
    if (sortBy === field) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(field);
      setSortDir('asc');
    }
    setOffset(0);
  };

  const addFilter = () => {
    if (!view?.columns.length) return;
    setFilters((prev) => [
      ...prev,
      {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        field: view.columns[0].name,
        op: 'contains',
        value: '',
      },
    ]);
    setOffset(0);
  };

  const updateFilter = (id: string, patch: Partial<FilterRule>) => {
    setFilters((prev) => prev.map((f) => (f.id === id ? { ...f, ...patch } : f)));
    setOffset(0);
  };

  const removeFilter = (id: string) => {
    setFilters((prev) => prev.filter((f) => f.id !== id));
    setOffset(0);
  };

  const refreshGovernance = useCallback(async () => {
    if (!adapter) return;
    try {
      const res = await adapter.callServerTool({
        name: 'app_get_governance_status',
        arguments: {},
      });
      const data = parseStructured<GovernanceStatus>(res);
      if (data) setGovStatus(data);
    } catch {
      // Ignore non-fatal status refresh failures
    }
  }, [adapter]);

  const handleSwitchDemoRole = async (role: string, tenantId?: string) => {
    if (!adapter) return;
    try {
      setLoading(true);
      const res = await adapter.callServerTool({
        name: 'app_set_demo_role',
        arguments: { role, tenant_id: tenantId ?? '' },
      });
      const err = extractError(res);
      if (err) throw new Error(err);
      const payload = parseStructured<ExplorerPayload>(res);
      if (payload?.view) applyViewPayload(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleAttachContext = async () => {
    if (!onAttachContext || !view || !canUpdateContext) return;
    const summary = `Dataset "${view.dataset.name}" (${view.filteredRows}/${view.totalRows} rows). Search="${debouncedSearch}". Filters=${serializeFilters()}. Sample rows: ${JSON.stringify(view.rows.slice(0, 5))}`;
    await onAttachContext(summary, view.dataset.name);
  };

  const numericCols = view?.columns.filter((c) => c.type === 'number') ?? [];
  const primaryNum = numericCols[0];
  const secondaryNum = numericCols[1];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-header">
          <div className="brand">
            <span className="brand-mark">D</span>
            <span>Data Explorer</span>
          </div>
          <span className="badge">{datasets.length}</span>
        </div>

        <div className="sidebar-actions">
          <button
            type="button"
            className="btn btn-primary"
            style={{ width: '100%' }}
            onClick={() => setShowImport(true)}
            disabled={!isConnected}
          >
            + Import JSON / CSV
          </button>
        </div>

        <div className="sidebar-section-label">Datasets</div>
        <div className="dataset-list">
          {datasets.map((ds) => (
            <button
              key={ds.id}
              type="button"
              className={`dataset-item ${ds.id === activeId ? 'active' : ''}`}
              onClick={() => selectDataset(ds.id)}
            >
              <div style={{ minWidth: 0, flex: 1 }}>
                <div className="dataset-item-name">{ds.name}</div>
                <div className="dataset-item-meta">
                  <span>{ds.rowCount} rows</span>
                  <span>·</span>
                  <span>{ds.columnCount} cols</span>
                  {ds.source === 'sample' && <span className="badge">sample</span>}
                </div>
              </div>
              {!ds.readOnly && (
                <span
                  role="button"
                  tabIndex={0}
                  className="delete-btn"
                  title="Delete dataset"
                  onClick={(e) => handleDelete(e, ds.id)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      handleDelete(e as unknown as React.MouseEvent, ds.id);
                    }
                  }}
                >
                  ✕
                </span>
              )}
            </button>
          ))}
        </div>

        {govStatus?.canSwitchDemoRole && (
          <div className="gov-switcher">
            <div className="gov-switcher-label">Demo Role (local only)</div>
            <select
              className="select"
              aria-label="Demo role"
              value={govStatus.principal.role}
              onChange={(e) => handleSwitchDemoRole(e.target.value)}
            >
              {govStatus.roles.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.id}
                </option>
              ))}
            </select>
            <select
              className="select"
              aria-label="Demo tenant"
              value={govStatus.principal.tenantId}
              onChange={(e) => handleSwitchDemoRole(govStatus.principal.role, e.target.value)}
            >
              {['west', 'east', 'north', 'south'].map((t) => (
                <option key={t} value={t}>
                  tenant: {t}
                </option>
              ))}
            </select>
          </div>
        )}
      </aside>

      <main className="main-pane">
        {(loading || !isConnected) && <div className="loading-bar" />}

        <header className="topbar">
          <div className="topbar-title-group">
            <h1 className="topbar-title">
              <span>{view?.dataset.name ?? 'Loading Data Explorer…'}</span>
              {view && <span className="badge badge-info">{view.dataset.source}</span>}
            </h1>
            {view?.dataset.description && (
              <p className="topbar-desc">{view.dataset.description}</p>
            )}
          </div>

          <div className="topbar-controls">
            <div className="segmented" role="tablist">
              <button
                type="button"
                className={tab === 'explore' ? 'active' : ''}
                onClick={() => setTab('explore')}
              >
                Explore
              </button>
              <button
                type="button"
                className={tab === 'json' ? 'active' : ''}
                onClick={() => setTab('json')}
              >
                Schema &amp; JSON
              </button>
              <button
                type="button"
                className={tab === 'audit' ? 'active' : ''}
                onClick={() => {
                  setTab('audit');
                  refreshGovernance();
                }}
              >
                Audit Log
              </button>
            </div>
            {canUpdateContext && view && (
              <button type="button" className="btn btn-sm" onClick={handleAttachContext}>
                Attach to chat
              </button>
            )}
          </div>
        </header>

        <div className="content-body">
          {standaloneBar}
          {(connectError || error) && (
            <div className="error-banner">
              <span>{connectError ? connectError.message : error}</span>
              {error && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setError(null)}
                >
                  Dismiss
                </button>
              )}
            </div>
          )}

          {!view ? (
            <div className="empty-state">
              {isConnected
                ? 'Loading dataset…'
                : standaloneBar
                  ? 'Paste a valid Bearer JWT above and click Connect to query /mcp/.'
                  : 'Connecting to Data Explorer MCP server…'}
            </div>
          ) : (
            <>
              {view.governance && (
                <div className="gov-strip">
                  <span className="badge badge-str">GOVERNED</span>
                  <span>
                    Role: <strong>{view.governance.role}</strong>
                  </span>
                  <span>·</span>
                  <span>
                    Purpose: <strong>{view.governance.purpose}</strong>
                  </span>
                  {view.governance.rls && (
                    <>
                      <span>·</span>
                      <span>
                        RLS:{' '}
                        <strong>
                          {view.governance.rls.field}={view.governance.rls.value}
                        </strong>
                      </span>
                    </>
                  )}
                  {view.governance.redactedFields.length > 0 && (
                    <>
                      <span>·</span>
                      <span>
                        Masked/dropped:{' '}
                        <strong>{view.governance.redactedFields.join(', ')}</strong>
                      </span>
                    </>
                  )}
                  {view.governance.traceId && (
                    <>
                      <span>·</span>
                      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>
                        trace:{view.governance.traceId.slice(0, 8)}
                      </span>
                    </>
                  )}
                </div>
              )}

              <div className="kpi-grid">
                <div className="kpi-card">
                  <div className="kpi-label">Matching Rows</div>
                  <div className="kpi-value">{view.filteredRows.toLocaleString()}</div>
                  <div className="kpi-sub">
                    {view.filteredRows === view.totalRows
                      ? 'All records shown'
                      : `of ${view.totalRows.toLocaleString()} total`}
                  </div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-label">Fields</div>
                  <div className="kpi-value">{view.columns.length}</div>
                  <div className="kpi-sub">
                    {numericCols.length} numeric ·{' '}
                    {view.columns.length - numericCols.length} other
                  </div>
                </div>
                {primaryNum && (
                  <div className="kpi-card">
                    <div className="kpi-label">{primaryNum.name} (sum)</div>
                    <div className="kpi-value">
                      {primaryNum.sum !== undefined ? formatNumber(primaryNum.sum) : '—'}
                    </div>
                    <div className="kpi-sub">
                      avg {primaryNum.mean !== undefined ? formatNumber(primaryNum.mean) : '—'}
                    </div>
                  </div>
                )}
                {secondaryNum && (
                  <div className="kpi-card">
                    <div className="kpi-label">{secondaryNum.name} (avg)</div>
                    <div className="kpi-value">
                      {secondaryNum.mean !== undefined ? formatNumber(secondaryNum.mean) : '—'}
                    </div>
                    <div className="kpi-sub">
                      max {secondaryNum.max !== undefined ? formatNumber(secondaryNum.max) : '—'}
                    </div>
                  </div>
                )}
              </div>

              <section className="card">
                <div className="card-body filter-bar">
                  <div className="filter-row">
                    <input
                      type="search"
                      className="input search-input"
                      placeholder="Search across all fields…"
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                    />
                    <button type="button" className="btn" onClick={addFilter}>
                      + Add Filter
                    </button>
                    {(search || filters.length > 0 || sortBy) && (
                      <button
                        type="button"
                        className="btn btn-ghost"
                        onClick={() => {
                          setSearch('');
                          setDebouncedSearch('');
                          setFilters([]);
                          setSortBy('');
                          setOffset(0);
                        }}
                      >
                        Reset
                      </button>
                    )}
                  </div>

                  {filters.length > 0 && (
                    <div className="filter-row">
                      {filters.map((f) => (
                        <div key={f.id} className="filter-chip">
                          <select
                            className="select"
                            value={f.field}
                            onChange={(e) => updateFilter(f.id, { field: e.target.value })}
                          >
                            {view.columns.map((c) => (
                              <option key={c.name} value={c.name}>
                                {c.name}
                              </option>
                            ))}
                          </select>
                          <select
                            className="select"
                            value={f.op}
                            onChange={(e) =>
                              updateFilter(f.id, { op: e.target.value as FilterOp })
                            }
                          >
                            {FILTER_OPS.map((op) => (
                              <option key={op.value} value={op.value}>
                                {op.label}
                              </option>
                            ))}
                          </select>
                          {f.op !== 'is_null' && f.op !== 'not_null' && (
                            <input
                              className="input"
                              style={{ width: 120 }}
                              placeholder="value"
                              value={f.value}
                              onChange={(e) => updateFilter(f.id, { value: e.target.value })}
                            />
                          )}
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => removeFilter(f.id)}
                          >
                            ✕
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </section>

              {tab === 'explore' ? (
                <>
                  <ChartPanel
                    columns={view.columns}
                    chart={chart}
                    chartType={chartType}
                    groupBy={groupBy}
                    metric={metric}
                    valueField={valueField}
                    loading={chartLoading}
                    onChangeChartType={setChartType}
                    onChangeGroupBy={setGroupBy}
                    onChangeMetric={(m) => {
                      setMetric(m);
                      if (m !== 'count' && !valueField && numericCols[0]) {
                        setValueField(numericCols[0].name);
                      }
                    }}
                    onChangeValueField={setValueField}
                  />
                  <DataTable
                    columns={view.columns}
                    rows={view.rows}
                    totalRows={view.totalRows}
                    filteredRows={view.filteredRows}
                    offset={offset}
                    limit={PAGE_SIZE}
                    sortBy={sortBy}
                    sortDir={sortDir}
                    selectedIndex={selectedRow?.idx ?? null}
                    onSort={handleSort}
                    onPageChange={setOffset}
                    onSelectRow={(row, idx) => setSelectedRow({ row, idx })}
                  />
                </>
              ) : tab === 'json' ? (
                <JsonInspector columns={view.columns} rows={view.rows} />
              ) : (
                <AuditPanel
                  status={govStatus}
                  events={govStatus?.recentAuditEvents ?? []}
                  onRefresh={refreshGovernance}
                />
              )}
            </>
          )}
        </div>
      </main>

      {selectedRow && (
        <div className="row-drawer-overlay" onClick={() => setSelectedRow(null)}>
          <div className="row-drawer" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <span>Row #{offset + selectedRow.idx + 1}</span>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setSelectedRow(null)}
              >
                ✕
              </button>
            </div>
            <div className="modal-body" style={{ flex: 1 }}>
              <pre className="json-pre" style={{ maxHeight: 'none', flex: 1 }}>
                {JSON.stringify(selectedRow.row, null, 2)}
              </pre>
            </div>
          </div>
        </div>
      )}

      {showImport && (
        <ImportModal
          onClose={() => setShowImport(false)}
          onImportText={handleImportText}
          onImportPath={handleImportPath}
        />
      )}
    </div>
  );
}
