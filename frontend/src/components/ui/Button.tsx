import React from "react";
import { clsx } from "clsx";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
}

export function Button({
  variant = "primary",
  size = "md",
  className,
  children,
  ...props
}: ButtonProps) {
  const base =
    "inline-flex items-center justify-center gap-2 rounded-xl font-medium transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-cyan-400/50 disabled:opacity-50 disabled:pointer-events-none active:scale-[0.98] cursor-pointer";
  const variants = {
    primary:
      "bg-gradient-to-r from-cyan-500 via-indigo-500 to-violet-500 text-white shadow-[0_6px_20px_-4px_rgba(99,102,241,0.5)] hover:brightness-110 border border-white/25",
    secondary:
      "glass-pill text-slate-800 dark:text-slate-100 hover:bg-white/80 dark:hover:bg-white/14",
    ghost:
      "text-slate-600 dark:text-slate-300 hover:bg-white/55 dark:hover:bg-white/10",
    danger:
      "bg-gradient-to-r from-rose-500 to-pink-600 text-white shadow-[0_6px_18px_-4px_rgba(244,63,94,0.45)] hover:brightness-110 border border-white/20",
  };
  const sizes = {
    sm: "text-xs px-3 py-1.5",
    md: "text-sm px-4 py-2",
  };

  return (
    <button className={clsx(base, variants[variant], sizes[size], className)} {...props}>
      {children}
    </button>
  );
}
