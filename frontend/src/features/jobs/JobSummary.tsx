import { Alert } from "../../components/ui/Alert";
import type { Job } from "../datasets/api";

const nf = new Intl.NumberFormat();
const count = (value: number | null | undefined) =>
  value === null || value === undefined ? "—" : nf.format(value);

export function JobSummary({ job }: { job: Job }) {
  return (
    <>
      {job.status === "failed" && (
        <Alert tone="error">
          The import failed. {job.failure_message ?? "No reason was recorded."}
        </Alert>
      )}
      {(job.status === "queued" || job.status === "running") && (
        <p role="status">
          {job.status === "queued"
            ? "Waiting for a worker to pick this up…"
            : "Checking and importing rows…"}
        </p>
      )}
      <div className="stats">
        <div className="stat">
          <b>{count(job.total_row_count)}</b>rows read
        </div>
        <div className="stat">
          <b>{count(job.accepted_transaction_count)}</b>accepted
        </div>
        <div className="stat">
          <b>{count(job.rejected_row_count)}</b>rejected
        </div>
      </div>
    </>
  );
}
