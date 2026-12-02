export interface EvidenceItem {
  url?: string;
  quote?: string;
  additionalQuotes?: string[];
  checkedAt?: string;
  checkedAtTime?: string;
  method?: string;
  value?: string;
  items?: EvidenceItem[];
}

export interface SupplierOffer {
  name: string;
  category?: string;
  unit: string;
  priceRub: number;
  minimum?: string;
  priceDate?: string;
  sourceUrl: string;
}

export interface DocumentLink {
  url: string;
  label?: string;
}

export interface ReputationLink {
  url: string;
  label?: string;
  kind: "map" | "business_directory";
  checkedAt?: string;
  source?: string;
}

export interface SourceLink {
  url: string;
  label?: string;
  kind?: string;
}

export interface FieldWarning {
  field: string;
  lastSeenAt: string;
}

export interface SupplierDTO {
  id: string;
  name: string;
  city?: string | null;
  description?: string;
  categories: string[];
  regions: string[];
  products: string[];
  productsByCategory?: Record<string, string[]>;
  minimum?: string | null;
  price?: string | null;
  priceNote?: string | null;
  delivery?: string | null;
  documents?: string | null;
  phone?: string | null;
  email?: string | null;
  website?: string | null;
  checkedAt?: string | null;
  checkedAtTime?: string | null;
  lastAttemptedAt?: string | null;
  lastAttemptedAtTime?: string | null;
  sourceStatus?: string | null;
  sourceError?: string | null;
  documentStatus?: string | null;
  priceListDate?: string | null;
  priceDate?: string | null;
  acquisition?: string | null;
  discoveryId?: string | null;
  discoverySourceUrl?: string | null;
  sourceUrl?: string | null;
  offers?: SupplierOffer[];
  evidence?: Record<string, EvidenceItem>;
  fieldWarnings?: FieldWarning[];
  documentLinks?: DocumentLink[];
  reputationLinks?: ReputationLink[];
  sources?: SourceLink[];
  modelReview?: {
    mode?: string;
    model?: string;
    usedForAdmission?: boolean;
  };
}

export interface CatalogResponseDTO {
  updatedAt: string;
  suppliers: SupplierDTO[];
  total?: number;
}

export interface DiscoveryCandidateDTO {
  id: string;
  name: string;
  city?: string | null;
  originRegion?: string | null;
  description?: string | null;
  category?: string | null;
  categories?: string[];
  products?: string[];
  level?: "profile" | "index";
  profileStatus?: string | null;
  profileCheckedAt?: string | null;
  sourceUrl: string;
  sourceName?: string | null;
  website?: string | null;
}

export interface DiscoverySearchResponseDTO {
  updatedAt: string;
  candidates: DiscoveryCandidateDTO[];
  total: number;
  offset: number;
  limit: number;
}

export interface UserSummaryDTO {
  id: number;
  username: string;
  displayName: string;
  role: "admin" | "buyer";
  isActive: boolean;
  dailyLlmLimit: number;
  llmUsedToday: number;
  createdAt: string;
  lastLoginAt?: string | null;
}

export interface AuthMeResponseDTO {
  authenticated: boolean;
  user: UserSummaryDTO | null;
  llmConfigured: boolean;
}

export type SupplierStatusTag = "" | "shortlisted" | "contacted" | "rejected";

export interface SupplierMarkDTO {
  supplierId: string;
  isFavorite: boolean;
  inComparison: boolean;
  statusTag: SupplierStatusTag;
  note: string;
  updatedAt: string;
}

export interface SupplierMarkPatchDTO {
  isFavorite?: boolean;
  inComparison?: boolean;
  statusTag?: SupplierStatusTag;
  note?: string;
}

export interface MarksResponseDTO {
  marks: Record<string, SupplierMarkDTO>;
}

export interface AdminUserDTO extends UserSummaryDTO {
  favoritesCount: number;
  notesCount: number;
  comparisonCount: number;
}

export interface AdminUserCreateDTO {
  username: string;
  displayName: string;
  password: string;
  role: "admin" | "buyer";
  dailyLlmLimit: number;
}

export interface AdminUserUpdateDTO {
  displayName?: string;
  password?: string;
  role?: "admin" | "buyer";
  isActive?: boolean;
  dailyLlmLimit?: number;
}

export interface LlmAuditDTO {
  id: number;
  username: string;
  candidateId: string;
  candidateName: string;
  provider: string;
  model: string;
  outcome: string;
  llmStatus: string;
  promptTokens: number;
  completionTokens: number;
  elapsedMs: number;
  reason: string;
  createdAt: string;
}

export interface AdmissionGateDTO {
  key: string;
  label: string;
  passed: boolean;
  detail: string;
}

export interface ModelProposalDTO {
  field: string;
  value: string;
  quote: string;
  url: string;
}

export interface InspectOutcomeDTO {
  id?: string;
  name?: string;
  status?: string;
  reason?: string | null;
  pages?: number | null;
  catalogId?: string | null;
  visitedUrls?: string[];
  modelProposals?: ModelProposalDTO[];
  gates?: AdmissionGateDTO[];
  model?: {
    provider?: string;
    model?: string;
    status?: string;
    elapsedMs?: number;
    prompt_tokens?: number;
    completion_tokens?: number;
    verifiedProposals?: number;
    rejected?: number;
    usedFields?: string[];
    mode?: string;
  };
}

export interface PromoteCandidateResponseDTO {
  candidateId: string;
  outcome: InspectOutcomeDTO | null;
  status: string;
  reason?: string | null;
  llmRemainingToday?: number | null;
}

export interface AdminSupplierCreateDTO {
  name: string;
  city: string;
  description: string;
  categories: string[];
  regions: string[];
  products: string[];
  minimum: string;
  price: string;
  delivery: string;
  documents: string;
  phone: string;
  email: string;
  website: string;
  sourceNote: string;
}

export interface HiddenSupplierDTO {
  supplierId: string;
  supplierName: string;
  hiddenBy: string;
  hiddenAt: string;
}

export interface ServiceStatusDTO {
  state: string;
  counts: Record<string, number | null>;
  catalogUpdatedAt?: string | null;
  discoveryUpdatedAt?: string | null;
  lastSuccessfulAt?: string | null;
  llmConfigured: boolean;
  lastSourceAttempt?: {
    startedAt?: string;
    finishedAt?: string;
    status?: string;
    stages?: Record<string, { status?: string; reason?: string | null }>;
  } | null;
  lastPromotionAttempt?: {
    startedAt?: string;
    finishedAt?: string;
    status?: string;
    stages?: Record<string, { status?: string; reason?: string | null; attempted?: number }>;
  } | null;
  schedule?: { intervalHours?: number | null; nextAt?: string | null; active?: boolean | null };
  promotionSchedule?: { intervalHours?: number | null; nextAt?: string | null; active?: boolean | null };
}
