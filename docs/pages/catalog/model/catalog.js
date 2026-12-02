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
    for (const key of ["id", "name", "city", "description", "minimum", "price", "priceNote", "delivery", "documents", "phone", "email", "website", "checkedAt", "documentStatus", "sourceStatus", "sourceError", "lastAttemptedAt", "priceListDate"]) {
      supplier[key] = cleanString(item[key]);
    }
    ids.add(supplier.id);
    supplier.categories = stringList(item.categories);
    supplier.regions = stringList(item.regions);
    supplier.products = stringList(item.products);
    supplier.productsByCategory = Object.fromEntries(supplier.categories.map((category) => [
      category, Array.isArray(item.productsByCategory?.[category]) ? stringList(item.productsByCategory[category])
        : supplier.categories.length === 1 ? supplier.products : []
    ]));
    supplier.offers = Array.isArray(item.offers) ? item.offers.filter((offer) =>
      offer && cleanString(offer.name) && Number.isFinite(offer.priceRub) && offer.priceRub >= 0 && cleanString(offer.unit) && safeWebsite(offer.sourceUrl)
    ).map((offer) => ({
      name: cleanString(offer.name), category: cleanString(offer.category), unit: cleanString(offer.unit),
      priceRub: offer.priceRub, minimum: cleanString(offer.minimum), priceDate: cleanString(offer.priceDate),
      sourceUrl: offer.sourceUrl
    })) : [];
    supplier.fieldWarnings = Array.isArray(item.fieldWarnings) ? item.fieldWarnings.filter((warning) =>
      warning && cleanString(warning.field) && formattedDate(warning.lastSeenAt)
    ).map((warning) => ({ field: warning.field, lastSeenAt: warning.lastSeenAt })) : [];
    supplier.evidence = item.evidence && typeof item.evidence === "object" ? item.evidence : {};
    supplier.documentLinks = Array.isArray(item.documentLinks)
      ? item.documentLinks.filter((document) => document && safeWebsite(document.url)).map((document) => ({ url: document.url, label: cleanString(document.label) }))
      : [];
    supplier.reputationLinks = Array.isArray(item.reputationLinks) ? item.reputationLinks.filter((entry) =>
      entry && ["map", "business_directory"].includes(entry.kind) && safeWebsite(entry.url)
    ).map((entry) => ({
      url: entry.url, label: cleanString(entry.label), kind: entry.kind,
      checkedAt: cleanString(entry.checkedAt), source: cleanString(entry.source)
    })) : [];
    supplier.sources = Array.isArray(item.sources)
      ? item.sources.filter((source) => source && safeWebsite(source.url)).map((source) => ({
          label: cleanString(source.label), url: source.url
        }))
      : [];
    return supplier;
  });
  return { suppliers, updatedAt: cleanString(raw.updatedAt) };
}

export function normalizedText(text) {
  return text.toLocaleLowerCase("ru").replaceAll("ё", "е").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

const cheeseForms = new Set(["сыр", "сыра", "сыру", "сыром", "сыре", "сыры", "сыров", "сырам", "сырами", "сырах"]);

export function hasWord(normalized, word) {
  return cheeseForms.has(word) ? normalized.split(" ").some((part) => cheeseForms.has(part)) : normalized.includes(word);
}

export function matchingProducts(supplier, query) {
  const tokens = normalizedText(query).split(" ").filter(Boolean);
  return tokens.length ? supplier.products.filter((product) => tokens.every((token) => hasWord(normalizedText(product), token))) : [];
}

const currency = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 });

export function matchingRows(supplier, query, category = "") {
  const tokens = normalizedText(query).split(" ").filter(Boolean);
  const allowed = category ? new Set((supplier.productsByCategory[category] || []).map(normalizedText)) : null;
  return supplier.offers.filter((row) => {
    if (allowed && !allowed.has(normalizedText(row.name))) return false;
    const name = normalizedText(row.name);
    return tokens.every((token) => hasWord(name, token));
  });
}

export function priceText(row) {
  return currency.format(row.priceRub) + " ₽/" + row.unit;
}

export function selectedTerm(supplier, filter) {
  const query = filter.query || "";
  const words = normalizedText(query).split(" ").filter(Boolean);
  const isProductQuery = words.length && supplier.products.some((name) => words.every((word) => hasWord(normalizedText(name), word)));
  return filter.product || (isProductQuery ? query : "");
}

export function priceForFilter(supplier, filter) {
  const term = selectedTerm(supplier, filter);
  if (!term) return supplier;
  const rows = matchingRows(supplier, term, filter.category);
  if (!rows.length) {
    if (!supplier.price) return supplier;
    const exampleName = normalizedText(supplier.price.split(",")[0]);
    if (normalizedText(term).split(" ").filter(Boolean).every((part) => hasWord(exampleName, part))) return supplier;
    return { ...supplier, price: "", priceNote: "", unpricedProduct: term };
  }
  const row = rows.find((item) => normalizedText(item.name) === normalizedText(term)) || rows[0];
  const date = formattedDate(row.priceDate || supplier.priceListDate);
  return { ...supplier, price: row.name + ", " + priceText(row) + (date ? " (цена от " + date + ")" : ""), priceNote: null,
    evidence: { ...supplier.evidence, price: { url: row.sourceUrl, checkedAt: supplier.checkedAt } } };
}

export function orderSuppliers(suppliers, filter) {
  const { order } = filter;
  function priority(supplier) {
    if (order === "minimum") return Boolean(supplier.minimum);
    if (order === "price") return Boolean(priceForFilter(supplier, filter).price);
    return false;
  }
  return [...suppliers].sort((a, b) => Number(priority(b)) - Number(priority(a)) || compareNames(a.name, b.name));
}

export function findSuppliers(suppliers, filter) {
  const { query, category, product, city, region } = filter;
  const tokens = normalizedText(query).split(" ").filter(Boolean);
  const matches = suppliers.filter((supplier) => {
    if (category && !supplier.categories.includes(category)) return false;
    const products = category ? supplier.productsByCategory[category] || [] : supplier.products;
    if (product) {
      const words = normalizedText(product).split(" ").filter(Boolean);
      if (!products.some((entry) => words.every((word) => hasWord(normalizedText(entry), word)))) return false;
    }
    if (city && supplier.city !== city) return false;
    if (region && !supplier.regions.includes(region)) return false;
    const assortment = category ? [category, ...products] : [supplier.description, ...supplier.categories, ...products];
    const searchText = normalizedText([supplier.name, supplier.city, ...supplier.regions, ...assortment].join(" "));
    return tokens.every((token) => hasWord(searchText, token));
  });
  return orderSuppliers(matches, filter);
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
