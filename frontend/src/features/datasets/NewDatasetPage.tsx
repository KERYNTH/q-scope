import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router";
import { describeError } from "../../api/client";
import { Alert } from "../../components/ui/Alert";
import { useAuth } from "../auth/authContext";
import { useCreateDataset } from "./api";

export function NewDatasetPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const create = useCreateDataset();
  const [name, setName] = useState("");

  if (user?.role === "viewer") return <Navigate to="/datasets" replace />;

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    create.mutate(name.trim(), {
      onSuccess: (dataset) => navigate(`/datasets/${dataset.dataset_id}`),
    });
  }

  return (
    <>
      <h1>New dataset</h1>
      <form className="card" style={{ maxWidth: 480 }} onSubmit={onSubmit}>
        {create.isError && (
          <Alert tone="error">{describeError(create.error)}</Alert>
        )}
        <div className="field">
          <label htmlFor="name">Name</label>
          <input
            id="name"
            required
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <span className="hint">
            Using the same name again creates the next version of that dataset.
            You will upload the file on the next screen.
          </span>
        </div>
        <button
          className="btn btn-primary"
          type="submit"
          disabled={create.isPending}
        >
          {create.isPending ? "Creating…" : "Create dataset"}
        </button>
      </form>
    </>
  );
}
