import { useEffect, useState } from "react";
import { Loader2, Sparkles } from "lucide-react";
import { api } from "../services/apiClient";

export function BackendWarmupBanner({ compact = false }: { compact?: boolean }) {
  const [warming, setWarming] = useState(false);

  useEffect(() => {
    // Only ping in real browser environments when backend might be asleep on free tier
    if (typeof window === "undefined" || !api.checkBackendHealth) return;
    let active = true;
    const delayTimer = window.setTimeout(() => {
      if (active) setWarming(true);
    }, 2200);

    api
      .checkBackendHealth(65000)
      .catch(() => false)
      .finally(() => {
        active = false;
        window.clearTimeout(delayTimer);
        setWarming(false);
      });

    return () => {
      active = false;
      window.clearTimeout(delayTimer);
    };
  }, []);

  if (!warming) return null;

  return (
    <div
      className={`glass-pill flex items-center gap-2 rounded-full border border-cyan-400/45 bg-cyan-500/15 px-3.5 py-1.5 text-xs font-medium text-cyan-800 dark:text-cyan-200 ${
        compact ? "" : "mx-auto w-fit"
      }`}
    >
      <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-500 shrink-0" />
      <Sparkles className="h-3 w-3 text-cyan-400 shrink-0 hidden sm:inline" />
      <span>Waking cloud AI backend (~30–50s on free tier)...</span>
    </div>
  );
}
