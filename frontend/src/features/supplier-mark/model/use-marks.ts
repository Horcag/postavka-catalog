import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  MarksResponseDTO,
  SupplierMarkDTO,
  SupplierMarkPatchDTO,
} from "@/shared/api";
import { clearComparisonMarks, fetchMarks, upsertMark } from "../api/marks";

export const MARKS_QUERY_KEY = ["marks"] as const;

export function useSupplierMarks(enabled = true) {
  const queryClient = useQueryClient();

  const marksQuery = useQuery({
    queryKey: MARKS_QUERY_KEY,
    queryFn: fetchMarks,
    enabled,
    staleTime: 30_000,
  });

  const updateMutation = useMutation({
    mutationFn: ({ supplierId, patch }: { supplierId: string; patch: SupplierMarkPatchDTO }) =>
      upsertMark(supplierId, patch),
    onMutate: async ({ supplierId, patch }) => {
      await queryClient.cancelQueries({ queryKey: MARKS_QUERY_KEY });
      const previous = queryClient.getQueryData<MarksResponseDTO>(MARKS_QUERY_KEY);
      queryClient.setQueryData<MarksResponseDTO>(MARKS_QUERY_KEY, (current) => {
        const existing = current?.marks[supplierId];
        const optimistic: SupplierMarkDTO = {
          supplierId,
          isFavorite: patch.isFavorite ?? existing?.isFavorite ?? false,
          inComparison: patch.inComparison ?? existing?.inComparison ?? false,
          statusTag: patch.statusTag ?? existing?.statusTag ?? "",
          note: patch.note !== undefined ? patch.note : (existing?.note ?? ""),
          updatedAt: new Date().toISOString(),
        };
        return { marks: { ...(current?.marks ?? {}), [supplierId]: optimistic } };
      });
      return { previous };
    },
    onError: (_error, _variables, context) => {
      if (context?.previous) {
        queryClient.setQueryData(MARKS_QUERY_KEY, context.previous);
      }
    },
    onSuccess: (saved) => {
      queryClient.setQueryData<MarksResponseDTO>(MARKS_QUERY_KEY, (current) => ({
        marks: { ...(current?.marks ?? {}), [saved.supplierId]: saved },
      }));
    },
  });

  const clearComparisonMutation = useMutation({
    mutationFn: clearComparisonMarks,
    onSuccess: () => {
      queryClient.setQueryData<MarksResponseDTO>(MARKS_QUERY_KEY, (current) => {
        if (!current) return { marks: {} };
        const next: Record<string, SupplierMarkDTO> = {};
        for (const [id, mark] of Object.entries(current.marks)) {
          next[id] = { ...mark, inComparison: false };
        }
        return { marks: next };
      });
    },
  });

  const marks = marksQuery.data?.marks ?? {};
  const favoriteIds = new Set(
    Object.values(marks)
      .filter((m) => m.isFavorite)
      .map((m) => m.supplierId),
  );
  const comparisonIds = new Set(
    Object.values(marks)
      .filter((m) => m.inComparison)
      .map((m) => m.supplierId),
  );

  return {
    marks,
    favoriteIds,
    comparisonIds,
    isLoading: marksQuery.isLoading,
    isSaving: updateMutation.isPending,
    updateMark: (supplierId: string, patch: SupplierMarkPatchDTO) =>
      updateMutation.mutateAsync({ supplierId, patch }),
    clearComparison: () => clearComparisonMutation.mutateAsync(),
  };
}
