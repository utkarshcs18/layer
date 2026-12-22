/**
 * Layer API client.
 *
 * Security: BYOK API keys are passed ONLY in the X-LLM-API-Key request header
 * from React in-memory state and are never persisted to localStorage or sessionStorage.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface RepositorySummary {
  id: string;
  owner: string;
  name: string;
  full_name: string;
  url: string;
  branch: string;
  commit_sha: string;
  status: "indexing" | "ready" | "error";
  file_count: number;
  chunk_count: number;
  created_at: string;
  error_message?: string | null;
}

export interface RepoFileNode {
  path: string;
  name: string;
  type: "file" | "dir";
  language?: string | null;
  chunk_count: number;
  children: RepoFileNode[];
}

export interface Citation {
  file_path: string;
  start_line: number;
  end_line: number;
  symbol?: string | null;
  verified: boolean;
  snippet?: string | null;
}

export type LLMProviderName = "openai" | "gemini" | "anthropic" | "custom";

export interface ChatResponse {
  answer: string;
  citations: Citation[];
  confidence: "supported" | "partial" | "no_evidence";
  repository_id: string;
  commit_sha: string;
  provider: string;
  model: string;
}

export interface FileContentResponse {
  repository_id: string;
  file_path: string;
  commit_sha: string;
  language: string;
  content: string;
  line_count: number;
}

async function safeFetch(input: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, { credentials: "include", ...init });
  } catch {
    throw new Error(
      `Cannot reach Layer backend at ${API_BASE}. Make sure the FastAPI server is running on port 8000.`
    );
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) detail = data.detail;
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function listRepositories(): Promise<RepositorySummary[]> {
  const res = await safeFetch(`${API_BASE}/api/repos`, { cache: "no-store" });
  return handleResponse<RepositorySummary[]>(res);
}

export async function connectRepository(url: string, branch?: string): Promise<RepositorySummary> {
  const res = await safeFetch(`${API_BASE}/api/repos`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, branch: branch || null }),
  });
  return handleResponse<RepositorySummary>(res);
}

export async function deleteRepository(repoId: string): Promise<void> {
  const res = await safeFetch(`${API_BASE}/api/repos/${encodeURIComponent(repoId)}`, {
    method: "DELETE",
    credentials: "include",
  });
  await handleResponse<{ status: string }>(res);
}

export async function reindexRepository(repoId: string): Promise<RepositorySummary> {
  const res = await safeFetch(`${API_BASE}/api/repos/${encodeURIComponent(repoId)}/reindex`, {
    method: "POST",
    credentials: "include",
  });
  return handleResponse<RepositorySummary>(res);
}

export async function getRepositoryTree(repoId: string): Promise<RepoFileNode[]> {
  const res = await safeFetch(`${API_BASE}/api/repos/${encodeURIComponent(repoId)}/tree`, {
    cache: "no-store",
  });
  return handleResponse<RepoFileNode[]>(res);
}

export async function getRepositoryFile(repoId: string, filePath: string): Promise<FileContentResponse> {
  const res = await safeFetch(
    `${API_BASE}/api/repos/${encodeURIComponent(repoId)}/file?path=${encodeURIComponent(filePath)}`,
    { cache: "no-store" }
  );
  return handleResponse<FileContentResponse>(res);
}

export async function sendChatMessage(params: {
  repositoryId: string;
  question: string;
  provider: LLMProviderName;
  model?: string;
  customProviderName?: string;
  customBaseUrl?: string;
  apiKey: string;
  history: { role: "user" | "assistant"; content: string }[];
  commitSha?: string;
  agentic?: boolean;
}): Promise<ChatResponse> {
  const endpoint = params.agentic ? `${API_BASE}/api/agent/investigate` : `${API_BASE}/api/chat`;
  const res = await safeFetch(endpoint, {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-LLM-API-Key": params.apiKey,
    },
    body: JSON.stringify({
      repository_id: params.repositoryId,
      question: params.question,
      provider: params.provider,
      model: params.model || null,
      custom_provider_name: params.customProviderName || null,
      custom_base_url: params.customBaseUrl || null,
      history: params.history,
      commit_sha: params.commitSha || null,
    }),
  });
  return handleResponse<ChatResponse>(res);
}

export interface ArchitectureMapResponse {
  file_count: number;
  edge_count: number;
  entry_points: string[];
  nodes: { path: string; symbols: string[]; imports: string[] }[];
  edges: { source: string; target: string }[];
}

export async function getRepositoryArchitecture(repoId: string): Promise<ArchitectureMapResponse> {
  const res = await safeFetch(`${API_BASE}/api/repos/${encodeURIComponent(repoId)}/architecture`, {
    cache: "no-store",
    credentials: "include",
  });
  return handleResponse<ArchitectureMapResponse>(res);
}
