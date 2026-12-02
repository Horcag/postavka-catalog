import { compareNames, formattedDate, hasWord, normalizedText, safeWebsite } from "../model/catalog.js";
import { mountPickers, replaceOptions, setPickValue } from "./pickers.js";
import { button, el, emptyState } from "./supplier.js";

export function readCandidates(raw) {
  if (!raw || !Array.isArray(raw.candidates)) throw new Error("Missing candidates");
  const candidates = raw.candidates.filter((item) =>
    item && typeof item.name === "string" && item.name.trim() && safeWebsite(item.sourceUrl)
  );
  return { candidates, updatedAt: raw.updatedAt };
}

function link(url, label) {
  const anchor = el("a", "", label);
  anchor.href = url.href;
  anchor.rel = "noopener noreferrer";
  anchor.target = "_blank";
  return anchor;
}

export function discoveryView(service) {
  mountPickers(document.getElementById("discover-view"));
  const container = document.getElementById("discovery-results");
  const status = document.getElementById("discovery-status");
  const field = document.getElementById("discovery-search");
  let dataset;
  let loading = false;
  let revision = 0;
  let debounce;
  let request;
  let fingerprint;
  let rowsFromApi;
  let searchFailed = false;
  let page = 1;
  const pageSize = 24;
  const city = document.getElementById("discovery-city");
  const detailed = document.getElementById("profiles-only");
  const pagination = document.getElementById("discovery-pages");
  const prev = document.getElementById("discovery-prev");
  const next = document.getElementById("discovery-next");
  function render() {
    if (!dataset) return;
    const tokens = normalizedText(field.value).split(" ").filter(Boolean);
    const entries = rowsFromApi?.candidates || dataset.value.candidates.filter((item) => {
      if (city.value && item.city !== city.value) return false;
      if (detailed.checked && (item.level || "profile") !== "profile") return false;
      const text = normalizedText([item.name, item.city, item.originRegion, item.description, item.category, ...(item.categories || []), ...(item.products || []), ...(item.descriptionTerms || [])].filter(Boolean).join(" "));
      return tokens.every((token) => hasWord(text, token));
    });
    const total = rowsFromApi?.total ?? entries.length;
    const pageCount = Math.ceil(total / pageSize);
    page = Math.max(1, Math.min(page, pageCount));
    pagination.hidden = pageCount < 2;
    prev.disabled = page === 1;
    next.disabled = page >= pageCount;
    document.getElementById("discovery-page").textContent = "Страница " + page + " из " + pageCount;
    const date = formattedDate(dataset.value.updatedAt);
    status.textContent = "Найдено: " + total + ". " + (searchFailed ? "Поиск по загруженной копии" : dataset.live ? "Данные сервера" : "Резервная копия") + (date ? ". Дата указателя: " + date : ".");
    if (!entries.length) {
      const clear = field.value || city.value || detailed.checked ? button("Сбросить условия поиска", "btn", () => {
        field.value = "";
        setPickValue("discovery-city", "");
        detailed.checked = false;
        field.focus();
        changed();
      }) : null;
      container.replaceChildren(emptyState("Кандидатов не найдено", "Попробуйте другую формулировку или вернитесь к каталогу поставщиков.", clear));
      return;
    }
    const items = el("ul", "candidate-list");
    for (const item of rowsFromApi ? entries : entries.slice((page - 1) * pageSize, page * pageSize)) {
      const row = el("li");
      const info = el("div", "candidate-info");
      info.append(el("h3", "", item.name));
      const depth = (item.level || "profile") === "profile" ? "Детальная карточка" : "Запись в указателе";
      const address = [item.city, item.originRegion].filter(Boolean).join(", ");
      if (address) info.append(el("p", "supplier-city", "Город / регион компании: " + address));
      const profileDate = formattedDate(item.profileCheckedAt);
      info.append(el("p", "candidate-depth", depth + (profileDate ? ", проверена " + profileDate : "")));
      if (item.profileStatus === "stale" || item.profileStatus === "unavailable") {
        const label = item.profileStatus === "stale" ? "Не удалось обновить карточку" : "Карточка сейчас недоступна";
        info.append(el("p", "stale-label", label));
      }
      const facts = el("div", "candidate-goods");
      facts.textContent = (item.products?.length ? item.products.join(", ") : (item.categories || []).join(", ")) || item.category || "Товарная рубрика не указана";
      const links = el("div", "candidate-links");
      links.append(link(safeWebsite(item.sourceUrl), item.sourceName || "Карточка в каталоге"));
      const website = safeWebsite(item.website);
      if (website) links.append(link(website, "Страница компании"));
      row.append(info, facts, links);
      items.append(row);
    }
    container.replaceChildren(items);
  }
  function refresh() {
    if (!dataset) return;
    const key = JSON.stringify([field.value, city.value, detailed.checked]);
    if (fingerprint !== key) page = 1;
    fingerprint = key;
    rowsFromApi = null;
    render();
    clearTimeout(debounce);
    request?.abort();
    const current = ++revision;
    if (!dataset.live) return;
    debounce = setTimeout(async () => {
      request = new AbortController();
      try {
        const response = await service.searchDiscovery({
          q: field.value.trim(), city: city.value, level: detailed.checked ? "profile" : "",
          limit: String(pageSize), offset: String((page - 1) * pageSize)
        }, request.signal);
        const validated = readCandidates(response);
        if (!Number.isInteger(response.total) || response.total < validated.candidates.length) throw new Error("Missing total");
        if (current !== revision) return;
        rowsFromApi = { candidates: validated.candidates, total: response.total };
        searchFailed = false;
      } catch {
        if (current !== revision) return;
        searchFailed = true;
      }
      render();
    }, 110);
  }
  async function load() {
    if (dataset) { refresh(); return; }
    if (loading) return;
    loading = true;
    status.textContent = "Загружаем кандидатов.";
    container.replaceChildren();
    try {
      dataset = await service.dataset("discovery", readCandidates);
      const cities = [...new Set(dataset.value.candidates.map((item) => item.city).filter(Boolean))].sort(compareNames);
      replaceOptions("discovery-city", "Все города", cities);
      refresh();
    } catch {
      status.textContent = "Источники поиска временно недоступны.";
      container.replaceChildren(button("Повторить поиск кандидатов", "btn", load));
    } finally { loading = false; }
  }
  function changed() { page = 1; refresh(); }
  field.addEventListener("input", changed);
  city.addEventListener("change", changed);
  detailed.addEventListener("change", changed);
  function turnPage(amount) {
    page += amount;
    refresh();
    status.scrollIntoView({ block: "start" });
    status.tabIndex = -1;
    status.focus({ preventScroll: true });
  }
  prev.addEventListener("click", () => turnPage(-1));
  next.addEventListener("click", () => turnPage(1));
  return load;
}
