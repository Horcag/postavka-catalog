import type { SupplierDTO, SupplierOffer } from "@/shared/api";
import { compareNames, formatRubPrice, formattedDate, hasWord, normalizedText } from "@/shared/lib";

export interface CatalogFilter {
  query: string;
  category: string;
  product: string;
  city: string;
  region: string;
  order: "name" | "minimum" | "price";
  favoritesOnly: boolean;
}

export const DEFAULT_CATALOG_FILTER: CatalogFilter = {
  query: "",
  category: "",
  product: "",
  city: "",
  region: "",
  order: "name",
  favoritesOnly: false,
};

export function productsForCategory(supplier: SupplierDTO, category: string): string[] {
  if (!category) return supplier.products;
  const mapped = supplier.productsByCategory?.[category];
  if (Array.isArray(mapped) && mapped.length > 0) return mapped;
  return supplier.categories.length === 1 ? supplier.products : [];
}

export function matchingProducts(products: string[], query: string): string[] {
  const tokens = normalizedText(query).split(" ").filter(Boolean);
  if (!tokens.length) return [];
  return products.filter((product) =>
    tokens.every((token) => hasWord(normalizedText(product), token)),
  );
}

export function matchingOffers(
  supplier: SupplierDTO,
  query: string,
  category = "",
): SupplierOffer[] {
  const offers = supplier.offers ?? [];
  const tokens = normalizedText(query).split(" ").filter(Boolean);
  const allowed = category
    ? new Set(productsForCategory(supplier, category).map(normalizedText))
    : null;
  return offers.filter((row) => {
    if (allowed && !allowed.has(normalizedText(row.name))) return false;
    const name = normalizedText(row.name);
    return tokens.every((token) => hasWord(name, token));
  });
}

export function selectedProductTerm(supplier: SupplierDTO, filter: CatalogFilter): string {
  const query = filter.query.trim();
  const words = normalizedText(query).split(" ").filter(Boolean);
  const isProductQuery =
    words.length > 0 &&
    supplier.products.some((name) => words.every((word) => hasWord(normalizedText(name), word)));
  return filter.product || (isProductQuery ? query : "");
}

export interface EffectivePrice {
  price: string;
  priceNote: string;
  priceDate: string;
  unpricedProduct: string;
  sourceUrl?: string;
}

export function resolvePriceForFilter(
  supplier: SupplierDTO,
  filter: CatalogFilter,
): EffectivePrice {
  const term = selectedProductTerm(supplier, filter);
  if (!term) {
    return {
      price: supplier.price ?? "",
      priceNote: supplier.priceNote ?? "",
      priceDate: supplier.priceDate ?? supplier.priceListDate ?? "",
      unpricedProduct: "",
      sourceUrl: supplier.evidence?.price?.url ?? supplier.evidence?.priceNote?.url,
    };
  }
  const rows = matchingOffers(supplier, term, filter.category);
  if (!rows.length) {
    if (supplier.price) {
      const exampleName = normalizedText(supplier.price.split(",")[0] ?? "");
      const ok = normalizedText(term)
        .split(" ")
        .filter(Boolean)
        .every((part) => hasWord(exampleName, part));
      if (ok) {
        return {
          price: supplier.price,
          priceNote: "",
          priceDate: supplier.priceDate ?? supplier.priceListDate ?? "",
          unpricedProduct: "",
          sourceUrl: supplier.evidence?.price?.url,
        };
      }
    }
    return {
      price: "",
      priceNote: "",
      priceDate: "",
      unpricedProduct: term,
      sourceUrl: supplier.evidence?.price?.url ?? supplier.website ?? undefined,
    };
  }
  const row = rows.find((item) => normalizedText(item.name) === normalizedText(term)) ?? rows[0];
  const pDate = formattedDate(row.priceDate);
  const lDate = formattedDate(supplier.priceListDate);
  const dated = pDate ? ` (цена от ${pDate})` : lDate ? ` (прайс от ${lDate})` : "";
  return {
    price: `${row.name}, ${formatRubPrice(row.priceRub, row.unit)}${dated}`,
    priceNote: "",
    priceDate: row.priceDate ?? supplier.priceListDate ?? "",
    unpricedProduct: "",
    sourceUrl: row.sourceUrl,
  };
}

export function filterAndSortSuppliers(
  suppliers: SupplierDTO[],
  filter: CatalogFilter,
  favoriteIds?: ReadonlySet<string>,
): SupplierDTO[] {
  const tokens = normalizedText(filter.query).split(" ").filter(Boolean);
  const matched = suppliers.filter((supplier) => {
    if (filter.favoritesOnly && favoriteIds && !favoriteIds.has(supplier.id)) return false;
    if (filter.category && !supplier.categories.includes(filter.category)) return false;
    const products = productsForCategory(supplier, filter.category);
    if (filter.product) {
      const words = normalizedText(filter.product).split(" ").filter(Boolean);
      if (!products.some((entry) => words.every((word) => hasWord(normalizedText(entry), word)))) {
        return false;
      }
    }
    if (filter.city && supplier.city !== filter.city) return false;
    if (filter.region && !supplier.regions.includes(filter.region)) return false;
    const assortment = filter.category
      ? [filter.category, ...products]
      : [supplier.description ?? "", ...supplier.categories, ...products];
    const searchText = normalizedText(
      [supplier.name, supplier.city ?? "", ...supplier.regions, ...assortment].join(" "),
    );
    return tokens.every((token) => hasWord(searchText, token));
  });

  return [...matched].sort((a, b) => {
    const priority = (item: SupplierDTO): number => {
      if (filter.order === "minimum") return item.minimum ? 1 : 0;
      if (filter.order === "price") return resolvePriceForFilter(item, filter).price ? 1 : 0;
      return 0;
    };
    return priority(b) - priority(a) || compareNames(a.name, b.name);
  });
}

export function staleReasonText(supplier: SupplierDTO): string {
  if (/timed?\s*out|timeout|тайм[ -]?аут|превышено время|истекло время/i.test(supplier.sourceError ?? "")) {
    return "При последней попытке сайт не ответил вовремя.";
  }
  return "При последней попытке повторно подтвердить условия не удалось.";
}

export function supplierOriginBadge(supplier: SupplierDTO): {
  label: string;
  tone: "accent" | "success" | "neutral";
} {
  if (supplier.acquisition === "manual") {
    return { label: "Добавлен админом", tone: "success" };
  }
  if (supplier.acquisition === "discovery") {
    const modelAssisted =
      supplier.modelReview?.mode === "model_assisted" ||
      supplier.modelReview?.usedForAdmission === true ||
      Object.values(supplier.evidence ?? {}).some(
        (ev) => ev?.method === "model" || ev?.items?.some((item) => item?.method === "model"),
      );
    return modelAssisted
      ? { label: "Продэкспо + Luna AI", tone: "accent" }
      : { label: "Продэкспо (автопроверка)", tone: "accent" };
  }
  return { label: "Автосбор 6 ч", tone: "neutral" };
}
