import { type ReactNode, useState } from "react";
import { AlertTriangle, Check, Copy, ExternalLink, Mail, Phone, Globe } from "lucide-react";
import type { SupplierDTO } from "@/shared/api";
import { checkStamp, safeWebsite } from "@/shared/lib";
import { Badge, Modal } from "@/shared/ui";
import {
  DEFAULT_CATALOG_FILTER,
  resolvePriceForFilter,
  selectedProductTerm,
  staleReasonText,
  type CatalogFilter,
} from "../model/supplier";
import { EvidenceDetails } from "./EvidenceBadge";
import { OfferTable } from "./OfferTable";

export interface SupplierDialogProps {
  supplier: SupplierDTO | null;
  filter?: CatalogFilter;
  onClose: () => void;
  headerActions?: ReactNode;
  noteSection?: ReactNode;
}

export function SupplierDialog({
  supplier,
  filter = DEFAULT_CATALOG_FILTER,
  onClose,
  headerActions,
  noteSection,
}: SupplierDialogProps) {
  const [copied, setCopied] = useState(false);

  if (!supplier) return null;

  const website = safeWebsite(supplier.website);
  const price = resolvePriceForFilter(supplier, filter);
  const productQuery = selectedProductTerm(supplier, filter);
  const lastCheck = checkStamp(supplier.checkedAt, supplier.checkedAtTime);
  const lastAttempt = checkStamp(supplier.lastAttemptedAt, supplier.lastAttemptedAtTime);
  const companySources = (supplier.sources ?? []).filter(
    (s) => s.kind !== "exhibition" && s.url !== supplier.discoverySourceUrl,
  );
  const exhibitionUrl = safeWebsite(
    supplier.discoverySourceUrl ??
      supplier.sources?.find((source) => source.kind === "exhibition")?.url,
  );

  const handleCopy = async () => {
    const target = new URL(`#supplier/${supplier.id}`, window.location.href).href;
    try {
      await navigator.clipboard.writeText(target);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard unavailable.
    }
  };

  return (
    <Modal open={Boolean(supplier)} title="Карточка поставщика" onClose={onClose}>
      <div className="space-y-6">
        <div className="space-y-2">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
                {supplier.name}
              </h2>
              {supplier.categories.length > 0 ? (
                <p className="mt-1 text-sm text-[var(--soft)]">{supplier.categories.join(" · ")}</p>
              ) : null}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {supplier.acquisition === "discovery" ? (
                <Badge tone="accent">Продэкспо + Luna AI</Badge>
              ) : supplier.acquisition === "manual" ? (
                <Badge tone="success">Добавлен админом</Badge>
              ) : (
                <Badge tone="neutral">Автосбор с сайта (6 ч)</Badge>
              )}
              {supplier.sourceStatus === "stale" ? (
                <Badge tone="warning">
                  <AlertTriangle className="h-3 w-3" />
                  Повторная сверка не удалась
                </Badge>
              ) : null}
            </div>
          </div>
          {supplier.description ? (
            <p className="text-sm leading-relaxed text-[var(--soft)]">{supplier.description}</p>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2 border-y border-[var(--rule)] py-3">
          {headerActions}
          <button
            type="button"
            onClick={handleCopy}
            className="ml-auto inline-flex items-center gap-1.5 text-xs font-medium text-[var(--soft)] underline underline-offset-2 hover:text-[var(--ink)] cursor-pointer"
          >
            {copied ? <Check className="h-3.5 w-3.5 text-[#1c6b3a]" /> : <Copy className="h-3.5 w-3.5" />}
            <span>{copied ? "Ссылка скопирована" : "Скопировать ссылку"}</span>
          </button>
        </div>

        {noteSection}

        <section className="grid grid-cols-1 sm:grid-cols-2 gap-4 rounded-[4px] bg-[var(--canvas)] border border-[var(--rule)] p-4 text-xs">
          <div>
            <span className="block text-[var(--mute)]">Успешная сверка сайта</span>
            <span className="font-medium text-[var(--ink)]">{lastCheck || "Дата не записана"}</span>
          </div>
          <div>
            <span className="block text-[var(--mute)]">Последняя попытка</span>
            <span className="font-medium text-[var(--ink)]">{lastAttempt || "Дата не записана"}</span>
          </div>
          {supplier.sourceStatus === "stale" ? (
            <p className="sm:col-span-2 text-[var(--accent)]">
              {staleReasonText(supplier)} Показаны последние подтверждённые условия.
            </p>
          ) : null}
        </section>

        <section className="space-y-3">
          <h3 className="text-sm font-semibold uppercase tracking-wide text-[var(--mute)]">Контакты</h3>
          <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-sm">
            <div>
              <dt className="text-xs text-[var(--mute)]">Телефон</dt>
              <dd className="mt-0.5 font-medium">
                {supplier.phone ? (
                  <a
                    href={`tel:${supplier.phone.replace(/[^+\d]/g, "")}`}
                    className="inline-flex items-center gap-1.5 underline underline-offset-2 hover:text-[var(--accent)]"
                  >
                    <Phone className="h-3.5 w-3.5 text-[var(--mute)]" />
                    <span>{supplier.phone}</span>
                  </a>
                ) : (
                  <span className="text-[var(--mute)] font-normal">Не указан</span>
                )}
                <EvidenceDetails proof={supplier.evidence?.phone} supplier={supplier} />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[var(--mute)]">Электронная почта</dt>
              <dd className="mt-0.5 font-medium break-all">
                {supplier.email ? (
                  <a
                    href={`mailto:${supplier.email}`}
                    className="inline-flex items-center gap-1.5 underline underline-offset-2 hover:text-[var(--accent)]"
                  >
                    <Mail className="h-3.5 w-3.5 text-[var(--mute)] shrink-0" />
                    <span>{supplier.email}</span>
                  </a>
                ) : (
                  <span className="text-[var(--mute)] font-normal">Не указана</span>
                )}
                <EvidenceDetails proof={supplier.evidence?.email} supplier={supplier} />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[var(--mute)]">Сайт поставщика</dt>
              <dd className="mt-0.5 font-medium">
                {website ? (
                  <a
                    href={website.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 underline underline-offset-2 hover:text-[var(--accent)]"
                  >
                    <Globe className="h-3.5 w-3.5 text-[var(--mute)]" />
                    <span>{website.hostname.replace(/^www\./, "")}</span>
                  </a>
                ) : (
                  <span className="text-[var(--mute)] font-normal">Не указан</span>
                )}
              </dd>
            </div>
          </dl>
        </section>

        <section className="space-y-3 border-t border-[var(--rule)] pt-5">
          <h3 className="text-sm font-semibold uppercase tracking-wide text-[var(--mute)]">
            Условия закупки
          </h3>
          <dl className="divide-y divide-[var(--rule)] text-sm">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 py-2.5">
              <dt className="text-[var(--mute)]">Город поставщика</dt>
              <dd className="sm:col-span-2">{supplier.city || "Не указан"}</dd>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 py-2.5">
              <dt className="text-[var(--mute)]">Куда доставляют</dt>
              <dd className="sm:col-span-2">
                {supplier.regions.length ? supplier.regions.join(", ") : "Не указано"}
              </dd>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 py-2.5">
              <dt className="text-[var(--mute)]">Минимальный заказ</dt>
              <dd className="sm:col-span-2">
                <div>{supplier.minimum || <span className="text-[var(--mute)]">Не найдено в источнике</span>}</div>
                <EvidenceDetails proof={supplier.evidence?.minimum} supplier={supplier} />
              </dd>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 py-2.5">
              <dt className="text-[var(--mute)]">
                {productQuery ? `Цена «${productQuery}»` : "Оптовая цена"}
              </dt>
              <dd className="sm:col-span-2">
                <div>
                  {price.price ? (
                    <span className="font-medium">{price.price}</span>
                  ) : price.priceNote ? (
                    <span className="text-[var(--soft)]">{price.priceNote}</span>
                  ) : (
                    <span className="text-[var(--mute)]">Не найдено в источнике</span>
                  )}
                </div>
                <EvidenceDetails
                  proof={supplier.evidence?.price ?? supplier.evidence?.priceNote}
                  supplier={supplier}
                />
                {!price.price && supplier.email ? (
                  <a
                    href={`mailto:${supplier.email}?subject=${encodeURIComponent("Запрос оптовой цены и условий поставки")}&body=${encodeURIComponent("Добрый день!\n\nПрошу рассчитать поставку.\nТовар: \nКоличество и единица: \nАдрес и дата доставки: \n\nПодскажите наличие, цену с доставкой и документы.")}`}
                    className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-[var(--accent)] underline underline-offset-2"
                  >
                    <Mail className="h-3.5 w-3.5" />
                    <span>Запросить прайс по почте</span>
                  </a>
                ) : null}
              </dd>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 py-2.5">
              <dt className="text-[var(--mute)]">Условия доставки</dt>
              <dd className="sm:col-span-2">
                <div>{supplier.delivery || <span className="text-[var(--mute)]">Не найдено в источнике</span>}</div>
                <EvidenceDetails proof={supplier.evidence?.delivery} supplier={supplier} />
              </dd>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 py-2.5">
              <dt className="text-[var(--mute)]">Документы и сертификаты</dt>
              <dd className="sm:col-span-2 space-y-1.5">
                <div>
                  {supplier.documents || (
                    <span className="text-[var(--mute)]">Сведения о документах не опубликованы</span>
                  )}
                </div>
                {(supplier.documentLinks ?? []).length > 0 ? (
                  <ul className="space-y-1 text-xs">
                    {supplier.documentLinks!.map((doc, idx) => {
                      const docUrl = safeWebsite(doc.url);
                      if (!docUrl) return null;
                      return (
                        <li key={idx}>
                          <a
                            href={docUrl.href}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-[var(--accent)] underline underline-offset-2"
                          >
                            <span>{doc.label || "Открыть документ"}</span>
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        </li>
                      );
                    })}
                  </ul>
                ) : null}
                <EvidenceDetails proof={supplier.evidence?.documents} supplier={supplier} />
              </dd>
            </div>
          </dl>
        </section>

        <OfferTable supplier={supplier} initialQuery={productQuery} />

        {supplier.products.length > 0 ? (
          <section className="space-y-2.5 border-t border-[var(--rule)] pt-5">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-[var(--mute)]">
              В ассортименте ({supplier.products.length})
            </h3>
            {Array.isArray(supplier.evidence?.products?.items) &&
            supplier.evidence.products.items.length > 0 ? (
              <ul className="space-y-2 text-sm">
                {supplier.products.map((product) => {
                  const origin = supplier.evidence?.products?.items?.find(
                    (entry) => entry.value === product,
                  );
                  return (
                    <li
                      key={product}
                      className="rounded-[3px] border border-[var(--rule)] bg-[var(--canvas)] px-3 py-2"
                    >
                      <div className="font-medium text-[var(--ink)]">{product}</div>
                      <EvidenceDetails proof={origin} supplier={supplier} />
                    </li>
                  );
                })}
              </ul>
            ) : (
              <div className="space-y-2">
                <p className="text-sm leading-relaxed text-[var(--ink)]">
                  {supplier.products.join(", ")}
                </p>
                <EvidenceDetails
                  proof={supplier.evidence?.products ?? supplier.evidence?.categories}
                  supplier={supplier}
                />
              </div>
            )}
          </section>
        ) : null}

        {companySources.length > 0 || exhibitionUrl ? (
          <section className="space-y-2 border-t border-[var(--rule)] pt-5 text-xs">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-[var(--mute)]">Источники</h3>
            <ul className="space-y-1">
              {companySources.map((src, idx) => {
                const url = safeWebsite(src.url);
                if (!url) return null;
                return (
                  <li key={idx}>
                    <a
                      href={url.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[var(--ink)] underline underline-offset-2 hover:text-[var(--accent)]"
                    >
                      <span>{src.label || url.hostname}</span>
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  </li>
                );
              })}
              {exhibitionUrl ? (
                <li>
                  <a
                    href={exhibitionUrl.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-[var(--ink)] underline underline-offset-2 hover:text-[var(--accent)]"
                  >
                    <span>Карточка участника выставки «Продэкспо»</span>
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </li>
              ) : null}
            </ul>
          </section>
        ) : null}
      </div>
    </Modal>
  );
}
