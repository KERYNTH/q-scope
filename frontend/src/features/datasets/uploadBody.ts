/** The multipart body for a dataset file upload: the file plus the confirmed column mapping. */
export function buildUploadBody(
  file: File,
  columnMapping: Record<string, string>,
): FormData {
  const form = new FormData();
  form.set("file", file);
  form.set("column_mapping", JSON.stringify(columnMapping));
  return form;
}
