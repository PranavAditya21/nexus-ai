import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Eye,
  FileText,
  FolderPlus,
  Info,
  Pencil,
  RefreshCw,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { useWorkspace } from "../context/WorkspaceContext";
import { api, ApiError } from "../services/apiClient";
import type { DocumentItem } from "../types/api";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { PdfCitationModal } from "../components/PdfCitationModal";

const PROCESSING_STATES = new Set(["uploaded", "extracting", "chunking", "embedding", "indexing"]);

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function LibraryPage() {
  const queryClient = useQueryClient();
  const { workspaces, activeWorkspaceId, activeWorkspace, setActiveWorkspaceId, refetchWorkspaces } =
    useWorkspace();

  const [newWsName, setNewWsName] = useState("");
  const [newWsDesc, setNewWsDesc] = useState("");
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState("");
  const [dragActive, setDragActive] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [metaDoc, setMetaDoc] = useState<DocumentItem | null>(null);
  const [viewerTarget, setViewerTarget] = useState<{
    documentId: string;
    title: string;
    page: number;
  } | null>(null);

  const docsQuery = useQuery({
    queryKey: ["documents", activeWorkspaceId],
    queryFn: () => api.listDocuments(activeWorkspaceId!),
    enabled: Boolean(activeWorkspaceId),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return items.some((d) => PROCESSING_STATES.has(d.status)) ? 1500 : false;
    },
  });

  // Also refresh dashboard overview when documents finish
  useEffect(() => {
    void queryClient.invalidateQueries({ queryKey: ["analytics-overview"] });
  }, [docsQuery.data, queryClient]);

  const createWsMutation = useMutation({
    mutationFn: () => api.createWorkspace(newWsName, newWsDesc),
    onSuccess: (created) => {
      setNewWsName("");
      setNewWsDesc("");
      refetchWorkspaces();
      setActiveWorkspaceId(created.id);
    },
  });

  const renameWsMutation = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => api.updateWorkspace(id, name),
    onSuccess: () => {
      setRenamingId(null);
      refetchWorkspaces();
    },
  });

  const deleteWsMutation = useMutation({
    mutationFn: (id: string) => api.deleteWorkspace(id),
    onSuccess: () => refetchWorkspaces(),
  });

  const uploadMutation = useMutation({
    mutationFn: async (files: File[]) => {
      const pdfFiles = files.filter((f) => f.name.toLowerCase().endsWith(".pdf"));
      const importFiles = files.filter((f) =>
        [".txt", ".md", ".markdown", ".docx"].some((ext) => f.name.toLowerCase().endsWith(ext))
      );
      const unknownFiles = files.filter((f) => !pdfFiles.includes(f) && !importFiles.includes(f));
      if (unknownFiles.length > 0 && pdfFiles.length === 0 && importFiles.length === 0) {
        return api.uploadDocuments(activeWorkspaceId!, unknownFiles);
      }
      const results: DocumentItem[] = [];
      if (pdfFiles.length > 0) {
        results.push(...(await api.uploadDocuments(activeWorkspaceId!, pdfFiles)));
      }
      if (importFiles.length > 0) {
        results.push(...(await api.importDocuments(activeWorkspaceId!, importFiles)));
      }
      return results;
    },
    onSuccess: () => {
      setUploadError(null);
      void queryClient.invalidateQueries({ queryKey: ["documents", activeWorkspaceId] });
      refetchWorkspaces();
    },
    onError: (err) => {
      setUploadError(err instanceof ApiError ? err.message : "Upload failed");
    },
  });

  const reprocessMutation = useMutation({
    mutationFn: (docId: string) => api.reprocessDocument(docId),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["documents", activeWorkspaceId] }),
  });

  const deleteDocMutation = useMutation({
    mutationFn: (docId: string) => api.deleteDocument(docId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents", activeWorkspaceId] });
      refetchWorkspaces();
    },
  });

  const handleFiles = (fileList: FileList | null) => {
    if (!fileList || !activeWorkspaceId) return;
    const files = Array.from(fileList);
    if (files.length > 0) uploadMutation.mutate(files);
  };

  const documents = docsQuery.data?.items ?? [];

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      <Card className="p-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Workspaces & Document Library</h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
            Organize isolated knowledge bases, upload PDFs, and track real ingestion stages.
          </p>
        </div>
      </Card>

      {/* Workspace creation & management */}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="p-5 space-y-4">
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <FolderPlus className="h-4 w-4 text-cyan-500" />
            Create Workspace
          </h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (newWsName.trim()) createWsMutation.mutate();
            }}
            className="space-y-3"
          >
            <input
              type="text"
              required
              placeholder="Workspace name (e.g., RAG Papers)"
              value={newWsName}
              onChange={(e) => setNewWsName(e.target.value)}
              className="glass-input w-full rounded-xl px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-400/50"
            />
            <input
              type="text"
              placeholder="Short description (optional)"
              value={newWsDesc}
              onChange={(e) => setNewWsDesc(e.target.value)}
              className="glass-input w-full rounded-xl px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-400/50"
            />
            <Button type="submit" className="w-full" disabled={createWsMutation.isPending}>
              {createWsMutation.isPending ? "Creating..." : "Create Workspace"}
            </Button>
          </form>

          <div className="space-y-2 pt-3 border-t border-slate-200/70 dark:border-white/10">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Your Workspaces
            </p>
            <div className="space-y-1.5 max-h-52 overflow-y-auto">
              {workspaces.map((ws) => (
                <div
                  key={ws.id}
                  className={`flex items-center justify-between rounded-xl px-3 py-2 text-sm transition-colors ${
                    ws.id === activeWorkspaceId
                      ? "bg-gradient-to-r from-cyan-500/20 to-indigo-500/20 text-cyan-800 dark:text-cyan-200 border border-cyan-500/35"
                      : "hover:bg-white/50 dark:hover:bg-white/10 border border-transparent"
                  }`}
                >
                  {renamingId === ws.id ? (
                    <form
                      className="flex flex-1 items-center gap-1"
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (renameText.trim()) renameWsMutation.mutate({ id: ws.id, name: renameText });
                      }}
                    >
                      <input
                        value={renameText}
                        onChange={(e) => setRenameText(e.target.value)}
                        className="flex-1 rounded border px-2 py-0.5 text-xs bg-white dark:bg-slate-900"
                      />
                      <Button size="sm" type="submit">
                        Save
                      </Button>
                    </form>
                  ) : (
                    <>
                      <button
                        onClick={() => setActiveWorkspaceId(ws.id)}
                        className="flex-1 text-left truncate font-medium cursor-pointer"
                      >
                        {ws.name}
                      </button>
                      <div className="flex items-center gap-1">
                        <button
                          title="Rename workspace"
                          onClick={() => {
                            setRenamingId(ws.id);
                            setRenameText(ws.name);
                          }}
                          className="p-1 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 cursor-pointer"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          title="Delete workspace"
                          onClick={() => deleteWsMutation.mutate(ws.id)}
                          className="p-1 text-slate-400 hover:text-rose-600 cursor-pointer"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              ))}
            </div>
          </div>
        </Card>

        {/* Drag-and-drop upload & Document table */}
        <div className="lg:col-span-2 space-y-5">
          <Card className="p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">
                {activeWorkspace ? `Upload to "${activeWorkspace.name}"` : "Select or create a workspace"}
              </h2>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                handleFiles(e.dataTransfer.files);
              }}
              className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition-all duration-200 ${
                dragActive
                  ? "border-cyan-400 bg-cyan-500/10 shadow-[0_0_24px_rgba(34,211,238,0.2)]"
                  : "border-slate-300/80 dark:border-white/20 bg-white/30 dark:bg-white/5"
              } ${!activeWorkspaceId ? "opacity-50 pointer-events-none" : ""}`}
            >
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400/20 to-indigo-500/20 border border-white/25 mb-3">
                <UploadCloud className="h-6 w-6 text-cyan-500" />
              </div>
              <p className="text-sm font-medium">Drag and drop PDF, Markdown, TXT, or DOCX files here</p>
              <p className="text-xs text-slate-600 dark:text-slate-300 mt-1">
                Supports research papers, Word docs, Markdown notes, and manuals (.pdf, .docx, .md, .txt)
              </p>
              <label className="mt-4">
                <input
                  type="file"
                  accept=".pdf,.docx,.md,.markdown,.txt,application/pdf"
                  multiple
                  className="hidden"
                  onChange={(e) => handleFiles(e.target.files)}
                />
                <span className="inline-flex cursor-pointer items-center rounded-xl bg-gradient-to-r from-cyan-500 via-indigo-500 to-violet-500 px-4 py-2 text-xs font-medium text-white shadow-[0_6px_18px_-4px_rgba(99,102,241,0.5)] hover:brightness-110 transition-all">
                  {uploadMutation.isPending ? "Uploading..." : "Browse Documents"}
                </span>
              </label>
            </div>

            {uploadError && (
              <div className="rounded-xl border border-rose-400/40 bg-rose-500/15 backdrop-blur-md px-3.5 py-2.5 text-xs text-rose-700 dark:text-rose-200">
                {uploadError}
              </div>
            )}
          </Card>

          <Card className="overflow-hidden">
            <div className="border-b border-slate-200/70 dark:border-white/10 px-5 py-3.5 flex items-center justify-between">
              <h2 className="text-base font-semibold">Indexed Documents ({documents.length})</h2>
            </div>

            {documents.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500 dark:text-slate-400">
                {activeWorkspaceId
                  ? "No documents in this workspace yet."
                  : "Create or select a workspace to view documents."}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="bg-white/40 dark:bg-white/5 text-xs uppercase text-slate-500 dark:text-slate-400">
                    <tr>
                      <th className="px-4 py-3">Document</th>
                      <th className="px-4 py-3">Pages</th>
                      <th className="px-4 py-3">Size</th>
                      <th className="px-4 py-3">Stage / Status</th>
                      <th className="px-4 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/60 dark:divide-white/10">
                    {documents.map((doc) => (
                      <tr key={doc.id} className="hover:bg-white/45 dark:hover:bg-white/5 transition-colors">
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2.5">
                            <FileText className="h-4 w-4 text-cyan-500 shrink-0" />
                            <div>
                              <p className="font-medium">{doc.original_filename}</p>
                              <p className="text-xs text-slate-400">
                                {new Date(doc.uploaded_at).toLocaleString()}
                              </p>
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3 text-slate-600 dark:text-slate-300">{doc.page_count}</td>
                        <td className="px-4 py-3 text-slate-600 dark:text-slate-300">
                          {formatBytes(doc.file_size)}
                        </td>
                        <td className="px-4 py-3">
                          <div className="space-y-1">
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
                            {doc.latest_job && doc.status !== "completed" && doc.status !== "failed" && (
                              <p className="text-[11px] text-slate-500">
                                {doc.latest_job.processed_pages}/{doc.latest_job.total_pages || doc.page_count} pages
                              </p>
                            )}
                            {doc.latest_job && doc.status === "completed" && (
                              <p className="text-[11px] text-slate-500">
                                {doc.latest_job.total_chunks} chunks indexed
                              </p>
                            )}
                            {doc.error_message && (
                              <p className="text-[11px] text-rose-500 max-w-xs truncate" title={doc.error_message}>
                                {doc.error_message}
                              </p>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center justify-end gap-1">
                            <button
                              title="Open PDF"
                              onClick={() =>
                                setViewerTarget({
                                  documentId: doc.id,
                                  title: doc.title || doc.original_filename,
                                  page: 1,
                                })
                              }
                              className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                            >
                              <Eye className="h-4 w-4" />
                            </button>
                            <button
                              title="View metadata"
                              onClick={() => setMetaDoc(doc)}
                              className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                            >
                              <Info className="h-4 w-4" />
                            </button>
                            <button
                              title="Retry processing"
                              onClick={() => reprocessMutation.mutate(doc.id)}
                              className="rounded p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                            >
                              <RefreshCw className="h-4 w-4" />
                            </button>
                            <button
                              title="Delete document"
                              onClick={() => deleteDocMutation.mutate(doc.id)}
                              className="rounded p-1.5 text-slate-500 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950 cursor-pointer"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      </div>

      {/* Metadata modal */}
      {metaDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 backdrop-blur-md p-4">
          <div className="glass-surface-strong w-full max-w-lg rounded-3xl p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-semibold">Document Metadata</h3>
              <Button variant="ghost" size="sm" onClick={() => setMetaDoc(null)}>
                Close
              </Button>
            </div>
            <dl className="grid grid-cols-3 gap-2 text-sm">
              <dt className="font-medium text-slate-500 dark:text-slate-400">Filename</dt>
              <dd className="col-span-2">{metaDoc.original_filename}</dd>
              <dt className="font-medium text-slate-500 dark:text-slate-400">Title</dt>
              <dd className="col-span-2">{metaDoc.title || "—"}</dd>
              <dt className="font-medium text-slate-500 dark:text-slate-400">Author</dt>
              <dd className="col-span-2">{metaDoc.author || "—"}</dd>
              <dt className="font-medium text-slate-500 dark:text-slate-400">Embedding Model</dt>
              <dd className="col-span-2">{metaDoc.embedding_model || "—"}</dd>
              <dt className="font-medium text-slate-500 dark:text-slate-400">SHA-256</dt>
              <dd className="col-span-2 break-all text-xs font-mono">{metaDoc.file_hash}</dd>
            </dl>
          </div>
        </div>
      )}

      {viewerTarget && (
        <PdfCitationModal
          documentId={viewerTarget.documentId}
          documentTitle={viewerTarget.title}
          initialPage={viewerTarget.page}
          onClose={() => setViewerTarget(null)}
        />
      )}
    </div>
  );
}
