import { Link, useParams } from "react-router";
import { ApiError, describeError } from "../../api/client";
import { Alert } from "../../components/ui/Alert";
import { useAuth } from "../auth/authContext";
import { JobSummary } from "../jobs/JobSummary";
import { RejectionTable } from "../jobs/RejectionTable";
import {
  useDataset,
  useLatestJob,
  useProcessDataset,
  type Dataset,
} from "./api";
import { StatusBadge } from "./StatusBadge";
import { UploadForm } from "./UploadForm";

const STEPS = ["Created", "File uploaded", "Processing", "Ready"] as const;

function stepStates(status: Dataset["status"]): string[] {
  if (status === "failed") return ["done", "done", "failed", "pending"];
  const current = { created: 0, uploaded: 1, processing: 2, ready: 3 }[status];
  return STEPS.map((_, i) =>
    i < current || status === "ready"
      ? "done"
      : i === current
        ? "current"
        : "pending",
  );
}

export function DatasetDetailPage() {
  const { datasetId = "" } = useParams();
  const { user } = useAuth();
  const dataset = useDataset(datasetId);
  const job = useLatestJob(datasetId);
  const process = useProcessDataset(datasetId);
  const canWrite = user?.role === "admin" || user?.role === "researcher";

  if (dataset.isPending) return <p role="status">Loading…</p>;
  if (dataset.isError) {
    const notFound =
      dataset.error instanceof ApiError && dataset.error.status === 404;
    return (
      <>
        <Alert tone="error">
          {notFound
            ? "This dataset does not exist."
            : describeError(dataset.error)}
        </Alert>
        <Link to="/datasets">Back to datasets</Link>
      </>
    );
  }

  const data = dataset.data;
  const latestJob = job.data ?? null;
  const hasFile = data.status !== "created";
  const busy = data.status === "processing";
  const states = stepStates(data.status);

  return (
    <>
      <p>
        <Link to="/datasets">← Datasets</Link>
      </p>
      <div className="page-head">
        <div>
          <h1>
            {data.name} <span className="muted">v{data.version_number}</span>
          </h1>
          <StatusBadge status={data.status} />
          {data.original_file_name && (
            <span className="muted"> · {data.original_file_name}</span>
          )}
        </div>
        {canWrite && hasFile && (
          <button
            className="btn btn-primary"
            disabled={busy || process.isPending}
            onClick={() => process.mutate()}
          >
            {busy
              ? "Processing…"
              : data.status === "ready"
                ? "Process again"
                : data.status === "failed"
                  ? "Try again"
                  : "Process dataset"}
          </button>
        )}
      </div>

      <ol className="steps" aria-label="Progress">
        {STEPS.map((label, i) => (
          <li key={label} data-state={states[i]}>
            {label}
          </li>
        ))}
      </ol>

      {process.isError &&
        !(
          process.error instanceof ApiError &&
          process.error.errorCode === "JOB_ALREADY_ACTIVE"
        ) && <Alert tone="error">{describeError(process.error)}</Alert>}

      {data.status === "created" &&
        (canWrite ? (
          <UploadForm datasetId={datasetId} />
        ) : (
          <p className="muted">
            No file has been uploaded to this dataset yet.
          </p>
        ))}

      {latestJob && (
        <section className="card" aria-labelledby="job-heading">
          <h2 id="job-heading">Latest import</h2>
          <JobSummary job={latestJob} />
          {(latestJob.rejected_row_count ?? 0) > 0 &&
            latestJob.status !== "running" && (
              <>
                <h3>Rejected rows</h3>
                <RejectionTable
                  jobId={latestJob.job_id}
                  truncated={latestJob.validation_errors_truncated}
                />
              </>
            )}
          {latestJob.status === "succeeded" &&
            latestJob.rejected_row_count === 0 && (
              <p className="muted">Every row was accepted.</p>
            )}
        </section>
      )}
    </>
  );
}
