import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";
import { cn } from "@/shared/lib";

export interface SelectOption {
  value: string;
  label: string;
}

export interface SelectProps {
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  ariaLabel?: string;
  variant?: "underline" | "boxed";
  searchable?: boolean;
  className?: string;
}

export function Select({
  value,
  options,
  onChange,
  placeholder = "Выберите...",
  ariaLabel,
  variant = "boxed",
  searchable,
  className,
}: SelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  const showSearch = searchable ?? options.length > 8;
  const selected = options.find((opt) => opt.value === value);

  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase("ru");
    if (!q) return options;
    return options.filter((opt) => opt.label.toLocaleLowerCase("ru").includes(q));
  }, [options, query]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) {
        setOpen(false);
        setQuery("");
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        setQuery("");
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    if (showSearch) {
      requestAnimationFrame(() => searchInputRef.current?.focus());
    }
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, showSearch]);

  return (
    <div ref={containerRef} className={cn("relative", className)}>
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel}
        onClick={() => {
          setOpen((prev) => !prev);
          setQuery("");
        }}
        className={cn(
          "flex w-full items-center justify-between gap-2 text-left text-sm transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]",
          variant === "underline"
            ? "border-b border-[var(--control-rule)] bg-transparent py-1.5 font-medium text-[var(--ink)] hover:border-[var(--ink)]"
            : "rounded-[3px] border border-[var(--control-rule)] bg-[var(--paper)] px-3 py-1.5 font-medium text-[var(--ink)] hover:bg-[var(--hover)]",
          open && (variant === "underline" ? "border-[var(--accent)]" : "border-[var(--accent)]"),
        )}
      >
        <span className={cn("truncate", !selected && "text-[var(--mute)] font-normal")}>
          {selected ? selected.label : placeholder}
        </span>
        <ChevronDown
          className={cn(
            "h-4 w-4 shrink-0 text-[var(--mute)] transition-transform duration-150",
            open && "rotate-180 text-[var(--accent)]",
          )}
        />
      </button>

      {open ? (
        <div
          role="listbox"
          className="absolute left-0 right-0 z-40 mt-1 min-w-[200px] overflow-hidden rounded-[4px] border border-[var(--strong-rule)] bg-[var(--paper)] shadow-lg"
        >
          {showSearch ? (
            <div className="relative border-b border-[var(--rule)] p-1.5 bg-[var(--canvas)]">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--mute)]" />
              <input
                ref={searchInputRef}
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Быстрый фильтр..."
                className="w-full rounded-[3px] border border-[var(--rule)] bg-[var(--paper)] py-1 pl-7 pr-2 text-xs focus:outline-none focus:border-[var(--accent)]"
              />
            </div>
          ) : null}

          <div className="max-h-60 overflow-y-auto py-1">
            {filtered.length === 0 ? (
              <div className="px-3 py-2 text-xs text-[var(--mute)]">Ничего не найдено</div>
            ) : (
              filtered.map((opt) => {
                const isSelected = opt.value === value;
                return (
                  <button
                    key={opt.value || "__empty__"}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    onClick={() => {
                      onChange(opt.value);
                      setOpen(false);
                      setQuery("");
                    }}
                    className={cn(
                      "flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-sm transition-colors cursor-pointer",
                      isSelected
                        ? "bg-[var(--blush)] text-[var(--accent)] font-medium"
                        : "text-[var(--ink)] hover:bg-[var(--hover)]",
                    )}
                  >
                    <span className="truncate">{opt.label}</span>
                    {isSelected ? <Check className="h-3.5 w-3.5 shrink-0" /> : null}
                  </button>
                );
              })
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
