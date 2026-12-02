import { formattedDate, matchingRows, priceText, safeWebsite } from "../model/catalog.js";

function textElement(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

export function offerTable(supplier, query) {
  const block = document.createElement("section");
  block.className = "detail-section offer-section";
  block.append(textElement("h3", "Товарные цены"));
  if (supplier.priceListDate) block.append(textElement("p", "Дата прайса: " + formattedDate(supplier.priceListDate)));
  const label = textElement("label", "Найти товар в прайсе");
  label.htmlFor = "offer-query";
  const input = document.createElement("input");
  input.type = "search";
  input.id = "offer-query";
  input.placeholder = "Название товара";
  input.value = query;
  const count = document.createElement("p");
  count.className = "offer-count";
  count.setAttribute("role", "status");
  const table = document.createElement("table");
  const title = table.createTHead().insertRow();
  for (const text of ["Товар и источник", "Цена", "Мин. партия"]) {
    const th = textElement("th", text); th.scope = "col"; title.append(th);
  }
  const body = table.createTBody();
  const nav = document.createElement("div");
  nav.className = "discovery-pages";
  const prev = textElement("button", "Назад"), next = textElement("button", "Далее");
  for (const btn of [prev, next]) { btn.type = "button"; btn.className = "btn"; }
  const position = document.createElement("span");
  nav.append(prev, position, next);
  block.append(label, input, count, table, nav);
  let page = 1;
  function show() {
    const rows = matchingRows(supplier, input.value);
    const pages = Math.ceil(rows.length / 10);
    count.textContent = rows.length ? "Строк прайса: " + rows.length : "Товар в опубликованном прайсе не найден.";
    table.hidden = !rows.length;
    nav.hidden = pages < 2;
    prev.disabled = page <= 1;
    next.disabled = page >= pages;
    position.textContent = page + " из " + pages;
    body.replaceChildren();
    for (const row of rows.slice((page - 1) * 10, page * 10)) {
      const tr = body.insertRow();
      const anchor = textElement("a", row.name);
      anchor.href = safeWebsite(row.sourceUrl).href;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      tr.insertCell().append(anchor);
      const price = tr.insertCell();
      price.append(priceText(row));
      if (row.priceDate && row.priceDate !== supplier.priceListDate) price.append(textElement("small", formattedDate(row.priceDate)));
      tr.insertCell().textContent = row.minimum || "Не указано";
    }
  }
  input.addEventListener("input", () => { page = 1; show(); });
  prev.addEventListener("click", () => { page -= 1; show(); });
  next.addEventListener("click", () => { page += 1; show(); });
  show();
  return block;
}
