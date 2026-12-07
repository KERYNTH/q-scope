import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { session } from "../api/client";
import { renderApp } from "./renderApp";
import {
  BASE,
  http,
  HttpResponse,
  problem,
  researcher,
  server,
} from "./server";

// jsdom's FormData cannot travel through Node's fetch, so the form builder is replaced here
// (and tested on its own in uploadBody.test.ts); this file checks what it was asked to build.
const built = vi.hoisted(() => ({
  calls: [] as [File, Record<string, string>][],
}));
vi.mock("../features/datasets/uploadBody", () => ({
  buildUploadBody: (file: File, mapping: Record<string, string>) => {
    built.calls.push([file, mapping]);
    return new URLSearchParams();
  },
}));

const DATASET_ID = "22222222-2222-4222-8222-222222222222";
const JOB_ID = "33333333-3333-4333-8333-333333333333";

const dataset = (status: string, extra = {}) => ({
  dataset_id: DATASET_ID,
  owner_user_id: researcher.user_id,
  name: "payments",
  version_number: 1,
  status,
  original_file_name: status === "created" ? null : "payments.csv",
  source_file_sha256: null,
  column_mapping: null,
  created_at: "2026-12-01T10:00:00Z",
  ...extra,
});

const job = (status: string, extra = {}) => ({
  job_id: JOB_ID,
  dataset_id: DATASET_ID,
  status,
  started_at: null,
  finished_at: null,
  total_row_count: null,
  accepted_transaction_count: null,
  rejected_row_count: null,
  validation_errors_truncated: false,
  failure_message: null,
  resulting_graph_id: null,
  created_at: "2026-12-01T10:01:00Z",
  ...extra,
});

const page = (items: unknown[], total = items.length, size = 20) => ({
  items,
  page: { page_number: 1, page_size: size, total_item_count: total },
});

beforeEach(() => {
  built.calls.length = 0;
  session.set("tok");
  server.use(http.get(`${BASE}/auth/me`, () => HttpResponse.json(researcher)));
});

describe("datasets list", () => {
  it("lists datasets with their status", async () => {
    server.use(
      http.get(`${BASE}/datasets`, () =>
        HttpResponse.json(page([dataset("ready")])),
      ),
    );
    renderApp("/datasets");
    const link = await screen.findByRole("link", { name: "payments" });
    expect(link).toHaveAttribute("href", `/datasets/${DATASET_ID}`);
    expect(screen.getByText("Ready")).toBeInTheDocument();
  });

  it("explains an API failure in words", async () => {
    server.use(
      http.get(`${BASE}/datasets`, () =>
        problem(503, "SERVICE_UNAVAILABLE", "Service unavailable"),
      ),
    );
    renderApp("/datasets");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Service unavailable",
    );
  });

  it("creates a dataset and goes to its page", async () => {
    server.use(
      http.post(`${BASE}/datasets`, async ({ request }) => {
        expect(await request.json()).toEqual({ name: "payments" });
        return HttpResponse.json(dataset("created"), { status: 201 });
      }),
      http.get(`${BASE}/datasets/${DATASET_ID}`, () =>
        HttpResponse.json(dataset("created")),
      ),
      http.get(`${BASE}/datasets/${DATASET_ID}/jobs`, () =>
        HttpResponse.json(page([])),
      ),
    );
    renderApp("/datasets/new");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Name"), "payments");
    await user.click(screen.getByRole("button", { name: "Create dataset" }));
    expect(
      await screen.findByRole("heading", { name: /payments/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Upload a CSV file" }),
    ).toBeInTheDocument();
  });
});

describe("upload", () => {
  const csv = (header: string) =>
    new File([`${header}\nT1,A,B,10.00,USD,2020-01-01\n`], "payments.csv", {
      type: "text/csv",
    });

  let uploaded = false;
  function openUpload() {
    uploaded = false;
    server.use(
      http.get(`${BASE}/datasets/${DATASET_ID}`, () =>
        HttpResponse.json(dataset(uploaded ? "uploaded" : "created")),
      ),
      http.get(`${BASE}/datasets/${DATASET_ID}/jobs`, () =>
        HttpResponse.json(page([])),
      ),
    );
    renderApp(`/datasets/${DATASET_ID}`);
  }

  it("suggests a column mapping and sends the one the user confirms", async () => {
    openUpload();
    server.use(
      http.post(`${BASE}/datasets/${DATASET_ID}/upload`, () => {
        uploaded = true;
        return HttpResponse.json(dataset("uploaded"));
      }),
    );
    const user = userEvent.setup();
    await user.upload(
      await screen.findByLabelText("CSV file"),
      csv("id,from_account,to_account,amt,ccy,when,kind,branch"),
    );
    // Matched automatically from common names.
    expect(await screen.findByLabelText("Amount")).toHaveValue("amt");
    expect(screen.getByLabelText("Type (optional)")).toHaveValue("kind");
    await user.click(screen.getByRole("button", { name: "Upload file" }));
    await screen.findByText("File uploaded", { selector: ".badge" });
    expect(built.calls).toHaveLength(1);
    const [file, mapping] = built.calls[0]!;
    expect(file.name).toBe("payments.csv");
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

  it("will not upload until every required field has a column", async () => {
    openUpload();
    const user = userEvent.setup();
    await user.upload(
      await screen.findByLabelText("CSV file"),
      csv("id,amount"),
    );
    expect(await screen.findByText(/Still needed/)).toHaveTextContent(
      "Sending account",
    );
    expect(screen.getByRole("button", { name: "Upload file" })).toBeDisabled();
  });

  it.each([
    [413, "FILE_TOO_LARGE", "File too large", "larger than the upload limit"],
    [
      415,
      "UNSUPPORTED_FILE_TYPE",
      "Unsupported file",
      "does not look like a CSV",
    ],
  ])("explains a %i answer", async (status, code, title, expected) => {
    openUpload();
    server.use(
      http.post(`${BASE}/datasets/${DATASET_ID}/upload`, () =>
        problem(status, code, title),
      ),
    );
    const user = userEvent.setup();
    await user.upload(
      await screen.findByLabelText("CSV file"),
      csv(
        "transaction_id,source_account,destination_account,amount,currency,timestamp",
      ),
    );
    await user.click(
      await screen.findByRole("button", { name: "Upload file" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(expected);
  });

  it("shows which field the server rejected on a 422", async () => {
    openUpload();
    server.use(
      http.post(`${BASE}/datasets/${DATASET_ID}/upload`, () =>
        problem(422, "VALIDATION_FAILED", "Invalid upload", {
          invalid_fields: [
            {
              field_name: "amount",
              message: "column 'amount' is not in the file",
            },
          ],
        }),
      ),
    );
    const user = userEvent.setup();
    await user.upload(
      await screen.findByLabelText("CSV file"),
      csv(
        "transaction_id,source_account,destination_account,amount,currency,timestamp",
      ),
    );
    await user.click(
      await screen.findByRole("button", { name: "Upload file" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "amount: column 'amount' is not in the file",
    );
  });
});

describe("processing", () => {
  it("polls the job and then shows the counts and every rejected row", async () => {
    let started = false;
    let jobPolls = 0;
    const rejections = [
      {
        row_number: 2,
        field_name: "amount",
        error_code: "INVALID_DECIMAL",
        message: "x",
        offending_value: "ten",
      },
      {
        row_number: 3,
        field_name: "amount",
        error_code: "NEGATIVE_AMOUNT",
        message: "x",
        offending_value: "-5",
      },
      {
        row_number: 4,
        field_name: "source_account",
        error_code: "SELF_TRANSFER",
        message: "x",
        offending_value: null,
      },
    ];
    const finished = job("succeeded", {
      total_row_count: 14,
      accepted_transaction_count: 3,
      rejected_row_count: 11,
      resulting_graph_id: "44444444-4444-4444-8444-444444444444",
    });
    server.use(
      http.get(`${BASE}/datasets/${DATASET_ID}`, () =>
        HttpResponse.json(
          dataset(
            !started ? "uploaded" : jobPolls >= 2 ? "ready" : "processing",
          ),
        ),
      ),
      http.post(`${BASE}/datasets/${DATASET_ID}/process`, () => {
        started = true;
        return HttpResponse.json(job("queued"), { status: 202 });
      }),
      http.get(`${BASE}/datasets/${DATASET_ID}/jobs`, () => {
        if (!started) return HttpResponse.json(page([]));
        jobPolls += 1;
        return HttpResponse.json(
          page([jobPolls >= 2 ? finished : job("running")]),
        );
      }),
      http.get(`${BASE}/jobs/${JOB_ID}/validation-errors`, () =>
        HttpResponse.json(page(rejections, 11, 25)),
      ),
    );
    renderApp(`/datasets/${DATASET_ID}`);
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", { name: "Process dataset" }),
    );

    expect(
      await screen.findByText(/Checking and importing rows/),
    ).toBeInTheDocument();
    const stats = (await screen.findByText("rows read")).closest(
      ".stats",
    ) as HTMLElement;
    // Shows "—" while the job runs, then the exact counts once it has finished.
    expect(
      await within(stats).findByText("14", {}, { timeout: 8000 }),
    ).toBeInTheDocument();
    expect(within(stats).getByText("3")).toBeInTheDocument();
    expect(within(stats).getByText("11")).toBeInTheDocument();

    expect(
      await screen.findByRole("cell", { name: "Not a valid number" }),
    ).toBeInTheDocument();
    expect(screen.getByText("ten")).toBeInTheDocument();

    await user.selectOptions(
      screen.getByLabelText("Show only (this page)"),
      "SELF_TRANSFER",
    );
    expect(
      screen.queryByRole("cell", { name: "Not a valid number" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("cell", {
        name: "Sender and receiver are the same account",
      }),
    ).toBeInTheDocument();
  }, 20000);

  it("shows why a failed import failed", async () => {
    server.use(
      http.get(`${BASE}/datasets/${DATASET_ID}`, () =>
        HttpResponse.json(dataset("failed")),
      ),
      http.get(`${BASE}/datasets/${DATASET_ID}/jobs`, () =>
        HttpResponse.json(
          page([job("failed", { failure_message: "Every row was rejected." })]),
        ),
      ),
    );
    renderApp(`/datasets/${DATASET_ID}`);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Every row was rejected.",
    );
    expect(
      screen.getByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
  });

  it("hides write actions from a viewer", async () => {
    server.use(
      http.get(`${BASE}/auth/me`, () =>
        HttpResponse.json({ ...researcher, role: "viewer" }),
      ),
      http.get(`${BASE}/datasets/${DATASET_ID}`, () =>
        HttpResponse.json(dataset("uploaded")),
      ),
      http.get(`${BASE}/datasets/${DATASET_ID}/jobs`, () =>
        HttpResponse.json(page([])),
      ),
    );
    renderApp(`/datasets/${DATASET_ID}`);
    await screen.findByRole("heading", { name: /payments/ });
    expect(
      screen.queryByRole("button", { name: "Process dataset" }),
    ).not.toBeInTheDocument();
  });

  it("says so when the dataset does not exist", async () => {
    server.use(
      http.get(`${BASE}/datasets/${DATASET_ID}`, () =>
        problem(404, "RESOURCE_NOT_FOUND", "Dataset not found"),
      ),
    );
    renderApp(`/datasets/${DATASET_ID}`);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This dataset does not exist.",
    );
  });
});
