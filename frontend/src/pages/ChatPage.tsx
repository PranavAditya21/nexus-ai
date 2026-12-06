import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  FileText,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  RotateCcw,
  Send,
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

  const completedDocs = (docsQuery.data?.items ?? []).filter((d) => d.status === "completed");
  const conversations = convsQuery.data?.items ?? [];

  return (
    <div className="flex h-full overflow-hidden">
      {/* Conversation History Sidebar */}
      <aside className="hidden md:flex w-64 shrink-0 flex-col border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3">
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
              className={`group flex items-center justify-between rounded-lg px-2.5 py-2 text-xs ${
                conv.id === conversationId
                  ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                  : "hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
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
                className="opacity-0 group-hover:opacity-100 p-1 text-slate-400 hover:text-rose-600 cursor-pointer"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </aside>

      {/* Main Chat Pane */}
      <section className="flex flex-1 flex-col min-w-0 bg-slate-50 dark:bg-slate-950">
        {/* Top Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 py-2.5">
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
          <div className="border-b border-slate-200 dark:border-slate-800 bg-slate-100/70 dark:bg-slate-900/70 px-4 py-3 text-xs space-y-3">
            <div className="flex flex-wrap items-center gap-6">
              <div className="flex items-center gap-2">
                <span className="font-semibold">Mode:</span>
                {(["standard", "comparison", "deep"] as const).map((m) => (
                  <button
                    key={m}
                    onClick={() => setResearchMode(m)}
                    className={`rounded-md px-2.5 py-1 capitalize cursor-pointer ${
                      researchMode === m
                        ? "bg-indigo-600 text-white"
                        : "bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700"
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
                  className="w-16 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-2 py-1"
                />
              </div>
            </div>

            {completedDocs.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">Document Scope:</span>
                <button
                  onClick={() => setSelectedDocIds([])}
                  className={`rounded px-2 py-0.5 cursor-pointer ${
                    selectedDocIds.length === 0
                      ? "bg-indigo-600 text-white"
                      : "bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700"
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
                      className={`rounded px-2 py-0.5 cursor-pointer ${
                        selected
                          ? "bg-indigo-600 text-white"
                          : "bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700"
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
        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {messages.length === 0 && !isStreaming && (
            <div className="mx-auto max-w-2xl py-10 text-center space-y-4">
              <h2 className="text-xl font-bold tracking-tight">Enterprise Agentic Research</h2>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                Ask questions grounded in your uploaded PDFs. Every factual claim is checked and linked to verifiable page citations.
              </p>

              {(suggestionsQuery.data?.questions ?? []).length > 0 && (
                <div className="grid gap-2 pt-4 text-left">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Suggested from workspace documents
                  </p>
                  {suggestionsQuery.data!.questions.map((q) => (
                    <button
                      key={q}
                      onClick={() => void sendQuery(q)}
                      className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 text-sm hover:border-indigo-400 text-left transition-colors cursor-pointer"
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
                <div className="max-w-xl rounded-2xl bg-indigo-600 px-4 py-2.5 text-sm text-white shadow-xs">
                  {msg.content}
                </div>
              ) : (
                <div className="w-full rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-xs space-y-3">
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
                        <span className="text-[11px] text-slate-400">{msg.latency_ms} ms</span>
                      )}
                    </div>

                    <div className="flex items-center gap-1">
                      <button
                        title="Copy answer"
                        onClick={() => handleCopy(msg)}
                        className="rounded p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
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
                          className="rounded p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                        </button>
                      )}
                      <button
                        title="Helpful"
                        onClick={() => void handleFeedback(msg.id, 1)}
                        className={`rounded p-1 cursor-pointer ${
                          feedbackGiven[msg.id] === 1
                            ? "text-emerald-600"
                            : "text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                        }`}
                      >
                        <ThumbsUp className="h-3.5 w-3.5" />
                      </button>
                      <button
                        title="Not helpful"
                        onClick={() => void handleFeedback(msg.id, -1)}
                        className={`rounded p-1 cursor-pointer ${
                          feedbackGiven[msg.id] === -1
                            ? "text-rose-600"
                            : "text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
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
                    <div className="flex flex-wrap gap-1.5 pt-2 border-t border-slate-100 dark:border-slate-800">
                      {msg.citations.map((cit) => (
                        <button
                          key={`${msg.id}-${cit.citation_index}`}
                          onClick={() => {
                            setActiveCitations(msg.citations);
                            setViewerCitation(cit);
                          }}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 px-2 py-1 text-[11px] hover:border-indigo-400 cursor-pointer"
                        >
                          <FileText className="h-3 w-3 text-indigo-600" />
                          [{cit.citation_index}] {cit.original_filename} · p.{cit.page_number}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}

          {isStreaming && (
            <div className="mx-auto max-w-3xl rounded-2xl border border-indigo-200 dark:border-indigo-900 bg-white dark:bg-slate-900 p-5 space-y-2">
              <div className="flex items-center gap-2 text-xs font-medium text-indigo-600">
                <span className="h-2 w-2 animate-pulse rounded-full bg-indigo-600" />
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
            <div className="mx-auto max-w-3xl rounded-lg border border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/60 p-3 text-sm text-rose-700 dark:text-rose-300">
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
          className="border-t border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4"
        >
          <div className="mx-auto flex max-w-3xl items-center gap-2">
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
              className="flex-1 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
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

      {/* Right Source Panel */}
      {showSources && (
        <aside className="hidden xl:flex w-80 shrink-0 flex-col border-l border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 overflow-y-auto">
          <h3 className="text-sm font-semibold mb-3">Evidence & Page Citations</h3>
          {activeCitations.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Verified source passages will appear here when you ask a research question.
            </p>
          ) : (
            <div className="space-y-3">
              {activeCitations.map((cit) => (
                <button
                  key={`${cit.chunk_id}-${cit.citation_index}`}
                  onClick={() => setViewerCitation(cit)}
                  className="w-full rounded-xl border border-slate-200 dark:border-slate-800 p-3 text-left hover:border-indigo-400 transition-colors space-y-1.5 cursor-pointer"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-indigo-600">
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
                  <p className="text-[11px] text-slate-400">
                    Relevance score: {cit.relevance_score.toFixed(3)} · Click to inspect PDF
                  </p>
                </button>
              ))}
            </div>
          )}
        </aside>
      )}

      {viewerCitation && (
        <PdfCitationModal
          documentId={viewerCitation.document_id}
          documentTitle={viewerCitation.document_title || viewerCitation.original_filename}
          initialPage={viewerCitation.page_number}
          highlightText={viewerCitation.quoted_text}
          onClose={() => setViewerCitation(null)}
        />
      )}
    </div>
  );
}
