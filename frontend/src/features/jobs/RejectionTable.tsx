import { useState } from "react";
import { describeError } from "../../api/client";
import { Alert } from "../../components/ui/Alert";
import { Pager } from "../../components/ui/Pager";
import { useRejections } from "../datasets/api";
import { REASONS } from "./reasons";

export function RejectionTable({
  jobId,
  truncated,
}: {
  jobId: string;
  truncated: boolean;
}) {
  const [page, setPage] = useState(1);
  const [reason, setReason] = useState("");
  const errors = useRejections(jobId, page);

  if (errors.isPending) return <p role="status">Loading rejected rows…</p>;
  if (errors.isError)
    return <Alert tone="error">{describeError(errors.error)}</Alert>;
  const { items, page: meta } = errors.data;
  const shown = reason
    ? items.filter((item) => item.error_code === reason)
    : items;

  return (
    <div>
      {truncated && (
        <Alert tone="warn">
          This file had more problems than are stored, so the list below is
          incomplete. The counts above are exact.
        </Alert>
      )}
      <div className="field" style={{ maxWidth: 320 }}>
        <label htmlFor="reason">Show only (this page)</label>
        <select
          id="reason"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        >
          <option value="">All reasons</option>
          {Object.entries(REASONS).map(([code, label]) => (
            <option key={code} value={code}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <table className="data">
        <thead>
          <tr>
            <th>Row</th>
            <th>Column</th>
            <th>Reason</th>
            <th>Value in the file</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((item) => (
            <tr
              key={`${item.row_number}-${item.field_name}-${item.error_code}`}
            >
              <td>{item.row_number}</td>
              <td>{item.field_name}</td>
              <td>{REASONS[item.error_code] ?? item.message}</td>
              <td className="mono">{item.offending_value ?? "—"}</td>
            </tr>
          ))}
          {shown.length === 0 && (
            <tr>
              <td colSpan={4} className="muted">
                Nothing matches on this page.
              </td>
            </tr>
          )}
        </tbody>
      </table>
      <Pager
        page={page}
        pageSize={meta.page_size}
        total={meta.total_item_count}
        onPage={setPage}
      />
    </div>
  );
}
