"use client";

import React, { useEffect, useRef } from "react";
import { X, FileCode2, GitCommitHorizontal } from "lucide-react";
import type { FileContentResponse } from "@/lib/api";

interface SourceViewerProps {
  file: FileContentResponse | null;
  highlightRange?: { start: number; end: number } | null;
  loading?: boolean;
  onClose: () => void;
}

export function SourceViewer({ file, highlightRange, loading, onClose }: SourceViewerProps) {
  const highlightRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (highlightRef.current) {
      highlightRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [file?.file_path, highlightRange?.start, highlightRange?.end]);

  if (!file && !loading) return null;

  const lines = file ? file.content.split("\n") : [];

  return (
    <aside className="fixed inset-y-0 right-0 z-40 w-full sm:w-[420px] lg:static lg:w-[400px] xl:w-[480px] shrink-0 border-l border-slate-200 bg-slate-50 flex flex-col h-full shadow-2xl lg:shadow-none">
      <div className="flex items-center justify-between px-4 py-3 border-b border-slate-200 bg-white">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-sm font-medium text-slate-900 truncate">
            <FileCode2 className="w-4 h-4 text-blue-600 shrink-0" />
            <span className="truncate">{file ? file.file_path : "Loading file..."}</span>
          </div>
          {file && (
            <div className="flex items-center gap-3 mt-1 text-[11px] text-slate-500">
              <span className="uppercase tracking-wider">{file.language}</span>
              <span className="flex items-center gap-1 font-mono">
                <GitCommitHorizontal className="w-3 h-3" />
                {file.commit_sha.slice(0, 7)}
              </span>
              {highlightRange && (
                <span className="text-blue-600 font-mono font-medium">
                  L{highlightRange.start}–{highlightRange.end}
                </span>
              )}
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
          aria-label="Close source viewer"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 overflow-auto p-3 font-mono text-[12px] leading-5 bg-white">
        {loading ? (
          <div className="text-slate-400 text-xs p-4">Loading source file...</div>
        ) : (
          <div className="min-w-max">
            {lines.map((line, idx) => {
              const lineNo = idx + 1;
              const isHighlighted =
                highlightRange != null &&
                lineNo >= highlightRange.start &&
                lineNo <= highlightRange.end;

              return (
                <div
                  key={lineNo}
                  ref={
                    isHighlighted && lineNo === highlightRange?.start
                      ? highlightRef
                      : undefined
                  }
                  className={`flex gap-3 px-2 py-0.5 rounded ${
                    isHighlighted
                      ? "bg-blue-50 border-l-2 border-blue-600 text-slate-900"
                      : "text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  <span className="w-9 text-right select-none text-slate-400 shrink-0">
                    {lineNo}
                  </span>
                  <span className="whitespace-pre">{line || " "}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
}
