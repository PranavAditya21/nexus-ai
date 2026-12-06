import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AuthProvider } from "../context/AuthContext";
import { ThemeProvider } from "../context/ThemeContext";
import { WorkspaceProvider } from "../context/WorkspaceContext";
import { api, ApiError } from "../services/apiClient";

vi.mock("../components/PdfCitationModal", () => ({
  PdfCitationModal: ({
    documentTitle,
    initialPage,
    highlightText,
    onClose,
  }: {
    documentTitle: string;
    initialPage: number;
    highlightText?: string;
    onClose: () => void;
  }) => (
    <div data-testid="pdf-citation-modal">
      <span>{documentTitle}</span>
      <span>Page {initialPage}</span>
      {highlightText && <span>{highlightText}</span>}
      <button onClick={onClose}>Close PDF</button>
    </div>
  ),
}));

function renderApp(initialEntries: string[] = ["/"]) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <AuthProvider>
          <WorkspaceProvider>
            <MemoryRouter initialEntries={initialEntries}>
              <App />
            </MemoryRouter>
          </WorkspaceProvider>
        </AuthProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

describe("NEXUS AI Frontend", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders login screen and handles invalid login error state", async () => {
    vi.spyOn(api, "login").mockRejectedValueOnce(new ApiError("Invalid email or password", 401));

    renderApp(["/login"]);
    expect(await screen.findByText(/Sign in to NEXUS AI/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Email/i), {
      target: { value: "bad@nexus.ai" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "wrongpass" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    expect(await screen.findByText(/Invalid email or password/i)).toBeInTheDocument();
  });

  it("renders Dashboard, navigates to Library, lists & uploads PDFs", async () => {
    localStorage.setItem("nexus_access_token", "fake-jwt");
    vi.spyOn(api, "me").mockResolvedValue({
      id: "u1",
      email: "alice@nexus.ai",
      full_name: "Alice",
      is_active: true,
      created_at: new Date().toISOString(),
    });
    vi.spyOn(api, "listWorkspaces").mockResolvedValue({
      items: [
        {
          id: "ws1",
          name: "Agentic RAG",
          description: "",
          owner_id: "u1",
          document_count: 1,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      ],
      total: 1,
    });
    vi.spyOn(api, "getOverviewAnalytics").mockResolvedValue({
      total_workspaces: 1,
      total_documents: 1,
      indexed_documents: 1,
      failed_documents: 0,
      total_chunks: 12,
      total_conversations: 1,
      total_messages: 2,
      avg_response_latency_ms: 420,
      citation_coverage: 1,
      unsupported_question_rate: 0,
      recent_documents: [
        {
          id: "d1",
          workspace_id: "ws1",
          original_filename: "nexus_paper.pdf",
          status: "completed",
          page_count: 5,
          uploaded_at: new Date().toISOString(),
        },
      ],
      recent_conversations: [],
    });
    vi.spyOn(api, "listDocuments").mockResolvedValue({
      items: [
        {
          id: "d1",
          workspace_id: "ws1",
          original_filename: "nexus_paper.pdf",
          file_hash: "abc",
          file_size: 2048,
          mime_type: "application/pdf",
          page_count: 5,
          status: "completed",
          error_message: null,
          embedding_model: "BAAI/bge-small-en-v1.5",
          title: "NEXUS Paper",
          author: "Alice",
          subject: "RAG",
          uploaded_at: new Date().toISOString(),
          processed_at: new Date().toISOString(),
          latest_job: {
            id: "j1",
            status: "completed",
            stage: "completed",
            total_pages: 5,
            processed_pages: 5,
            total_chunks: 12,
            error_message: null,
            started_at: null,
            completed_at: null,
          },
        },
      ],
      total: 1,
    });
    const uploadSpy = vi.spyOn(api, "uploadDocuments").mockResolvedValue([]);

    renderApp(["/"]);
    expect(await screen.findByText(/Welcome back, Alice/i)).toBeInTheDocument();
    expect(await screen.findByText("nexus_paper.pdf")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: /Workspaces & Library/i }));
    expect(await screen.findByText(/Indexed Documents \(1\)/i)).toBeInTheDocument();

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const pdfFile = new File(["%PDF-1.4"], "new_report.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput, { target: { files: [pdfFile] } });

    await waitFor(() => expect(uploadSpy).toHaveBeenCalledWith("ws1", [pdfFile]));
  });

  it("handles Research Chat streaming and opens Citation Viewer at cited page", async () => {
    localStorage.setItem("nexus_access_token", "fake-jwt");
    vi.spyOn(api, "me").mockResolvedValue({
      id: "u1",
      email: "alice@nexus.ai",
      full_name: "Alice",
      is_active: true,
      created_at: new Date().toISOString(),
    });
    vi.spyOn(api, "listWorkspaces").mockResolvedValue({
      items: [
        {
          id: "ws1",
          name: "Agentic RAG",
          description: "",
          owner_id: "u1",
          document_count: 1,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      ],
      total: 1,
    });
    vi.spyOn(api, "listConversations").mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(api, "listDocuments").mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(api, "getSuggestions").mockResolvedValue({ workspace_id: "ws1", questions: [] });
    vi.spyOn(api, "streamChat").mockImplementation(async (_payload, handlers) => {
      handlers.onStatus?.("generating", {});
      handlers.onToken?.("Hybrid search combines Qdrant and BM25 [1].");
      handlers.onDone?.({
        conversation_id: "conv1",
        conversation_title: "Hybrid Search",
        supporting_documents: ["rag.pdf"],
        user_message: {
          id: "m1",
          conversation_id: "conv1",
          role: "user",
          content: "How does hybrid search work?",
          confidence: null,
          is_unsupported: false,
          unsupported_reason: null,
          latency_ms: null,
          execution_metadata: null,
          citations: [],
          created_at: new Date().toISOString(),
        },
        assistant_message: {
          id: "m2",
          conversation_id: "conv1",
          role: "assistant",
          content: "Hybrid search combines Qdrant and BM25 [1].",
          confidence: 0.94,
          is_unsupported: false,
          unsupported_reason: null,
          latency_ms: 350,
          execution_metadata: {},
          citations: [
            {
              citation_index: 1,
              document_id: "d1",
              original_filename: "rag.pdf",
              document_title: "RAG Whitepaper",
              chunk_id: "d1:3",
              page_number: 4,
              page_end: 4,
              quoted_text: "Hybrid search combines Qdrant dense vectors and BM25.",
              relevance_score: 0.94,
              verified: true,
            },
          ],
          created_at: new Date().toISOString(),
        },
      });
    });

    renderApp(["/chat"]);
    const input = await screen.findByPlaceholderText(/Ask a research question/i);
    await waitFor(() => expect(input).not.toBeDisabled());
    fireEvent.change(input, { target: { value: "How does hybrid search work?" } });
    fireEvent.click(screen.getByRole("button", { name: /Ask/i }));

    expect(await screen.findByText(/Hybrid search combines Qdrant and BM25/i)).toBeInTheDocument();

    // Click inline citation [1] to open PDF viewer on Page 4
    fireEvent.click(screen.getByRole("button", { name: "[1]" }));
    const modal = await screen.findByTestId("pdf-citation-modal");
    expect(modal).toHaveTextContent("RAG Whitepaper");
    expect(modal).toHaveTextContent("Page 4");
  });

  it("renders Analytics dashboard with real backend metrics", async () => {
    localStorage.setItem("nexus_access_token", "fake-jwt");
    vi.spyOn(api, "me").mockResolvedValue({
      id: "u1",
      email: "alice@nexus.ai",
      full_name: "Alice",
      is_active: true,
      created_at: new Date().toISOString(),
    });
    vi.spyOn(api, "listWorkspaces").mockResolvedValue({ items: [], total: 0 });
    vi.spyOn(api, "getOverviewAnalytics").mockResolvedValue({
      total_workspaces: 2,
      total_documents: 4,
      indexed_documents: 3,
      failed_documents: 1,
      total_chunks: 48,
      total_conversations: 3,
      total_messages: 10,
      avg_response_latency_ms: 512,
      citation_coverage: 0.95,
      unsupported_question_rate: 0.1,
      recent_documents: [],
      recent_conversations: [],
    });
    vi.spyOn(api, "getRetrievalAnalytics").mockResolvedValue({
      total_queries: 7,
      avg_retrieval_latency_ms: 18.4,
      avg_rerank_latency_ms: 34.2,
      retrieval_success_rate: 0.857,
      recent_queries: [],
    });
    vi.spyOn(api, "getEvaluationRuns").mockResolvedValue({ runs: [] });

    renderApp(["/analytics"]);
    expect(await screen.findByText(/System & Retrieval Analytics/i)).toBeInTheDocument();
    expect(await screen.findByText("48")).toBeInTheDocument();
    expect(await screen.findByText("95.0%")).toBeInTheDocument();
    expect(await screen.findByText("18.4 ms")).toBeInTheDocument();
  });
});
