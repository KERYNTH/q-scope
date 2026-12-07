import { createBrowserRouter, Navigate } from "react-router";
import { AppShell } from "../components/AppShell";
import { LoginPage } from "../features/auth/LoginPage";
import { RequireAuth } from "../features/auth/RequireAuth";
import { DatasetDetailPage } from "../features/datasets/DatasetDetailPage";
import { DatasetsPage } from "../features/datasets/DatasetsPage";
import { NewDatasetPage } from "../features/datasets/NewDatasetPage";

export const routes = [
  { path: "/login", element: <LoginPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [
          { path: "/", element: <Navigate to="/datasets" replace /> },
          { path: "/datasets", element: <DatasetsPage /> },
          { path: "/datasets/new", element: <NewDatasetPage /> },
          { path: "/datasets/:datasetId", element: <DatasetDetailPage /> },
          { path: "*", element: <Navigate to="/datasets" replace /> },
        ],
      },
    ],
  },
];

export const createRouter = () => createBrowserRouter(routes);
