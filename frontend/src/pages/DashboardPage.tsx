import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  FileText,
  FolderKanban,
  MessageSquareText,
  Plus,
  Sparkles,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { api } from "../services/apiClient";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";

export function DashboardPage() {
  const { user } = useAuth();
  const { data, isLoading, error } = useQuery({
    queryKey: ["analytics-overview"],
    queryFn: api.getOverviewAnalytics,
  });

  const stats = [
    {
      label: "Workspaces",
      value: data?.total_workspaces ?? 0,
      icon: FolderKanban,
      accent: "from-cyan-400/25 to-blue-500/20 text-cyan-600 dark:text-cyan-300",
    },
    {
      label: "Total Documents",
      value: data?.total_documents ?? 0,
      icon: FileText,
      accent: "from-indigo-400/25 to-violet-500/20 text-indigo-600 dark:text-indigo-300",
    },
    {
      label: "Indexed Documents",
      value: data?.indexed_documents ?? 0,
      icon: CheckCircle2,
      accent: "from-emerald-400/25 to-teal-500/20 text-emerald-600 dark:text-emerald-300",
    },
    {
      label: "Conversations",
      value: data?.total_conversations ?? 0,
      icon: MessageSquareText,
      accent: "from-fuchsia-400/25 to-purple-500/20 text-fuchsia-600 dark:text-fuchsia-300",
    },
  ];

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      <Card className="p-6 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold tracking-tight">
            Welcome back{user?.full_name ? `, ${user.full_name}` : ""}
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-300">
            Manage knowledge workspaces, verify ingestion status, and run cited multi-document research.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Link to="/library">
            <Button variant="secondary">
              <Plus className="h-4 w-4" />
              Upload PDFs
            </Button>
          </Link>
          <Link to="/chat">
            <Button>
              <Sparkles className="h-4 w-4" />
              New Research Chat
            </Button>
          </Link>
        </div>
      </Card>

      {error && (
        <Card className="p-4 border-rose-400/40 bg-rose-500/10 text-sm text-rose-700 dark:text-rose-200">
          Failed to load dashboard metrics. Please verify backend connectivity.
        </Card>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {stats.map(({ label, value, icon: Icon, accent }) => (
          <Card key={label} className="p-5 flex items-center justify-between hover:translate-y-[-2px]">
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">
                {label}
              </p>
              <p className="mt-1 text-2xl font-bold tabular-nums">{isLoading ? "—" : value}</p>
            </div>
            <div
              className={`flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br ${accent} border border-white/25`}
            >
              <Icon className="h-5 w-5" />
            </div>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Recent Document Processing</h2>
            <Link to="/library" className="text-xs font-semibold text-cyan-600 dark:text-cyan-300 hover:underline">
              Open Library
            </Link>
          </div>
          {data?.recent_documents.length ? (
            <div className="divide-y divide-slate-200/60 dark:divide-white/10">
              {data.recent_documents.map((doc) => (
                <div key={doc.id} className="flex items-center justify-between py-3 text-sm">
                  <div className="min-w-0 pr-3">
                    <p className="truncate font-medium">{doc.original_filename}</p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">{doc.page_count} pages</p>
                  </div>
                  <Badge
                    tone={
                      doc.status === "completed"
                        ? "completed"
                        : doc.status === "failed"
                        ? "failed"
                        : "processing"
                    }
                  >
                    {doc.status}
                  </Badge>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-slate-500 dark:text-slate-400">
              No documents uploaded yet. Create a workspace and upload PDFs to start indexing.
            </p>
          )}
        </Card>

        <Card className="p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Recent Research Activity</h2>
            <Link to="/chat" className="text-xs font-semibold text-cyan-600 dark:text-cyan-300 hover:underline">
              Open Chat
            </Link>
          </div>
          {data?.recent_conversations.length ? (
            <div className="divide-y divide-slate-200/60 dark:divide-white/10">
              {data.recent_conversations.map((conv) => (
                <Link
                  key={conv.id}
                  to={`/chat?conversation=${conv.id}`}
                  className="flex items-center justify-between py-3 text-sm hover:text-cyan-600 dark:hover:text-cyan-300 transition-colors"
                >
                  <span className="truncate font-medium">{conv.title}</span>
                  <span className="text-xs text-slate-500 dark:text-slate-400 shrink-0 ml-2">
                    {new Date(conv.updated_at).toLocaleDateString()}
                  </span>
                </Link>
              ))}
            </div>
          ) : (
            <p className="text-sm text-slate-500 dark:text-slate-400">
              No research conversations yet. Start a query in Research Chat.
            </p>
          )}
        </Card>
      </div>
    </div>
  );
}
