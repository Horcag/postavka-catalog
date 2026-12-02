import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "@/shared/lib";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
  children: ReactNode;
}

export function Button({
  variant = "secondary",
  size = "md",
  className,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-[3px] font-medium transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        variant === "primary" &&
          "bg-[var(--ink)] text-[var(--paper)] hover:bg-[#353732] border border-[var(--ink)]",
        variant === "secondary" &&
          "bg-[var(--paper)] text-[var(--ink)] border border-[var(--control-rule)] hover:bg-[var(--hover)]",
        variant === "ghost" && "bg-transparent text-[var(--soft)] hover:bg-[var(--hover)] hover:text-[var(--ink)]",
        variant === "danger" &&
          "bg-[var(--blush)] text-[var(--accent)] border border-[var(--accent)]/30 hover:bg-[#f3ded3]",
        className,
      )}
      {...props}
    />
  );
}
