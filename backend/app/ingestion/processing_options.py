"""Options a processing run can be given. Each has exactly one supported value for now."""

from dataclasses import dataclass
from typing import Any

from app.ingestion.rules import INGESTION_RULES_VERSION

SUPPORTED_VALUES = {
    "self_transfer_policy": ("reject",),
    "currency_policy": ("store_only",),
    "naive_timestamp_policy": ("assume_utc",),
}


class InvalidProcessingOptionsError(ValueError):
    """An option has an unsupported value or there is an unknown option."""


@dataclass(frozen=True)
class ProcessingOptions:
    # Rows whose source and destination account are equal are rejected (open question U6).
    self_transfer_policy: str = "reject"
    # Amounts keep their own currency; nothing is converted (open question U3).
    currency_policy: str = "store_only"
    # Timestamps without a timezone are read as UTC and the original text is kept (U8).
    naive_timestamp_policy: str = "assume_utc"

    @classmethod
    def from_mapping(cls, raw: dict[str, Any] | None) -> "ProcessingOptions":
        raw = raw or {}
        unknown = sorted(set(raw) - set(SUPPORTED_VALUES))
        if unknown:
            raise InvalidProcessingOptionsError(f"unknown option(s): {', '.join(unknown)}")
        for name, value in raw.items():
            if value not in SUPPORTED_VALUES[name]:
                allowed = ", ".join(SUPPORTED_VALUES[name])
                raise InvalidProcessingOptionsError(f"{name} must be one of: {allowed}")
        return cls(**raw)

    def to_dict(self) -> dict[str, str]:
        return {
            "self_transfer_policy": self.self_transfer_policy,
            "currency_policy": self.currency_policy,
            "naive_timestamp_policy": self.naive_timestamp_policy,
        }

    def to_construction_config(self) -> dict[str, Any]:
        """What identifies a graph build: the same config on the same data gives the same graph."""
        return {
            "edge_model": "event",
            **self.to_dict(),
            "ingestion_rules_version": INGESTION_RULES_VERSION,
        }
