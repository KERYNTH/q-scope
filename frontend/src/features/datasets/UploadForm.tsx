import { useState, type ChangeEvent, type FormEvent } from "react";
import { ApiError, describeError } from "../../api/client";
import { Alert } from "../../components/ui/Alert";
import { useUploadFile } from "./api";
import {
  ALL_FIELDS,
  FIELD_LABELS,
  missingFields,
  OPTIONAL_FIELDS,
  parseCsvHeader,
  suggestMapping,
  toApiMapping,
  type CanonicalField,
  type Mapping,
} from "./columnMapping";

function uploadMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 413)
      return "That file is larger than the upload limit.";
    if (error.status === 415)
      return `That does not look like a CSV file. ${error.detail ?? "It must be UTF-8 text with a header row."}`;
    if (error.status === 422 && error.invalidFields.length > 0) {
      return error.invalidFields
        .map((f) => `${f.field_name}: ${f.message}`)
        .join("; ");
    }
  }
  return describeError(error);
}

export function UploadForm({ datasetId }: { datasetId: string }) {
  const upload = useUploadFile(datasetId);
  const [file, setFile] = useState<File | null>(null);
  const [header, setHeader] = useState<string[]>([]);
  const [mapping, setMapping] = useState<Mapping | null>(null);
  const [readError, setReadError] = useState<string | null>(null);

  async function onFile(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0] ?? null;
    setFile(chosen);
    setReadError(null);
    setMapping(null);
    if (!chosen) return;
    // Only the first 64 KB are read here, to find the column names.
    const columns = parseCsvHeader(await chosen.slice(0, 65536).text());
    if (columns.length < 2) {
      setReadError(
        "Could not find a header row with column names in this file.",
      );
      return;
    }
    setHeader(columns);
    setMapping(suggestMapping(columns));
  }

  const missing = mapping ? missingFields(mapping) : [];
  const ready = file !== null && mapping !== null && missing.length === 0;

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!file || !mapping || missing.length > 0) return;
    upload.mutate({ file, columnMapping: toApiMapping(mapping) });
  }

  return (
    <form className="card" onSubmit={onSubmit}>
      <h2>Upload a CSV file</h2>
      <p className="muted">
        One row per transaction, with a header row. The file is checked row by
        row after you start processing.
      </p>
      {upload.isError && (
        <Alert tone="error">{uploadMessage(upload.error)}</Alert>
      )}
      {readError && <Alert tone="error">{readError}</Alert>}
      <div className="field">
        <label htmlFor="file">CSV file</label>
        <input id="file" type="file" accept=".csv,text/csv" onChange={onFile} />
      </div>

      {mapping && (
        <fieldset style={{ border: 0, padding: 0, margin: "0 0 14px" }}>
          <legend style={{ fontWeight: 600, marginBottom: 6 }}>
            Which column holds what?
          </legend>
          <p className="hint">We matched what we could. Check each one.</p>
          {ALL_FIELDS.map((field: CanonicalField) => (
            <div className="field" key={field}>
              <label htmlFor={`map-${field}`}>{FIELD_LABELS[field]}</label>
              <select
                id={`map-${field}`}
                value={mapping[field]}
                onChange={(e) =>
                  setMapping({ ...mapping, [field]: e.target.value })
                }
              >
                <option value="">
                  {(OPTIONAL_FIELDS as readonly string[]).includes(field)
                    ? "— not in this file —"
                    : "— choose a column —"}
                </option>
                {header.map((column) => (
                  <option key={column} value={column}>
                    {column}
                  </option>
                ))}
              </select>
            </div>
          ))}
          {missing.length > 0 && (
            <Alert tone="warn">
              Still needed:{" "}
              {missing.map((field) => FIELD_LABELS[field]).join(", ")}.
            </Alert>
          )}
        </fieldset>
      )}

      <button
        className="btn btn-primary"
        type="submit"
        disabled={!ready || upload.isPending}
      >
        {upload.isPending ? "Uploading…" : "Upload file"}
      </button>
    </form>
  );
}
