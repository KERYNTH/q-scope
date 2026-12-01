import pytest

from app.ingestion.column_mapping import (
    CANONICAL_FIELDS,
    REQUIRED_FIELDS,
    InvalidColumnMappingError,
    find_missing_columns,
    identity_column_mapping,
    parse_column_mapping,
)


def valid_mapping(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {name: f"col_{name}" for name in REQUIRED_FIELDS}
    values.update(overrides)
    return values


def problems_of(raw: object) -> dict[str, str]:
    with pytest.raises(InvalidColumnMappingError) as raised:
        parse_column_mapping(raw)
    return {problem.field_name: problem.message for problem in raised.value.problems}


def test_identity_mapping_uses_the_canonical_names() -> None:
    assert identity_column_mapping().to_dict() == {name: name for name in REQUIRED_FIELDS}


def test_valid_mapping_round_trips_and_omits_unset_optional_fields() -> None:
    mapping = parse_column_mapping(valid_mapping())
    assert set(mapping.to_dict()) == set(REQUIRED_FIELDS)
    assert mapping.transaction_type is None


def test_optional_field_is_kept_when_given() -> None:
    mapping = parse_column_mapping(valid_mapping(transaction_type="kind"))
    assert mapping.to_dict()["transaction_type"] == "kind"
    assert set(mapping.to_dict()) == set(CANONICAL_FIELDS)


@pytest.mark.parametrize("not_an_object", [None, [], "text", 5, True])
def test_mapping_must_be_a_json_object(not_an_object: object) -> None:
    assert "column_mapping" in problems_of(not_an_object)


def test_every_missing_required_field_is_reported_together() -> None:
    assert set(problems_of({})) == set(REQUIRED_FIELDS)


def test_unknown_fields_are_reported() -> None:
    assert "risk_score" in problems_of(valid_mapping(risk_score="x"))


@pytest.mark.parametrize("bad_value", ["", "   ", None, 3, ["a"]])
def test_column_names_must_be_non_empty_text(bad_value: object) -> None:
    assert "amount" in problems_of(valid_mapping(amount=bad_value))


def test_two_fields_cannot_share_one_column() -> None:
    problems = problems_of(valid_mapping(source_account="same", destination_account="same"))
    assert "destination_account" in problems and "same" in problems["destination_account"]


def test_missing_columns_are_found_against_the_header() -> None:
    mapping = parse_column_mapping(valid_mapping())
    header = [f"col_{name}" for name in REQUIRED_FIELDS if name != "amount"]
    missing = find_missing_columns(mapping, header)
    assert [problem.field_name for problem in missing] == ["amount"]


def test_column_matching_is_exact_and_case_sensitive() -> None:
    mapping = parse_column_mapping(valid_mapping(amount="Amount"))
    header = [f"col_{name}" for name in REQUIRED_FIELDS if name != "amount"] + ["amount"]
    assert [problem.field_name for problem in find_missing_columns(mapping, header)] == ["amount"]
