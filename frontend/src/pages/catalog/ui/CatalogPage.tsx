import { useMemo, useState } from "react";
import { AlertTriangle, ChevronDown, Info, RotateCcw, Search, Star, StickyNote } from "lucide-react";
import {
  EvidenceDetails,
  filterAndSortSuppliers,
  matchingProducts,
  productsForCategory,
  resolvePriceForFilter,
  type CatalogFilter,
} from "@/entities/supplier";
import { CompareButton, FavoriteButton, STATUS_OPTIONS } from "@/features/supplier-mark";
import type { SupplierDTO, SupplierMarkDTO } from "@/shared/api";
import { checkStamp, cn, compareNames, supplierCountLabel } from "@/shared/lib";
import { Badge, Button, EmptyState, Select } from "@/shared/ui";

export interface CatalogPageProps {
  suppliers: SupplierDTO[];
  filter: CatalogFilter;
  onFilterChange: (next: CatalogFilter) => void;
  marks: Record<string, SupplierMarkDTO>;
  favoriteIds: ReadonlySet<string>;
  comparisonIds: ReadonlySet<string>;
  onToggleFavorite: (supplierId: string) => void;
  onToggleCompare: (supplierId: string) => void;
  onOpenSupplier: (supplier: SupplierDTO) => void;
  onOpenCompare: () => void;
  onGoDiscover: (initialQuery: string) => void;
}

const statusLabelMap = Object.fromEntries(STATUS_OPTIONS.map((o) => [o.value, o.label]));

const SORT_OPTIONS = [
  { value: "name", label: "По алфавиту" },
  { value: "minimum", label: "С данными о мин. заказе" },
  { value: "price", label: "С данными о цене" },
];

export function CatalogPage({
  suppliers,
  filter,
  onFilterChange,
  marks,
  favoriteIds,
  comparisonIds,
  onToggleFavorite,
  onToggleCompare,
  onOpenSupplier,
  onOpenCompare,
  onGoDiscover,
}: CatalogPageProps) {
  const [guideOpen, setGuideOpen] = useState(false);

  const categories = useMemo(
    () => [...new Set(suppliers.flatMap((s) => s.categories))].sort(compareNames),
    [suppliers],
  );
  const regions = useMemo(
    () => [...new Set(suppliers.flatMap((s) => s.regions))].sort(compareNames),
    [suppliers],
  );
  const cities = useMemo(
    () =>
      [...new Set(suppliers.map((s) => s.city).filter((c): c is string => Boolean(c)))].sort(
        compareNames,
      ),
    [suppliers],
  );
  const products = useMemo(() => {
    const raw = suppliers.flatMap((s) => productsForCategory(s, filter.category));
    return [...new Set(raw)].sort(compareNames);
  }, [suppliers, filter.category]);

  const matches = useMemo(
    () => filterAndSortSuppliers(suppliers, filter, favoriteIds),
    [suppliers, filter, favoriteIds],
  );

  const hasActiveFilters = Boolean(
    filter.query ||
      filter.category ||
      filter.product ||
      filter.city ||
      filter.region ||
      filter.favoritesOnly,
  );

  const resetAll = () =>
    onFilterChange({
      query: "",
      category: "",
      product: "",
      city: "",
      region: "",
      order: filter.order,
      favoritesOnly: false,
    });

  return (
    <section className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pt-6">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-4xl sm:text-5xl font-semibold tracking-tight text-[var(--ink)] leading-none">
              Поставщики
            </h1>
            <button
              type="button"
              onClick={() => setGuideOpen((prev) => !prev)}
              aria-expanded={guideOpen}
              className="inline-flex items-center gap-1.5 rounded-[3px] border border-[var(--rule)] bg-[var(--paper)] px-2.5 py-1 text-xs font-medium text-[var(--soft)] hover:bg-[var(--hover)] hover:text-[var(--ink)] cursor-pointer"
            >
              <Info className="h-3.5 w-3.5 text-[var(--accent)]" />
              <span>Как устроен сервис</span>
              <ChevronDown
                className={cn("h-3.5 w-3.5 transition-transform", guideOpen && "rotate-180")}
              />
            </button>
          </div>
          <p className="mt-2 text-sm text-[var(--mute)]">
            Проверенные оптовые условия с цитатами из первоисточников, личным избранным и заметками.
          </p>
        </div>
        <div className="relative w-full sm:w-96">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--mute)]" />
          <input
            type="search"
            value={filter.query}
            onChange={(e) => onFilterChange({ ...filter, query: e.target.value })}
            placeholder="Название, продукт или город"
            aria-label="Поиск по названию, продукту или городу"
            className="w-full rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] py-2.5 pl-9 pr-3 text-sm focus:outline-2 focus:outline-[var(--accent)]"
          />
        </div>
      </div>

      {guideOpen ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 rounded-[4px] border border-[var(--rule)] bg-[var(--paper)] p-4 text-xs">
          <div className="space-y-1">
            <div className="font-semibold text-[var(--ink)]">1. Базовый каталог (Автосбор 6 ч)</div>
            <p className="text-[var(--soft)] leading-relaxed">
              9 проверенных оптовых сайтов регулярно перепроверяются по расписанию: цены, прайс-листы
              PDF, договоры и условия доставки привязаны к ссылкам и датам.
            </p>
          </div>
          <div className="space-y-1">
            <div className="font-semibold text-[var(--ink)]">2. «Найти ещё» + Luna AI</div>
            <p className="text-[var(--soft)] leading-relaxed">
              Реестр ~1 000 пищевых участников выставки «Продэкспо». При проверке агент LangGraph +
              GPT-6 Luna читает сайт, сверяет цитаты и при прохождении 5 критериев сам добавляет
              компанию в каталог.
            </p>
          </div>
          <div className="space-y-1">
            <div className="font-semibold text-[var(--ink)]">3. Личные заметки и избранное</div>
            <p className="text-[var(--soft)] leading-relaxed">
              Избранное (★), список сравнения, статус работы и заметки сохраняются на сервере
              отдельно для каждого логина — другой пользователь их не видит.
            </p>
          </div>
          <div className="space-y-1">
            <div className="font-semibold text-[var(--ink)]">4. Роли Закупщик и Админ</div>
            <p className="text-[var(--soft)] leading-relaxed">
              Закупщик ищет, сравнивает, ведёт заметки и запускает AI-проверки в рамках суточной
              квоты. Админ управляет пользователями, квотами, добавляет/скрывает поставщиков и
              видит журнал Luna AI.
            </p>
          </div>
        </div>
      ) : null}

      <div className="border-t-2 border-b border-[var(--ink)] border-b-[var(--rule)] py-3.5">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
          <div className="space-y-1">
            <span className="block text-xs text-[var(--mute)]">Категория</span>
            <Select
              variant="underline"
              ariaLabel="Категория"
              value={filter.category}
              options={[
                { value: "", label: "Все продукты" },
                ...categories.map((cat) => ({ value: cat, label: cat })),
              ]}
              onChange={(val) => onFilterChange({ ...filter, category: val, product: "" })}
            />
          </div>

          <div className="space-y-1">
            <span className="block text-xs text-[var(--mute)]">Товар</span>
            <Select
              variant="underline"
              ariaLabel="Товар"
              value={filter.product}
              options={[
                { value: "", label: "Все товары" },
                ...products.map((prod) => ({ value: prod, label: prod })),
              ]}
              onChange={(val) => onFilterChange({ ...filter, product: val })}
            />
          </div>

          <div className="space-y-1">
            <span className="block text-xs text-[var(--mute)]">Куда доставляют</span>
            <Select
              variant="underline"
              ariaLabel="Куда доставляют"
              value={filter.region}
              options={[
                { value: "", label: "Все направления" },
                ...regions.map((reg) => ({ value: reg, label: reg })),
              ]}
              onChange={(val) => onFilterChange({ ...filter, region: val })}
            />
          </div>

          <div className="space-y-1">
            <span className="block text-xs text-[var(--mute)]">Город поставщика</span>
            <Select
              variant="underline"
              ariaLabel="Город поставщика"
              value={filter.city}
              options={[
                { value: "", label: "Все города" },
                ...cities.map((c) => ({ value: c, label: c })),
              ]}
              onChange={(val) => onFilterChange({ ...filter, city: val })}
            />
          </div>

          <div className="space-y-1 lg:border-l lg:border-[var(--rule)] lg:pl-4">
            <span className="block text-xs text-[var(--mute)]">Сортировка</span>
            <Select
              variant="underline"
              ariaLabel="Сортировка"
              searchable={false}
              value={filter.order}
              options={SORT_OPTIONS}
              onChange={(val) =>
                onFilterChange({ ...filter, order: val as CatalogFilter["order"] })
              }
            />
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-sm">
        <h2 className="font-semibold text-[var(--ink)]">{supplierCountLabel(matches.length)}</h2>

        <button
          type="button"
          onClick={() => onFilterChange({ ...filter, favoritesOnly: !filter.favoritesOnly })}
          aria-pressed={filter.favoritesOnly}
          className={cn(
            "inline-flex items-center gap-1.5 rounded-[3px] border px-2.5 py-1 text-xs font-medium cursor-pointer transition-colors",
            filter.favoritesOnly
              ? "border-[#c78b18] bg-[#fdf6e7] text-[#9b6607]"
              : "border-[var(--rule)] bg-[var(--paper)] text-[var(--soft)] hover:bg-[var(--hover)]",
          )}
        >
          <Star className={cn("h-3.5 w-3.5", filter.favoritesOnly && "fill-[#d69619]")} />
          <span>Только избранное ({favoriteIds.size})</span>
        </button>

        {hasActiveFilters ? (
          <button
            type="button"
            onClick={resetAll}
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--soft)] underline underline-offset-2 hover:text-[var(--ink)] cursor-pointer"
          >
            <RotateCcw className="h-3 w-3" />
            <span>Сбросить фильтры</span>
          </button>
        ) : null}

        {comparisonIds.size > 0 ? (
          <button
            type="button"
            onClick={onOpenCompare}
            className="ml-auto text-xs font-semibold text-[var(--accent)] underline underline-offset-2 cursor-pointer"
          >
            Сравнить выбранных ({comparisonIds.size})
          </button>
        ) : null}
      </div>

      {matches.length === 0 ? (
        <EmptyState
          title="Поставщики не найдены"
          description={
            filter.favoritesOnly
              ? "В избранном пока нет поставщиков под выбранные фильтры."
              : "Проверьте фильтры или поищите нового производителя в реестре выставки «Продэкспо»."
          }
          actions={
            <>
              <Button variant="primary" onClick={resetAll}>
                Сбросить фильтры
              </Button>
              <Button
                variant="secondary"
                onClick={() => onGoDiscover(filter.query || filter.product || filter.category)}
              >
                Найти в реестре Продэкспо
              </Button>
            </>
          }
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-y border-[var(--strong-rule)] bg-[var(--table-head)] text-xs font-medium text-[var(--soft)]">
                <th className="py-2.5 px-3 w-[23%]">Поставщик</th>
                <th className="py-2.5 px-3 w-[19%]">Ассортимент</th>
                <th className="py-2.5 px-3 w-[15%]">Куда доставляют</th>
                <th className="py-2.5 px-3 w-[16%]">Минимальный заказ</th>
                <th className="py-2.5 px-3 w-[16%]">Оптовая цена</th>
                <th className="py-2.5 px-3 w-[11%] text-right">Действия</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--rule)]">
              {matches.map((supplier) => {
                const mark = marks[supplier.id];
                const isFav = Boolean(mark?.isFavorite);
                const isCmp = Boolean(mark?.inComparison);
                const available = productsForCategory(supplier, filter.category);
                const matched = matchingProducts(available, filter.query);
                const exact = filter.product ? matchingProducts(available, filter.product) : [];
                const goods = exact.length
                  ? exact
                  : matched.length
                    ? matched
                    : filter.category
                      ? available.length
                        ? available
                        : [filter.category]
                      : supplier.categories;
                const price = resolvePriceForFilter(supplier, filter);
                const checked = checkStamp(supplier.checkedAt, supplier.checkedAtTime, false);

                return (
                  <tr
                    key={supplier.id}
                    className={cn(
                      "align-top transition-colors hover:bg-[var(--hover)]/60",
                      isCmp && "bg-[var(--blush)]/60",
                    )}
                  >
                    <th
                      scope="row"
                      className={cn(
                        "py-3.5 px-3 font-normal",
                        isCmp && "shadow-[inset_3px_0_0_var(--mark)]",
                      )}
                    >
                      <button
                        type="button"
                        onClick={() => onOpenSupplier(supplier)}
                        className="text-left text-base font-semibold tracking-tight text-[var(--ink)] underline decoration-[var(--strong-rule)] underline-offset-4 hover:text-[var(--accent)] hover:decoration-[var(--accent)] cursor-pointer"
                      >
                        {supplier.name}
                      </button>
                      <div className="mt-1 text-xs text-[var(--mute)]">
                        {supplier.city ? `База: ${supplier.city}` : "Город не указан"}
                        {checked ? ` · сверка ${checked}` : ""}
                      </div>
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {supplier.acquisition === "discovery" ? (
                          <Badge tone="accent">Продэкспо + Luna AI</Badge>
                        ) : supplier.acquisition === "manual" ? (
                          <Badge tone="success">Добавлен админом</Badge>
                        ) : (
                          <Badge tone="neutral">Автосбор 6 ч</Badge>
                        )}
                        {mark?.statusTag ? (
                          <Badge tone={mark.statusTag === "rejected" ? "warning" : "success"}>
                            {statusLabelMap[mark.statusTag] ?? mark.statusTag}
                          </Badge>
                        ) : null}
                        {mark?.note ? (
                          <Badge tone="neutral">
                            <StickyNote className="h-3 w-3" />
                            Заметка
                          </Badge>
                        ) : null}
                        {supplier.sourceStatus === "stale" ? (
                          <Badge tone="warning">
                            <AlertTriangle className="h-3 w-3" />
                            Устаревшая сверка
                          </Badge>
                        ) : null}
                      </div>
                    </th>

                    <td className="py-3.5 px-3 text-[var(--ink)]">
                      <span>{goods.slice(0, 4).join(", ")}</span>
                      {goods.length > 4 ? (
                        <button
                          type="button"
                          onClick={() => onOpenSupplier(supplier)}
                          className="ml-1.5 text-xs text-[var(--mute)] underline underline-offset-2 hover:text-[var(--ink)] cursor-pointer"
                        >
                          ещё {goods.length - 4}
                        </button>
                      ) : null}
                    </td>

                    <td className="py-3.5 px-3 text-[var(--ink)]">
                      {supplier.regions.length ? (
                        supplier.regions.join(", ")
                      ) : (
                        <span className="text-[var(--mute)]">Не указано</span>
                      )}
                    </td>

                    <td className="py-3.5 px-3">
                      <div className={supplier.minimum ? "text-[var(--ink)]" : "text-[var(--mute)]"}>
                        {supplier.minimum || "Не найдено"}
                      </div>
                      <EvidenceDetails proof={supplier.evidence?.minimum} supplier={supplier} compact />
                    </td>

                    <td className="py-3.5 px-3">
                      {price.unpricedProduct ? (
                        <span className="text-xs text-[var(--mute)]">
                          Цена «{price.unpricedProduct}» не собрана
                        </span>
                      ) : price.price ? (
                        <div className="font-medium text-[var(--ink)]">{price.price}</div>
                      ) : price.priceNote ? (
                        <div className="text-[var(--soft)]">По запросу</div>
                      ) : (
                        <span className="text-[var(--mute)]">Не найдено</span>
                      )}
                      <EvidenceDetails
                        proof={
                          price.sourceUrl
                            ? { url: price.sourceUrl, quote: supplier.evidence?.price?.quote }
                            : supplier.evidence?.price ?? supplier.evidence?.priceNote
                        }
                        supplier={supplier}
                        compact
                      />
                    </td>

                    <td className="py-3.5 px-3">
                      <div className="flex items-center justify-end gap-1.5">
                        <FavoriteButton
                          compact
                          active={isFav}
                          supplierName={supplier.name}
                          onToggle={() => onToggleFavorite(supplier.id)}
                        />
                        <CompareButton
                          active={isCmp}
                          supplierName={supplier.name}
                          onToggle={() => onToggleCompare(supplier.id)}
                        />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
