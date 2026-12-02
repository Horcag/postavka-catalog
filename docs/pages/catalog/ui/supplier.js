import { formattedDate, matchingProducts, safeWebsite } from "../model/catalog.js";

export function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

export function button(text, className, action) {
  const node = el("button", className, text);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

export function emptyState(heading, description, action) {
  const block = el("div", "empty");
  block.append(el("h3", "", heading), el("p", "", description));
  if (action) block.append(action);
  return block;
}

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "./assets/icons.svg#" + name);
  svg.append(use);
  return svg;
}

export function selectionButton(supplier, selected, toggle) {
  const node = button("", "toggle-compare", () => toggle(supplier.id));
  node.dataset.toggle = supplier.id;
  setSelectionButton(node, supplier, selected);
  return node;
}

export function setSelectionButton(node, supplier, selected) {
  const label = selected ? "В сравнении" : "Сравнить";
  node.replaceChildren(icon(selected ? "check" : "plus"), el("span", "toggle-label", label));
  node.setAttribute("aria-pressed", String(selected));
  node.setAttribute("aria-label", selected ? "В сравнении: " + supplier.name + ", убрать" : "Сравнить: " + supplier.name);
  node.title = selected ? "Убрать из сравнения" : "Добавить в сравнение";
  node.closest("tr")?.classList.toggle("chosen", selected);
}

function ledgerCell(className, label, content) {
  const cell = el("td", className);
  const mobileLabel = el("span", "mobile-label", label);
  mobileLabel.setAttribute("aria-hidden", "true");
  cell.append(mobileLabel);
  const val = el("span", "cell-value");
  val.append(content || el("span", "missing", "Не указано"));
  cell.append(val);
  return cell;
}

export function supplierRow(supplier, selected, toggle, openDetail, filter) {
  const row = el("tr", selected ? "chosen" : "");
  row.dataset.supplier = supplier.id;
  const identity = el("th", "identity");
  identity.scope = "row";
  identity.append(button(supplier.name, "name-button", () => openDetail(supplier)));
  const base = el("span", "supplier-city", supplier.city ? "База: " + supplier.city : "Город не указан");
  identity.append(base);

  const matched = matchingProducts(supplier, filter.query);
  const goods = matched.length ? matched : supplier.categories;
  const productCell = ledgerCell("assortment", "Ассортимент", goods.join(", "));
  const region = ledgerCell("destination", "Доставка", supplier.regions.join(", "));
  const minimum = ledgerCell("minimum", "Мин. заказ", supplier.minimum);
  let price = supplier.price;
  const amount = price.match(/\d[\d \u00a0]*(?:[.,]\d+)?\s*₽\s*\/\s*[а-яё]+\.?/i);
  if (amount) {
    const fragment = document.createDocumentFragment();
    const context = (price.slice(0, amount.index) + price.slice(amount.index + amount[0].length)).replace(/,\s*,/g, ",").replace(/^[,\s]+|[,\s]+$/g, "");
    fragment.append(amount[0]);
    if (context) fragment.append(el("span", "price-detail", context));
    price = fragment;
  } else if (!price && supplier.priceNote) {
    price = /по запросу|у менеджера/i.test(supplier.priceNote) ? "По запросу" : supplier.priceNote;
  }
  const pricing = ledgerCell("pricing" + (supplier.price ? " published" : ""), "Цена", price);
  if (!supplier.price && supplier.priceNote) pricing.title = supplier.priceNote;
  const choice = el("td", "choose");
  choice.append(selectionButton(supplier, selected, toggle));
  row.append(identity, productCell, region, minimum, pricing, choice);
  return row;
}

function externalLink(url, label) {
  const node = el("a", "", label);
  node.href = url.href;
  node.target = "_blank";
  node.rel = "noopener noreferrer";
  return node;
}

function contactLink(supplier, key) {
  const value = supplier[key];
  if (!value) return null;
  let href;
  if (key === "website") {
    const url = safeWebsite(value);
    return url ? externalLink(url, url.hostname.replace(/^www\./, "")) : null;
  }
  if (key === "phone" && /^[+\d\s().-]+$/.test(value) && /\d{5,}/.test(value.replace(/\D/g, ""))) {
    href = "tel:" + value.replace(/[^+\d]/g, "");
  }
  if (key === "email" && /^[^\s@?&#/]+@[^\s@?&#/]+\.[^\s@?&#/]+$/.test(value)) href = "mailto:" + value;
  if (!href) return value;
  const node = el("a", "", value);
  node.href = href;
  return node;
}

export const conditionFields = [
  ["city", "Город поставщика"], ["regions", "Куда доставляют"], ["minimum", "Минимальный заказ"],
  ["price", "Оптовая цена"], ["delivery", "Условия доставки"], ["documents", "Документы"]
];
const contactFields = [["phone", "Телефон"], ["email", "Электронная почта"], ["website", "Сайт поставщика"]];
export const comparisonFields = [
  ["city", "Город базы"], ["regions", "Доставка в"], ["minimum", "Мин. заказ"], ["price", "Оптовая цена"],
  ["delivery", "Условия доставки"], ["products", "Примеры товаров"], ["categories", "Категории"],
  ["documents", "Документы"], ...contactFields,
  ["sources", "Источники"], ["checkedAt", "Дата проверки"], ["note", "Моя заметка"]
];

function sourceList(supplier) {
  if (!supplier.sources.length) return null;
  const list = el("ul", "source-list");
  for (const source of supplier.sources) {
    const item = el("li");
    const url = safeWebsite(source.url);
    item.append(externalLink(url, source.label || url.hostname));
    list.append(item);
  }
  return list;
}

export function fieldContent(supplier, key, note = "") {
  let value = supplier[key];
  if (key === "price") value = [supplier.price, supplier.priceNote].filter(Boolean).join(" ");
  if (key === "checkedAt") value = formattedDate(value);
  if (key === "note") value = note;
  if (key === "sources") value = sourceList(supplier);
  if (["phone", "email", "website"].includes(key)) value = contactLink(supplier, key);
  if (Array.isArray(value)) value = value.join(", ");
  if (value) return value;
  return el("span", "missing", key === "note" ? "Пока нет" : "Не указано");
}

function section(title) {
  const node = el("section", "detail-section");
  node.append(el("h3", "", title));
  return node;
}

function factsSection(title, fields, supplier) {
  const node = section(title);
  const items = el("dl", "detail-facts");
  for (const [key, label] of fields) {
    const value = el("dd");
    value.append(fieldContent(supplier, key));
    items.append(el("dt", "", label), value);
  }
  node.append(items);
  return node;
}

export function supplierDetail(supplier, selected, toggle, currentNote, saveNote, storageAvailable) {
  const content = document.createDocumentFragment();
  const title = el("h2", "", supplier.name);
  title.id = "detail-title";
  content.append(title);
  if (supplier.categories.length) content.append(el("p", "categories", supplier.categories.join(", ")));
  if (supplier.description) content.append(el("p", "card-description", supplier.description));
  content.append(selectionButton(supplier, selected, toggle));
  content.append(factsSection("Контакты", contactFields, supplier), factsSection("Условия закупки", conditionFields, supplier));
  if (supplier.products.length) {
    const assortment = section("В ассортименте");
    assortment.append(el("p", "", supplier.products.join(", ")));
    content.append(assortment);
  }
  const sources = section("Источники");
  sources.append(fieldContent(supplier, "sources"));
  const checkedAt = formattedDate(supplier.checkedAt);
  if (checkedAt) sources.append(el("p", "checked", "Дата проверки: " + checkedAt));
  const notes = section("Моя заметка");
  const note = el("textarea", "note");
  note.value = currentNote;
  note.id = "supplier-note";
  note.setAttribute("aria-label", "Моя заметка о поставщике " + supplier.name);
  note.setAttribute("aria-describedby", "note-hint");
  note.placeholder = "Например, что уточнить при следующем звонке";
  const hint = el("p", "note-status", storageAvailable ? "Заметка сохраняется в этом браузере." : "Хранилище недоступно. Заметка сохранится до закрытия страницы.");
  hint.id = "note-hint";
  hint.setAttribute("role", "status");
  note.addEventListener("input", () => {
    const success = saveNote(supplier.id, note.value);
    const message = success ? "Сохранено в этом браузере." : "Хранилище недоступно. Заметка сохранится до закрытия страницы.";
    if (hint.textContent !== message) hint.textContent = message;
  });
  notes.append(note, hint);
  content.append(sources, notes);
  return content;
}
