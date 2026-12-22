"""Pydantic schemas for Layer API requests and responses."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class ConnectRepoRequest(BaseModel):
    url: str = Field(..., description="Public GitHub repository URL (https://github.com/owner/repo)")
    branch: str | None = Field(default=None, description="Optional branch name; defaults to repo default branch")


class RepoFileNode(BaseModel):
    path: str
    name: str
    type: Literal["file", "dir"]
    language: str | None = None
    chunk_count: int = 0
    children: list["RepoFileNode"] = Field(default_factory=list)


class RepositorySummary(BaseModel):
    id: str
    owner_session_id: str = "default"
    owner: str
    name: str
    full_name: str
    url: str
    branch: str
    commit_sha: str
    status: Literal["indexing", "ready", "error"]
    file_count: int = 0
    chunk_count: int = 0
    created_at: datetime
    error_message: str | None = None


class CodeChunk(BaseModel):
    id: str
    repository_id: str
    commit_sha: str
    file_path: str
    language: str
    symbol: str
    start_line: int
    end_line: int
    chunk_type: Literal["function", "class", "method", "section", "module"]
    content: str
    content_hash: str


class Citation(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    symbol: str | None = None
    verified: bool = True
    snippet: str | None = None


class ChatMessageInput(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    repository_id: str
    question: str = Field(..., min_length=1, max_length=4000)
    provider: Literal["openai", "gemini", "anthropic", "custom"] = "openai"
    model: str | None = None
    custom_provider_name: str | None = Field(default=None, max_length=100)
    custom_base_url: str | None = Field(default=None, max_length=500)
    history: list[ChatMessageInput] = Field(default_factory=list)
    commit_sha: str | None = None


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    confidence: Literal["supported", "partial", "no_evidence"]
    repository_id: str
    commit_sha: str
    provider: str
    model: str


class FileContentResponse(BaseModel):
    repository_id: str
    file_path: str
    commit_sha: str
    language: str
    content: str
    line_count: int
