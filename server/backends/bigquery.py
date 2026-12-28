"""BigQuery read-only backend adapter (Always-Free tier friendly).

Security controls:
- Queries ONLY allow-listed dataset/table identifiers (never interpolated user input).
- Strict column allow-list for filter/sort fields.
- All filter values passed via typed ScalarQueryParameter (prevents SQL injection).
- Hard `maximum_bytes_billed` cost guard enforced on every query job.
"""

from __future__ import annotations

import os
from typing import Any

from ..datasets import profile_columns

CREDIT_PROFILE_COLUMNS: dict[str, str] = {
    "record_id": "STRING",
    "tenant_id": "STRING",
    "state": "STRING",
    "full_name": "STRING",
    "email": "STRING",
    "dob": "STRING",
    "ssn": "STRING",
    "credit_score": "INT64",
    "annual_income": "INT64",
    "utilization_pct": "FLOAT64",
    "delinquency_count": "INT64",
    "account_status": "STRING",
    "updated_at": "STRING",
}

OP_SQL: dict[str, str] = {
    "eq": "=",
    "neq": "!=",
    "gt": ">",
    "gte": ">=",
    "lt": "<",
    "lte": "<=",
}

DEFAULT_TABLES: dict[str, dict[str, Any]] = {
    "credit_profiles": {
        "name": "Credit Profiles (BigQuery Synthetic)",
        "description": "Synthetic FCRA-like consumer records stored in BigQuery Always-Free dataset.",
        "table": "credit_profiles",
        "columns": CREDIT_PROFILE_COLUMNS,
    },
}


class BigQueryBackend:
    """Read-only governed BigQuery adapter implementing DataBackend."""

    name = "bigquery"

    def __init__(
        self,
        project_id: str | None = None,
        dataset_name: str | None = None,
        default_max_bytes_billed: int = 104_857_600,
    ) -> None:
        self.project_id = project_id or os.environ.get("MCP_BQ_PROJECT", "").strip()
        self.dataset_name = dataset_name or os.environ.get("MCP_BQ_DATASET", "governed_mcp").strip()
        self.default_max_bytes_billed = default_max_bytes_billed
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from google.cloud import bigquery
            except ImportError as exc:
                raise RuntimeError(
                    "google-cloud-bigquery is not installed. Run: pip install '.[gcp]'"
                ) from exc
            self._client = bigquery.Client(project=self.project_id or None)
        return self._client

    def _table_ref(self, dataset_id: str) -> tuple[str, dict[str, str]]:
        cfg = DEFAULT_TABLES.get(dataset_id)
        if not cfg:
            raise FileNotFoundError(
                f"Dataset '{dataset_id}' is not allow-listed in BigQueryBackend."
            )
        if not self.project_id:
            raise RuntimeError("MCP_BQ_PROJECT must be set when MCP_BACKEND=bigquery.")
        fqn = f"`{self.project_id}.{self.dataset_name}.{cfg['table']}`"
        return fqn, cfg["columns"]

    def list_datasets(self) -> list[dict[str, Any]]:
        return [
            {
                "id": ds_id,
                "name": cfg["name"],
                "description": cfg["description"],
                "source": "bigquery",
                "rowCount": 0,
                "columnCount": len(cfg["columns"]),
                "createdAt": "bigquery",
                "readOnly": True,
            }
            for ds_id, cfg in DEFAULT_TABLES.items()
        ]

    def get_default_id(self) -> str:
        return "credit_profiles"

    def load_raw(self, dataset_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        view = self.query_view(dataset_id=dataset_id, offset=0, limit=500, include_defaults=False)
        return view["dataset"], view["rows"]

    def import_text(self, name: str, text: str, ext: str = ".json") -> dict[str, Any]:
        raise PermissionError("BigQueryBackend is read-only; load data via scripts/deploy_gcp.sh.")

    def import_file(self, file_path: str, name: str | None = None) -> dict[str, Any]:
        raise PermissionError("BigQueryBackend is read-only; load data via scripts/deploy_gcp.sh.")

    def delete_dataset(self, dataset_id: str) -> bool:
        raise PermissionError("BigQueryBackend is read-only.")

    def query_view(
        self,
        dataset_id: str,
        *,
        offset: int = 0,
        limit: int = 100,
        search: str = "",
        filters: list[dict[str, Any]] | None = None,
        sort_by: str = "",
        sort_dir: str = "asc",
        include_defaults: bool = True,
        excluded_search_fields: frozenset[str] = frozenset(),
        max_bytes_billed: int | None = None,
    ) -> dict[str, Any]:
        from google.cloud import bigquery

        table_fqn, col_types = self._table_ref(dataset_id)
        where_clauses: list[str] = []
        params: list[Any] = []
        param_idx = 0

        def next_param(value: Any, bq_type: str) -> str:
            nonlocal param_idx
            pname = f"p{param_idx}"
            param_idx += 1
            params.append(bigquery.ScalarQueryParameter(pname, bq_type, value))
            return f"@{pname}"

        for flt in filters or []:
            field = str(flt.get("field", ""))
            op = str(flt.get("op", "eq"))
            val = flt.get("value")
            if field not in col_types:
                raise ValueError(f"Unknown or disallowed filter column: {field!r}")
            bq_type = col_types[field]
            if op == "is_null":
                where_clauses.append(f"`{field}` IS NULL")
            elif op == "not_null":
                where_clauses.append(f"`{field}` IS NOT NULL")
            elif op == "contains":
                p = next_param(f"%{str(val).lower()}%", "STRING")
                where_clauses.append(f"LOWER(CAST(`{field}` AS STRING)) LIKE {p}")
            elif op in OP_SQL:
                if bq_type == "INT64":
                    cast_val: Any = int(val)
                elif bq_type == "FLOAT64":
                    cast_val = float(val)
                else:
                    cast_val = str(val)
                p = next_param(cast_val, bq_type)
                where_clauses.append(f"`{field}` {OP_SQL[op]} {p}")

        needle = (search or "").strip().lower()
        if needle:
            p = next_param(f"%{needle}%", "STRING")
            searchable = [c for c in col_types if c not in excluded_search_fields]
            if searchable:
                ors = " OR ".join(f"LOWER(CAST(`{c}` AS STRING)) LIKE {p}" for c in searchable)
                where_clauses.append(f"({ors})")

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        order_sql = ""
        if sort_by:
            if sort_by not in col_types:
                raise ValueError(f"Unknown or disallowed sort column: {sort_by!r}")
            direction = "DESC" if sort_dir.lower() == "desc" else "ASC"
            order_sql = f"ORDER BY `{sort_by}` {direction}"

        safe_limit = max(1, min(limit, 500))
        safe_offset = max(0, offset)
        select_cols = ", ".join(f"`{c}`" for c in col_types)
        sql = f"SELECT {select_cols} FROM {table_fqn} {where_sql} {order_sql} LIMIT {safe_limit} OFFSET {safe_offset}"

        job_cfg = bigquery.QueryJobConfig(
            query_parameters=params,
            use_legacy_sql=False,
            maximum_bytes_billed=max_bytes_billed or self.default_max_bytes_billed,
        )
        client = self._get_client()
        job = client.query(sql, job_config=job_cfg)
        rows = [dict(row.items()) for row in job.result()]
        bytes_billed = int(job.total_bytes_billed or 0)
        cache_hit = bool(job.cache_hit)

        meta = self.list_datasets()[0]
        columns = profile_columns(rows) if rows else [
            {"name": c, "type": "number" if t in ("INT64", "FLOAT64") else "string", "nullCount": 0, "uniqueCount": 0, "topValues": []}
            for c, t in col_types.items()
        ]
        return {
            "dataset": meta,
            "columns": columns,
            "totalRows": len(rows),
            "filteredRows": len(rows),
            "offset": safe_offset,
            "limit": safe_limit,
            "rows": rows,
            "bytesBilled": bytes_billed,
            "cacheHit": cache_hit,
        }
