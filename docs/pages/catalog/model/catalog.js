const collator = new Intl.Collator("ru", { sensitivity: "base", numeric: true });
const dateFormat = new Intl.DateTimeFormat("ru", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
const keyPrefix = "postavka:" + new URL(".", document.baseURI).pathname;

export function compareNames(a, b) {
  return collator.compare(a, b);
}

export function formattedDate(iso) {
  if (typeof iso !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return "";
  const day = new Date(iso + "T12:00:00Z");
  if (Number.isNaN(day.getTime()) || day.toISOString().slice(0, 10) !== iso) return "";
  return dateFormat.format(day);
}

function cleanString(value) {
  return typeof value === "string" ? value.trim() : "";
}

function stringList(value) {
  return Array.isArray(value) ? [...new Set(value.map(cleanString).filter(Boolean))] : [];
}

export function safeWebsite(value) {
  if (!value) return null;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url : null;
  } catch {
    return null;
  }
}

export function readCatalog(raw) {
  if (!raw || !Array.isArray(raw.suppliers)) throw new Error("Missing suppliers");
  const ids = new Set();
  const suppliers = raw.suppliers.map((item) => {
    if (!item || !cleanString(item.id) || !cleanString(item.name) || ids.has(item.id.trim())) {
      throw new Error("Invalid supplier");
    }
    const supplier = {};
    for (const key of ["id", "name", "city", "description", "minimum", "price", "priceNote", "delivery", "documents", "phone", "email", "website", "checkedAt"]) {
      supplier[key] = cleanString(item[key]);
    }
    ids.add(supplier.id);
    supplier.categories = stringList(item.categories);
    supplier.regions = stringList(item.regions);
    supplier.products = stringList(item.products);
    supplier.sources = Array.isArray(item.sources)
      ? item.sources.filter((source) => source && safeWebsite(source.url)).map((source) => ({
          label: cleanString(source.label), url: source.url
        }))
      : [];
    return supplier;
  });
  return { suppliers, updatedAt: cleanString(raw.updatedAt) };
}

function normalizedText(text) {
  return text.toLocaleLowerCase("ru").replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

export function matchingProducts(supplier, query) {
  const tokens = normalizedText(query).split(" ").filter(Boolean);
  return supplier.products.filter((product) => tokens.some((token) => normalizedText(product).includes(token)));
}

export function findSuppliers(suppliers, { query, category, city, region, order }) {
  const tokens = normalizedText(query).split(" ").filter(Boolean);
  return suppliers.filter((supplier) => {
    if (category && !supplier.categories.includes(category)) return false;
    if (city && supplier.city !== city) return false;
    if (region && !supplier.regions.includes(region)) return false;
    const searchText = normalizedText([supplier.name, supplier.description, supplier.city, ...supplier.regions, ...supplier.categories, ...supplier.products].join(" "));
    return tokens.every((token) => searchText.includes(token));
  }).sort((a, b) => {
    const priority = order === "minimum" || order === "price" ? Number(Boolean(b[order])) - Number(Boolean(a[order])) : 0;
    return priority || compareNames(a.name, b.name);
  });
}

export function loadLocal(key) {
  try {
    const value = JSON.parse(localStorage.getItem(keyPrefix + ":" + key) || "[]");
    return { value: Array.isArray(value) ? value : [], available: true };
  } catch {
    return { value: [], available: false };
  }
}

export function saveLocal(key, value) {
  try {
    localStorage.setItem(keyPrefix + ":" + key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}
