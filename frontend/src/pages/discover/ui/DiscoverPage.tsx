import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ExternalLink, Search, Sparkles } from "lucide-react";
import { InspectButton, InspectResultPanel } from "@/features/candidate-inspect";
import {
  apiRequest,
  type AdminSupplierCreateDTO,
  type DiscoveryCandidateDTO,
  type DiscoverySearchResponseDTO,
  type PromoteCandidateResponseDTO,
  type SupplierDTO,
} from "@/shared/api";
import { useAuth } from "@/shared/auth";
import { formattedDate, safeWebsite } from "@/shared/lib";
import { Badge, Button, EmptyState } from "@/shared/ui";

export interface DiscoverPageProps {
  initialQuery?: string;
  suppliers: SupplierDTO[];
  onOpenSupplier: (supplier: SupplierDTO) => void;
  onOpenSupplierById: (supplierId: string) => void;
}

const PAGE_SIZE = 24;

export function DiscoverPage({
  initialQuery = "",
  suppliers,
  onOpenSupplier,
  onOpenSupplierById,
}: DiscoverPageProps) {
  const { user, llmConfigured } = useAuth();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState(initialQuery);
  const [city, setCity] = useState("");
  const [profilesOnly, setProfilesOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [results, setResults] = useState<Record<string, PromoteCandidateResponseDTO>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  const searchQuery = useQuery({
    queryKey: ["discovery", "search", query, city, profilesOnly, page],
    queryFn: ({ signal }) =>
      apiRequest<DiscoverySearchResponseDTO>("discovery/search", {
        query: {
          q: query.trim(),
          city: city.trim(),
          level: profilesOnly ? "profile" : "",
          has_website: profilesOnly ? "true" : "",
          limit: PAGE_SIZE,
          offset: (page - 1) * PAGE_SIZE,
        },
        signal,
      }),
    placeholderData: (prev) => prev,
  });

  const manualApproveMutation = useMutation({
    mutationFn: (payload: AdminSupplierCreateDTO) =>
      apiRequest<SupplierDTO>("admin/suppliers", { method: "POST", body: payload }),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["catalog"] });
      onOpenSupplier(created);
    },
  });

  const data = searchQuery.data;
  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const candidates = data?.candidates ?? [];
  const isAdmin = user?.role === "admin";

  const handleManualApprove = (
    item: DiscoveryCandidateDTO,
    inspectRes: PromoteCandidateResponseDTO,
  ) => {
    const proposals = inspectRes.outcome?.modelProposals ?? [];
    const byField = (field: string) =>
      proposals.find((p) => p.field === field)?.value ?? "";
    const extractedProducts = proposals
      .filter((p) => p.field === "products")
      .map((p) => p.value);

    manualApproveMutation.mutate({
      name: byField("identity") || item.name,
      city: item.city ?? "",
      description: item.description ?? "Добавлен администратором из реестра Продэкспо",
      categories: item.categories?.length ? item.categories : item.category ? [item.category] : [],
      regions: item.originRegion ? [item.originRegion] : item.city ? [item.city] : [],
      products: extractedProducts.length ? extractedProducts : (item.products ?? []),
      minimum: byField("minimum"),
      price: "",
      delivery: byField("delivery"),
      documents: "",
      phone: byField("phone"),
      email: byField("email"),
      website: item.website ?? item.sourceUrl,
      sourceNote: `Добавлен из реестра Продэкспо (${item.id}) после ручной проверки администратором`,
    });
  };

  const remainingQuota =
    isAdmin
      ? "без ограничений (админ)"
      : `${Math.max(0, (user?.dailyLlmLimit ?? 0) - (user?.llmUsedToday ?? 0))} из ${user?.dailyLlmLimit ?? 0} сегодня`;

  return (
    <section className="pt-6 space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-4xl font-semibold tracking-tight text-[var(--ink)]">Найти ещё</h1>
          <p className="mt-1.5 max-w-2xl text-sm text-[var(--soft)]">
            Реестр российских участников выставки «Продэкспо». Нажмите «Проверить сайт (Luna AI)»,
            чтобы агент LangGraph + GPT-6 Luna прочитал сайт компании, показал найденные факты и
            при прохождении всех 5 критериев автоматически добавил поставщика в основной каталог.
          </p>
        </div>
        <div className="text-xs text-[var(--mute)] border border-[var(--rule)] rounded-[3px] bg-[var(--paper)] px-3 py-2">
          <div className="flex items-center gap-1.5 font-medium text-[var(--ink)]">
            <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span>Luna AI: {llmConfigured ? "подключена (gpt-6-luna)" : "режим правил"}</span>
          </div>
          <div className="mt-0.5">Лимит проверок: {remainingQuota}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 border-t-2 border-b border-[var(--ink)] border-b-[var(--rule)] py-3.5">
        <label className="relative block">
          <span className="block text-xs text-[var(--mute)] mb-1">Название, товар или рубрика</span>
          <Search className="pointer-events-none absolute left-2.5 bottom-2.5 h-4 w-4 text-[var(--mute)]" />
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            placeholder="Например, сыр, сироп, Смоленск"
            className="w-full rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] py-1.5 pl-8 pr-3 text-sm"
          />
        </label>

        <label className="block">
          <span className="block text-xs text-[var(--mute)] mb-1">Город компании</span>
          <input
            type="search"
            value={city}
            onChange={(e) => {
              setCity(e.target.value);
              setPage(1);
            }}
            placeholder="Например, Москва"
            className="w-full rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] py-1.5 px-3 text-sm"
          />
        </label>

        <label className="flex items-center gap-2 self-end pb-2 text-sm text-[var(--ink)] cursor-pointer select-none">
          <input
            type="checkbox"
            checked={profilesOnly}
            onChange={(e) => {
              setProfilesOnly(e.target.checked);
              setPage(1);
            }}
            className="h-4 w-4 accent-[var(--accent)]"
          />
          <span>Только с детальной карточкой и сайтом</span>
        </label>
      </div>

      <div className="flex items-center justify-between text-xs text-[var(--mute)]">
        <span>
          {searchQuery.isLoading
            ? "Загружаем реестр..."
            : `Найдено: ${total}${data?.updatedAt ? ` · дата указателя ${formattedDate(data.updatedAt)}` : ""}`}
        </span>
        {totalPages > 1 ? (
          <span>
            Страница {page} из {totalPages}
          </span>
        ) : null}
      </div>

      {candidates.length === 0 && !searchQuery.isLoading ? (
        <EmptyState
          title="Кандидатов не найдено"
          description="Попробуйте изменить поисковый запрос или снимите фильтр по детальной карточке."
          actions={
            <Button
              variant="secondary"
              onClick={() => {
                setQuery("");
                setCity("");
                setProfilesOnly(false);
                setPage(1);
              }}
            >
              Сбросить условия
            </Button>
          }
        />
      ) : (
        <ul className="divide-y divide-[var(--rule)] border-y border-[var(--rule)] bg-[var(--paper)]">
          {candidates.map((item) => {
            const accepted = suppliers.find(
              (s) => s.acquisition === "discovery" && s.discoveryId === item.id,
            );
            const sourceUrl = safeWebsite(item.sourceUrl);
            const siteUrl = safeWebsite(item.website);
            const inspectResult = results[item.id];
            const inspectError = errors[item.id];
            const address = [item.city, item.originRegion].filter(Boolean).join(", ");

            return (
              <li key={item.id} className="p-4 hover:bg-[var(--hover)]/35">
                <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-base font-semibold text-[var(--ink)]">{item.name}</h3>
                      <Badge tone={item.level === "profile" ? "success" : "neutral"}>
                        {item.level === "profile" ? "Детальная карточка" : "Запись в указателе"}
                      </Badge>
                      {accepted ? <Badge tone="accent">Уже в каталоге</Badge> : null}
                    </div>
                    {address ? <p className="text-xs text-[var(--mute)]">{address}</p> : null}
                    <p className="text-xs text-[var(--soft)]">
                      {(item.products?.length
                        ? item.products.join(", ")
                        : (item.categories ?? []).join(", ")) ||
                        item.category ||
                        "Пищевая рубрика"}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {accepted ? (
                      <Button size="sm" variant="primary" onClick={() => onOpenSupplier(accepted)}>
                        Открыть в каталоге
                      </Button>
                    ) : null}

                    {item.level === "profile" && !siteUrl ? (
                      <Badge tone="neutral">Нет сайта в карточке</Badge>
                    ) : (
                      <InspectButton
                        candidateId={item.id}
                        label={accepted ? "Перепроверить (AI)" : "Проверить сайт (Luna AI)"}
                        onResult={(res) => {
                          setErrors((prev) => ({ ...prev, [item.id]: "" }));
                          setResults((prev) => ({ ...prev, [item.id]: res }));
                        }}
                        onError={(msg) => setErrors((prev) => ({ ...prev, [item.id]: msg }))}
                      />
                    )}

                    {siteUrl ? (
                      <a
                        href={siteUrl.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-[var(--ink)] underline underline-offset-2 hover:text-[var(--accent)] px-1.5"
                      >
                        <span>Сайт</span>
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : null}

                    {sourceUrl ? (
                      <a
                        href={sourceUrl.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-[var(--mute)] underline underline-offset-2 hover:text-[var(--ink)] px-1.5"
                      >
                        <span>Продэкспо</span>
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : null}
                  </div>
                </div>

                {inspectError ? (
                  <p className="mt-2 rounded-[3px] border border-[var(--accent)]/30 bg-[var(--blush)] px-3 py-2 text-xs text-[var(--accent)]">
                    {inspectError}
                  </p>
                ) : null}

                {inspectResult ? (
                  <InspectResultPanel
                    result={inspectResult}
                    onOpenCatalogCard={onOpenSupplierById}
                    onManualApprove={
                      isAdmin ? () => handleManualApprove(item, inspectResult) : undefined
                    }
                    manualApprovePending={manualApproveMutation.isPending}
                  />
                ) : null}
              </li>
            );
          })}
        </ul>
      )}

      {totalPages > 1 ? (
        <nav className="flex items-center justify-center gap-3 pt-2" aria-label="Страницы кандидатов">
          <Button
            size="sm"
            variant="secondary"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
          >
            <ChevronLeft className="h-4 w-4" />
            <span>Назад</span>
          </Button>
          <span className="text-xs text-[var(--soft)]">
            Страница {page} из {totalPages}
          </span>
          <Button
            size="sm"
            variant="secondary"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
          >
            <span>Далее</span>
            <ChevronRight className="h-4 w-4" />
          </Button>
        </nav>
      ) : null}
    </section>
  );
}
