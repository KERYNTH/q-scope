export const REASONS: Record<string, string> = {
  MISSING_VALUE: "A required value is empty",
  INVALID_DECIMAL: "Not a valid number",
  NEGATIVE_AMOUNT: "Amount is negative",
  INVALID_TIMESTAMP: "Date or time not understood",
  INVALID_CURRENCY: "Currency code not recognised",
  DUPLICATE_TRANSACTION_ID: "Transaction id used more than once",
  SELF_TRANSFER: "Sender and receiver are the same account",
  MISSING_COLUMN: "A mapped column is not in the file",
};
