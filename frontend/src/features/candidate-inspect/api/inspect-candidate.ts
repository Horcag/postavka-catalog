import { apiRequest, type PromoteCandidateResponseDTO } from "@/shared/api";

export function inspectCandidateRequest(candidateId: string): Promise<PromoteCandidateResponseDTO> {
  return apiRequest<PromoteCandidateResponseDTO>("discovery/inspect", {
    method: "POST",
    body: { candidateId },
  });
}
