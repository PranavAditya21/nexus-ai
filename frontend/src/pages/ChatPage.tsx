import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  FileText,
  GitBranch,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  RotateCcw,
  Send,
  Shield,
  SlidersHorizontal,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { useWorkspace } from "../context/WorkspaceContext";
import { api, ApiError } from "../services/apiClient";
import type { ChatMessage, Citation } from "../types/api";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { CitationMarkdown } from "../components/CitationMarkdown";
import { PdfCitationModal } from "../components/PdfCitationModal";

export function ChatPage() {
  const { activeWorkspaceId, activeWorkspace } = useWorkspace();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const [conversationId, setConversationId] = useState<string | null>(
    searchParams.get("conversation")
  );
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [streamingText, setStreamingText] = useState("");
  const [streamStage, setStreamStage] = useState<string | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [feedbackGiven, setFeedbackGiven] = useState<Record<string, 1 | -1>>({});

  // Research controls
  const [showSources, setShowSources] = useState(true);
  const [showControls, setShowControls] = useState(false);
  const [researchMode, setResearchMode] = useState<"standard" | "comparison" | "deep">("standard");
  const [topK, setTopK] = useState(15);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);

  const [activeCitations, setActiveCitations] = useState<Citation[]>([]);
  const [viewerCitation, setViewerCitation] = useState<Citation | null>(null);
  const [dockPdfViewer, setDockPdfViewer] = useState(false);
  const [expandedTraces, setExpandedTraces] = useState<Record<string, boolean>>({});

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const skipFetchConvRef = useRef<string | null>(null);

  const convsQuery = useQuery({
    queryKey: ["conversations", activeWorkspaceId],
    queryFn: () => api.listConversations(activeWorkspaceId!),
    enabled: Boolean(activeWorkspaceId),
  });

  const docsQuery = useQuery({
    queryKey: ["documents", activeWorkspaceId],
    queryFn: () => api.listDocuments(activeWorkspaceId!),
    enabled: Boolean(activeWorkspaceId),
  });

  const suggestionsQuery = useQuery({
    queryKey: ["suggestions", activeWorkspaceId],
    queryFn: () => api.getSuggestions(activeWorkspaceId!),
    enabled: Boolean(activeWorkspaceId),
  });

  // Load messages when selecting an existing conversation
  useEffect(() => {
    if (!conversationId) {
      setMessages([]);
      setActiveCitations([]);
      return;
    }
    if (skipFetchConvRef.current === conversationId) {
      skipFetchConvRef.current = null;
      return;
    }
    api
      .getConversationMessages(conversationId)
      .then((msgs) => {
        setMessages(msgs);
        const lastAssistant = [...msgs].reverse().find((m) => m.role === "assistant");
        setActiveCitations(lastAssistant?.citations ?? []);
      })
      .catch(() => {
        setChatError("Could not load conversation history.");
      });
  }, [conversationId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingText]);

  const deleteConvMutation = useMutation({
    mutationFn: (id: string) => api.deleteConversation(id),
    onSuccess: (_data, deletedId) => {
      if (conversationId === deletedId) {
        setConversationId(null);
        setSearchParams({});
      }
      void queryClient.invalidateQueries({ queryKey: ["conversations", activeWorkspaceId] });
    },
  });

  const sendQuery = async (promptText: string) => {
    if (!activeWorkspaceId || !promptText.trim() || isStreaming) return;

    setChatError(null);
    const trimmed = promptText.trim();
    setQuestion("");
    setIsStreaming(true);
    setStreamingText("");
    setStreamStage("analyzing");

    const optimisticUserMsg: ChatMessage = {
      id: `temp-${Date.now()}`,
      conversation_id: conversationId || "",
      role: "user",
      content: trimmed,
      confidence: null,
      is_unsupported: false,
      unsupported_reason: null,
      latency_ms: null,
      execution_metadata: null,
      citations: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await api.streamChat(
        {
          workspace_id: activeWorkspaceId,
          question: trimmed,
          conversation_id: conversationId,
          document_ids: selectedDocIds.length > 0 ? selectedDocIds : null,
          research_mode: researchMode,
          top_k: topK,
          rerank_top_k: 6,
        },
        {
          onStatus: (stage) => setStreamStage(stage),
          onToken: (tok) => setStreamingText((prev) => prev + tok),
          onDone: (resp) => {
            skipFetchConvRef.current = resp.conversation_id;
            setConversationId(resp.conversation_id);
            setSearchParams({ conversation: resp.conversation_id });
            setMessages((prev) => [
              ...prev.filter((m) => m.id !== optimisticUserMsg.id),
              resp.user_message,
              resp.assistant_message,
            ]);
            setActiveCitations(resp.assistant_message.citations);
            setStreamingText("");
            setStreamStage(null);
            void queryClient.invalidateQueries({ queryKey: ["conversations", activeWorkspaceId] });
            void queryClient.invalidateQueries({ queryKey: ["analytics-overview"] });
          },
        },
        controller.signal
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setChatError(err instanceof ApiError ? err.message : "Failed to generate research response");
      }
    } finally {
      setIsStreaming(false);
      setStreamStage(null);
      abortRef.current = null;
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
    setIsStreaming(false);
    setStreamStage(null);
  };

  const handleCopy = (msg: ChatMessage) => {
    void navigator.clipboard.writeText(msg.content);
    setCopiedId(msg.id);
    setTimeout(() => setCopiedId(null), 1500);
  };

  const handleFeedback = async (msgId: string, rating: 1 | -1) => {
    await api.submitFeedback(msgId, rating);
    setFeedbackGiven((prev) => ({ ...prev, [msgId]: rating }));
  };

  const handleExportMarkdown = () => {
    if (messages.length === 0) return;
    const lines: string[] = [
      `# NEXUS AI Research Brief`,
      `**Workspace:** ${activeWorkspace?.name || "Research Workspace"}`,
      `**Research Mode:** ${researchMode}`,
      `**Exported:** ${new Date().toISOString()}`,
      "",
      "---",
      "",
    ];
    for (const m of messages) {
      if (m.role === "user") {
        lines.push(`## Question\n\n${m.content}\n`);
      } else {
        lines.push(`### Grounded Synthesis\n\n${m.content}\n`);
        if (m.citations.length > 0) {
          lines.push(`**Verified Citations:**`);
          for (const c of m.citations) {
            lines.push(
              `- **[${c.citation_index}] ${c.original_filename} (Page ${c.page_number})** — "${c.quoted_text.replace(/\s+/g, " ").trim()}"`
            );
          }
          lines.push("");
        }
        lines.push("---\n");
      }
    }
    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `nexus-research-brief-${Date.now()}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const completedDocs = (docsQuery.data?.items ?? []).filter((d) => d.status === "completed");
  const conversations = convsQuery.data?.items ?? [];

  return (
    <div className="flex h-full overflow-hidden gap-3 p-3">
      {/* Conversation History Sidebar */}
      <aside className="hidden md:flex w-64 shrink-0 flex-col glass-surface rounded-2xl p-3">
        <Button
          onClick={() => {
            setConversationId(null);
            setSearchParams({});
            setMessages([]);
            setActiveCitations([]);
          }}
          className="w-full mb-3"
          size="sm"
        >
          <Plus className="h-4 w-4" />
          New Conversation
        </Button>

        <div className="flex-1 overflow-y-auto space-y-1">
          {conversations.map((conv) => (
            <div
              key={conv.id}
              className={`group flex items-center justify-between rounded-xl px-2.5 py-2 text-xs transition-colors ${
                conv.id === conversationId
                  ? "bg-gradient-to-r from-cyan-500/20 to-indigo-500/20 text-cyan-800 dark:text-cyan-200 border border-cyan-500/35"
                  : "hover:bg-white/55 dark:hover:bg-white/10 text-slate-600 dark:text-slate-300 border border-transparent"
              }`}
            >
              <button
                onClick={() => {
                  setConversationId(conv.id);
                  setSearchParams({ conversation: conv.id });
                }}
                className="flex-1 truncate text-left font-medium cursor-pointer"
              >
                {conv.title}
              </button>
              <button
                title="Delete conversation"
                onClick={() => deleteConvMutation.mutate(conv.id)}
                className="opacity-0 group-hover:opacity-100 p-1 text-slate-400 hover:text-rose-500 cursor-pointer"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </aside>

      {/* Main Chat Pane */}
      <section className="flex flex-1 flex-col min-w-0 glass-surface rounded-2xl overflow-hidden">
        {/* Top Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/70 dark:border-white/10 bg-white/35 dark:bg-white/5 px-4 py-3">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold">
              {activeWorkspace ? activeWorkspace.name : "Select a workspace"}
            </span>
            <Badge tone="indigo">{researchMode} mode</Badge>
            {selectedDocIds.length > 0 && (
              <Badge tone="neutral">{selectedDocIds.length} docs scoped</Badge>
            )}
          </div>

          <div className="flex items-center gap-2">
            {messages.length > 0 && (
              <Button
                variant="secondary"
                size="sm"
                onClick={handleExportMarkdown}
                title="Download Q&A thread and verified citations as Markdown"
              >
                <Download className="h-3.5 w-3.5" />
                Export .md
              </Button>
            )}
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setShowControls((s) => !s)}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Research Controls
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setShowSources((s) => !s)}
            >
              {showSources ? (
                <PanelRightClose className="h-3.5 w-3.5" />
              ) : (
                <PanelRightOpen className="h-3.5 w-3.5" />
              )}
              Sources ({activeCitations.length})
            </Button>
          </div>
        </div>

        {showControls && (
          <div className="border-b border-slate-200/70 dark:border-white/10 bg-white/30 dark:bg-white/5 px-4 py-3 text-xs space-y-3">
            <div className="flex flex-wrap items-center gap-6">
              <div className="flex items-center gap-2">
                <span className="font-semibold">Mode:</span>
                {(["standard", "comparison", "deep"] as const).map((m) => (
                  <button
                    key={m}
                    onClick={() => setResearchMode(m)}
                    className={`rounded-xl px-3 py-1 capitalize cursor-pointer transition-all ${
                      researchMode === m
                        ? "bg-gradient-to-r from-cyan-500 to-indigo-500 text-white shadow-sm"
                        : "glass-pill text-slate-700 dark:text-slate-200"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
              <div className="flex items-center gap-2">
                <label htmlFor="topk-input" className="font-semibold">
                  Top-K Candidates:
                </label>
                <input
                  id="topk-input"
                  type="number"
                  min={3}
                  max={40}
                  value={topK}
                  onChange={(e) => setTopK(Number(e.target.value) || 15)}
                  className="glass-input w-16 rounded-lg px-2 py-1"
                />
              </div>
            </div>

            {completedDocs.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">Document Scope:</span>
                <button
                  onClick={() => setSelectedDocIds([])}
                  className={`rounded-lg px-2.5 py-1 cursor-pointer ${
                    selectedDocIds.length === 0
                      ? "bg-gradient-to-r from-cyan-500 to-indigo-500 text-white"
                      : "glass-pill"
                  }`}
                >
                  All ({completedDocs.length})
                </button>
                {completedDocs.map((doc) => {
                  const selected = selectedDocIds.includes(doc.id);
                  return (
                    <button
                      key={doc.id}
                      onClick={() =>
                        setSelectedDocIds((prev) =>
                          selected ? prev.filter((id) => id !== doc.id) : [...prev, doc.id]
                        )
                      }
                      className={`rounded-lg px-2.5 py-1 cursor-pointer ${
                        selected
                          ? "bg-gradient-to-r from-cyan-500 to-indigo-500 text-white"
                          : "glass-pill"
                      }`}
                    >
                      {doc.original_filename}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* Message List */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-5">
          {messages.length === 0 && !isStreaming && (
            <div className="mx-auto max-w-2xl py-10 text-center space-y-4">
              <div className="inline-flex items-center gap-2 glass-pill rounded-full px-3.5 py-1 text-xs font-medium text-cyan-700 dark:text-cyan-200">
                <span className="h-1.5 w-1.5 rounded-full bg-cyan-400" />
                Zero-Hallucination Grounded Synthesis
              </div>
              <h2 className="text-2xl font-bold tracking-tight">Enterprise Agentic Research</h2>
              <p className="text-sm text-slate-600 dark:text-slate-300">
                Ask questions grounded in your uploaded PDFs. Every factual claim is checked and linked to verifiable page citations.
              </p>

              {(suggestionsQuery.data?.questions ?? []).length > 0 && (
                <div className="grid gap-2.5 pt-4 text-left">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                    Suggested from workspace documents
                  </p>
                  {suggestionsQuery.data!.questions.map((q) => (
                    <button
                      key={q}
                      onClick={() => void sendQuery(q)}
                      className="glass-pill rounded-2xl p-3.5 text-sm hover:border-cyan-400/60 hover:bg-white/75 dark:hover:bg-white/14 text-left transition-all cursor-pointer"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {messages.map((msg, idx) => (
            <div
              key={msg.id}
              className={`mx-auto max-w-3xl ${
                msg.role === "user" ? "flex justify-end" : "flex justify-start"
              }`}
            >
              {msg.role === "user" ? (
                <div className="max-w-xl rounded-2xl rounded-tr-sm bg-gradient-to-r from-cyan-500 via-indigo-500 to-violet-500 px-4 py-2.5 text-sm text-white shadow-[0_8px_22px_-6px_rgba(99,102,241,0.55)] border border-white/25">
                  {msg.content}
                </div>
              ) : (
                <div className="glass-surface-strong w-full rounded-2xl p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {msg.is_unsupported ? (
                        <Badge tone="failed">
                          <AlertTriangle className="h-3 w-3" />
                          Insufficient Evidence
                        </Badge>
                      ) : (
                        <Badge tone="completed">
                          <CheckCircle2 className="h-3 w-3" />
                          Verified Grounding
                        </Badge>
                      )}
                      {msg.latency_ms !== null && (
                        <span className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                          {msg.latency_ms} ms
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-1">
                      <button
                        title="Copy answer"
                        onClick={() => handleCopy(msg)}
                        className="rounded-lg p-1.5 text-slate-500 hover:bg-white/60 dark:hover:bg-white/10 cursor-pointer"
                      >
                        {copiedId === msg.id ? (
                          <Check className="h-3.5 w-3.5 text-emerald-500" />
                        ) : (
                          <Copy className="h-3.5 w-3.5" />
                        )}
                      </button>
                      {idx > 0 && messages[idx - 1]?.role === "user" && (
                        <button
                          title="Retry response"
                          onClick={() => void sendQuery(messages[idx - 1].content)}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-white/60 dark:hover:bg-white/10 cursor-pointer"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                        </button>
                      )}
                      <button
                        title="Helpful"
                        onClick={() => void handleFeedback(msg.id, 1)}
                        className={`rounded-lg p-1.5 cursor-pointer ${
                          feedbackGiven[msg.id] === 1
                            ? "text-emerald-500"
                            : "text-slate-500 hover:bg-white/60 dark:hover:bg-white/10"
                        }`}
                      >
                        <ThumbsUp className="h-3.5 w-3.5" />
                      </button>
                      <button
                        title="Not helpful"
                        onClick={() => void handleFeedback(msg.id, -1)}
                        className={`rounded-lg p-1.5 cursor-pointer ${
                          feedbackGiven[msg.id] === -1
                            ? "text-rose-500"
                            : "text-slate-500 hover:bg-white/60 dark:hover:bg-white/10"
                        }`}
                      >
                        <ThumbsDown className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  <CitationMarkdown
                    content={msg.content}
                    citations={msg.citations}
                    onCitationClick={(cit) => {
                      setActiveCitations(msg.citations);
                      setViewerCitation(cit);
                    }}
                  />

                  {msg.citations.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-3 border-t border-slate-200/70 dark:border-white/10">
                      {msg.citations.map((cit) => (
                        <button
                          key={`${msg.id}-${cit.citation_index}`}
                          onClick={() => {
                            setActiveCitations(msg.citations);
                            setViewerCitation(cit);
                          }}
                          className="glass-pill inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium hover:border-cyan-400/60 cursor-pointer transition-all"
                        >
                          <FileText className="h-3 w-3 text-cyan-500" />
                          [{cit.citation_index}] {cit.original_filename} · p.{cit.page_number}
                        </button>
                      ))}
                    </div>
                  )}

                  {msg.execution_metadata && Object.keys(msg.execution_metadata).length > 0 && (() => {
                    const meta = msg.execution_metadata;
                    const traceOpen = Boolean(expandedTraces[msg.id]);
                    const denseCount = Number(meta.dense_count ?? 0);
                    const sparseCount = Number(meta.sparse_count ?? 0);
                    const rerankedCount = Number(meta.reranked_count ?? 0);
                    const evidenceScore = meta.evidence_score !== undefined ? Number(meta.evidence_score).toFixed(2) : null;
                    const retries = Number(meta.retry_count ?? 0);

                    return (
                      <div className="pt-2">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedTraces((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                          }
                          className="glass-pill inline-flex items-center gap-2 rounded-xl px-2.5 py-1 text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:border-cyan-400/50 cursor-pointer transition-all"
                        >
                          <GitBranch className="h-3 w-3 text-cyan-500" />
                          <span>AI Pipeline Trace</span>
                          <span className="text-slate-400">·</span>
                          <span className="font-mono">{denseCount}D+{sparseCount}S → {rerankedCount}R</span>
                          {evidenceScore && (
                            <>
                              <span className="text-slate-400">·</span>
                              <span className="font-mono text-emerald-600 dark:text-emerald-300">
                                Score {evidenceScore}
                              </span>
                            </>
                          )}
                          {traceOpen ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                        </button>

                        {traceOpen && (
                          <div className="mt-2 rounded-xl border border-slate-200/70 dark:border-white/10 bg-white/40 dark:bg-slate-950/50 p-3 text-xs space-y-2">
                            <div className="grid gap-2 sm:grid-cols-2">
                              <div>
                                <span className="text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400">
                                  Query Analysis & Rewrite
                                </span>
                                <p className="font-medium mt-0.5">
                                  Intent: {String(meta.query_intent ?? "factual")}
                                  {meta.rewritten_question ? ` · "${String(meta.rewritten_question)}"` : ""}
                                </p>
                              </div>
                              <div>
                                <span className="text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400">
                                  Hybrid RRF & Reranking
                                </span>
                                <p className="font-mono mt-0.5">
                                  Dense {denseCount} + BM25 {sparseCount} → Reranked {rerankedCount} (
                                  {Number(meta.retrieval_latency_ms ?? 0)}ms + {Number(meta.rerank_latency_ms ?? 0)}ms)
                                </p>
                              </div>
                              <div>
                                <span className="text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400">
                                  Grounding & Model
                                </span>
                                <p className="mt-0.5">
                                  Status: <span className="font-semibold">{String(meta.evidence_status ?? "verified")}</span> · Retries: {retries}
                                  {meta.llm_model ? ` · ${String(meta.llm_model)}` : ""}
                                </p>
                              </div>
                              <div className="flex items-center gap-1.5">
                                <Shield className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
                                <span>
                                  {meta.prompt_injection_detected
                                    ? "Prompt-injection attempt sanitized inside evidence XML"
                                    : "Untrusted PDF isolation active"}
                                </span>
                              </div>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>
              )}
            </div>
          ))}

          {isStreaming && (
            <div className="glass-surface-strong mx-auto max-w-3xl rounded-2xl border border-cyan-400/40 p-5 space-y-2">
              <div className="flex items-center gap-2 text-xs font-medium text-cyan-600 dark:text-cyan-300">
                <span className="h-2 w-2 animate-pulse rounded-full bg-cyan-400" />
                Stage: {streamStage || "processing"}
              </div>
              {streamingText && (
                <p className="whitespace-pre-wrap text-sm text-slate-700 dark:text-slate-200">
                  {streamingText}
                </p>
              )}
            </div>
          )}

          {chatError && (
            <div className="mx-auto max-w-3xl rounded-2xl border border-rose-400/40 bg-rose-500/15 backdrop-blur-md p-3.5 text-sm text-rose-700 dark:text-rose-200">
              {chatError}
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        {/* Input Box */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendQuery(question);
          }}
          className="border-t border-slate-200/70 dark:border-white/10 bg-white/35 dark:bg-white/5 p-3.5 sm:p-4"
        >
          <div className="mx-auto flex max-w-3xl items-center gap-2.5">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={!activeWorkspaceId || isStreaming}
              placeholder={
                activeWorkspaceId
                  ? "Ask a research question across your documents..."
                  : "Create or select a workspace first..."
              }
              className="glass-input flex-1 rounded-2xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-400/50"
            />
            {isStreaming ? (
              <Button type="button" variant="danger" onClick={handleStop}>
                <Square className="h-4 w-4" />
                Stop
              </Button>
            ) : (
              <Button type="submit" disabled={!activeWorkspaceId || !question.trim()}>
                <Send className="h-4 w-4" />
                Ask
              </Button>
            )}
          </div>
        </form>
      </section>

      {/* Right Split Pane: Docked PDF Viewer OR Citations Inspector */}
      {viewerCitation && dockPdfViewer ? (
        <aside className="hidden xl:flex w-[32rem] shrink-0 flex-col">
          <PdfCitationModal
            documentId={viewerCitation.document_id}
            documentTitle={viewerCitation.document_title || viewerCitation.original_filename}
            initialPage={viewerCitation.page_number}
            highlightText={viewerCitation.quoted_text}
            docked
            onToggleDock={() => setDockPdfViewer(false)}
            onClose={() => {
              setViewerCitation(null);
              setDockPdfViewer(false);
            }}
          />
        </aside>
      ) : (
        showSources && (
          <aside className="hidden xl:flex w-80 shrink-0 flex-col glass-surface rounded-2xl p-4 overflow-y-auto">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-semibold">Evidence & Page Citations</h3>
              {viewerCitation && (
                <button
                  onClick={() => setDockPdfViewer(true)}
                  className="text-[11px] font-semibold text-cyan-600 dark:text-cyan-300 hover:underline cursor-pointer"
                >
                  Dock PDF
                </button>
              )}
            </div>
            {activeCitations.length === 0 ? (
              <p className="text-xs text-slate-600 dark:text-slate-300">
                Verified source passages will appear here when you ask a research question.
              </p>
            ) : (
              <div className="space-y-3">
                {activeCitations.map((cit) => (
                  <button
                    key={`${cit.chunk_id}-${cit.citation_index}`}
                    onClick={() => setViewerCitation(cit)}
                    className="glass-pill w-full rounded-2xl p-3.5 text-left hover:border-cyan-400/60 transition-all space-y-1.5 cursor-pointer"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-cyan-700 dark:text-cyan-300">
                        [{cit.citation_index}] Page {cit.page_number}
                      </span>
                      <Badge tone={cit.verified ? "completed" : "neutral"}>
                        {cit.verified ? "Verified" : "Unverified"}
                      </Badge>
                    </div>
                    <p className="truncate text-xs font-medium">{cit.original_filename}</p>
                    <p className="line-clamp-4 text-xs text-slate-600 dark:text-slate-300">
                      "{cit.quoted_text}"
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Relevance score: {cit.relevance_score.toFixed(3)} · Click to inspect PDF
                    </p>
                  </button>
                ))}
              </div>
            )}
          </aside>
        )
      )}

      {viewerCitation && !dockPdfViewer && (
        <PdfCitationModal
          documentId={viewerCitation.document_id}
          documentTitle={viewerCitation.document_title || viewerCitation.original_filename}
          initialPage={viewerCitation.page_number}
          highlightText={viewerCitation.quoted_text}
          onToggleDock={() => setDockPdfViewer(true)}
          onClose={() => setViewerCitation(null)}
        />
      )}
    </div>
  );
}
