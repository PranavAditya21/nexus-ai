export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  user: User;
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface Workspace {
  id: string;
  name: string;
  description: string;
  owner_id: string;
  document_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentJob {
  id: string;
  status: string;
  stage: string;
  total_pages: number;
  processed_pages: number;
  total_chunks: number;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface DocumentItem {
  id: string;
  workspace_id: string;
  original_filename: string;
  file_hash: string;
  file_size: number;
  mime_type: string;
  page_count: number;
  status: string;
  error_message: string | null;
  embedding_model: string | null;
  title: string | null;
  author: string | null;
  subject: string | null;
  uploaded_at: string;
  processed_at: string | null;
  latest_job: DocumentJob | null;
}

export interface DocumentStatus {
  document_id: string;
  status: string;
  stage: string;
  total_pages: number;
  processed_pages: number;
  total_chunks: number;
  error_message: string | null;
}

export interface Citation {
  id?: string | null;
  citation_index: number;
  document_id: string;
  original_filename: string;
  document_title: string;
  chunk_id: string;
  page_number: number;
  page_end: number;
  quoted_text: string;
  relevance_score: number;
  verified: boolean;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  confidence: number | null;
  is_unsupported: boolean;
  unsupported_reason: string | null;
  latency_ms: number | null;
  execution_metadata: Record<string, unknown> | null;
  citations: Citation[];
  created_at: string;
}

export interface ChatResponse {
  conversation_id: string;
  conversation_title: string;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  supporting_documents: string[];
}

export interface Conversation {
  id: string;
  workspace_id: string;
  user_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface OverviewAnalytics {
  total_workspaces: number;
  total_documents: number;
  indexed_documents: number;
  failed_documents: number;
  total_chunks: number;
  total_conversations: number;
  total_messages: number;
  avg_response_latency_ms: number;
  citation_coverage: number;
  unsupported_question_rate: number;
  recent_documents: Array<{
    id: string;
    workspace_id: string;
    original_filename: string;
    status: string;
    page_count: number;
    uploaded_at: string;
  }>;
  recent_conversations: Array<{
    id: string;
    workspace_id: string;
    title: string;
    updated_at: string;
  }>;
}

export interface RetrievalAnalytics {
  total_queries: number;
  avg_retrieval_latency_ms: number;
  avg_rerank_latency_ms: number;
  retrieval_success_rate: number;
  recent_queries: Array<{
    request_id: string;
    query: string;
    evidence_count: number;
    retrieval_latency_ms: number;
    rerank_latency_ms: number;
    created_at: string;
  }>;
}

export interface EvaluationRunItem {
  id: string;
  workspace_id: string | null;
  config_name: string;
  config_details: Record<string, unknown>;
  metrics: Record<string, number | string>;
  dataset_size: number;
  created_at: string;
}
