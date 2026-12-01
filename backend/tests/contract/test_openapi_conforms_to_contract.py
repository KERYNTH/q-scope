"""The implemented API must be a subset of the approved contract (docs/api/openapi.yaml,
generated from docs/api/src/ by `make api-bundle`).

At M3 completion this becomes an equality check.
"""

from pathlib import Path

import yaml

from app.main import create_application

CONTRACT_PATH = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi.yaml"
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _operations(
    openapi_document: dict[str, object], path_prefix: str = ""
) -> dict[tuple[str, str], str]:
    operations: dict[tuple[str, str], str] = {}
    paths = openapi_document["paths"]
    assert isinstance(paths, dict)
    for path, path_item in paths.items():
        for method, operation in path_item.items():
            if method in HTTP_METHODS:
                operations[(path_prefix + path, method)] = operation["operationId"]
    return operations


def test_every_implemented_operation_is_in_the_contract() -> None:
    contract = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    implemented = _operations(create_application().openapi())
    contract_operations = _operations(contract, path_prefix="/api/v1")

    undocumented = {key for key in implemented if key not in contract_operations}
    assert not undocumented, f"Implemented but not in contract: {undocumented}"

    mismatched_ids = {
        key: (implemented[key], contract_operations[key])
        for key in implemented
        if implemented[key] != contract_operations[key]
    }
    assert not mismatched_ids, f"operationId mismatch: {mismatched_ids}"
