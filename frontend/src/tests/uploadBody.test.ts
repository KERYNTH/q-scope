import { describe, expect, it } from "vitest";
import { buildUploadBody } from "../features/datasets/uploadBody";

describe("buildUploadBody", () => {
  it("carries the file and the mapping as JSON", () => {
    const file = new File(["a,b\n1,2\n"], "x.csv", { type: "text/csv" });
    const form = buildUploadBody(file, { amount: "amt" });
    expect((form.get("file") as File).name).toBe("x.csv");
    expect(JSON.parse(String(form.get("column_mapping")))).toEqual({
      amount: "amt",
    });
  });
});
