import { describe, expect, it } from "vitest";
import {
  missingFields,
  parseCsvHeader,
  suggestMapping,
  toApiMapping,
} from "../features/datasets/columnMapping";

describe("parseCsvHeader", () => {
  it("reads the first row only", () => {
    expect(parseCsvHeader("a,b,c\n1,2,3\n")).toEqual(["a", "b", "c"]);
  });
  it("handles a BOM, quotes and CRLF", () => {
    expect(parseCsvHeader('﻿id,"from, account","say ""hi"""\r\n1,2,3')).toEqual(
      ["id", "from, account", 'say "hi"'],
    );
  });
});

describe("suggestMapping", () => {
  it("matches canonical names exactly", () => {
    const mapping = suggestMapping([
      "transaction_id",
      "source_account",
      "destination_account",
      "amount",
      "currency",
      "timestamp",
    ]);
    expect(missingFields(mapping)).toEqual([]);
    expect(mapping.transaction_type).toBe("");
  });
  it("recognises common alternative names and keeps the file's spelling", () => {
    const mapping = suggestMapping([
      "id",
      "from_account",
      "to_account",
      "amt",
      "ccy",
      "when",
      "kind",
      "branch",
    ]);
    expect(mapping).toEqual({
      transaction_id: "id",
      source_account: "from_account",
      destination_account: "to_account",
      amount: "amt",
      currency: "ccy",
      timestamp: "when",
      transaction_type: "kind",
    });
  });
  it("reports what is missing and leaves unmapped optional fields out", () => {
    const mapping = suggestMapping(["id", "amount"]);
    expect(missingFields(mapping)).toEqual([
      "source_account",
      "destination_account",
      "currency",
      "timestamp",
    ]);
    expect(toApiMapping(mapping)).toEqual({
      transaction_id: "id",
      amount: "amount",
    });
  });
});
