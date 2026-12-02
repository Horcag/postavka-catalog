import { useState } from "react";
import { ExternalLink } from "lucide-react";
import type { SupplierDTO } from "@/shared/api";
import { formatRubPrice, formattedDate, safeWebsite } from "@/shared/lib";
import { matchingOffers } from "../model/supplier";

export interface OfferTableProps {
  supplier: SupplierDTO;
  initialQuery?: string;
}

export function OfferTable({ supplier, initialQuery = "" }: OfferTableProps) {
  const [filterText, setFilterText] = useState(initialQuery);
  const offers = supplier.offers ?? [];
  if (!offers.length) return null;

  const rows = matchingOffers(supplier, filterText);
  const shown = rows.slice(0, 12);
  const listDate = formattedDate(supplier.priceListDate);

  return (
    <section className="space-y-3 border-t border-[var(--rule)] pt-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-[var(--ink)]">
          Прайс-лист ({offers.length} позиций{listDate ? ` от ${listDate}` : ""})
        </h3>
        <input
          type="search"
          value={filterText}
          onChange={(e) => setFilterText(e.target.value)}
          placeholder="Фильтр по товару..."
          className="w-48 rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-2.5 py-1 text-xs"
        />
      </div>
      {shown.length === 0 ? (
        <p className="text-xs text-[var(--mute)]">Совпадений в прайсе не найдено.</p>
      ) : (
        <div className="overflow-x-auto border border-[var(--rule)] rounded-[3px]">
          <table className="w-full text-left text-xs">
            <thead className="bg-[var(--table-head)] text-[var(--soft)]">
              <tr>
                <th className="px-3 py-2 font-medium">Товар</th>
                <th className="px-3 py-2 font-medium">Цена</th>
                <th className="px-3 py-2 font-medium">Мин. партия</th>
                <th className="px-3 py-2 font-medium">Дата</th>
                <th className="px-3 py-2 font-medium">Источник</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--rule)]">
              {shown.map((row, index) => {
                const url = safeWebsite(row.sourceUrl);
                return (
                  <tr key={`${row.name}-${index}`}>
                    <td className="px-3 py-2 font-medium text-[var(--ink)]">{row.name}</td>
                    <td className="px-3 py-2 whitespace-nowrap">{formatRubPrice(row.priceRub, row.unit)}</td>
                    <td className="px-3 py-2 text-[var(--soft)]">{row.minimum || "—"}</td>
                    <td className="px-3 py-2 text-[var(--mute)] whitespace-nowrap">
                      {formattedDate(row.priceDate) || listDate || "—"}
                    </td>
                    <td className="px-3 py-2">
                      {url ? (
                        <a
                          href={url.href}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-[var(--accent)] underline underline-offset-2"
                        >
                          <span>Строка</span>
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > shown.length ? (
        <p className="text-[11px] text-[var(--mute)]">
          Показаны первые {shown.length} из {rows.length} позиций. Уточните запрос выше.
        </p>
      ) : null}
    </section>
  );
}
