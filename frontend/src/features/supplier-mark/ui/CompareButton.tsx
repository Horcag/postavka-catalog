import { Check, Plus } from "lucide-react";
import { cn } from "@/shared/lib";

export interface CompareButtonProps {
  active: boolean;
  supplierName: string;
  onToggle: () => void;
}

export function CompareButton({ active, supplierName, onToggle }: CompareButtonProps) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-pressed={active}
      aria-label={active ? `Убрать из сравнения: ${supplierName}` : `Сравнить: ${supplierName}`}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-[3px] border px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer whitespace-nowrap",
        active
          ? "border-[var(--accent)] bg-[var(--blush)] text-[var(--accent)]"
          : "border-[var(--control-rule)] bg-[var(--paper)] text-[var(--ink)] hover:bg-[var(--hover)]",
      )}
    >
      {active ? <Check className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
      <span>{active ? "В сравнении" : "Сравнить"}</span>
    </button>
  );
}
