import type { ReactNode } from "react";
import { cn } from "@/shared/lib";

export interface BadgeProps {
  tone?: "neutral" | "accent" | "success" | "warning";
  className?: string;
  children: ReactNode;
}

export function Badge({ tone = "neutral", className, children }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-[3px] px-2 py-0.5 text-[11px] font-medium leading-tight border",
        tone === "neutral" && "bg-[var(--table-head)] text-[var(--soft)] border-[var(--rule)]",
        tone === "accent" && "bg-[var(--blush)] text-[var(--accent)] border-[var(--accent)]/30",
        tone === "success" && "bg-[#ebf5ee] text-[#1c6b3a] border-[#1c6b3a]/25",
        tone === "warning" && "bg-[#fdf5e6] text-[#94580c] border-[#94580c]/25",
        className,
      )}
    >
      {children}
    </span>
  );
}
