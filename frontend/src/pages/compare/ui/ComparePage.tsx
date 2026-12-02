import { Star, Trash2 } from "lucide-react";
import { EvidenceDetails } from "@/entities/supplier";
import { STATUS_OPTIONS } from "@/features/supplier-mark";
import type { SupplierDTO, SupplierMarkDTO } from "@/shared/api";
import { checkStamp, safeWebsite, supplierCountLabel } from "@/shared/lib";
import { Badge, Button, EmptyState } from "@/shared/ui";

export interface ComparePageProps {
  suppliers: SupplierDTO[];
  marks: Record<string, SupplierMarkDTO>;
  comparisonIds: ReadonlySet<string>;
  onRemove: (supplierId: string) => void;
  onClearAll: () => void;
  onOpenSupplier: (supplier: SupplierDTO) => void;
  onGoCatalog: () => void;
}

const statusMap = Object.fromEntries(STATUS_OPTIONS.map((o) => [o.value, o.label]));

export function ComparePage({
  suppliers,
  marks,
  comparisonIds,
  onRemove,
  onClearAll,
  onOpenSupplier,
  onGoCatalog,
}: ComparePageProps) {
  const chosen = suppliers.filter((s) => comparisonIds.has(s.id));

  if (chosen.length === 0) {
    return (
      <section className="pt-6 space-y-4">
        <h1 className="text-4xl font-semibold tracking-tight text-[var(--ink)]">Сравнение</h1>
        <EmptyState
          title="Пока некого сравнивать"
          description="Отметьте поставщиков кнопкой «Сравнить» в каталоге — список сохраняется в вашем профиле."
          actions={
            <Button variant="primary" onClick={onGoCatalog}>
              Открыть каталог
            </Button>
          }
        />
      </section>
    );
  }

  return (
    <section className="pt-6 space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-4xl font-semibold tracking-tight text-[var(--ink)]">Сравнение</h1>
          <p className="mt-1 text-sm text-[var(--mute)]">
            {supplierCountLabel(chosen.length)} в таблице сопоставления условий
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Button variant="secondary" size="sm" onClick={onGoCatalog}>
            Добавить из каталога
          </Button>
          <Button variant="danger" size="sm" onClick={onClearAll}>
            <Trash2 className="h-3.5 w-3.5" />
            <span>Очистить сравнение</span>
          </Button>
        </div>
      </div>

      <div className="overflow-x-auto border border-[var(--strong-rule)] rounded-[4px] bg-[var(--paper)]">
        <table className="w-full min-w-[680px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-[var(--strong-rule)] bg-[var(--table-head)]">
              <th className="p-3.5 w-44 text-xs font-medium text-[var(--soft)]">Условие</th>
              {chosen.map((supplier) => {
                const mark = marks[supplier.id];
                return (
                  <th key={supplier.id} className="p-3.5 align-top border-l border-[var(--rule)]">
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => onOpenSupplier(supplier)}
                        className="text-left text-base font-semibold underline decoration-[var(--strong-rule)] underline-offset-4 hover:text-[var(--accent)] cursor-pointer"
                      >
                        {supplier.name}
                      </button>
                      {mark?.isFavorite ? (
                        <Star className="h-4 w-4 shrink-0 fill-[#d69619] text-[#c78b18]" />
                      ) : null}
                    </div>
                    <button
                      type="button"
                      onClick={() => onRemove(supplier.id)}
                      className="mt-2 text-xs text-[var(--mute)] underline underline-offset-2 hover:text-[var(--accent)] cursor-pointer"
                    >
                      Убрать
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--rule)]">
            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Мой статус и заметка</th>
              {chosen.map((supplier) => {
                const mark = marks[supplier.id];
                return (
                  <td key={supplier.id} className="p-3.5 align-top border-l border-[var(--rule)] space-y-1.5">
                    {mark?.statusTag ? (
                      <Badge tone={mark.statusTag === "rejected" ? "warning" : "success"}>
                        {statusMap[mark.statusTag] ?? mark.statusTag}
                      </Badge>
                    ) : null}
                    <p className="text-xs text-[var(--ink)] whitespace-pre-wrap">
                      {mark?.note || <span className="text-[var(--mute)]">Заметки пока нет</span>}
                    </p>
                  </td>
                );
              })}
            </tr>

            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Город базы</th>
              {chosen.map((s) => (
                <td key={s.id} className="p-3.5 align-top border-l border-[var(--rule)]">
                  {s.city || <span className="text-[var(--mute)]">Не указан</span>}
                </td>
              ))}
            </tr>

            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Доставка в</th>
              {chosen.map((s) => (
                <td key={s.id} className="p-3.5 align-top border-l border-[var(--rule)]">
                  {s.regions.length ? s.regions.join(", ") : <span className="text-[var(--mute)]">Не указано</span>}
                </td>
              ))}
            </tr>

            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Мин. заказ</th>
              {chosen.map((s) => (
                <td key={s.id} className="p-3.5 align-top border-l border-[var(--rule)]">
                  <div>{s.minimum || <span className="text-[var(--mute)]">Не найдено</span>}</div>
                  <EvidenceDetails proof={s.evidence?.minimum} supplier={s} />
                </td>
              ))}
            </tr>

            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Оптовая цена</th>
              {chosen.map((s) => (
                <td key={s.id} className="p-3.5 align-top border-l border-[var(--rule)]">
                  <div>
                    {s.price || s.priceNote || <span className="text-[var(--mute)]">Не найдено</span>}
                  </div>
                  <EvidenceDetails proof={s.evidence?.price ?? s.evidence?.priceNote} supplier={s} />
                </td>
              ))}
            </tr>

            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Условия доставки</th>
              {chosen.map((s) => (
                <td key={s.id} className="p-3.5 align-top border-l border-[var(--rule)]">
                  <div>{s.delivery || <span className="text-[var(--mute)]">Не найдено</span>}</div>
                  <EvidenceDetails proof={s.evidence?.delivery} supplier={s} />
                </td>
              ))}
            </tr>

            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Документы</th>
              {chosen.map((s) => (
                <td key={s.id} className="p-3.5 align-top border-l border-[var(--rule)]">
                  <div>{s.documents || <span className="text-[var(--mute)]">Не опубликовано</span>}</div>
                  <EvidenceDetails proof={s.evidence?.documents} supplier={s} />
                </td>
              ))}
            </tr>

            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Контакты</th>
              {chosen.map((s) => {
                const site = safeWebsite(s.website);
                return (
                  <td key={s.id} className="p-3.5 align-top border-l border-[var(--rule)] space-y-1 text-xs">
                    {s.phone ? <div>Тел: {s.phone}</div> : null}
                    {s.email ? <div className="break-all">Email: {s.email}</div> : null}
                    {site ? (
                      <a
                        href={site.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-block text-[var(--accent)] underline underline-offset-2"
                      >
                        {site.hostname.replace(/^www\./, "")}
                      </a>
                    ) : null}
                  </td>
                );
              })}
            </tr>

            <tr>
              <th className="p-3.5 font-medium text-[var(--soft)] bg-[var(--canvas)]">Сверка сайта</th>
              {chosen.map((s) => (
                <td key={s.id} className="p-3.5 align-top border-l border-[var(--rule)] text-xs text-[var(--mute)]">
                  {checkStamp(s.checkedAt, s.checkedAtTime) || "—"}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}
