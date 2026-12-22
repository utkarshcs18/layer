"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight, FileCode2 } from "lucide-react";
import type { RepoFileNode } from "@/lib/api";

interface FileTreeProps {
  nodes: RepoFileNode[];
  selectedPath?: string | null;
  highlightedPaths?: Set<string>;
  onSelectFile: (path: string) => void;
}

function TreeNode({
  node,
  depth,
  selectedPath,
  highlightedPaths,
  onSelectFile,
}: {
  node: RepoFileNode;
  depth: number;
  selectedPath?: string | null;
  highlightedPaths?: Set<string>;
  onSelectFile: (path: string) => void;
}) {
  const [expanded, setExpanded] = useState(depth < 2);

  if (node.type === "dir") {
    return (
      <div>
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          className="w-full flex items-center justify-between py-1.5 px-2 rounded-md text-left text-[13px] text-slate-700 hover:bg-slate-100 hover:text-slate-900 transition-colors"
          style={{ paddingLeft: `${depth * 12 + 8}px` }}
        >
          <span className="truncate font-medium">{node.name}</span>
          {expanded ? (
            <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          ) : (
            <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          )}
        </button>

        {expanded && node.children.length > 0 && (
          <div className="relative">
            <div
              className="absolute top-0 bottom-1 w-px bg-slate-200"
              style={{ left: `${depth * 12 + 14}px` }}
            />
            {node.children.map((child) => (
              <TreeNode
                key={child.path}
                node={child}
                depth={depth + 1}
                selectedPath={selectedPath}
                highlightedPaths={highlightedPaths}
                onSelectFile={onSelectFile}
              />
            ))}
          </div>
        )}
      </div>
    );
  }

  const isSelected = selectedPath === node.path;
  const isCited = highlightedPaths?.has(node.path);

  return (
    <button
      type="button"
      onClick={() => onSelectFile(node.path)}
      className={`w-full flex items-center justify-between gap-2 py-1.5 px-2 rounded-md text-left text-[13px] transition-colors ${
        isSelected
          ? "bg-blue-50 text-blue-700 border border-blue-200 font-medium"
          : isCited
          ? "bg-blue-50/60 text-blue-700 hover:bg-blue-50"
          : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
      }`}
      style={{ paddingLeft: `${depth * 12 + 16}px` }}
      title={node.path}
    >
      <span className="flex items-center gap-1.5 min-w-0">
        <FileCode2 className="w-3.5 h-3.5 shrink-0 opacity-60" />
        <span className="truncate">{node.name}</span>
      </span>
      {isCited && (
        <span className="text-[10px] px-1.5 py-0.5 rounded bg-blue-100 text-blue-700 font-medium shrink-0">
          Cited
        </span>
      )}
    </button>
  );
}

export function FileTree({ nodes, selectedPath, highlightedPaths, onSelectFile }: FileTreeProps) {
  if (nodes.length === 0) {
    return (
      <div className="px-3 py-6 text-xs text-slate-400 text-center">
        No indexable source files loaded yet.
      </div>
    );
  }

  return (
    <div className="space-y-0.5 py-1">
      {nodes.map((node) => (
        <TreeNode
          key={node.path}
          node={node}
          depth={0}
          selectedPath={selectedPath}
          highlightedPaths={highlightedPaths}
          onSelectFile={onSelectFile}
        />
      ))}
    </div>
  );
}
