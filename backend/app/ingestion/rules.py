"""The error codes and messages of the import rules, in one place.

Codes are part of the API contract (ValidationErrorRecord.error_code) and of a database CHECK
constraint, so they only change together with those.
"""

MISSING_COLUMN = "MISSING_COLUMN"
MISSING_VALUE = "MISSING_VALUE"
INVALID_DECIMAL = "INVALID_DECIMAL"
NEGATIVE_AMOUNT = "NEGATIVE_AMOUNT"
INVALID_TIMESTAMP = "INVALID_TIMESTAMP"
INVALID_CURRENCY = "INVALID_CURRENCY"
DUPLICATE_TRANSACTION_ID = "DUPLICATE_TRANSACTION_ID"
SELF_TRANSFER = "SELF_TRANSFER"

# Increase whenever a rule changes in a way that could change which rows are accepted. It is
# stored with every graph so results can be traced to the rules that produced them.
INGESTION_RULES_VERSION = 1

MAXIMUM_OFFENDING_VALUE_LENGTH = 200

MESSAGES = {
    MISSING_VALUE: "a value is required",
    INVALID_CURRENCY: "currency must be three letters (for example USD)",
    DUPLICATE_TRANSACTION_ID: "this transaction id already appears in an earlier valid row",
    SELF_TRANSFER: "source and destination account are the same",
}

# Display and sort order of fields within one row's issues.
FIELD_ORDER = (
    "transaction_id",
    "source_account",
    "destination_account",
    "amount",
    "currency",
    "timestamp",
)
