"use client";

import React, { useState } from "react";
import { X, Github, KeyRound, ShieldAlert, CheckCircle2 } from "lucide-react";
import type { LLMProviderName } from "@/lib/api";

interface ConnectRepoModalProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  onClose: () => void;
  onConnect: (url: string, branch?: string) => Promise<void>;
}

export function ConnectRepoModal({
  open,
  loading,
  error,
  onClose,
  onConnect,
}: ConnectRepoModalProps) {
  const [url, setUrl] = useState("");
  const [branch, setBranch] = useState("");

  if (!open) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!url.trim() || loading) return;
    await onConnect(url.trim(), branch.trim() || undefined);
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 backdrop-blur-sm p-4">
      <div className="w-full max-w-md rounded-2xl bg-white border border-slate-200 shadow-2xl p-6">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2.5">
            <Github className="w-5 h-5 text-slate-900" />
            <h2 className="text-base font-semibold text-slate-900">Connect GitHub Repository</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <p className="text-xs text-slate-500 mb-4 leading-relaxed">
          Enter a public <code className="text-slate-800 bg-slate-100 px-1 py-0.5 rounded">https://github.com/owner/repo</code> URL.
          Layer indexes Python, JS/TS, HTML, CSS, Go, Rust, Java, SQL, Markdown, and config files
          while automatically excluding <code className="text-slate-800 bg-slate-100 px-1 py-0.5 rounded">.env</code> and credential files.
        </p>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Repository URL
            </label>
            <input
              type="url"
              required
              placeholder="https://github.com/username/repo-name"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              className="w-full rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Branch <span className="text-slate-400 font-normal">(optional, defaults to repo default)</span>
            </label>
            <input
              type="text"
              placeholder="main"
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              className="w-full rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-blue-500"
            />
          </div>

          {error && (
            <div className="rounded-xl bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-full text-xs font-medium text-slate-600 hover:text-slate-900 hover:bg-slate-100"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading || !url.trim()}
              className="px-4 py-2 rounded-full text-xs font-semibold bg-slate-900 text-white hover:bg-slate-800 disabled:opacity-50 transition-colors"
            >
              {loading ? "Indexing..." : "Connect & Index"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

interface BYOKSettingsModalProps {
  open: boolean;
  provider: LLMProviderName;
  model: string;
  customProviderName: string;
  customBaseUrl: string;
  apiKey: string;
  onClose: () => void;
  onSave: (
    provider: LLMProviderName,
    model: string,
    apiKey: string,
    customProviderName: string,
    customBaseUrl: string
  ) => void;
}

const DEFAULT_MODELS: Record<LLMProviderName, string> = {
  openai: "gpt-4o-mini",
  gemini: "gemini-2.5-flash",
  anthropic: "claude-3-5-sonnet-latest",
  custom: "llama-3.3-70b-versatile",
};

export function BYOKSettingsModal({
  open,
  provider: initialProvider,
  model: initialModel,
  customProviderName: initialCustomName,
  customBaseUrl: initialCustomUrl,
  apiKey: initialKey,
  onClose,
  onSave,
}: BYOKSettingsModalProps) {
  const [provider, setProvider] = useState<LLMProviderName>(initialProvider);
  const [model, setModel] = useState(initialModel);
  const [customProviderName, setCustomProviderName] = useState(initialCustomName);
  const [customBaseUrl, setCustomBaseUrl] = useState(initialCustomUrl);
  const [apiKey, setApiKey] = useState(initialKey);

  if (!open) return null;

  function handleProviderChange(next: LLMProviderName) {
    setProvider(next);
    setModel(DEFAULT_MODELS[next]);
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    onSave(
      provider,
      model.trim() || DEFAULT_MODELS[provider],
      apiKey.trim(),
      customProviderName.trim(),
      customBaseUrl.trim()
    );
    onClose();
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 backdrop-blur-sm p-4">
      <div className="w-full max-w-md rounded-2xl bg-white border border-slate-200 shadow-2xl p-6">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2.5">
            <KeyRound className="w-5 h-5 text-blue-600" />
            <h2 className="text-base font-semibold text-slate-900">BYOK Provider Settings</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 mb-4 flex gap-2.5">
          <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <p className="text-[11px] text-amber-900 leading-relaxed">
            <strong>Choose one provider:</strong> Select OpenAI, Gemini, Anthropic, or Custom
            below and enter that provider&apos;s API key. Your key is held in React memory only
            and cleared on reload.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">Provider</label>
            <div className="grid grid-cols-4 gap-1.5">
              {(["openai", "gemini", "anthropic", "custom"] as LLMProviderName[]).map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => handleProviderChange(p)}
                  className={`py-2 px-2 rounded-xl text-xs font-medium capitalize border transition-colors ${
                    provider === p
                      ? "bg-blue-50 border-blue-500 text-blue-700"
                      : "bg-slate-50 border-slate-200 text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {p}
                </button>
              ))}
            </div>
          </div>

          {provider === "custom" && (
            <>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Provider Name
                </label>
                <input
                  type="text"
                  required
                  value={customProviderName}
                  onChange={(e) => setCustomProviderName(e.target.value)}
                  placeholder="e.g. Groq, OpenRouter, Together"
                  className="w-full rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-blue-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  OpenAI Compatible Base URL
                </label>
                <input
                  type="url"
                  required
                  value={customBaseUrl}
                  onChange={(e) => setCustomBaseUrl(e.target.value)}
                  placeholder="https://api.groq.com/openai/v1"
                  className="w-full rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-blue-500"
                />
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">Model</label>
            <input
              type="text"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder={DEFAULT_MODELS[provider]}
              className="w-full rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              API Key <span className="text-slate-400 font-normal">(session memory only)</span>
            </label>
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder="Paste your provider API key..."
              className="w-full rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-blue-500"
            />
          </div>

          <div className="flex items-center justify-between pt-2">
            <span className="flex items-center gap-1.5 text-[11px] text-slate-500">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
              {apiKey.trim() ? "Key ready in memory" : "No key set"}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 rounded-full text-xs font-medium text-slate-600 hover:text-slate-900 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-full text-xs font-semibold bg-slate-900 text-white hover:bg-slate-800 transition-colors"
              >
                Save in Memory
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
