import {
  apiRequest,
  type MarksResponseDTO,
  type SupplierMarkDTO,
  type SupplierMarkPatchDTO,
} from "@/shared/api";

export function fetchMarks(): Promise<MarksResponseDTO> {
  return apiRequest<MarksResponseDTO>("marks");
}

export function upsertMark(
  supplierId: string,
  patch: SupplierMarkPatchDTO,
): Promise<SupplierMarkDTO> {
  return apiRequest<SupplierMarkDTO>(`marks/${encodeURIComponent(supplierId)}`, {
    method: "PUT",
    body: patch,
  });
}

export function clearComparisonMarks(): Promise<{ cleared: number }> {
  return apiRequest<{ cleared: number }>("marks/clear-comparison", { method: "POST" });
}
