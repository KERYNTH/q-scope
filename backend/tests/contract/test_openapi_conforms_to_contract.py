"""The implemented API must be a subset of the approved contract (docs/api/src/).

The contract is split into small files. Only each path's file and its operation ids matter here,
so they are read directly; no generated single-file bundle is needed.

At M3 completion this becomes an equality check.
"""

from pathlib import Path
from typing import Any

import yaml

from app.main import create_application

CONTRACT_DIRECTORY = Path(__file__).resolve().parents[3] / "docs" / "api" / "src"
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _read_yaml(path: Path) -> dict[str, Any]:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict), f"{path} is not a YAML mapping"
    return loaded


def _contract_operations(path_prefix: str = "/api/v1") -> dict[tuple[str, str], str]:
    """(path, method) -> operationId for every operation listed in the contract's root file."""
    root = _read_yaml(CONTRACT_DIRECTORY / "openapi.yaml")
    operations: dict[tuple[str, str], str] = {}
    for path, path_reference in root["paths"].items():
        path_item = _read_yaml(CONTRACT_DIRECTORY / path_reference["$ref"])
        for method, operation in path_item.items():
            if method in HTTP_METHODS:
                operations[(path_prefix + path, method)] = operation["operationId"]
    return operations


def _implemented_operations() -> dict[tuple[str, str], str]:
    openapi_document = create_application().openapi()
    return {
        (path, method): operation["operationId"]
        for path, path_item in openapi_document["paths"].items()
        for method, operation in path_item.items()
        if method in HTTP_METHODS
    }


def test_the_contract_lists_operations() -> None:
    assert len(_contract_operations()) >= 20  # guards against a loader that finds nothing


def test_every_implemented_operation_is_in_the_contract() -> None:
    implemented = _implemented_operations()
    contract_operations = _contract_operations()

    undocumented = {key for key in implemented if key not in contract_operations}
    assert not undocumented, f"Implemented but not in contract: {undocumented}"

    mismatched_ids = {
        key: (implemented[key], contract_operations[key])
        for key in implemented
        if implemented[key] != contract_operations[key]
    }
    assert not mismatched_ids, f"operationId mismatch: {mismatched_ids}"
