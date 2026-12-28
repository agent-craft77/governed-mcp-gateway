"""Dataset storage, parsing, profiling, filtering, and aggregation."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MiB safety cap
SAMPLE_DATA_DIR = Path(__file__).parent / "sample_data"

SAMPLE_META: dict[str, dict[str, str]] = {
    "credit_profiles": {
        "name": "Credit Profiles (Synthetic FCRA)",
        "description": "2,000 synthetic consumer credit records demonstrating RLS, RBAC, and PII masking (zero real PII).",
    },
    "cloud_spend": {
        "name": "Cloud Spend (H2 2026)",
        "description": "Monthly cloud cost, request volume, and error rates by service and team.",
    },
    "api_metrics": {
        "name": "API Latency & Errors",
        "description": "Endpoint latency percentiles (p50/p95/p99), RPM, and error percentages.",
    },
    "product_catalog": {
        "name": "Product Catalog",
        "description": "Hardware catalog with categories, brands, pricing, ratings, and stock status.",
    },
}

SAMPLE_FILES: dict[str, str] = {
    "credit_profiles": "credit_profiles_synthetic.json",
}

_ISO_DATE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)
_SAFE_ID_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _slugify(text: str) -> str:
    slug = _SAFE_ID_RE.sub("-", text.strip().lower()).strip("-")
    return slug[:40] or "dataset"


def _is_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _to_number(val: Any) -> float | None:
    if _is_number(val):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _coerce_csv_value(raw: str | None) -> Any:
    if raw is None:
        return None
    s = raw.strip()
    if s == "":
        return None
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "none", "nan"):
        return None
    try:
        if "." in s or "e" in low:
            return float(s)
        return int(s)
    except ValueError:
        return s


def _normalize_records(parsed: Any) -> tuple[list[dict[str, Any]], str | None]:
    """Normalize parsed JSON into a list of flat-ish record dicts.

    Returns (records, note).
    """
    if isinstance(parsed, list):
        if not parsed:
            return [], "Empty JSON array"
        if all(isinstance(item, dict) for item in parsed):
            return parsed, None
        return [
            item if isinstance(item, dict) else {"index": idx, "value": item}
            for idx, item in enumerate(parsed)
        ], "Wrapped non-object array items with index/value"

    if isinstance(parsed, dict):
        # Look for the largest top-level list of dicts (common API envelope pattern)
        best_key: str | None = None
        best_list: list[dict[str, Any]] | None = None
        for k, v in parsed.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                if best_list is None or len(v) > len(best_list):
                    best_key = k
                    best_list = v
        if best_list is not None and best_key is not None:
            return best_list, f"Extracted records from top-level key '{best_key}'"
        return [parsed], "Wrapped single JSON object as 1-row dataset"

    return [{"value": parsed}], "Wrapped scalar JSON value as 1-row dataset"


def parse_data_text(text: str, ext: str = ".json") -> tuple[list[dict[str, Any]], str | None]:
    """Parse JSON, JSONL, or CSV text into normalized record dicts."""
    ext_low = ext.lower()
    if ext_low == ".csv":
        reader = csv.DictReader(io.StringIO(text))
        rows = [{k: _coerce_csv_value(v) for k, v in row.items() if k is not None} for row in reader]
        return rows, "Parsed CSV file"

    stripped = text.strip()
    if not stripped:
        raise ValueError("Input data is empty.")

    try:
        parsed = json.loads(stripped)
        return _normalize_records(parsed)
    except json.JSONDecodeError as json_err:
        # Try JSONL (newline-delimited JSON)
        records: list[Any] = []
        for line_no, line in enumerate(stripped.splitlines(), start=1):
            s = line.strip()
            if not s:
                continue
            try:
                records.append(json.loads(s))
            except json.JSONDecodeError:
                if line_no == 1:
                    raise ValueError(f"Invalid JSON: {json_err}") from json_err
                raise ValueError(f"Invalid JSONL at line {line_no}") from json_err
        if not records:
            raise ValueError(f"Invalid JSON: {json_err}") from json_err
        norm, _ = _normalize_records(records)
        return norm, "Parsed as JSONL (newline-delimited JSON)"


def _infer_column_type(values: list[Any]) -> str:
    non_null = [v for v in values if v is not None]
    if not non_null:
        return "null"
    types_seen: set[str] = set()
    for v in non_null:
        if isinstance(v, bool):
            types_seen.add("boolean")
        elif _is_number(v):
            types_seen.add("number")
        elif isinstance(v, (dict, list)):
            types_seen.add("json")
        elif isinstance(v, str):
            if _ISO_DATE_RE.match(v):
                types_seen.add("date")
            else:
                types_seen.add("string")
        else:
            types_seen.add("string")
    if len(types_seen) == 1:
        return next(iter(types_seen))
    if types_seen <= {"date", "string"}:
        return "string"
    if types_seen <= {"number", "string"}:
        return "mixed"
    return "mixed"


def _collect_columns(records: list[dict[str, Any]]) -> list[str]:
    seen: dict[str, None] = {}
    for row in records:
        if isinstance(row, dict):
            for key in row.keys():
                seen[str(key)] = None
    return list(seen.keys())


def profile_columns(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    columns = _collect_columns(records)
    profiles: list[dict[str, Any]] = []
    for col in columns:
        values = [row.get(col) for row in records]
        col_type = _infer_column_type(values)
        null_count = sum(1 for v in values if v is None or v == "")
        non_null = [v for v in values if v is not None and v != ""]
        hashable_values = [
            json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else v
            for v in non_null
        ]
        counts = Counter(hashable_values)
        unique_count = len(counts)
        top_values = [
            {"value": k, "count": c}
            for k, c in counts.most_common(6)
        ]

        profile: dict[str, Any] = {
            "name": col,
            "type": col_type,
            "nullCount": null_count,
            "uniqueCount": unique_count,
            "topValues": top_values,
        }

        if col_type == "number":
            nums = [float(v) for v in non_null if _is_number(v)]
            if nums:
                profile["min"] = round(min(nums), 4)
                profile["max"] = round(max(nums), 4)
                profile["sum"] = round(sum(nums), 4)
                profile["mean"] = round(sum(nums) / len(nums), 4)

        profiles.append(profile)
    return profiles


def _value_to_search_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _match_filter(cell: Any, op: str, target: Any) -> bool:
    if op == "is_null":
        return cell is None or cell == ""
    if op == "not_null":
        return cell is not None and cell != ""

    target_str = "" if target is None else str(target).strip()
    if op == "contains":
        return target_str.lower() in _value_to_search_text(cell).lower()
    if op == "eq":
        if isinstance(cell, bool):
            return str(cell).lower() == target_str.lower()
        num_c = _to_number(cell)
        num_t = _to_number(target_str)
        if num_c is not None and num_t is not None and not isinstance(cell, str):
            return num_c == num_t
        return _value_to_search_text(cell).lower() == target_str.lower()
    if op == "neq":
        return not _match_filter(cell, "eq", target)

    # Numeric comparisons
    num_c = _to_number(cell)
    num_t = _to_number(target_str)
    if num_c is not None and num_t is not None:
        if op == "gt":
            return num_c > num_t
        if op == "gte":
            return num_c >= num_t
        if op == "lt":
            return num_c < num_t
        if op == "lte":
            return num_c <= num_t
        return False

    # Lexicographical fallback (great for ISO dates)
    str_c = _value_to_search_text(cell)
    if op == "gt":
        return str_c > target_str
    if op == "gte":
        return str_c >= target_str
    if op == "lt":
        return str_c < target_str
    if op == "lte":
        return str_c <= target_str
    return False


def filter_and_sort_records(
    records: list[dict[str, Any]],
    search: str = "",
    filters: list[dict[str, Any]] | None = None,
    sort_by: str = "",
    sort_dir: str = "asc",
    excluded_search_fields: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    result = records

    needle = (search or "").strip().lower()
    if needle:
        result = [
            row
            for row in result
            if any(
                k not in excluded_search_fields
                and needle in _value_to_search_text(v).lower()
                for k, v in row.items()
            )
        ]

    if filters:
        active = [
            f for f in filters if isinstance(f, dict) and f.get("field") and f.get("op")
        ]
        for flt in active:
            field = str(flt["field"])
            op = str(flt["op"])
            val = flt.get("value", "")
            result = [row for row in result if _match_filter(row.get(field), op, val)]

    if sort_by:
        reverse = sort_dir.lower() == "desc"
        non_null = [r for r in result if r.get(sort_by) is not None]
        nulls = [r for r in result if r.get(sort_by) is None]

        def sort_key(row: dict[str, Any]) -> tuple[int, Any]:
            val = row.get(sort_by)
            if _is_number(val):
                return (0, float(val))
            if isinstance(val, bool):
                return (0, 1 if val else 0)
            return (1, _value_to_search_text(val).lower())

        non_null.sort(key=sort_key, reverse=reverse)
        result = non_null + nulls

    return result


def aggregate_records(
    records: list[dict[str, Any]],
    group_by: str,
    metric: str = "count",
    value_field: str = "",
    top_n: int = 12,
) -> dict[str, Any]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        raw_key = row.get(group_by)
        if raw_key is None or raw_key == "":
            label = "(empty)"
        elif isinstance(raw_key, (dict, list)):
            label = json.dumps(raw_key, sort_keys=True)
        else:
            label = str(raw_key)
        buckets[label].append(row)

    metric_low = metric.lower()
    if metric_low not in ("count", "sum", "avg", "min", "max"):
        metric_low = "count"

    points: list[dict[str, Any]] = []
    for label, group_rows in buckets.items():
        if metric_low == "count" or not value_field:
            val: float = float(len(group_rows))
        else:
            nums = [
                n for n in (_to_number(r.get(value_field)) for r in group_rows) if n is not None
            ]
            if not nums:
                val = 0.0
            elif metric_low == "sum":
                val = sum(nums)
            elif metric_low == "avg":
                val = sum(nums) / len(nums)
            elif metric_low == "min":
                val = min(nums)
            else:
                val = max(nums)
        points.append({"label": label, "value": round(val, 4), "count": len(group_rows)})

    # If all non-empty labels look like ISO dates, sort chronologically
    real_labels = [p["label"] for p in points if p["label"] != "(empty)"]
    is_date_series = bool(real_labels) and all(_ISO_DATE_RE.match(lbl) for lbl in real_labels)

    if is_date_series:
        points.sort(key=lambda p: (p["label"] == "(empty)", p["label"]))
    else:
        points.sort(key=lambda p: p["value"], reverse=True)

    total_groups = len(points)
    cap = max(1, min(top_n, 100))
    if not is_date_series and len(points) > cap:
        points = points[:cap]

    return {
        "groupBy": group_by,
        "metric": metric_low,
        "valueField": value_field if metric_low != "count" else "",
        "isDateSeries": is_date_series,
        "totalGroups": total_groups,
        "points": points,
    }


def _suggest_chart_defaults(columns: list[dict[str, Any]]) -> dict[str, str]:
    date_cols = [c["name"] for c in columns if c["type"] == "date"]
    cat_cols = [
        c["name"]
        for c in columns
        if c["type"] in ("string", "boolean") and 1 <= c["uniqueCount"] <= 50
    ]
    num_cols = [c["name"] for c in columns if c["type"] == "number"]

    group_by = ""
    chart_type = "bar"
    if date_cols and num_cols:
        group_by = date_cols[0]
        chart_type = "line"
    elif cat_cols:
        # Prefer a field with 3..12 unique values for cleaner initial visualization
        nice = [
            c["name"]
            for c in columns
            if c["name"] in cat_cols and 2 <= c["uniqueCount"] <= 12
        ]
        group_by = nice[0] if nice else cat_cols[0]
        chart_type = "bar"
    elif columns:
        group_by = columns[0]["name"]

    metric = "sum" if num_cols else "count"
    value_field = num_cols[0] if num_cols else ""
    return {
        "groupBy": group_by,
        "metric": metric,
        "valueField": value_field,
        "chartType": chart_type,
    }


class DatasetStore:
    """Manages built-in sample datasets and user-imported JSON/CSV datasets."""

    def __init__(self, data_dir: Path | None = None) -> None:
        base = data_dir or Path.home() / ".local" / "share" / "data-explorer"
        self.data_dir = Path(base) / "datasets"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._samples: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
        self._load_samples()

    def _load_samples(self) -> None:
        for ds_id, meta in SAMPLE_META.items():
            filename = SAMPLE_FILES.get(ds_id, f"{ds_id}.json")
            path = SAMPLE_DATA_DIR / filename
            if not path.exists():
                continue
            raw = json.loads(path.read_text(encoding="utf-8"))
            records, _ = _normalize_records(raw)
            cols = profile_columns(records)
            self._samples[ds_id] = (
                {
                    "id": ds_id,
                    "name": meta["name"],
                    "description": meta["description"],
                    "source": "sample",
                    "rowCount": len(records),
                    "columnCount": len(cols),
                    "createdAt": "built-in",
                    "readOnly": True,
                },
                records,
            )

    def _user_path(self, dataset_id: str) -> Path:
        safe = _SAFE_ID_RE.sub("", dataset_id)
        if not safe or safe != dataset_id:
            raise ValueError(f"Invalid dataset id: {dataset_id!r}")
        return self.data_dir / f"{safe}.json"

    def list_datasets(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        # User datasets first (newest first)
        user_items: list[dict[str, Any]] = []
        for path in self.data_dir.glob("*.json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                meta = payload.get("meta")
                if isinstance(meta, dict) and meta.get("id"):
                    user_items.append(meta)
            except (OSError, json.JSONDecodeError):
                continue
        user_items.sort(key=lambda m: m.get("createdAt", ""), reverse=True)
        items.extend(user_items)

        for ds_id in SAMPLE_META:
            if ds_id in self._samples:
                items.append(self._samples[ds_id][0])
        return items

    def get_default_id(self) -> str:
        all_ds = self.list_datasets()
        if all_ds:
            return all_ds[0]["id"]
        return "cloud_spend"

    def load_raw(self, dataset_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if dataset_id in self._samples:
            return self._samples[dataset_id]
        path = self._user_path(dataset_id)
        if not path.exists():
            raise FileNotFoundError(f"Dataset '{dataset_id}' not found.")
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload["meta"], payload["records"]

    def save_dataset(
        self,
        name: str,
        records: list[dict[str, Any]],
        description: str = "",
        source: str = "pasted",
        source_path: str = "",
    ) -> dict[str, Any]:
        clean_name = name.strip() or "Untitled Dataset"
        ds_id = f"{_slugify(clean_name)}-{uuid.uuid4().hex[:6]}"
        cols = profile_columns(records)
        meta: dict[str, Any] = {
            "id": ds_id,
            "name": clean_name,
            "description": description.strip() or f"{len(records)} rows across {len(cols)} fields.",
            "source": source,
            "sourcePath": source_path,
            "rowCount": len(records),
            "columnCount": len(cols),
            "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "readOnly": False,
        }
        target = self._user_path(ds_id)
        tmp_fd, tmp_name = tempfile.mkstemp(dir=self.data_dir, suffix=".tmp")
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
                json.dump({"meta": meta, "records": records}, fh, ensure_ascii=False)
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return meta

    def delete_dataset(self, dataset_id: str) -> bool:
        if dataset_id in self._samples:
            raise ValueError("Built-in sample datasets cannot be deleted.")
        path = self._user_path(dataset_id)
        if not path.exists():
            return False
        path.unlink()
        return True

    def import_text(self, name: str, text: str, ext: str = ".json") -> dict[str, Any]:
        raw_bytes = text.encode("utf-8")
        if len(raw_bytes) > MAX_FILE_BYTES:
            raise ValueError(f"Data exceeds {MAX_FILE_BYTES // (1024 * 1024)} MiB limit.")
        records, note = parse_data_text(text, ext=ext)
        return self.save_dataset(
            name=name,
            records=records,
            description=note or "",
            source="pasted" if ext == ".json" else ext.lstrip("."),
        )

    def import_file(self, file_path: str, name: str | None = None) -> dict[str, Any]:
        p = Path(file_path).expanduser().resolve()
        if not p.exists():
            raise FileNotFoundError(f"File not found: {p}")
        if not p.is_file():
            raise ValueError(f"Path is not a file: {p}")
        size = p.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ValueError(f"File exceeds {MAX_FILE_BYTES // (1024 * 1024)} MiB limit.")
        ext = p.suffix.lower() or ".json"
        text = p.read_text(encoding="utf-8")
        records, note = parse_data_text(text, ext=ext)
        ds_name = (name or "").strip() or p.stem.replace("_", " ").replace("-", " ").title()
        return self.save_dataset(
            name=ds_name,
            records=records,
            description=note or f"Loaded from {p.name}",
            source=ext.lstrip(".") or "file",
            source_path=str(p),
        )

    def query_view(
        self,
        dataset_id: str,
        offset: int = 0,
        limit: int = 100,
        search: str = "",
        filters: list[dict[str, Any]] | None = None,
        sort_by: str = "",
        sort_dir: str = "asc",
        include_defaults: bool = True,
        excluded_search_fields: frozenset[str] = frozenset(),
    ) -> dict[str, Any]:
        meta, all_records = self.load_raw(dataset_id)
        columns = profile_columns(all_records)
        filtered = filter_and_sort_records(
            all_records,
            search=search,
            filters=filters,
            sort_by=sort_by,
            sort_dir=sort_dir,
            excluded_search_fields=excluded_search_fields,
        )
        safe_offset = max(0, offset)
        safe_limit = max(1, min(limit, 500))
        page_rows = filtered[safe_offset : safe_offset + safe_limit]

        result: dict[str, Any] = {
            "dataset": meta,
            "columns": columns,
            "totalRows": len(all_records),
            "filteredRows": len(filtered),
            "offset": safe_offset,
            "limit": safe_limit,
            "rows": page_rows,
        }
        if include_defaults:
            visible_cols = [c for c in columns if c["name"] not in excluded_search_fields]
            defaults = _suggest_chart_defaults(visible_cols or columns)
            result["chartDefaults"] = defaults
            if defaults["groupBy"]:
                result["initialChart"] = aggregate_records(
                    filtered,
                    group_by=defaults["groupBy"],
                    metric=defaults["metric"],
                    value_field=defaults["valueField"],
                )
        return result
