import { compareNames, findSuppliers, formattedDate, loadLocal, readCatalog, saveLocal } from "./model/catalog.js";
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
const filter = { query: "", category: "", city: "", region: "", order: "name" };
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

function toggleSelection(id) {
  if (selected.has(id)) selected.delete(id);
  else selected.add(id);
  if (!saveLocal("comparison", [...selected])) warnStorage();
  navCount();
  for (const control of document.querySelectorAll("button[data-toggle]")) {
    if (control.dataset.toggle === id) setSelectionButton(control, suppliersById.get(id), selected.has(id));
  }
  if (isCompare()) renderComparison();
}

function openDetail(supplier) {
  catalogFocus = document.activeElement;
  byId("supplier-detail").replaceChildren(supplierDetail(
    supplier, selected.has(supplier.id), toggleSelection, notes.get(supplier.id) || "", saveNote, storageAvailable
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
  const heading = compare ? "Сравнение" : "Поставщики";
  document.title = heading + " | Поставка";
  byId("page-title").textContent = heading;
  byId("catalog-search").hidden = !ready || compare;
  updateTab("catalog-tab", !compare);
  updateTab("compare-tab", compare);
  byId("catalog-view").hidden = !ready || compare;
  byId("compare-view").hidden = !ready || !compare;
  if (!ready) return;
  if (compare) renderComparison();
  else renderResults();
}

function supplierCount(n) {
  const last = n % 10, tens = n % 100;
  const word = tens >= 11 && tens <= 14 ? "поставщиков" : last === 1 ? "поставщик" : last >= 2 && last <= 4 ? "поставщика" : "поставщиков";
  return String(n) + " " + word;
}

function renderResults() {
  const matches = findSuppliers(suppliers, filter);
  const count = supplierCount(matches.length);
  byId("results-title").textContent = count;
  byId("results-announcer").textContent = "Результат поиска: " + count + ".";
  byId("sort-help").textContent = sortHelp[filter.order];
  byId("sort-help").classList.toggle("sr-only", filter.order === "name");
  const applied = [filter.category, filter.city && "город: " + filter.city, filter.region && "доставка: " + filter.region].filter(Boolean);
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
    empty.replaceChildren(emptyState("Поставщики не найдены", "Попробуйте другое название, категорию продукта или направление доставки.", reset));
  } else {
    list.replaceChildren();
    empty.replaceChildren(emptyState("Справочник пока пуст", "В текущей версии каталога пока нет записей."));
  }
}

function resetFilters(includeQuery = false) {
  for (const id of ["category", "city", "region"]) {
    filter[id] = "";
    byId(id).value = "";
  }
  if (includeQuery) {
    filter.query = "";
    byId("search").value = "";
  }
  renderResults();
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
}

function renderComparison() {
  const chosen = [...selected].map((id) => suppliersById.get(id)).filter(Boolean);
  const container = byId("comparison");
  byId("comparison-heading").textContent = chosen.length ? supplierCount(chosen.length) + " в сравнении" : "Выбранные поставщики";
  if (!chosen.length) {
    const link = el("a", "btn primary", "Открыть каталог");
    link.href = "#catalog";
    container.replaceChildren(emptyState("Пока некого сравнивать", "Добавьте поставщиков кнопкой «Сравнить» в каталоге.", link));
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
    cell.append(name, remove);
    head.append(cell);
  }
  const body = table.createTBody();
  for (const [key, label] of comparisonFields) {
    const row = body.insertRow();
    const header = el("th", "", label);
    header.scope = "row";
    row.append(header);
    for (const supplier of chosen) row.insertCell().append(fieldContent(supplier, key, notes.get(supplier.id)));
  }
  outer.append(table);
  const hint = chosen.length === 1 ? el("p", "compare-hint", "Выберите ещё одного поставщика в каталоге, чтобы сопоставить условия.") : null;
  container.replaceChildren(...(hint ? [hint, outer] : [outer]));
}

async function load() {
  const loadStatus = byId("load-status");
  byId("retry").hidden = true;
  byId("load-title").textContent = "Загружаем справочник";
  byId("load-text").textContent = "";
  try {
    const response = await fetch("./data/catalog.json", { cache: "no-cache" });
    if (!response.ok) throw new Error("Catalogue unavailable");
    const catalog = readCatalog(await response.json());
    suppliers = catalog.suppliers;
    suppliersById = new Map(suppliers.map((s) => [s.id, s]));
    for (const id of selected) if (!suppliersById.has(id)) selected.delete(id);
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
    ready = true;
    loadStatus.hidden = true;
    renderPage();
  } catch {
    byId("load-title").textContent = "Не удалось загрузить каталог";
    byId("load-text").textContent = "Проверьте соединение и попробуйте ещё раз.";
    byId("retry").hidden = false;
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
byId("search").addEventListener("input", (event) => { filter.query = event.target.value; renderResults(); });
byId("sort").addEventListener("change", (event) => { filter.order = event.target.value; renderResults(); });
for (const id of ["category", "city", "region"]) {
  byId(id).addEventListener("change", (event) => { filter[id] = event.target.value; renderResults(); });
}
byId("filter-toggle").addEventListener("click", (event) => {
  const btn = event.currentTarget;
  btn.setAttribute("aria-expanded", String(btn.getAttribute("aria-expanded") !== "true"));
});
byId("reset-filters").addEventListener("click", () => {
  resetFilters();
  if (byId("filter-toggle").getClientRects().length) byId("filter-toggle").focus();
  else byId("category").focus();
});
document.querySelector(".skip").addEventListener("click", (event) => {
  event.preventDefault();
  byId("workspace").focus();
});
window.addEventListener("hashchange", () => {
  if (byId("supplier-dialog").open) byId("supplier-dialog").close();
  renderPage();
  window.scrollTo(0, 0);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "/" || event.ctrlKey || event.altKey || event.metaKey || !ready || isCompare() || byId("supplier-dialog").open) return;
  if (event.target.matches("input, textarea, select, [contenteditable=true]")) return;
  event.preventDefault();
  byId("search").focus();
});
if (!storageAvailable) warnStorage();
renderPage();
load();
