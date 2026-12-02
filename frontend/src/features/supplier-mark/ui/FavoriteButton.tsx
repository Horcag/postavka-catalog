import { Star } from "lucide-react";
import { cn } from "@/shared/lib";

export interface FavoriteButtonProps {
  active: boolean;
  supplierName: string;
  compact?: boolean;
  onToggle: () => void;
}

export function FavoriteButton({
  active,
  supplierName,
  compact = false,
  onToggle,
}: FavoriteButtonProps) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-pressed={active}
      aria-label={active ? `Убрать из избранного: ${supplierName}` : `В избранное: ${supplierName}`}
      title={active ? "Убрать из избранного" : "Добавить в избранное"}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-[3px] border text-xs font-medium transition-colors cursor-pointer",
        compact ? "h-8 w-8" : "px-2.5 py-1.5",
        active
          ? "border-[#c78b18] bg-[#fdf6e7] text-[#9b6607]"
          : "border-[var(--rule)] bg-[var(--paper)] text-[var(--mute)] hover:border-[var(--control-rule)] hover:text-[var(--ink)]",
      )}
    >
      <Star className={cn("h-3.5 w-3.5", active && "fill-[#d69619] text-[#c78b18]")} />
      {!compact ? <span>{active ? "В избранном" : "В избранное"}</span> : null}
    </button>
  );
}
