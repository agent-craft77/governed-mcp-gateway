"""Protocol shared by LocalBackend and future BigQueryBackend."""

from __future__ import annotations

from typing import Any, Protocol


class DataBackend(Protocol):
    name: str

    def list_datasets(self) -> list[dict[str, Any]]: ...
    def get_default_id(self) -> str: ...
    def load_raw(self, dataset_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]: ...
    def import_text(self, name: str, text: str, ext: str = ".json") -> dict[str, Any]: ...
    def import_file(self, file_path: str, name: str | None = None) -> dict[str, Any]: ...
    def delete_dataset(self, dataset_id: str) -> bool: ...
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
    ) -> dict[str, Any]: ...
