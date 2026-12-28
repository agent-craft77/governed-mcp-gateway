"""Local JSON/JSONL/CSV backend adapter wrapping DatasetStore."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..datasets import DatasetStore


class LocalBackend:
    name = "local"

    def __init__(self, data_dir: Path | None = None) -> None:
        self._store = DatasetStore(data_dir=data_dir)

    def list_datasets(self) -> list[dict[str, Any]]:
        return self._store.list_datasets()

    def get_default_id(self) -> str:
        return self._store.get_default_id()

    def load_raw(self, dataset_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return self._store.load_raw(dataset_id)

    def import_text(self, name: str, text: str, ext: str = ".json") -> dict[str, Any]:
        return self._store.import_text(name=name, text=text, ext=ext)

    def import_file(self, file_path: str, name: str | None = None) -> dict[str, Any]:
        return self._store.import_file(file_path=file_path, name=name)

    def delete_dataset(self, dataset_id: str) -> bool:
        return self._store.delete_dataset(dataset_id)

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
    ) -> dict[str, Any]:
        return self._store.query_view(
            dataset_id=dataset_id,
            offset=offset,
            limit=limit,
            search=search,
            filters=filters,
            sort_by=sort_by,
            sort_dir=sort_dir,
            include_defaults=include_defaults,
            excluded_search_fields=excluded_search_fields,
        )
