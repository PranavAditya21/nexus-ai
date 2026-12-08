import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, BarChart2, Clock, Database, Play, ShieldCheck } from "lucide-react";
import { useWorkspace } from "../context/WorkspaceContext";
import { api, ApiError } from "../services/apiClient";
import type { EvaluationRunItem } from "../types/api";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";

const ABLATION_ORDER = [
  { key: "retrieval:dense_only", label: "Dense Only (Vector)", color: "from-sky-400 to-blue-500" },
  { key: "retrieval:sparse_only", label: "Sparse Only (BM25)", color: "from-amber-400 to-orange-500" },
  { key: "retrieval:hybrid_rrf", label: "Hybrid RRF (k=60)", color: "from-indigo-400 to-violet-500" },
  { key: "retrieval:hybrid_rrf_rerank", label: "Hybrid RRF + Rerank", color: "from-cyan-400 to-emerald-400" },
];

function latestByConfig(runs: EvaluationRunItem[]): Record<string, EvaluationRunItem> {
  const map: Record<string, EvaluationRunItem> = {};
  for (const r of runs) {
    if (!map[r.config_name]) {
      map[r.config_name] = r;
    }
  }
  return map;
}

export function AnalyticsPage() {
  const queryClient = useQueryClient();
  const { activeWorkspaceId } = useWorkspace();
  const [evalError, setEvalError] = useState<string | null>(null);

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

  const runBenchmarkMutation = useMutation({
    mutationFn: () => api.runEvaluationBenchmark(activeWorkspaceId || undefined),
    onSuccess: () => {
      setEvalError(null);
      void queryClient.invalidateQueries({ queryKey: ["analytics-evaluation"] });
      void queryClient.invalidateQueries({ queryKey: ["analytics-retrieval"] });
    },
    onError: (err) => {
      setEvalError(err instanceof ApiError ? err.message : "Failed to run retrieval benchmark");
    },
  });

  const o = overviewQuery.data;
  const r = retrievalQuery.data;
  const evalRuns = evalQuery.data?.runs ?? [];
  const latestMap = latestByConfig(evalRuns);
  const chartItems = ABLATION_ORDER.filter((item) => Boolean(latestMap[item.key]));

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
      <Card className="p-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">System & Retrieval Analytics</h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
            Live measurements computed directly from PostgreSQL/SQLite retrieval logs, citations, and evaluation runs.
          </p>
        </div>

        <Button
          onClick={() => runBenchmarkMutation.mutate()}
          disabled={runBenchmarkMutation.isPending}
        >
          <Play className="h-4 w-4" />
          {runBenchmarkMutation.isPending ? "Running 4-Way Benchmark..." : "Run 4-Way Benchmark"}
        </Button>
      </Card>

      {evalError && (
        <Card className="p-4 border-rose-400/40 bg-rose-500/15 text-sm text-rose-700 dark:text-rose-200">
          {evalError}
        </Card>
      )}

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

      {chartItems.length > 0 && (
        <Card className="p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <BarChart2 className="h-4 w-4 text-cyan-500" />
              4-Way Retrieval Ablation Comparison (Recall@5 & MRR)
            </h2>
            <span className="text-xs text-slate-500 dark:text-slate-400">
              Dataset size: {latestMap[chartItems[0].key]?.dataset_size ?? 0} queries
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            {chartItems.map(({ key, label, color }) => {
              const metrics = latestMap[key]?.metrics ?? {};
              const recall = Number(metrics.recall_at_k ?? 0);
              const mrr = Number(metrics.mrr ?? 0);
              const ndcg = Number(metrics.ndcg_at_k ?? 0);
              const latency = Number(metrics.avg_retrieval_latency_ms ?? 0) + Number(metrics.avg_rerank_latency_ms ?? 0);

              return (
                <div
                  key={key}
                  className="glass-pill rounded-2xl p-4 space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold">{label}</span>
                    <span className="font-mono text-xs text-slate-500 dark:text-slate-300">
                      {latency.toFixed(1)} ms
                    </span>
                  </div>

                  <div className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-slate-600 dark:text-slate-300">Recall@K</span>
                      <span className="font-mono font-semibold">{(recall * 100).toFixed(1)}%</span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-200/70 dark:bg-white/10 overflow-hidden">
                      <div
                        style={{ width: `${Math.min(100, Math.max(4, recall * 100))}%` }}
                        className={`h-full rounded-full bg-gradient-to-r ${color}`}
                      />
                    </div>

                    <div className="flex justify-between pt-1">
                      <span className="text-slate-600 dark:text-slate-300">MRR / NDCG</span>
                      <span className="font-mono font-semibold">
                        {mrr.toFixed(3)} / {ndcg.toFixed(3)}
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-200/70 dark:bg-white/10 overflow-hidden">
                      <div
                        style={{ width: `${Math.min(100, Math.max(4, mrr * 100))}%` }}
                        className={`h-full rounded-full bg-gradient-to-r ${color} opacity-80`}
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      )}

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
                  <th className="px-4 py-2.5">Recall / MRR / NDCG</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/60 dark:divide-white/10">
                {evalRuns.map((run) => (
                  <tr key={run.id} className="hover:bg-white/45 dark:hover:bg-white/5 transition-colors">
                    <td className="px-4 py-2.5 font-medium">{run.config_name}</td>
                    <td className="px-4 py-2.5 tabular-nums">{run.dataset_size}</td>
                    <td className="px-4 py-2.5 font-mono text-xs">
                      Recall: {Number(run.metrics.recall_at_k ?? 0).toFixed(3)} · MRR:{" "}
                      {Number(run.metrics.mrr ?? 0).toFixed(3)} · NDCG:{" "}
                      {Number(run.metrics.ndcg_at_k ?? 0).toFixed(3)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="p-5 text-sm text-slate-500 dark:text-slate-400">
            No evaluation benchmark runs stored yet. Click "Run 4-Way Benchmark" above to evaluate your workspace retrieval pipeline.
          </p>
        )}
      </Card>
    </div>
  );
}
