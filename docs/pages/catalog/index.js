import { connectService } from "./api/supplier-service.js";
import { discoveryView } from "./ui/discovery.js";
import { focusPicker, mountPickers, replaceOptions, setPickValue } from "./ui/pickers.js";
import { compareNames, findSuppliers, formattedDate, loadLocal, normalizedText, orderSuppliers, readCatalog, saveLocal } from "./model/catalog.js";
import {
  button, comparisonFields, el, emptyState, fieldContent, setSelectionButton, supplierRow, supplierDetail
} from "./ui/supplier.js";

const byId = (id) => document.getElementById(id);
const initialSelection = loadLocal("comparison");
const initialNotes = loadLocal("notes");
const selected = new Set(initialSelection.value.filter((id) => typeof id === "string"));
const notes = new Map(initialNotes.value.filter((entry) =>
  Array.isArray(entry) && entry.length === 2 && entry.every((part) => typeof part === "string")
));
const filter = { query: "", category: "", product: "", city: "", region: "", order: "name" };
const sortHelp = {
  name: "Поставщики упорядочены по названию.",
  minimum: "Сначала поставщики, у которых опубликованы сведения о минимальном заказе. В каждой группе названия идут по алфавиту.",
  price: "Сначала поставщики с опубликованной ценой товара. Предложение запросить прайс не влияет на порядок. В каждой группе названия идут по алфавиту."
};
let suppliers = [];
let suppliersById = new Map();
let ready = false;
let storageAvailable = initialNotes.available && initialSelection.available;
let catalogFocus = null;
let clearedSelection = [];
let service;
let loadDiscovery;
let liveCatalog = false;
let searchFailed = false;
let searchRevision = 0;
let searchTimer;
let searchRequest;
let searchMatches = null;

function warnStorage() {
  storageAvailable = false;
  const warning = byId("storage-warning");
  warning.textContent = "Хранилище браузера недоступно. Заметки и выбор для сравнения останутся только на открытой странице.";
  warning.hidden = false;
}

function navCount() {
  byId("selection-count").textContent = String(selected.size);
  byId("compare-tab").classList.toggle("has-selection", selected.size > 0);
  byId("selection-link").hidden = !selected.size;
  byId("selection-link").textContent = "Сравнить выбранных (" + selected.size + ")";
}

function saveNote(id, text) {
  if (text.trim()) notes.set(id, text);
  else notes.delete(id);
  const success = saveLocal("notes", [...notes]);
  if (!success) warnStorage();
  return success;
}

function selectionChanged() {
  if (!saveLocal("comparison", [...selected])) warnStorage();
  navCount();
  if (isCompare()) renderComparison();
}

function toggleSelection(id) {
  clearedSelection = [];
  byId("undo-bar").hidden = true;
  if (selected.has(id)) selected.delete(id);
  else selected.add(id);
  selectionChanged();
  for (const control of document.querySelectorAll("button[data-toggle]")) {
    if (control.dataset.toggle === id) setSelectionButton(control, suppliersById.get(id), selected.has(id));
  }
}

function openDetail(supplier) {
  catalogFocus = document.activeElement;
  byId("dialog-owner").textContent = supplier.name;
  byId("supplier-detail").replaceChildren(supplierDetail(
    supplier, selected.has(supplier.id), toggleSelection, notes.get(supplier.id) || "", saveNote, storageAvailable, filter
  ));
  const dialog = byId("supplier-dialog");
  dialog.showModal();
  dialog.scrollTop = 0;
  byId("dialog-close").focus({ preventScroll: true });
}

function updateTab(id, active) {
  const tab = byId(id);
  tab.classList.toggle("active", active);
  if (active) tab.setAttribute("aria-current", "page");
  else tab.removeAttribute("aria-current");
}

function isCompare() {
  return location.hash === "#compare";
}

function renderPage() {
  const compare = isCompare();
  const discover = location.hash === "#discover";
  const catalog = !compare && !discover;
  const heading = compare ? "Сравнение" : discover ? "Найти ещё" : "Поставщики";
  document.title = heading + " | Поставка";
  byId("page-title").textContent = heading;
  byId("catalog-search").hidden = !ready || !catalog;
  updateTab("catalog-tab", catalog);
  updateTab("compare-tab", compare);
  updateTab("discover-tab", discover);
  byId("catalog-view").hidden = !ready || !catalog;
  byId("compare-view").hidden = !ready || !compare;
  byId("discover-view").hidden = !loadDiscovery || !discover;
  byId("load-status").hidden = ready || Boolean(discover && loadDiscovery);
  if (discover && loadDiscovery) { loadDiscovery(); return; }
  if (!ready) return;
  if (compare) renderComparison();
  else if (catalog) renderResults();
}

function supplierCount(n) {
  const last = n % 10, tens = n % 100;
  const word = tens >= 11 && tens <= 14 ? "поставщиков" : last === 1 ? "поставщик" : last >= 2 && last <= 4 ? "поставщика" : "поставщиков";
  return String(n) + " " + word;
}

function renderResults() {
  const matches = searchMatches === null ? findSuppliers(suppliers, filter)
    : orderSuppliers(searchMatches, filter);
  const count = supplierCount(matches.length);
  byId("results-title").textContent = count;
  byId("results-announcer").textContent = "Результат поиска: " + count + ".";
  byId("sort-help").textContent = sortHelp[filter.order];
  byId("sort-help").classList.toggle("sr-only", filter.order === "name");
  const applied = [filter.category, filter.product, filter.city && "город: " + filter.city, filter.region && "доставка: " + filter.region].filter(Boolean);
  byId("filter-summary").hidden = applied.length === 0;
  const summary = applied.join(", ");
  byId("filter-summary").textContent = summary;
  byId("reset-filters").hidden = applied.length === 0;
  byId("filters-heading").textContent = applied.length ? "Фильтры (" + applied.length + ")" : "Фильтры";
  const list = byId("supplier-list");
  const empty = byId("catalog-empty");
  empty.hidden = matches.length > 0;
  byId("ledger").hidden = matches.length === 0;
  if (matches.length) {
    list.replaceChildren(...matches.map((supplier) => supplierRow(supplier, selected.has(supplier.id), toggleSelection, openDetail, filter)));
  } else if (suppliers.length) {
    const reset = button("Сбросить поиск и фильтры", "btn primary", () => { resetFilters(true); byId("search").focus(); });
    list.replaceChildren();
    const block = emptyState("Поставщики не найдены", "Проверьте фильтры или поищите производителя среди участников отраслевого каталога.", reset);
    block.append(button("Найти ещё поставщиков", "btn discover-cta", () => {
      byId("discovery-search").value = filter.query || filter.product || filter.category;
      positions.discover = 0;
      location.hash = "#discover";
    }));
    empty.replaceChildren(block);
  } else {
    list.replaceChildren();
    empty.replaceChildren(emptyState("Справочник пока пуст", "В текущей версии каталога пока нет записей."));
  }
}

function resetFilters(includeQuery = false) {
  for (const id of ["category", "product", "city", "region"]) {
    filter[id] = "";
    setPickValue(id, "");
  }
  if (includeQuery) {
    filter.query = "";
    byId("search").value = "";
  }
  updateProducts();
  filterChanged();
}

function updateProducts() {
  const values = suppliers.flatMap((supplier) => filter.category ? supplier.productsByCategory[filter.category] || [] : supplier.products);
  const byName = new Map();
  for (const value of values) if (!byName.has(normalizedText(value))) byName.set(normalizedText(value), value);
  const products = [...byName.values()].sort(compareNames);
  filter.product = replaceOptions("product", products.length ? "Все товары" : "Позиции не указаны", products, !products.length);
}

function showDataMode() {
  byId("data-source").hidden = false;
  byId("mode-label").textContent = !liveCatalog ? "Резервная копия каталога" : searchFailed ? "Поиск по загруженной копии" : "Данные сервера";
  byId("mode-inline").hidden = liveCatalog && !searchFailed;
  byId("mode-inline").textContent = liveCatalog ? "Локальный поиск" : "Резервная копия";
  byId("source-detail").textContent = !liveCatalog ? "Сервер каталога недоступен. Используется сохранённая версия из этой публикации."
    : searchFailed ? "Серверный поиск временно недоступен. Фильтры применены к последней загруженной версии каталога."
    : "Каталог и поиск доступны через API.";
}

function rememberFilters() {
  try {
    history.replaceState({ ...(history.state || {}), purchasingFilters: { ...filter } }, "");
  } catch { /* The active tab continues to hold the selected filters. */ }
}

function restoreFilters() {
  const saved = history.state?.purchasingFilters;
  if (!saved || typeof saved !== "object") return;
  for (const id of ["category", "product", "city", "region", "sort"]) {
    if (id === "product") updateProducts();
    const key = id === "sort" ? "order" : id;
    const value = saved[key];
    const select = byId(id);
    const available = select.tomselect?.options;
    const valid = available ? Object.hasOwn(available, value) : [...select.options].some((option) => option.value === value);
    if (typeof value === "string" && valid) { setPickValue(id, value); filter[key] = value; }
  }
  if (typeof saved.query === "string") {
    byId("search").value = saved.query;
    filter.query = saved.query;
  }
}

function filterChanged() {
  rememberFilters();
  searchMatches = null;
  renderResults();
  clearTimeout(searchTimer);
  searchRequest?.abort();
  const revision = ++searchRevision;
  if (!liveCatalog) return;
  searchTimer = setTimeout(async () => {
    searchRequest = new AbortController();
    try {
      const response = readCatalog(await service.search(filter, searchRequest.signal));
      const result = findSuppliers(response.suppliers, filter);
      if (revision !== searchRevision) return;
      searchFailed = false;
      const previous = byId("supplier-list");
      const fingerprint = [...previous.children].map((row) => row.dataset.supplier).join("\n");
      searchMatches = result;
      let updated = false;
      for (const supplier of result) {
        if (JSON.stringify(suppliersById.get(supplier.id)) !== JSON.stringify(supplier)) updated = true;
        suppliersById.set(supplier.id, supplier);
      }
      if (updated) suppliers = [...suppliersById.values()];
      const sorted = orderSuppliers(result, filter);
      if (updated || fingerprint !== sorted.map((supplier) => supplier.id).join("\n")) renderResults();
    } catch {
      if (revision !== searchRevision) return;
      searchFailed = true;
    }
    showDataMode();
  }, 110);
}

function populateFilters() {
  const valuesByControl = {
    category: suppliers.flatMap((s) => s.categories),
    region: suppliers.flatMap((s) => s.regions),
    city: suppliers.map((s) => s.city)
  };
  for (const [id, values] of Object.entries(valuesByControl)) {
    const select = byId(id);
    for (const value of [...new Set(values.filter(Boolean))].sort(compareNames)) {
      select.add(new Option(value, value));
    }
  }
  updateProducts();
  mountPickers();
}

function renderComparison() {
  const chosen = [...selected].map((id) => suppliersById.get(id)).filter(Boolean);
  const container = byId("comparison");
  const unavailable = selected.size - chosen.length;
  const pending = unavailable ? el("p", "notice", "В текущей версии данных нет части выбранных поставщиков (" + unavailable + "). Выбор сохранён и восстановится при появлении их карточек.") : null;
  byId("comparison-heading").textContent = unavailable ? "Выбрано: " + selected.size + ". Доступно: " + chosen.length
    : chosen.length ? supplierCount(chosen.length) + " в сравнении" : "Выбранные поставщики";
  byId("clear-comparison").hidden = !selected.size;
  if (!chosen.length) {
    const link = el("a", "btn primary", "Открыть каталог");
    link.href = "#catalog";
    const state = pending || emptyState("Пока некого сравнивать", "Добавьте поставщиков кнопкой «Сравнить» в каталоге.", link);
    container.replaceChildren(state);
    return;
  }
  const outer = el("div", "compare-scroll");
  outer.setAttribute("role", "region");
  outer.setAttribute("aria-label", "Таблица сравнения поставщиков");
  outer.tabIndex = 0;
  const table = el("table");
  const caption = el("caption", "sr-only", "Сопоставление поставщиков по условиям работы и контактам");
  const cols = el("colgroup");
  cols.append(el("col", "compare-field"));
  for (const supplier of chosen) cols.append(el("col"));
  table.append(caption, cols);
  table.style.minWidth = "calc(clamp(94px, 17vw, 190px) + " + chosen.length + " * clamp(118px, 23vw, 234px))";
  const head = table.createTHead().insertRow();
  const first = el("th", "", "Условие");
  first.scope = "col";
  head.append(first);
  for (const [index, supplier] of chosen.entries()) {
    const cell = el("th");
    cell.scope = "col";
    const name = button(supplier.name, "name-button compare-name", () => openDetail(supplier));
    const remove = button("Убрать", "text-btn remove-btn", () => {
      toggleSelection(supplier.id);
      const remaining = container.querySelectorAll(".remove-btn");
      (remaining[Math.min(index, remaining.length - 1)] || container.querySelector("a"))?.focus();
    });
    remove.setAttribute("aria-label", "Убрать из сравнения: " + supplier.name);
    cell.append(name);
    if (supplier.sourceStatus === "stale") cell.append(el("span", "stale-label", "Сведения требуют обновления"));
    cell.append(remove);
    head.append(cell);
  }
  const body = table.createTBody();
  for (const [key, label] of comparisonFields) {
    const row = body.insertRow();
    const header = el("th", "", label);
    header.scope = "row";
    row.append(header);
    for (const supplier of chosen) row.insertCell().append(fieldContent(supplier, key, notes.get(supplier.id), filter));
  }
  outer.append(table);
  const hint = chosen.length === 1 ? el("p", "compare-hint", "Выберите ещё одного поставщика в каталоге, чтобы сопоставить условия.") : null;
  container.replaceChildren(...[pending, hint, outer].filter(Boolean));
}

async function load() {
  const loadStatus = byId("load-status");
  byId("retry").hidden = true;
  byId("load-title").textContent = "Загружаем справочник";
  byId("load-text").textContent = "";
  try {
    if (!service) {
      service = await connectService();
      loadDiscovery = discoveryView(service);
    }
    const { value: catalog, live } = await service.dataset("catalog", readCatalog);
    liveCatalog = live;
    showDataMode();
    if (live) {
      service.status().then((status) => {
        if (!status) return;
        const stamp = formattedDate(status.lastSuccessfulAt?.slice(0, 10));
        const recent = { partial: "Часть источников не обновилась.", failed: "Последнее обновление не завершилось.", running: "Сейчас идёт обновление.", interrupted: "Последнее обновление было прервано." };
        byId("refresh-detail").textContent = [stamp ? "Последнее успешное обновление: " + stamp : "", recent[status.state] || ""].filter(Boolean).join(" ");
      }).catch(() => { byId("refresh-detail").textContent = "Состояние фонового обновления сейчас недоступно."; });
    }
    suppliers = catalog.suppliers;
    suppliersById = new Map(suppliers.map((s) => [s.id, s]));
    navCount();
    const date = formattedDate(catalog.updatedAt);
    if (date) {
      for (const id of ["edition", "mobile-edition"]) {
        byId(id + "-date").textContent = date;
        byId(id + "-date").dateTime = catalog.updatedAt;
        byId(id).hidden = false;
      }
    }
    populateFilters();
    restoreFilters();
    ready = true;
    loadStatus.hidden = true;
    renderPage();
    if ([filter.query, filter.city, filter.region, filter.category, filter.product].some(Boolean)) filterChanged();
  } catch {
    byId("load-title").textContent = "Не удалось загрузить каталог";
    byId("load-text").textContent = "Проверьте соединение и попробуйте ещё раз.";
    byId("retry").hidden = false;
    renderPage();
  }
}

byId("retry").addEventListener("click", load);
byId("dialog-close").addEventListener("click", () => byId("supplier-dialog").close());
byId("supplier-dialog").addEventListener("close", () => {
  if (isCompare()) {
    const name = byId("detail-title")?.textContent;
    renderComparison();
    const original = [...byId("comparison").querySelectorAll(".compare-name")].find((item) => item.textContent === name);
    (original || byId("comparison").querySelector("a"))?.focus({ preventScroll: true });
  } else if (catalogFocus?.isConnected) {
    catalogFocus.focus({ preventScroll: true });
  }
});
byId("supplier-dialog").addEventListener("click", (event) => {
  if (event.target !== byId("supplier-dialog")) return;
  const rect = event.target.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) event.target.close();
});
byId("search").addEventListener("input", (event) => { filter.query = event.target.value; filterChanged(); });
byId("sort").addEventListener("change", (event) => { filter.order = event.target.value; rememberFilters(); renderResults(); });
for (const id of ["category", "product", "city", "region"]) {
  byId(id).addEventListener("change", (event) => {
    filter[id] = event.target.value;
    if (id === "category") updateProducts();
    filterChanged();
  });
}
byId("filter-toggle").addEventListener("click", (event) => {
  const btn = event.currentTarget;
  btn.setAttribute("aria-expanded", String(btn.getAttribute("aria-expanded") !== "true"));
});
byId("reset-filters").addEventListener("click", () => {
  resetFilters();
  if (byId("filter-toggle").getClientRects().length) byId("filter-toggle").focus();
  else focusPicker("category");
});
byId("clear-comparison").addEventListener("click", () => {
  clearedSelection = [...selected];
  selected.clear();
  selectionChanged();
  byId("undo-bar").hidden = false;
  byId("undo-comparison").focus();
});
byId("undo-comparison").addEventListener("click", () => {
  for (const id of clearedSelection) selected.add(id);
  clearedSelection = [];
  byId("undo-bar").hidden = true;
  selectionChanged();
  byId("clear-comparison").focus();
});
document.querySelector(".skip").addEventListener("click", (event) => {
  event.preventDefault();
  byId("workspace").focus();
});
const positions = { catalog: 0, compare: 0, discover: 0 };
const route = () => isCompare() ? "compare" : location.hash === "#discover" ? "discover" : "catalog";
let activeRoute = route();
if ("scrollRestoration" in history) history.scrollRestoration = "manual";
window.addEventListener("hashchange", () => {
  positions[activeRoute] = window.scrollY;
  activeRoute = route();
  if (ready) rememberFilters();
  if (byId("supplier-dialog").open) byId("supplier-dialog").close();
  renderPage();
  window.scrollTo(0, positions[activeRoute]);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "/" || event.ctrlKey || event.altKey || event.metaKey || !ready || location.hash === "#discover" || isCompare() || byId("supplier-dialog").open) return;
  if (event.target.matches("input, textarea, select, [contenteditable=true]")) return;
  event.preventDefault();
  byId("search").focus();
});
if (!storageAvailable) warnStorage();
renderPage();
load();
