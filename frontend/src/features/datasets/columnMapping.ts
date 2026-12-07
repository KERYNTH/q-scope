export const REQUIRED_FIELDS = [
  "transaction_id",
  "source_account",
  "destination_account",
  "amount",
  "currency",
  "timestamp",
] as const;
export const OPTIONAL_FIELDS = ["transaction_type"] as const;
export const ALL_FIELDS = [...REQUIRED_FIELDS, ...OPTIONAL_FIELDS] as const;
export type CanonicalField = (typeof ALL_FIELDS)[number];
export type Mapping = Record<CanonicalField, string>;

export const FIELD_LABELS: Record<CanonicalField, string> = {
  transaction_id: "Transaction id",
  source_account: "Sending account",
  destination_account: "Receiving account",
  amount: "Amount",
  currency: "Currency",
  timestamp: "Date and time",
  transaction_type: "Type (optional)",
};

// Other names a column commonly has. Used only to suggest a mapping; the user can change it.
const ALIASES: Record<CanonicalField, string[]> = {
  transaction_id: ["id", "txn_id", "tx_id", "transactionid", "transaction"],
  source_account: [
    "source",
    "from",
    "from_account",
    "sender",
    "origin",
    "orig",
  ],
  destination_account: [
    "destination",
    "to",
    "to_account",
    "receiver",
    "beneficiary",
    "dest",
  ],
  amount: ["amt", "value", "sum"],
  currency: ["ccy", "currency_code", "cur"],
  timestamp: ["date", "time", "datetime", "when", "occurred_at", "created_at"],
  transaction_type: ["type", "kind", "txn_type"],
};

const normalise = (name: string) =>
  name
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, "_");

/** The first row of a CSV file, split into column names (handles quotes and a leading BOM). */
export function parseCsvHeader(text: string): string[] {
  const input = text.replace(/^﻿/, "");
  const columns: string[] = [];
  let current = "";
  let inQuotes = false;
  for (let i = 0; i < input.length; i += 1) {
    const char = input[i];
    if (inQuotes) {
      if (char === '"' && input[i + 1] === '"') {
        current += '"';
        i += 1;
      } else if (char === '"') {
        inQuotes = false;
      } else {
        current += char;
      }
    } else if (char === '"') {
      inQuotes = true;
    } else if (char === ",") {
      columns.push(current.trim());
      current = "";
    } else if (char === "\n" || char === "\r") {
      break;
    } else {
      current += char;
    }
  }
  columns.push(current.trim());
  return columns.filter((name) => name !== "");
}

/** Suggest which file column holds each field; "" means nothing matched. */
export function suggestMapping(header: string[]): Mapping {
  const byName = new Map(header.map((name) => [normalise(name), name]));
  const mapping = {} as Mapping;
  for (const field of ALL_FIELDS) {
    const match = [field, ...ALIASES[field]]
      .map((candidate) => byName.get(candidate))
      .find((name) => name !== undefined);
    mapping[field] = match ?? "";
  }
  return mapping;
}

export function missingFields(mapping: Mapping): CanonicalField[] {
  return REQUIRED_FIELDS.filter((field) => mapping[field] === "");
}

/** The JSON the API expects: only mapped fields. */
export function toApiMapping(mapping: Mapping): Record<string, string> {
  return Object.fromEntries(
    ALL_FIELDS.filter((field) => mapping[field] !== "").map((field) => [
      field,
      mapping[field],
    ]),
  );
}
