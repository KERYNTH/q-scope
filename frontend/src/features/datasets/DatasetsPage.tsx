import { useState } from "react";
import { Link } from "react-router";
import { describeError } from "../../api/client";
import { Alert } from "../../components/ui/Alert";
import { Pager } from "../../components/ui/Pager";
import { useAuth } from "../auth/authContext";
import { useDatasets } from "./api";
import { StatusBadge } from "./StatusBadge";

export function DatasetsPage() {
  const { user } = useAuth();
  const [page, setPage] = useState(1);
  const datasets = useDatasets(page);
  const canWrite = user?.role === "admin" || user?.role === "researcher";

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Datasets</h1>
          <p className="muted">Transaction files you have imported.</p>
        </div>
        {canWrite && (
          <Link className="btn btn-primary" to="/datasets/new">
            New dataset
          </Link>
        )}
      </div>

      {datasets.isError && (
        <Alert tone="error">{describeError(datasets.error)}</Alert>
      )}
      {datasets.isPending && <p role="status">Loading datasets…</p>}
      {datasets.data && datasets.data.items.length === 0 && (
        <div className="card">
          <h2>No datasets yet</h2>
          <p className="muted">
            {canWrite
              ? "Create a dataset, then upload a CSV file of transactions."
              : "Ask a researcher or administrator to import one."}
          </p>
        </div>
      )}
      {datasets.data && datasets.data.items.length > 0 && (
        <div className="card">
          <table className="data">
            <thead>
              <tr>
                <th>Name</th>
                <th>Version</th>
                <th>Status</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {datasets.data.items.map((dataset) => (
                <tr key={dataset.dataset_id}>
                  <td>
                    <Link to={`/datasets/${dataset.dataset_id}`}>
                      {dataset.name}
                    </Link>
                  </td>
                  <td>v{dataset.version_number}</td>
                  <td>
                    <StatusBadge status={dataset.status} />
                  </td>
                  <td>{new Date(dataset.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager
            page={page}
            pageSize={datasets.data.page.page_size}
            total={datasets.data.page.total_item_count}
            onPage={setPage}
          />
        </div>
      )}
    </>
  );
}
