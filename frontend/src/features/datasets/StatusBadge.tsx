import { Badge } from "../../components/ui/Badge";
import type { Dataset } from "./api";

const LABELS: Record<Dataset["status"], string> = {
  created: "Waiting for file",
  uploaded: "File uploaded",
  processing: "Processing",
  ready: "Ready",
  failed: "Import failed",
};

export function StatusBadge({ status }: { status: Dataset["status"] }) {
  const tone =
    status === "ready"
      ? "good"
      : status === "failed"
        ? "bad"
        : status === "processing"
          ? "warn"
          : "neutral";
  return <Badge tone={tone}>{LABELS[status]}</Badge>;
}
