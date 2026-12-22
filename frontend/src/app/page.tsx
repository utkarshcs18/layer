"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Home,
  Code2,
  Settings,
  Paperclip,
  Send,
  Sparkles,
  Brain,
  MessageSquare,
  Trash2,
  KeyRound,
  GitBranch,
  History,
  Plus,
  PanelLeftClose,
  PanelLeftOpen,
  Bot,
  Network,
  RefreshCw,
} from "lucide-react";
import {
  connectRepository,
  deleteRepository,
  getRepositoryArchitecture,
  getRepositoryFile,
  getRepositoryTree,
  listRepositories,
  reindexRepository,
  sendChatMessage,
  type ArchitectureMapResponse,
  type Citation,
  type FileContentResponse,
  type LLMProviderName,
  type RepoFileNode,
  type RepositorySummary,
} from "@/lib/api";
import { LayerLogo } from "@/components/LayerLogo";
import { FileTree } from "@/components/FileTree";
import { SourceViewer } from "@/components/SourceViewer";
import { AssistantMessage } from "@/components/AssistantMessage";
import { BYOKSettingsModal, ConnectRepoModal } from "@/components/Modals";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  confidence?: "supported" | "partial" | "no_evidence";
  model?: string;
}

const STARTER_CARDS = [
  {
    icon: Code2,
    title: "Summarize architecture",
    prompt: "Explain this project architecture and main entry points",
    color: "text-blue-600",
  },
  {
    icon: Brain,
    title: "Find auth & security",
    prompt: "Where is authentication, session handling, or validation implemented?",
    color: "text-slate-700",
  },
  {
    icon: MessageSquare,
    title: "Trace data flow",
    prompt: "Trace how user requests flow from entry point to storage across files",
    color: "text-blue-600",
  },
];

export default function LayerWorkspace() {
  const [activeNav, setActiveNav] = useState<"home" | "code" | "settings">("home");
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [activeRepoId, setActiveRepoId] = useState<string | null>(null);
  const [treeByRepo, setTreeByRepo] = useState<Record<string, RepoFileNode[]>>({});

  // Preserve opened source file & chat history per repository across navigation
  const [openedFileByRepo, setOpenedFileByRepo] = useState<Record<string, FileContentResponse | null>>({});
  const [highlightByRepo, setHighlightByRepo] = useState<
    Record<string, { start: number; end: number } | null>
  >({});
  const [fileLoading, setFileLoading] = useState(false);

  const [messagesByRepo, setMessagesByRepo] = useState<Record<string, ChatMessage[]>>({});
  const [input, setInput] = useState("");
  const [agenticMode, setAgenticMode] = useState(false);
  const [archMap, setArchMap] = useState<ArchitectureMapResponse | null>(null);
  const [archOpen, setArchOpen] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  // Modals
  const [connectOpen, setConnectOpen] = useState(false);
  const [connectLoading, setConnectLoading] = useState(false);
  const [connectError, setConnectError] = useState<string | null>(null);

  // BYOK held strictly in React state (memory only) — user selects one provider
  const [sidebarOpen, setSidebarOpen] = useState(true);
  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setSidebarOpen(false);
    }
  }, []);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [provider, setProvider] = useState<LLMProviderName>("openai");
  const [model, setModel] = useState("gpt-4o-mini");
  const [customProviderName, setCustomProviderName] = useState("");
  const [customBaseUrl, setCustomBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");

  const activeRepo = useMemo(
    () => repos.find((r) => r.id === activeRepoId) ?? null,
    [repos, activeRepoId]
  );

  const tree = activeRepoId ? treeByRepo[activeRepoId] ?? [] : [];
  const messages = activeRepoId ? messagesByRepo[activeRepoId] ?? [] : [];
  const openedFile = activeRepoId ? openedFileByRepo[activeRepoId] ?? null : null;
  const highlightRange = activeRepoId ? highlightByRepo[activeRepoId] ?? null : null;

  const citedPaths = useMemo(() => {
    const set = new Set<string>();
    for (const m of messages) {
      for (const c of m.citations ?? []) {
        if (c.verified) set.add(c.file_path);
      }
    }
    return set;
  }, [messages]);

  useEffect(() => {
    listRepositories()
      .then((list) => {
        setRepos(list);
        if (list.length > 0) {
          setActiveRepoId((prev) => prev ?? list[0].id);
        }
      })
      .catch(() => {
        // Backend may not be running yet on initial render
      });
  }, []);

  const chatEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!activeRepoId || treeByRepo[activeRepoId]) return;
    getRepositoryTree(activeRepoId)
      .then((nodes) => {
        setTreeByRepo((prev) => ({ ...prev, [activeRepoId]: nodes }));
      })
      .catch(() => {});
  }, [activeRepoId, treeByRepo]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, chatLoading]);

  async function handleConnectRepo(url: string, branch?: string) {
    setConnectLoading(true);
    setConnectError(null);
    try {
      const repo = await connectRepository(url, branch);
      setRepos((prev) => [repo, ...prev.filter((r) => r.id !== repo.id)]);
      setActiveRepoId(repo.id);
      setActiveNav("code");
      setConnectOpen(false);
    } catch (err) {
      setConnectError(err instanceof Error ? err.message : "Failed to connect repository.");
    } finally {
      setConnectLoading(false);
    }
  }

  async function handleReindexRepo(repoId: string) {
    if (reindexing) return;
    setReindexing(true);
    try {
      const updated = await reindexRepository(repoId);
      setRepos((prev) => prev.map((r) => (r.id === repoId ? updated : r)));
      const freshTree = await getRepositoryTree(repoId);
      setTreeByRepo((prev) => ({ ...prev, [repoId]: freshTree }));
    } catch {
      // ignore
    } finally {
      setReindexing(false);
    }
  }

  async function handleDeleteRepo(repoId: string) {
    try {
      await deleteRepository(repoId);
      setRepos((prev) => {
        const next = prev.filter((r) => r.id !== repoId);
        if (activeRepoId === repoId) {
          setActiveRepoId(next[0]?.id ?? null);
        }
        return next;
      });
      setTreeByRepo((prev) => {
        const copy = { ...prev };
        delete copy[repoId];
        return copy;
      });
      setMessagesByRepo((prev) => {
        const copy = { ...prev };
        delete copy[repoId];
        return copy;
      });
      setOpenedFileByRepo((prev) => {
        const copy = { ...prev };
        delete copy[repoId];
        return copy;
      });
    } catch {
      // ignore
    }
  }

  async function handleOpenFile(path: string, range?: { start: number; end: number }) {
    if (!activeRepoId) return;
    setActiveNav("code");
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setSidebarOpen(false);
    }
    setFileLoading(true);
    setHighlightByRepo((prev) => ({ ...prev, [activeRepoId]: range ?? null }));
    try {
      const fileData = await getRepositoryFile(activeRepoId, path);
      setOpenedFileByRepo((prev) => ({ ...prev, [activeRepoId]: fileData }));
    } catch {
      // ignore
    } finally {
      setFileLoading(false);
    }
  }

  async function handleSendMessage(questionText?: string) {
    const q = (questionText ?? input).trim();
    if (!q || chatLoading) return;

    if (!activeRepoId) {
      setConnectOpen(true);
      return;
    }

    if (!apiKey.trim()) {
      setSettingsOpen(true);
      setChatError("Add your BYOK API key for your selected provider in Settings before chatting.");
      return;
    }

    setActiveNav("code");
    setChatError(null);
    const repoId = activeRepoId;
    const userMsg: ChatMessage = {
      id: `${Date.now()}-u`,
      role: "user",
      content: q,
    };

    const currentMsgs = messagesByRepo[repoId] ?? [];
    const historyPayload = currentMsgs.map((m) => ({ role: m.role, content: m.content }));
    setMessagesByRepo((prev) => ({ ...prev, [repoId]: [...(prev[repoId] ?? []), userMsg] }));
    if (!questionText) setInput("");
    setChatLoading(true);

    try {
      const res = await sendChatMessage({
        repositoryId: repoId,
        question: q,
        provider,
        model,
        customProviderName,
        customBaseUrl,
        apiKey,
        history: historyPayload,
        commitSha: activeRepo?.commit_sha,
        agentic: agenticMode,
      });

      const assistantMsg: ChatMessage = {
        id: `${Date.now()}-a`,
        role: "assistant",
        content: res.answer,
        citations: res.citations,
        confidence: res.confidence,
        model: res.model,
      };
      setMessagesByRepo((prev) => ({
        ...prev,
        [repoId]: [...(prev[repoId] ?? []), assistantMsg],
      }));
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "Failed to generate answer.");
    } finally {
      setChatLoading(false);
    }
  }

  const showWelcome = activeNav === "home" || messages.length === 0;

  return (
    <div className="h-[100dvh] w-full overflow-hidden bg-white text-slate-900 flex relative">
      {/* Mobile Sidebar Backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/25 md:hidden"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Left Navigation + Repository Explorer Shell */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 md:static shrink-0 bg-slate-50 border-r border-slate-200 flex flex-col transition-all duration-200 ${
          sidebarOpen
            ? "w-[290px] sm:w-[310px] translate-x-0 shadow-xl md:shadow-none"
            : "-translate-x-full md:translate-x-0 w-[290px] md:w-[62px]"
        }`}
      >
        {/* Brand Header */}
        <div className={`px-4 pt-4 pb-3 flex items-center ${sidebarOpen ? "justify-between" : "justify-center"}`}>
          <div className="flex items-center gap-2.5">
            <LayerLogo size={28} />
            {sidebarOpen && (
              <span className="text-[19px] font-semibold tracking-tight text-slate-900">Layer</span>
            )}
          </div>
          {sidebarOpen && (
            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              className="flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-full bg-white border border-slate-200 text-slate-600 hover:text-slate-900 hover:border-slate-300 shadow-sm transition-colors"
              title="Configure BYOK API Key (memory only)"
            >
              <KeyRound className="w-3 h-3 text-blue-600" />
              <span>{apiKey ? (provider === "custom" ? customProviderName || "custom" : provider) : "BYOK"}</span>
            </button>
          )}
        </div>

        {/* Icon Rail + File Tree Split */}
        <div className="flex-1 min-h-0 flex px-2 pb-3 gap-2">
          {/* Slim Icon Rail */}
          <nav className="w-11 shrink-0 flex flex-col items-center py-2 gap-3">
            {[
              { id: "home" as const, icon: Home, label: "Home" },
              { id: "code" as const, icon: Code2, label: "Explorer" },
              { id: "settings" as const, icon: Settings, label: "BYOK Settings" },
            ].map((item) => {
              const Icon = item.icon;
              const isActive = activeNav === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  title={item.label}
                  onClick={() => {
                    if (item.id === "settings") {
                      setSettingsOpen(true);
                    } else {
                      setActiveNav(item.id);
                    }
                  }}
                  className={`relative w-9 h-9 rounded-xl flex items-center justify-center transition-colors ${
                    isActive
                      ? "text-blue-600 bg-blue-50"
                      : "text-slate-500 hover:text-slate-900 hover:bg-slate-200/60"
                  }`}
                >
                  {isActive && (
                    <span className="absolute left-0 top-2 bottom-2 w-[2.5px] rounded-full bg-blue-600" />
                  )}
                  <Icon className="w-[18px] h-[18px]" />
                </button>
              );
            })}

            {/* Bottom-left Sidebar Toggle */}
            <button
              type="button"
              onClick={() => setSidebarOpen((prev) => !prev)}
              title={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"}
              className="mt-auto w-9 h-9 rounded-xl flex items-center justify-center text-slate-500 hover:text-slate-900 hover:bg-slate-200/60 transition-colors"
              aria-label={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"}
            >
              {sidebarOpen ? (
                <PanelLeftClose className="w-[18px] h-[18px]" />
              ) : (
                <PanelLeftOpen className="w-[18px] h-[18px]" />
              )}
            </button>
          </nav>

          {/* Explorer Card */}
          {sidebarOpen && (
            <div className="flex-1 min-w-0 bg-white border border-slate-200 rounded-2xl shadow-sm flex flex-col overflow-hidden">
            {/* Active Project Header */}
            <div className="px-3.5 py-3 border-b border-slate-100 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-[13px] font-semibold text-slate-900 truncate">
                  {activeRepo ? activeRepo.name : "Repository"}
                </div>
                {activeRepo && (
                  <div className="flex items-center gap-1.5 text-[10px] text-slate-500 mt-0.5 font-mono">
                    <GitBranch className="w-2.5 h-2.5" />
                    <span className="truncate">{activeRepo.branch}</span>
                    <span>·</span>
                    <span>{activeRepo.commit_sha.slice(0, 7)}</span>
                  </div>
                )}
              </div>
              {activeRepo && (
                <div className="flex items-center gap-0.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleReindexRepo(activeRepo.id)}
                    disabled={reindexing}
                    title="Re-index files (0 LLM tokens)"
                    className="w-6 h-6 rounded-full flex items-center justify-center text-slate-400 hover:text-blue-600 hover:bg-slate-100 disabled:opacity-50 transition-colors"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${reindexing ? "animate-spin" : ""}`} />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteRepo(activeRepo.id)}
                    title="Delete indexed repository data"
                    className="w-6 h-6 rounded-full flex items-center justify-center text-slate-400 hover:text-red-600 hover:bg-slate-100 transition-colors"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}
            </div>

            {/* Connected Repo History */}
            {repos.length > 0 && (
              <div className="px-2.5 py-2 border-b border-slate-100 bg-slate-50/70 space-y-1">
                <div className="flex items-center justify-between px-1">
                  <span className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    <History className="w-3 h-3" />
                    History ({repos.length})
                  </span>
                  <button
                    type="button"
                    onClick={() => setConnectOpen(true)}
                    className="flex items-center gap-0.5 text-[10px] font-medium text-blue-600 hover:text-blue-700"
                  >
                    <Plus className="w-3 h-3" />
                    Add
                  </button>
                </div>
                <div className="max-h-28 overflow-y-auto space-y-0.5">
                  {repos.map((r) => {
                    const selected = r.id === activeRepoId;
                    return (
                      <div
                        key={r.id}
                        className={`group flex items-center justify-between gap-1 px-2 py-1 rounded-lg text-[11px] cursor-pointer transition-colors ${
                          selected
                            ? "bg-blue-50 text-blue-700 font-medium"
                            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                        }`}
                        onClick={() => {
                          setActiveRepoId(r.id);
                          setActiveNav("code");
                        }}
                      >
                        <span className="truncate">{r.full_name}</span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteRepo(r.id);
                          }}
                          title={`Delete ${r.full_name}`}
                          className="opacity-0 group-hover:opacity-100 p-0.5 text-slate-400 hover:text-red-600 transition-opacity"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* File Tree */}
            <div className="flex-1 overflow-y-auto px-1.5 py-2">
              {activeRepo ? (
                <FileTree
                  nodes={tree}
                  selectedPath={openedFile?.file_path ?? null}
                  highlightedPaths={citedPaths}
                  onSelectFile={(path) => handleOpenFile(path)}
                />
              ) : (
                <div className="h-full flex flex-col items-center justify-center px-4 text-center">
                  <p className="text-xs text-slate-400 mb-3">
                    No repository connected yet.
                  </p>
                  <button
                    type="button"
                    onClick={() => setConnectOpen(true)}
                    className="px-3.5 py-1.5 rounded-full text-xs font-medium bg-slate-900 hover:bg-slate-800 text-white transition-colors"
                  >
                    + Connect GitHub
                  </button>
                </div>
              )}
            </div>
          </div>
          )}
        </div>
      </aside>

      {/* Main Chat Panel */}
      <main className="flex-1 min-w-0 flex flex-col bg-white">
        {/* Top Bar */}
        <header className="px-4 sm:px-6 md:px-8 py-3.5 sm:py-5 flex items-center justify-between gap-2 border-b border-slate-100">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="md:hidden p-1.5 -ml-1 rounded-lg text-slate-600 hover:bg-slate-100 shrink-0"
              aria-label="Open repository sidebar"
            >
              <PanelLeftOpen className="w-5 h-5" />
            </button>
            <div className="min-w-0">
              <h1 className="text-sm sm:text-base font-semibold text-slate-900 truncate">
                Chat with Layer
              </h1>
              <p className="text-[11px] sm:text-xs text-slate-500 mt-0.5 truncate">
                {activeRepo
                  ? `Grounded in ${activeRepo.full_name} @ ${activeRepo.commit_sha.slice(0, 7)} (${activeRepo.chunk_count} chunks)`
                  : "Explore codebases with syntax-aware search and grounded citations."}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
            {activeRepo && (
              <button
                type="button"
                onClick={async () => {
                  const data = await getRepositoryArchitecture(activeRepo.id);
                  setArchMap(data);
                  setArchOpen(true);
                }}
                className="flex items-center gap-1.5 px-2.5 sm:px-3.5 py-1.5 sm:py-2 rounded-full bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 text-xs font-medium transition-colors"
                title="View Architecture Map"
              >
                <Network className="w-3.5 h-3.5 text-blue-600" />
                <span className="hidden sm:inline">Architecture</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                if (activeRepoId) {
                  setMessagesByRepo((prev) => ({ ...prev, [activeRepoId]: [] }));
                }
                setActiveNav("code");
                setChatError(null);
              }}
              className="flex items-center gap-1.5 px-3 sm:px-4 py-1.5 sm:py-2 rounded-full bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold shadow-sm transition-colors"
              title="New chat"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">New chat</span>
            </button>
          </div>
        </header>

        {/* Chat Body or Welcome Empty State */}
        <div className="flex-1 overflow-y-auto px-3 sm:px-6 md:px-12 py-4 sm:py-6">
          {showWelcome ? (
            <div className="h-full max-w-2xl mx-auto flex flex-col items-center justify-center text-center pb-8">
              <LayerLogo size={52} />
              <h2 className="mt-5 text-2xl font-semibold tracking-tight text-slate-900">
                Welcome to Layer
              </h2>
              <div className="mt-2.5 flex flex-col items-center text-center">
                <p className="text-sm text-slate-600">
                  Ask anything about your codebase
                </p>
                <p className="mt-1 text-xs text-slate-400">
                  Every answer verified to the exact line
                </p>
              </div>

              {/* Straight-Line Actionable Starter Prompts */}
              <div className="mt-8 flex flex-wrap items-center justify-center gap-2.5">
                {STARTER_CARDS.map((card) => {
                  const Icon = card.icon;
                  return (
                    <button
                      key={card.title}
                      type="button"
                      onClick={() => handleSendMessage(card.prompt)}
                      className="group inline-flex items-center gap-2 px-3.5 py-2 rounded-full bg-slate-50 border border-slate-200 hover:border-slate-300 hover:bg-slate-100/80 transition-all text-left shadow-sm"
                    >
                      <Icon className={`w-3.5 h-3.5 shrink-0 ${card.color}`} />
                      <span className="text-xs font-medium text-slate-700 group-hover:text-slate-900 whitespace-nowrap transition-colors">
                        {card.title}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="max-w-3xl mx-auto space-y-6">
              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex flex-col ${
                    msg.role === "user" ? "items-end" : "items-start"
                  }`}
                >
                  <div
                    className={`max-w-[92%] sm:max-w-[85%] rounded-2xl px-3.5 sm:px-4 py-3 sm:py-3.5 text-sm leading-relaxed ${
                      msg.role === "user"
                        ? "bg-slate-900 text-white"
                        : "bg-slate-50/90 border border-slate-200 text-slate-800 shadow-sm"
                    }`}
                  >
                    {msg.role === "user" ? (
                      <div className="whitespace-pre-wrap">{msg.content}</div>
                    ) : (
                      <AssistantMessage
                        content={msg.content}
                        citations={msg.citations}
                        confidence={msg.confidence}
                        model={msg.model}
                        onCitationClick={(filePath, range) =>
                          handleOpenFile(filePath, range)
                        }
                      />
                    )}
                  </div>
                </div>
              ))}

              {chatLoading && (
                <div className="flex items-start">
                  <div className="rounded-2xl px-4 py-3 bg-slate-50 border border-slate-200 text-xs text-slate-500">
                    Retrieving syntax chunks and verifying citations...
                  </div>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>
          )}
        </div>

        {/* Bottom Floating Pill Chat Input */}
        <div className="px-3 sm:px-6 md:px-12 pb-3 sm:pb-4 pt-2">
          <div className="max-w-3xl mx-auto">
            {chatError && (
              <div className="mb-2.5 rounded-xl bg-red-50 border border-red-200 px-3.5 py-2 text-xs text-red-700">
                {chatError}
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSendMessage();
              }}
              className="flex items-center gap-1.5 sm:gap-2 rounded-full bg-white border border-slate-200 px-3 sm:px-4 py-2 sm:py-2.5 shadow-sm focus-within:border-slate-400 transition-colors"
            >
              <button
                type="button"
                onClick={() => setConnectOpen(true)}
                title="Connect GitHub repository"
                className="p-1.5 rounded-full text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors shrink-0"
              >
                <Paperclip className="w-4 h-4" />
              </button>

              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder={
                  activeRepo
                    ? `Message Layer about ${activeRepo.name}`
                    : "Message Layer (connect a repo first)"
                }
                className="flex-1 min-w-0 bg-transparent text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
              />

              <button
                type="button"
                onClick={() => setAgenticMode((prev) => !prev)}
                title="Toggle Layer 3.0 read-only agentic investigation"
                className={`flex items-center gap-1 px-2 sm:px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors shrink-0 ${
                  agenticMode
                    ? "bg-blue-50 border-blue-300 text-blue-700"
                    : "bg-slate-50 border-slate-200 text-slate-500 hover:text-slate-800"
                }`}
              >
                <Bot className="w-3 h-3" />
                <span>{agenticMode ? "Agent 3.0" : "RAG"}</span>
              </button>

              <button
                type="submit"
                disabled={chatLoading || !input.trim()}
                className="p-1.5 rounded-full text-slate-400 hover:text-blue-600 disabled:opacity-40 transition-colors shrink-0"
                aria-label="Send message"
              >
                <Send className="w-4 h-4" />
              </button>
            </form>

            <p className="text-center text-[11px] text-slate-400 mt-2.5">
              Layer can make mistakes. Always verify cited files and line numbers.
            </p>
          </div>
        </div>
      </main>

      {/* Optional Right-Hand Source Viewer (opens on file or citation click) */}
      {(openedFile || fileLoading) && activeNav === "code" && (
        <SourceViewer
          file={openedFile}
          highlightRange={highlightRange}
          loading={fileLoading}
          onClose={() => {
            if (activeRepoId) {
              setOpenedFileByRepo((prev) => ({ ...prev, [activeRepoId]: null }));
              setHighlightByRepo((prev) => ({ ...prev, [activeRepoId]: null }));
            }
          }}
        />
      )}

      {/* Architecture Map Modal */}
      {archOpen && archMap && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 backdrop-blur-sm p-4">
          <div className="w-full max-w-2xl max-h-[80vh] rounded-2xl bg-white border border-slate-200 shadow-2xl flex flex-col overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Architecture Map</h2>
                <p className="text-xs text-slate-500">
                  {archMap.file_count} modules · {archMap.edge_count} static import edges
                </p>
              </div>
              <button
                type="button"
                onClick={() => setArchOpen(false)}
                className="px-3 py-1 rounded-full text-xs text-slate-600 hover:bg-slate-100"
              >
                Close
              </button>
            </div>
            <div className="p-5 overflow-y-auto space-y-4">
              {archMap.entry_points.length > 0 && (
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                    Entry Points
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {archMap.entry_points.map((ep) => (
                      <button
                        key={ep}
                        type="button"
                        onClick={() => {
                          setArchOpen(false);
                          handleOpenFile(ep);
                        }}
                        className="px-2.5 py-1 rounded-md bg-blue-50 text-blue-700 border border-blue-200 font-mono text-[11px]"
                      >
                        {ep}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              <div className="space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Modules & Dependencies
                </div>
                {archMap.nodes.map((node) => (
                  <div key={node.path} className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs">
                    <button
                      type="button"
                      onClick={() => {
                        setArchOpen(false);
                        handleOpenFile(node.path);
                      }}
                      className="font-mono font-semibold text-slate-900 hover:text-blue-600"
                    >
                      {node.path}
                    </button>
                    {node.imports.length > 0 && (
                      <div className="mt-1 text-[11px] text-slate-500 font-mono">
                        → {node.imports.join(", ")}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modals */}
      <ConnectRepoModal
        open={connectOpen}
        loading={connectLoading}
        error={connectError}
        onClose={() => setConnectOpen(false)}
        onConnect={handleConnectRepo}
      />

      <BYOKSettingsModal
        open={settingsOpen}
        provider={provider}
        model={model}
        customProviderName={customProviderName}
        customBaseUrl={customBaseUrl}
        apiKey={apiKey}
        onClose={() => setSettingsOpen(false)}
        onSave={(p, m, k, cName, cUrl) => {
          setProvider(p);
          setModel(m);
          setApiKey(k);
          setCustomProviderName(cName);
          setCustomBaseUrl(cUrl);
          setChatError(null);
        }}
      />
    </div>
  );
}
