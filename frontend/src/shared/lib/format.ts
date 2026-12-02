import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

const collator = new Intl.Collator("ru", { sensitivity: "base", numeric: true });
const dateFormat = new Intl.DateTimeFormat("ru", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const checkDayFormat = new Intl.DateTimeFormat("ru", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "Europe/Moscow",
});
const checkTimeFormat = new Intl.DateTimeFormat("ru", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "Europe/Moscow",
});
const currency = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 });

export function compareNames(a: string, b: string): number {
  return collator.compare(a, b);
}

export function formattedDate(iso?: string | null): string {
  if (!iso || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return "";
  const day = new Date(`${iso}T12:00:00Z`);
  if (Number.isNaN(day.getTime()) || day.toISOString().slice(0, 10) !== iso) return "";
  return dateFormat.format(day);
}

export function checkStamp(
  day?: string | null,
  timestamp?: string | null,
  includeTime = true,
): string {
  if (
    timestamp &&
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/i.test(timestamp)
  ) {
    const instant = new Date(timestamp);
    if (!Number.isNaN(instant.getTime())) {
      const d = checkDayFormat.format(instant);
      return includeTime ? `${d}, ${checkTimeFormat.format(instant)} МСК` : d;
    }
  }
  return formattedDate(day);
}

export function safeWebsite(value?: string | null): URL | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url : null;
  } catch {
    return null;
  }
}

export function normalizedText(text: string): string {
  return text
    .toLocaleLowerCase("ru")
    .replaceAll("ё", "е")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

const cheeseForms = new Set([
  "сыр",
  "сыра",
  "сыру",
  "сыром",
  "сыре",
  "сыры",
  "сыров",
  "сырам",
  "сырами",
  "сырах",
]);

export function hasWord(normalized: string, word: string): boolean {
  if (cheeseForms.has(word)) {
    return normalized.split(" ").some((part) => cheeseForms.has(part));
  }
  return normalized.includes(word);
}

export function supplierCountLabel(n: number): string {
  const last = n % 10;
  const tens = n % 100;
  const word =
    tens >= 11 && tens <= 14
      ? "поставщиков"
      : last === 1
        ? "поставщик"
        : last >= 2 && last <= 4
          ? "поставщика"
          : "поставщиков";
  return `${n} ${word}`;
}

export function formatRubPrice(priceRub: number, unit: string): string {
  return `${currency.format(priceRub)} ₽/${unit}`;
}
