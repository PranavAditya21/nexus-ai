import React from "react";
import { clsx } from "clsx";

export function Card({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className={clsx(
        "glass-surface rounded-2xl transition-all duration-200",
        className
      )}
    >
      {children}
    </div>
  );
}
