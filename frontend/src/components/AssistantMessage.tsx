"use client";

import React from "react";
import { FileCode2 } from "lucide-react";
import type { Citation } from "@/lib/api";

interface AssistantMessageProps {
  content: string;
  citations?: Citation[];
  confidence?: "supported" | "partial" | "no_evidence";
  model?: string;
  onCitationClick: (filePath: string, range: { start: number; end: number }) => void;
}

interface ParsedRef {
  filePath: string;
  start: number;
  end: number;
}

const BRACKET_GROUP_RE = /\[([^\]]*?\.[A-Za-z0-9]+:\d+(?:-\d+)?[^\]]*)\]/g;
const PAREN_GROUP_RE = /\(([^)]*?\.[A-Za-z0-9]+:\d+(?:-\d+)?[^)]*)\)/g;
const BACKTICK_REF_RE = /`([A-Za-z0-9_.\-/]+\.[A-Za-z0-9]+:\d+(?:-\d+)?)`/g;
const SINGLE_REF_RE = /([A-Za-z0-9_.\-/]+\.[A-Za-z0-9]+):(\d+)(?:-(\d+))?/g;

function collectRefs(inner: string, seen: Set<string>, refs: ParsedRef[]): void {
  let match: RegExpExecArray | null;
  SINGLE_REF_RE.lastIndex = 0;
  while ((match = SINGLE_REF_RE.exec(inner)) !== null) {
    const filePath = match[1];
    const start = parseInt(match[2], 10);
    const end = parseInt(match[3] || match[2], 10);
    const key = `${filePath}:${start}-${end}`;
    if (!seen.has(key)) {
      seen.add(key);
      refs.push({
        filePath,
        start: Math.min(start, end),
        end: Math.max(start, end),
      });
    }
  }
}

function extractRefsAndCleanText(text: string): { cleanText: string; refs: ParsedRef[] } {
  const refs: ParsedRef[] = [];
  const seen = new Set<string>();

  const cleanText = text
    .replace(BRACKET_GROUP_RE, (_full, inner: string) => {
      collectRefs(inner, seen, refs);
      return "";
    })
    .replace(PAREN_GROUP_RE, (_full, inner: string) => {
      collectRefs(inner, seen, refs);
      return "";
    })
    .replace(BACKTICK_REF_RE, (_full, inner: string) => {
      collectRefs(inner, seen, refs);
      return "";
    })
    .replace(/\s+([.,;:])/g, "$1")
    .replace(/\s{2,}/g, " ")
    .trim();

  return { cleanText, refs };
}

function renderInlineFormatting(text: string): React.ReactNode[] {
  // Handle **bold**, *italic*, `code`, and [label](url)
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*\n]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-900">
          {renderInlineFormatting(part.slice(2, -2))}
        </strong>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return (
        <em key={idx} className="italic text-slate-700">
          {part.slice(1, -1)}
        </em>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="px-1.5 py-0.5 mx-0.5 rounded-md bg-slate-100 border border-slate-200/80 font-mono text-[12px] text-slate-800"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    const linkMatch = /^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/.exec(part);
    if (linkMatch) {
      return (
        <a
          key={idx}
          href={linkMatch[2]}
          target="_blank"
          rel="noopener noreferrer"
          className="text-blue-600 hover:underline font-medium"
        >
          {linkMatch[1]}
        </a>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function ReferenceRow({
  refs,
  verifiedSet,
  onCitationClick,
}: {
  refs: ParsedRef[];
  verifiedSet: Set<string>;
  onCitationClick: (filePath: string, range: { start: number; end: number }) => void;
}) {
  if (refs.length === 0) return null;

  const displayRefs =
    verifiedSet.size > 0
      ? refs.filter((r) => verifiedSet.has(`${r.filePath}:${r.start}-${r.end}`) || verifiedSet.has(r.filePath))
      : refs;

  if (displayRefs.length === 0) return null;

  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5">
      <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mr-0.5">
        Ref:
      </span>
      {displayRefs.map((ref, idx) => (
        <button
          key={`${ref.filePath}:${ref.start}-${ref.end}-${idx}`}
          type="button"
          onClick={() => onCitationClick(ref.filePath, { start: ref.start, end: ref.end })}
          className="inline-flex items-center gap-1 text-[11px] font-mono px-2 py-0.5 rounded-md bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200/80 transition-colors"
        >
          <FileCode2 className="w-3 h-3 shrink-0 opacity-75" />
          <span>
            {ref.filePath}:{ref.start}
            {ref.end !== ref.start ? `-${ref.end}` : ""}
          </span>
        </button>
      ))}
    </div>
  );
}

type Block =
  | { type: "heading"; level: 2 | 3; text: string }
  | { type: "paragraph"; text: string }
  | { type: "list"; ordered: boolean; items: { indent: number; text: string }[] }
  | { type: "blockquote"; text: string }
  | { type: "table"; headers: string[]; rows: string[][] }
  | { type: "divider" }
  | { type: "code"; lang: string; code: string };

const BULLET_RE = /^\s*[-*•]\s+/;
const ORDERED_RE = /^\s*\d+[.)]\s+/;
const TABLE_SEP_RE = /^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$/;

function splitTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

function isSpecialLine(line: string): boolean {
  const trimmed = line.trim();
  return (
    trimmed === "" ||
    trimmed.startsWith("#") ||
    trimmed.startsWith("```") ||
    trimmed.startsWith(">") ||
    /^(-{3,}|\*{3,}|_{3,})$/.test(trimmed) ||
    BULLET_RE.test(line) ||
    ORDERED_RE.test(line)
  );
}

function parseBlocks(markdown: string): Block[] {
  const lines = markdown.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Horizontal rule
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      blocks.push({ type: "divider" });
      i++;
      continue;
    }

    // Fenced code block
    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      i++;
      blocks.push({ type: "code", lang, code: codeLines.join("\n") });
      continue;
    }

    // Headings (#, ##, ###, ####)
    const headingMatch = /^(#{1,4})\s+(.+)$/.exec(trimmed);
    if (headingMatch) {
      const level = headingMatch[1].length <= 2 ? 2 : 3;
      blocks.push({ type: "heading", level, text: headingMatch[2].trim() });
      i++;
      continue;
    }

    // Markdown table
    if (trimmed.includes("|") && i + 1 < lines.length && TABLE_SEP_RE.test(lines[i + 1])) {
      const headers = splitTableRow(trimmed);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().includes("|") && !isSpecialLine(lines[i])) {
        rows.push(splitTableRow(lines[i]));
        i++;
      }
      blocks.push({ type: "table", headers, rows });
      continue;
    }

    // Blockquote
    if (trimmed.startsWith(">")) {
      const quoteLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i++;
      }
      blocks.push({ type: "blockquote", text: quoteLines.join(" ") });
      continue;
    }

    // Bullet list
    if (BULLET_RE.test(line)) {
      const items: { indent: number; text: string }[] = [];
      while (i < lines.length && BULLET_RE.test(lines[i])) {
        const current = lines[i];
        const leadingSpaces = current.match(/^(\s*)/)?.[1].length ?? 0;
        const itemText = current.replace(BULLET_RE, "").trim();
        items.push({ indent: leadingSpaces >= 2 ? 1 : 0, text: itemText });
        i++;
      }
      blocks.push({ type: "list", ordered: false, items });
      continue;
    }

    // Numbered list
    if (ORDERED_RE.test(line)) {
      const items: { indent: number; text: string }[] = [];
      while (i < lines.length && ORDERED_RE.test(lines[i])) {
        const current = lines[i];
        const leadingSpaces = current.match(/^(\s*)/)?.[1].length ?? 0;
        const itemText = current.replace(ORDERED_RE, "").trim();
        items.push({ indent: leadingSpaces >= 2 ? 1 : 0, text: itemText });
        i++;
      }
      blocks.push({ type: "list", ordered: true, items });
      continue;
    }

    // Paragraph
    const paraLines: string[] = [];
    while (i < lines.length && !isSpecialLine(lines[i])) {
      if (lines[i].trim().includes("|") && i + 1 < lines.length && TABLE_SEP_RE.test(lines[i + 1])) {
        break;
      }
      paraLines.push(lines[i].trim());
      i++;
    }
    blocks.push({ type: "paragraph", text: paraLines.join(" ") });
  }

  return blocks;
}

export function AssistantMessage({
  content,
  citations,
  confidence,
  model,
  onCitationClick,
}: AssistantMessageProps) {
  const blocks = parseBlocks(content);
  const verifiedSet = new Set<string>();
  for (const c of citations ?? []) {
    if (c.verified) {
      verifiedSet.add(`${c.file_path}:${c.start_line}-${c.end_line}`);
      verifiedSet.add(c.file_path);
    }
  }

  return (
    <div className="space-y-3.5 text-[13.5px] leading-relaxed text-slate-700">
      {blocks.map((block, bIdx) => {
        if (block.type === "divider") {
          return <hr key={bIdx} className="border-slate-200/80 my-2" />;
        }

        if (block.type === "heading") {
          const { cleanText, refs } = extractRefsAndCleanText(block.text);
          return (
            <div key={bIdx} className="pt-2 first:pt-0">
              {block.level === 2 ? (
                <h3 className="text-[15px] font-semibold text-slate-900 pb-1.5 border-b border-slate-200/80">
                  {renderInlineFormatting(cleanText)}
                </h3>
              ) : (
                <h4 className="text-[13.5px] font-semibold text-slate-900">
                  {renderInlineFormatting(cleanText)}
                </h4>
              )}
              <ReferenceRow refs={refs} verifiedSet={verifiedSet} onCitationClick={onCitationClick} />
            </div>
          );
        }

        if (block.type === "code") {
          return (
            <div key={bIdx} className="rounded-xl overflow-hidden border border-slate-800/80 bg-slate-900">
              {block.lang && (
                <div className="px-3.5 py-1.5 bg-slate-800/80 text-[10px] font-mono uppercase tracking-wider text-slate-400">
                  {block.lang}
                </div>
              )}
              <pre className="text-slate-100 p-3.5 overflow-x-auto font-mono text-[12px] leading-5">
                <code>{block.code}</code>
              </pre>
            </div>
          );
        }

        if (block.type === "table") {
          return (
            <div key={bIdx} className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <table className="w-full text-left border-collapse text-[12.5px]">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-700 font-semibold">
                  <tr>
                    {block.headers.map((h, hIdx) => (
                      <th key={hIdx} className="px-3 py-2">
                        {renderInlineFormatting(h)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {block.rows.map((row, rIdx) => (
                    <tr key={rIdx} className="hover:bg-slate-50/70">
                      {row.map((cell, cIdx) => {
                        const { cleanText, refs } = extractRefsAndCleanText(cell);
                        return (
                          <td key={cIdx} className="px-3 py-2 align-top text-slate-600">
                            <div>{renderInlineFormatting(cleanText)}</div>
                            <ReferenceRow
                              refs={refs}
                              verifiedSet={verifiedSet}
                              onCitationClick={onCitationClick}
                            />
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }

        if (block.type === "blockquote") {
          const { cleanText, refs } = extractRefsAndCleanText(block.text);
          return (
            <blockquote
              key={bIdx}
              className="pl-3.5 py-1 border-l-2 border-blue-400 bg-blue-50/40 rounded-r-lg text-slate-600"
            >
              <p>{renderInlineFormatting(cleanText)}</p>
              <ReferenceRow refs={refs} verifiedSet={verifiedSet} onCitationClick={onCitationClick} />
            </blockquote>
          );
        }

        if (block.type === "list") {
          const ListTag = block.ordered ? "ol" : "ul";
          return (
            <ListTag key={bIdx} className="space-y-2.5">
              {block.items.map((item, idx) => {
                const { cleanText, refs } = extractRefsAndCleanText(item.text);
                return (
                  <li
                    key={idx}
                    className={`flex gap-2.5 ${item.indent > 0 ? "ml-5" : ""}`}
                  >
                    {block.ordered ? (
                      <span className="mt-0.5 text-[11px] font-semibold text-blue-600 bg-blue-50 border border-blue-200/70 rounded-full w-5 h-5 flex items-center justify-center shrink-0">
                        {idx + 1}
                      </span>
                    ) : (
                      <span className="mt-2 w-1.5 h-1.5 rounded-full bg-blue-500/70 shrink-0" />
                    )}
                    <div className="min-w-0 flex-1">
                      <div>{renderInlineFormatting(cleanText)}</div>
                      <ReferenceRow
                        refs={refs}
                        verifiedSet={verifiedSet}
                        onCitationClick={onCitationClick}
                      />
                    </div>
                  </li>
                );
              })}
            </ListTag>
          );
        }

        const { cleanText, refs } = extractRefsAndCleanText(block.text);
        if (!cleanText && refs.length === 0) return null;

        return (
          <div key={bIdx} className="space-y-1">
            {cleanText && <p>{renderInlineFormatting(cleanText)}</p>}
            <ReferenceRow
              refs={refs}
              verifiedSet={verifiedSet}
              onCitationClick={onCitationClick}
            />
          </div>
        );
      })}

      {(confidence || model) && (
        <div className="pt-2.5 border-t border-slate-200/80 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {confidence && (
              <span
                className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${
                  confidence === "supported"
                    ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                    : confidence === "partial"
                    ? "bg-amber-50 text-amber-700 border border-amber-200"
                    : "bg-slate-100 text-slate-500 border border-slate-200"
                }`}
              >
                {confidence.replace("_", " ")}
              </span>
            )}
          </div>
          {model && (
            <span className="text-[10px] font-mono text-slate-400">{model}</span>
          )}
        </div>
      )}
    </div>
  );
}
