import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api, ApiError, unwrap } from "../../api/client";
import { buildUploadBody } from "./uploadBody";
import type { components } from "../../types/apiSchema";

export type Dataset = components["schemas"]["DatasetResponse"];
export type Job = components["schemas"]["JobResponse"];

const ACTIVE_JOB = new Set(["queued", "running"]);
export const isJobActive = (job: Job | undefined) =>
  job !== undefined && ACTIVE_JOB.has(job.status);

/** Poll quickly at first, then slow down: 1s, 1.5s, 2.3s … up to 5s. */
const backoff = (updates: number) => Math.min(5000, 1000 * 1.5 ** updates);

export function useDatasets(page: number, pageSize = 20) {
  return useQuery({
    queryKey: ["datasets", page, pageSize],
    queryFn: () =>
      unwrap(
        api.GET("/datasets", {
          params: { query: { page_number: page, page_size: pageSize } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useDataset(datasetId: string) {
  return useQuery({
    queryKey: ["dataset", datasetId],
    queryFn: () =>
      unwrap(
        api.GET("/datasets/{dataset_id}", {
          params: { path: { dataset_id: datasetId } },
        }),
      ),
    retry: (count, error) =>
      !(error instanceof ApiError && error.status === 404) && count < 2,
    refetchInterval: (query) =>
      query.state.data?.status === "processing"
        ? backoff(query.state.dataUpdateCount)
        : false,
  });
}

/** The newest job of a dataset; polls while it is queued or running. */
export function useLatestJob(datasetId: string) {
  return useQuery({
    queryKey: ["dataset-jobs", datasetId],
    queryFn: async () => {
      const page = await unwrap(
        api.GET("/datasets/{dataset_id}/jobs", {
          params: {
            path: { dataset_id: datasetId },
            query: { page_number: 1, page_size: 1 },
          },
        }),
      );
      return page.items[0] ?? null;
    },
    refetchInterval: (query) =>
      isJobActive(query.state.data ?? undefined)
        ? backoff(query.state.dataUpdateCount)
        : false,
  });
}

export function useRejections(jobId: string | undefined, page: number) {
  return useQuery({
    queryKey: ["job-errors", jobId, page],
    enabled: jobId !== undefined,
    queryFn: () =>
      unwrap(
        api.GET("/jobs/{job_id}/validation-errors", {
          params: {
            path: { job_id: jobId! },
            query: { page_number: page, page_size: 25 },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useCreateDataset() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (name: string) =>
      unwrap(api.POST("/datasets", { body: { name } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["datasets"] }),
  });
}

export function useUploadFile(datasetId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      file,
      columnMapping,
    }: {
      file: File;
      columnMapping: Record<string, string>;
    }) =>
      unwrap(
        api.POST("/datasets/{dataset_id}/upload", {
          params: { path: { dataset_id: datasetId } },
          body: { file: file as unknown as string },
          bodySerializer: () => buildUploadBody(file, columnMapping),
        }),
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["dataset", datasetId] }),
  });
}

export function useProcessDataset(datasetId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/datasets/{dataset_id}/process", {
          params: { path: { dataset_id: datasetId } },
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["dataset", datasetId] });
      void queryClient.invalidateQueries({
        queryKey: ["dataset-jobs", datasetId],
      });
    },
  });
}
