export type ColumnType = 'number' | 'string' | 'boolean' | 'date' | 'json' | 'null' | 'mixed';

export interface DatasetMeta {
  id: string;
  name: string;
  description: string;
  source: string;
  sourcePath?: string;
  rowCount: number;
  columnCount: number;
  createdAt: string;
  readOnly?: boolean;
}

export interface ColumnProfile {
  name: string;
  type: ColumnType;
  nullCount: number;
  uniqueCount: number;
  topValues: Array<{ value: unknown; count: number }>;
  min?: number;
  max?: number;
  sum?: number;
  mean?: number;
  maskRule?: string;
}

export interface GovernanceMeta {
  allowed: boolean;
  reason: string;
  role: string;
  purpose: string;
  rls: { field: string; value: string } | null;
  columnRules: Record<string, string>;
  droppedColumns: string[];
  redactedFields: string[];
  maxRows: number;
  maxBytesBilled: number;
  traceId?: string;
  backend?: string;
  bytesBilled?: number;
  latencyMs?: number;
}

export interface RoleInfo {
  id: string;
  description: string;
  defaultPurpose: string;
  allowedPurposes: string[];
  allowedDatasets: string[];
  tenantScope: string;
  maxRows: number;
}

export interface AuditEventItem {
  timestamp: string;
  request_id: string;
  trace_id: string;
  transport: string;
  tool_name: string;
  dataset_id: string | null;
  subject_hash: string;
  role: string;
  tenant_id: string;
  purpose: string;
  auth_mode: string;
  decision: 'ALLOW' | 'DENY';
  reason: string;
  redacted_fields: string[];
  rows_returned: number;
  bytes_billed: number;
  backend: string;
  latency_ms: number;
  error_type: string | null;
}

export interface GovernanceStatus {
  authMode: string;
  canSwitchDemoRole: boolean;
  policyVersion: string;
  principal: {
    subject: string;
    tenantId: string;
    role: string;
    authMode: string;
  };
  roles: RoleInfo[];
  recentAuditEvents: AuditEventItem[];
}

export type FilterOp =
  | 'contains'
  | 'eq'
  | 'neq'
  | 'gt'
  | 'gte'
  | 'lt'
  | 'lte'
  | 'is_null'
  | 'not_null';

export interface FilterRule {
  id: string;
  field: string;
  op: FilterOp;
  value: string;
}

export type ChartType = 'bar' | 'hbar' | 'line' | 'donut';
export type AggMetric = 'count' | 'sum' | 'avg' | 'min' | 'max';

export interface ChartPoint {
  label: string;
  value: number;
  count: number;
}

export interface AggregateResult {
  groupBy: string;
  metric: AggMetric;
  valueField: string;
  isDateSeries: boolean;
  totalGroups: number;
  points: ChartPoint[];
}

export interface ChartDefaults {
  groupBy: string;
  metric: AggMetric;
  valueField: string;
  chartType: ChartType;
}

export interface DatasetView {
  dataset: DatasetMeta;
  columns: ColumnProfile[];
  totalRows: number;
  filteredRows: number;
  offset: number;
  limit: number;
  rows: Array<Record<string, unknown>>;
  chartDefaults?: ChartDefaults;
  initialChart?: AggregateResult;
  governance?: GovernanceMeta;
}

export interface ExplorerPayload {
  datasets: DatasetMeta[];
  activeDatasetId: string;
  initialQuery?: string;
  view: DatasetView;
  governanceStatus?: GovernanceStatus;
}
