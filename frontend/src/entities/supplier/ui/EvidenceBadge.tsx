import { ExternalLink, FileText, Sparkles } from "lucide-react";
import type { EvidenceItem, SupplierDTO } from "@/shared/api";
import { checkStamp, safeWebsite } from "@/shared/lib";

export interface EvidenceDetailsProps {
  proof?: EvidenceItem | null;
  supplier?: SupplierDTO;
  compact?: boolean;
}

export function EvidenceDetails({ proof, supplier, compact = false }: EvidenceDetailsProps) {
  const url = safeWebsite(proof?.url);
  if (!url) return null;

  const isExhibition =
    url.href === supplier?.discoverySourceUrl ||
    supplier?.sources?.some((src) => src.kind === "exhibition" && src.url === url.href);
  const isPdf = url.pathname.toLowerCase().endsWith(".pdf");
  const label = isExhibition
    ? "Открыть карточку выставки"
    : isPdf
      ? "Открыть документ поставщика"
      : "Открыть страницу поставщика";

  if (compact) {
    return (
      <a
        href={url.href}
        target="_blank"
        rel="noopener noreferrer"
        title={proof?.quote ?? "Открыть источник"}
        className="inline-flex items-center gap-1 text-[11px] text-[var(--mute)] underline underline-offset-2 hover:text-[var(--accent)] mt-1"
      >
        <span>Источник</span>
        <ExternalLink className="h-3 w-3" />
      </a>
    );
  }

  const excerpts = [
    ...(Array.isArray(proof?.additionalQuotes) ? proof.additionalQuotes : []),
    proof?.quote,
  ].filter((q): q is string => typeof q === "string" && q.trim().length > 0);
  const checked = checkStamp(proof?.checkedAt, proof?.checkedAtTime);

  return (
    <details className="mt-1.5 text-xs text-[var(--soft)]">
      <summary className="cursor-pointer select-none font-medium text-[var(--mute)] hover:text-[var(--ink)]">
        Откуда это известно
      </summary>
      <div className="mt-2 space-y-1.5 border-l-2 border-[var(--rule)] pl-3">
        {excerpts.map((quote, idx) => (
          <blockquote key={idx} className="italic text-[var(--ink)]">
            «{quote}»
          </blockquote>
        ))}
        <a
          href={url.href}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 font-medium text-[var(--accent)] underline underline-offset-2"
        >
          {isPdf ? <FileText className="h-3.5 w-3.5" /> : <ExternalLink className="h-3.5 w-3.5" />}
          <span>{label}</span>
        </a>
        {checked ? <p className="text-[11px] text-[var(--mute)]">Источник прочитан: {checked}</p> : null}
        {proof?.method === "model" ? (
          <p className="inline-flex items-center gap-1 text-[11px] text-[var(--accent)]">
            <Sparkles className="h-3 w-3" />
            <span>Извлечено агентом Luna (LangGraph) и сверено с текстом страницы.</span>
          </p>
        ) : proof?.method === "manual" ? (
          <p className="text-[11px] text-[var(--mute)]">Добавлено администратором с указанием источника.</p>
        ) : proof?.method === "rule" ? (
          <p className="text-[11px] text-[var(--mute)]">Извлечено по заданному правилу сбора.</p>
        ) : null}
      </div>
    </details>
  );
}
