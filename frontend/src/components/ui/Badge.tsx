import React from "react";
import { clsx } from "clsx";

const TONES: Record<string, string> = {
  completed:
    "bg-emerald-500/15 text-emerald-700 border-emerald-500/35 dark:bg-emerald-400/15 dark:text-emerald-300 dark:border-emerald-400/30 backdrop-blur-md",
  failed:
    "bg-rose-500/15 text-rose-700 border-rose-500/35 dark:bg-rose-400/15 dark:text-rose-300 dark:border-rose-400/30 backdrop-blur-md",
  processing:
    "bg-amber-500/15 text-amber-700 border-amber-500/35 dark:bg-amber-400/15 dark:text-amber-300 dark:border-amber-400/30 backdrop-blur-md",
  neutral:
    "bg-slate-500/10 text-slate-700 border-slate-400/30 dark:bg-white/10 dark:text-slate-200 dark:border-white/15 backdrop-blur-md",
  indigo:
    "bg-cyan-500/15 text-cyan-800 border-cyan-500/35 dark:bg-cyan-400/15 dark:text-cyan-200 dark:border-cyan-400/30 backdrop-blur-md",
};

export function Badge({
  tone = "neutral",
  children,
  className,
}: {
  tone?: "completed" | "failed" | "processing" | "neutral" | "indigo";
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium",
        TONES[tone] || TONES.neutral,
        className
      )}
    >
      {children}
    </span>
  );
}
