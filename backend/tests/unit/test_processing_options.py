import pytest

from app.ingestion.processing_options import InvalidProcessingOptionsError, ProcessingOptions
from app.ingestion.rules import INGESTION_RULES_VERSION


def test_defaults_are_the_only_supported_values() -> None:
    assert ProcessingOptions().to_dict() == {
        "self_transfer_policy": "reject",
        "currency_policy": "store_only",
        "naive_timestamp_policy": "assume_utc",
    }


@pytest.mark.parametrize("raw", [None, {}])
def test_missing_options_mean_defaults(raw: dict[str, str] | None) -> None:
    assert ProcessingOptions.from_mapping(raw) == ProcessingOptions()


def test_known_option_with_its_supported_value_is_accepted() -> None:
    assert (
        ProcessingOptions.from_mapping({"naive_timestamp_policy": "assume_utc"})
        == ProcessingOptions()
    )


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ({"naive_timestamp_policy": "assume_local"}, "naive_timestamp_policy must be one of"),
        ({"self_transfer_policy": "allow"}, "self_transfer_policy must be one of"),
        ({"currency_policy": "convert"}, "currency_policy must be one of"),
        ({"surprise": "x"}, "unknown option"),
        ({"naive_timestamp_policy": None}, "must be one of"),
    ],
)
def test_unsupported_values_and_unknown_options_are_refused(
    raw: dict[str, object], fragment: str
) -> None:
    with pytest.raises(InvalidProcessingOptionsError, match=fragment):
        ProcessingOptions.from_mapping(raw)  # type: ignore[arg-type]


def test_construction_config_identifies_the_build_including_the_rules_version() -> None:
    config = ProcessingOptions().to_construction_config()
    assert config == {
        "edge_model": "event",
        "self_transfer_policy": "reject",
        "currency_policy": "store_only",
        "naive_timestamp_policy": "assume_utc",
        "ingestion_rules_version": INGESTION_RULES_VERSION,
    }
