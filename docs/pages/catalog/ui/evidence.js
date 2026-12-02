import { formattedDate, safeWebsite } from "../model/catalog.js";

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text) node.textContent = text;
  return node;
}

function sourceLink(url, label) {
  const checked = safeWebsite(url);
  if (!checked) return null;
  const link = element("a", "fact-link", label);
  link.href = checked.href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function sourceDetails(proof) {
  const page = sourceLink(proof?.url, "Открыть страницу поставщика");
  if (!page) return null;
  const details = element("details", "fact-evidence");
  const title = element("summary", "", "Основание");
  const checked = formattedDate(proof.checkedAt);
  details.append(title);
  const excerpts = [...(Array.isArray(proof.additionalQuotes) ? proof.additionalQuotes : []), proof.quote];
  for (const quote of excerpts.filter(Boolean)) details.append(element("q", "fact-quote", quote));
  details.append(page);
  if (checked) details.append(element("small", "fact-date", "Проверено " + checked));
  return details;
}

function confirmedDocuments(supplier) {
  const links = (supplier.documentLinks || []).map((document) =>
    sourceLink(document.url, document.label || "Открыть документ")
  ).filter(Boolean);
  if (!links.length) {
    const message = supplier.documentStatus === "unverified"
      ? "При последней проверке файл подтвердить не удалось."
      : "Файл договора или сертификата в проверенных источниках не найден.";
    return element("small", "fact-note", message);
  }
  const list = element("ul", "fact-files");
  for (const link of links) {
    const item = element("li", "");
    item.append(link);
    list.append(item);
  }
  return list;
}

export function proofValue(supplier, key, {compact = false} = {}) {
  const section = element(compact ? "span" : "div", "field-proof");
  const byRequest = !supplier.price && key === "price" && supplier.priceNote;
  const info = byRequest ? (compact ? "По запросу" : supplier.priceNote) : supplier[key];
  const proof = supplier.evidence?.[byRequest ? "priceNote" : key] || supplier.evidence?.[key];
  section.append(element("span", info && !byRequest ? "fact-value" : "fact-unknown",
    info || (key === "documents" ? "Сведения о документах не опубликованы" : "Не найдено в источнике")));
  if (compact && proof?.url) {
    const link = sourceLink(proof.url, "Источник");
    if (link) {
      link.setAttribute("aria-label", "Источник сведений: " + supplier.name);
      link.title = proof.quote || "Открыть источник";
      section.append(link);
    }
  } else if (proof?.url) {
    const details = sourceDetails(proof);
    if (details) section.append(details);
  }
  const lost = (supplier.fieldWarnings || []).find((warning) => warning.field === key);
  if (!compact && lost) {
    const date = formattedDate(lost.lastSeenAt);
    section.append(element("small", "fact-note", "При обновлении это условие исчезло из источника." +
      (date ? " Последнее подтверждение: " + date + "." : "")));
  }
  if (key === "documents" && !compact) {
    section.append(confirmedDocuments(supplier));
    if (/деклараци|сертификат/i.test(supplier.documents || "")) {
      const registry = element("details", "fact-evidence");
      registry.append(element("summary", "", "Как проверить документ"),
        element("p", "fact-note", "Запросите номер документа на нужный товар. Сверьте продукцию, заявителя и статус в реестре."),
        sourceLink("https://pub.fsa.gov.ru/rds/declaration", "Декларации Росаккредитации"),
        sourceLink("https://pub.fsa.gov.ru/rss/certificate", "Сертификаты Росаккредитации"));
      section.append(registry);
    }
  }
  if (key === "price" && !compact && !supplier.price && /^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$/i.test(supplier.email || "")) {
    const mail = element("a", "fact-link", "Запросить цену по почте");
    const params = new URLSearchParams({
      subject: "Запрос оптовой цены и условий поставки",
      body: "Добрый день!\n\nПрошу рассчитать поставку.\nТовар: \nКоличество и единица: \nАдрес и дата доставки: \n\nПодскажите, пожалуйста, наличие, стоимость с доставкой, условия оплаты и какие документы вы предоставляете при отгрузке."
    });
    mail.href = "mailto:" + supplier.email + "?" + params.toString().replaceAll("+", "%20");
    mail.title = "Открыть черновик в почтовой программе";
    section.append(mail);
  }
  return section;
}

export function priceSummary(supplier) {
  return proofValue(supplier, "price", {compact: true});
}

export function noteEditor(supplier, currentNote, saveNote, storageAvailable) {
  const section = element("section", "detail-section buyer-note");
  const title = element("h3", "", "Моя заметка");
  const label = element("label", "sr-only", "Моя заметка о поставщике " + supplier.name);
  label.htmlFor = "supplier-note";
  const note = element("textarea", "buyer-notepad");
  note.id = "supplier-note";
  note.value = currentNote || "";
  note.rows = 3;
  note.placeholder = "Что уточнить: например, цена партии с доставкой";
  const status = element("p", "buyer-note-status", storageAvailable
    ? "Видно только в этом браузере." : "Доступно только до закрытия страницы.");
  status.id = "note-hint";
  status.setAttribute("role", "status");
  note.setAttribute("aria-describedby", status.id);
  note.addEventListener("input", () => {
    const saved = saveNote(supplier.id, note.value);
    const message = saved ? (note.value.trim() ? "Сохранено в этом браузере." : "Заметка очищена.")
      : "Изменения доступны только до закрытия страницы.";
    if (status.textContent !== message) status.textContent = message;
  });
  section.append(title, label, note, status);
  return section;
}

export function reputationSection(supplier) {
  const links = (supplier.reputationLinks || []).map((item) => sourceLink(item.url, item.label)).filter(Boolean);
  if (!links.length) return null;
  const section = element("section", "detail-section");
  section.append(element("h3", "", "Проверка компании"));
  const list = element("ul", "fact-files");
  for (const link of links) {
    const item = element("li", "");
    item.append(link);
    list.append(item);
  }
  section.append(list);
  return section;
}
