import { Loader2, Sparkles } from "lucide-react";
import { ApiError, type PromoteCandidateResponseDTO } from "@/shared/api";
import { Button } from "@/shared/ui";
import { useInspectCandidate } from "../model/use-inspect-candidate";

export interface InspectButtonProps {
  candidateId: string;
  label?: string;
  onResult?: (result: PromoteCandidateResponseDTO) => void;
  onError?: (message: string) => void;
}

export function InspectButton({
  candidateId,
  label = "Проверить сайт (Luna AI)",
  onResult,
  onError,
}: InspectButtonProps) {
  const mutation = useInspectCandidate();

  const handleClick = async () => {
    try {
      const result = await mutation.mutateAsync(candidateId);
      onResult?.(result);
    } catch (error) {
      const message =
        error instanceof ApiError ? error.detail : "Не удалось выполнить проверку сайта";
      onError?.(message);
    }
  };

  return (
    <Button size="sm" variant="secondary" onClick={handleClick} disabled={mutation.isPending}>
      {mutation.isPending ? (
        <Loader2 className="h-3.5 w-3.5 animate-spin" />
      ) : (
        <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
      )}
      <span>{mutation.isPending ? "Проверяем сайт..." : label}</span>
    </Button>
  );
}
