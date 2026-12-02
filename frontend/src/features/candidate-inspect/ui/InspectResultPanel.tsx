import { CheckCircle2, ExternalLink, PlusCircle, Sparkles, XCircle } from "lucide-react";
import type { PromoteCandidateResponseDTO } from "@/shared/api";
import { safeWebsite } from "@/shared/lib";
import { Badge, Button } from "@/shared/ui";

const FIELD_LABELS: Record<string, string> = {
  identity: "Организация",
  products: "Товар",
  email: "Email",
  phone: "Телефон",
  minimum: "Мин. заказ",
  delivery: "Доставка",
};

export interface InspectResultPanelProps {
  result: PromoteCandidateResponseDTO;
  onOpenCatalogCard?: (catalogId: string) => void;
  onManualApprove?: () => void;
  manualApprovePending?: boolean;
}

export function InspectResultPanel({
  result,
  onOpenCatalogCard,
  onManualApprove,
  manualApprovePending = false,
}: InspectResultPanelProps) {
  const outcome = result.outcome;
  const accepted = result.status === "accepted" || result.status === "reverified";
  const duplicate = result.status === "duplicate";
  const gates = outcome?.gates ?? [];
  const proposals = outcome?.modelProposals ?? [];
  const visitedUrls = outcome?.visitedUrls ?? [];
  const model = outcome?.model;
  const catalogId = outcome?.catalogId ?? null;

  return (
    <div
      className={`mt-3 rounded-[4px] border p-3.5 text-xs space-y-3 ${
        accepted || duplicate
          ? "border-[#1c6b3a]/30 bg-[#f4fbf6]"
          : "border-[var(--accent)]/30 bg-[var(--blush)]/45"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2 font-semibold text-[var(--ink)]">
            {accepted ? (
              <>
                <CheckCircle2 className="h-4 w-4 text-[#1c6b3a]" />
                <span>Прошёл проверку и добавлен в общий каталог</span>
              </>
            ) : duplicate ? (
              <>
                <CheckCircle2 className="h-4 w-4 text-[#1c6b3a]" />
                <span>Компания уже есть в общем каталоге</span>
              </>
            ) : (
              <>
                <XCircle className="h-4 w-4 text-[var(--accent)]" />
                <span>Не прошёл строгий автодопуск в общий каталог</span>
              </>
            )}
            {model?.model ? (
              <Badge tone="neutral">
                <Sparkles className="h-3 w-3 text-[var(--accent)]" />
                {model.model}
                {model.elapsedMs ? ` · ${(model.elapsedMs / 1000).toFixed(1)} с` : ""}
                {model.prompt_tokens ? ` · ${model.prompt_tokens + (model.completion_tokens ?? 0)} tok` : ""}
              </Badge>
            ) : null}
          </div>
          {result.reason ? <p className="text-[var(--soft)]">{result.reason}</p> : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {catalogId && onOpenCatalogCard ? (
            <Button size="sm" variant="primary" onClick={() => onOpenCatalogCard(catalogId)}>
              Открыть карточку в каталоге
            </Button>
          ) : null}
          {!accepted && !duplicate && onManualApprove ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={manualApprovePending}
              onClick={onManualApprove}
            >
              <PlusCircle className="h-3.5 w-3.5 text-[var(--accent)]" />
              <span>{manualApprovePending ? "Добавляем..." : "Всё равно добавить в каталог (админ)"}</span>
            </Button>
          ) : null}
        </div>
      </div>

      {gates.length > 0 ? (
        <div className="space-y-1.5">
          <div className="font-medium text-[var(--soft)]">Проверка 5 критериев допуска:</div>
          <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
            {gates.map((gate) => (
              <li
                key={gate.key}
                className="flex items-start gap-1.5 rounded-[3px] bg-[var(--paper)] border border-[var(--rule)] px-2.5 py-1.5"
              >
                {gate.passed ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#1c6b3a] shrink-0 mt-0.5" />
                ) : (
                  <XCircle className="h-3.5 w-3.5 text-[var(--accent)] shrink-0 mt-0.5" />
                )}
                <div>
                  <div className="font-medium text-[var(--ink)]">{gate.label}</div>
                  <div className="text-[11px] text-[var(--mute)]">{gate.detail}</div>
                </div>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {proposals.length > 0 ? (
        <div className="space-y-1.5">
          <div className="font-medium text-[var(--soft)]">
            Факты, извлечённые Luna AI и дословно сверенные со страницей ({proposals.length}):
          </div>
          <ul className="space-y-1">
            {proposals.map((item, idx) => (
              <li
                key={`${item.field}-${idx}`}
                className="rounded-[3px] bg-[var(--paper)] border border-[var(--rule)] px-2.5 py-1.5"
              >
                <span className="font-semibold text-[var(--ink)]">
                  {FIELD_LABELS[item.field] ?? item.field}:
                </span>{" "}
                <span className="text-[var(--ink)]">{item.value}</span>
                <div className="mt-0.5 italic text-[11px] text-[var(--mute)]">«{item.quote}»</div>
              </li>
            ))}
          </ul>
        </div>
      ) : !model?.status || visitedUrls.length === 0 ? (
        <p className="text-[11px] text-[var(--mute)]">
          Модель Luna AI не вызывалась, так как не удалось открыть страницы сайта компании (суточная
          квота не списана).
        </p>
      ) : (
        <p className="text-[11px] text-[var(--mute)]">
          Luna AI не нашла на прочитанных страницах дополнительных дословно подтверждённых закупочных
          фактов (возможно, сайт работает на клиентском JS или не публикует условия в открытом тексте).
        </p>
      )}

      {visitedUrls.length > 0 ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--mute)]">
          <span>Прочитано страниц ({visitedUrls.length}):</span>
          {visitedUrls.map((rawUrl) => {
            const parsed = safeWebsite(rawUrl);
            if (!parsed) return null;
            return (
              <a
                key={rawUrl}
                href={parsed.href}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-0.5 underline underline-offset-2 hover:text-[var(--accent)]"
              >
                <span>{parsed.pathname === "/" ? parsed.hostname : parsed.pathname}</span>
                <ExternalLink className="h-2.5 w-2.5" />
              </a>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
