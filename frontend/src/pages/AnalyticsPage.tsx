import { useQuery } from "@tanstack/react-query";
import { Activity, Clock, Database, ShieldCheck } from "lucide-react";
import { api } from "../services/apiClient";
import { Card } from "../components/ui/Card";

export function AnalyticsPage() {
  const overviewQuery = useQuery({
    queryKey: ["analytics-overview"],
    queryFn: api.getOverviewAnalytics,
  });
  const retrievalQuery = useQuery({
    queryKey: ["analytics-retrieval"],
    queryFn: api.getRetrievalAnalytics,
  });
  const evalQuery = useQuery({
    queryKey: ["analytics-evaluation"],
    queryFn: api.getEvaluationRuns,
  });

  const o = overviewQuery.data;
  const r = retrievalQuery.data;
  const evalRuns = evalQuery.data?.runs ?? [];

  const cards = [
    { label: "Total Indexed Chunks", value: o?.total_chunks ?? 0, icon: Database },
    {
      label: "Avg Retrieval Latency",
      value: `${r?.avg_retrieval_latency_ms ?? 0} ms`,
      icon: Clock,
    },
    {
      label: "Avg Rerank Latency",
      value: `${r?.avg_rerank_latency_ms ?? 0} ms`,
      icon: Activity,
    },
    {
      label: "Avg Response Latency",
      value: `${o?.avg_response_latency_ms ?? 0} ms`,
      icon: Clock,
    },
    {
      label: "Citation Coverage",
      value: `${((o?.citation_coverage ?? 0) * 100).toFixed(1)}%`,
      icon: ShieldCheck,
    },
    {
      label: "Unsupported Question Rate",
      value: `${((o?.unsupported_question_rate ?? 0) * 100).toFixed(1)}%`,
      icon: Activity,
    },
    {
      label: "Retrieval Success Rate",
      value: `${((r?.retrieval_success_rate ?? 0) * 100).toFixed(1)}%`,
      icon: ShieldCheck,
    },
    {
      label: "Document Failures",
      value: o?.failed_documents ?? 0,
      icon: Database,
    },
  ];

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      <Card className="p-6">
        <h1 className="text-2xl font-bold tracking-tight">System & Retrieval Analytics</h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
          Live measurements computed directly from PostgreSQL/SQLite retrieval logs, citations, and evaluation runs.
        </p>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map(({ label, value, icon: Icon }) => (
          <Card key={label} className="p-4 flex items-center justify-between hover:translate-y-[-2px]">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                {label}
              </p>
              <p className="mt-1 text-xl font-bold tabular-nums">{value}</p>
            </div>
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400/20 to-indigo-500/20 border border-white/25 text-cyan-600 dark:text-cyan-300">
              <Icon className="h-5 w-5" />
            </div>
          </Card>
        ))}
      </div>

      <Card className="overflow-hidden">
        <div className="border-b border-slate-200/70 dark:border-white/10 px-5 py-3.5">
          <h2 className="text-base font-semibold">Recent Retrieval Telemetry ({r?.total_queries ?? 0} total)</h2>
        </div>
        {r && r.recent_queries.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-white/40 dark:bg-white/5 text-xs uppercase text-slate-500 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">Query</th>
                  <th className="px-4 py-2.5">Evidence Count</th>
                  <th className="px-4 py-2.5">Retrieval (ms)</th>
                  <th className="px-4 py-2.5">Rerank (ms)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/60 dark:divide-white/10">
                {r.recent_queries.map((q) => (
                  <tr key={q.request_id} className="hover:bg-white/45 dark:hover:bg-white/5 transition-colors">
                    <td className="px-4 py-2.5 max-w-md truncate">{q.query}</td>
                    <td className="px-4 py-2.5 tabular-nums">{q.evidence_count}</td>
                    <td className="px-4 py-2.5 tabular-nums">{q.retrieval_latency_ms}</td>
                    <td className="px-4 py-2.5 tabular-nums">{q.rerank_latency_ms}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="p-5 text-sm text-slate-500 dark:text-slate-400">
            No retrieval queries recorded yet. Run a search or chat query to populate telemetry.
          </p>
        )}
      </Card>

      <Card className="overflow-hidden">
        <div className="border-b border-slate-200/70 dark:border-white/10 px-5 py-3.5">
          <h2 className="text-base font-semibold">Evaluation Benchmark Runs ({evalRuns.length})</h2>
        </div>
        {evalRuns.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-white/40 dark:bg-white/5 text-xs uppercase text-slate-500 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">Configuration</th>
                  <th className="px-4 py-2.5">Dataset Size</th>
                  <th className="px-4 py-2.5">Metrics</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/60 dark:divide-white/10">
                {evalRuns.map((run) => (
                  <tr key={run.id} className="hover:bg-white/45 dark:hover:bg-white/5 transition-colors">
                    <td className="px-4 py-2.5 font-medium">{run.config_name}</td>
                    <td className="px-4 py-2.5 tabular-nums">{run.dataset_size}</td>
                    <td className="px-4 py-2.5 font-mono text-xs">{JSON.stringify(run.metrics)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="p-5 text-sm text-slate-500 dark:text-slate-400">
            No evaluation benchmark runs stored yet. Run the Phase 7 evaluation suite to record real metrics.
          </p>
        )}
      </Card>
    </div>
  );
}
