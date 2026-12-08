import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Citation } from "../types/api";

interface CitationMarkdownProps {
  content: string;
  citations: Citation[];
  onCitationClick: (citation: Citation) => void;
}

export function CitationMarkdown({
  content,
  citations,
  onCitationClick,
}: CitationMarkdownProps) {
  // Convert inline [N] markers into clickable markdown links so citations stay inline inside prose & tables
  const transformed = content.replace(/\[(\d+)\](?!\()/g, (_m, num) => `[${num}](#cit-${num})`);

  return (
    <div className="prose prose-sm dark:prose-invert max-w-none prose-table:border-collapse prose-th:border prose-th:border-slate-300/70 dark:prose-th:border-white/15 prose-th:px-3 prose-th:py-1.5 prose-td:border prose-td:border-slate-200/70 dark:prose-td:border-white/10 prose-td:px-3 prose-td:py-1.5">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => {
            if (href && href.startsWith("#cit-")) {
              const idx = Number(href.replace("#cit-", ""));
              const match = citations.find((c) => c.citation_index === idx);
              if (match) {
                return (
                  <button
                    type="button"
                    onClick={() => onCitationClick(match)}
                    title={`${match.original_filename} (Page ${match.page_number})`}
                    className="mx-0.5 inline-flex items-center rounded-full border border-cyan-500/45 bg-cyan-500/15 px-2 py-0.5 text-[11px] font-semibold text-cyan-800 dark:text-cyan-200 hover:bg-cyan-500/25 cursor-pointer align-baseline transition-colors"
                  >
                    [{idx}]
                  </button>
                );
              }
              return <span className="text-xs font-semibold text-slate-400">[{idx}]</span>;
            }
            return (
              <a href={href} target="_blank" rel="noreferrer" className="text-cyan-600 dark:text-cyan-300 underline">
                {children}
              </a>
            );
          },
        }}
      >
        {transformed}
      </ReactMarkdown>
    </div>
  );
}
