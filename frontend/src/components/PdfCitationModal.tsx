import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileText, X, ZoomIn, ZoomOut } from "lucide-react";
import * as pdfjsLib from "pdfjs-dist";
import { api } from "../services/apiClient";
import { Button } from "./ui/Button";

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url
).toString();

interface PdfCitationModalProps {
  documentId: string;
  documentTitle: string;
  initialPage: number;
  highlightText?: string;
  onClose: () => void;
}

export function PdfCitationModal({
  documentId,
  documentTitle,
  initialPage,
  highlightText,
  onClose,
}: PdfCitationModalProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [pdfDoc, setPdfDoc] = useState<pdfjsLib.PDFDocumentProxy | null>(null);
  const [pageNumber, setPageNumber] = useState(Math.max(1, initialPage));
  const [numPages, setNumPages] = useState(1);
  const [scale, setScale] = useState(1.2);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [highlightBoxes, setHighlightBoxes] = useState<
    Array<{ left: number; top: number; width: number; height: number }>
  >([]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    api
      .fetchDocumentBytes(documentId)
      .then((buffer) => pdfjsLib.getDocument({ data: new Uint8Array(buffer) }).promise)
      .then((doc) => {
        if (cancelled) return;
        setPdfDoc(doc);
        setNumPages(doc.numPages);
        setPageNumber(Math.min(Math.max(1, initialPage), doc.numPages));
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load PDF");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [documentId, initialPage]);

  useEffect(() => {
    if (!pdfDoc || !canvasRef.current) return;
    let cancelled = false;

    pdfDoc.getPage(pageNumber).then(async (page) => {
      if (cancelled || !canvasRef.current) return;
      const viewport = page.getViewport({ scale });
      const canvas = canvasRef.current;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      canvas.width = viewport.width;
      canvas.height = viewport.height;

      await page.render({ canvasContext: ctx, viewport }).promise;

      // Compute highlight overlay boxes for text items matching cited snippet
      if (highlightText && !cancelled) {
        const needleWords = highlightText
          .toLowerCase()
          .split(/\s+/)
          .filter((w) => w.length >= 4)
          .slice(0, 8);
        const textContent = await page.getTextContent();
        const boxes: Array<{ left: number; top: number; width: number; height: number }> = [];

        for (const item of textContent.items) {
          if (!("str" in item) || !item.str.trim()) continue;
          const itemLower = item.str.toLowerCase();
          if (needleWords.some((w) => itemLower.includes(w))) {
            const tx = pdfjsLib.Util.transform(viewport.transform, item.transform);
            const fontHeight = Math.hypot(tx[2], tx[3]) || 12;
            const width = item.width * scale;
            boxes.push({
              left: tx[4],
              top: tx[5] - fontHeight,
              width: Math.max(width, 16),
              height: fontHeight * 1.2,
            });
          }
        }
        setHighlightBoxes(boxes);
      } else {
        setHighlightBoxes([]);
      }
    });

    return () => {
      cancelled = true;
    };
  }, [pdfDoc, pageNumber, scale, highlightText]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 backdrop-blur-md p-4">
      <div className="glass-surface-strong flex h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-3xl">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/70 dark:border-white/10 px-5 py-3.5">
          <div className="flex items-center gap-2.5 min-w-0">
            <FileText className="h-4 w-4 text-cyan-500 shrink-0" />
            <h3 className="truncate text-sm font-semibold">{documentTitle}</h3>
            <span className="rounded-full border border-cyan-500/35 bg-cyan-500/15 px-2.5 py-0.5 text-xs font-medium text-cyan-800 dark:text-cyan-200">
              Page {pageNumber} / {numPages}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={pageNumber <= 1}
              onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={pageNumber >= numPages}
              onClick={() => setPageNumber((p) => Math.min(numPages, p + 1))}
            >
              <ChevronRight className="h-4 w-4" />
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setScale((s) => Math.max(0.7, Number((s - 0.15).toFixed(2))))}
            >
              <ZoomOut className="h-4 w-4" />
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setScale((s) => Math.min(2.2, Number((s + 0.15).toFixed(2))))}
            >
              <ZoomIn className="h-4 w-4" />
            </Button>
            <button
              onClick={onClose}
              aria-label="Close PDF viewer"
              className="rounded-xl p-1.5 text-slate-500 hover:bg-white/60 dark:hover:bg-white/10 cursor-pointer transition-colors"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {highlightText && (
          <div className="border-b border-amber-400/30 bg-amber-500/10 backdrop-blur-sm px-5 py-2.5 text-xs text-amber-900 dark:text-amber-200">
            <span className="font-semibold">Cited passage: </span>"{highlightText}"
          </div>
        )}

        <div className="flex-1 overflow-auto bg-slate-900/10 dark:bg-slate-950/60 p-6 flex justify-center">
          {loading && <p className="text-sm text-slate-500 dark:text-slate-300">Loading PDF page...</p>}
          {error && <p className="text-sm text-rose-500">{error}</p>}
          {!loading && !error && (
            <div className="relative inline-block shadow-2xl rounded-lg overflow-hidden bg-white">
              <canvas ref={canvasRef} />
              {highlightBoxes.map((b, i) => (
                <div
                  key={i}
                  style={{
                    left: `${b.left}px`,
                    top: `${b.top}px`,
                    width: `${b.width}px`,
                    height: `${b.height}px`,
                  }}
                  className="pointer-events-none absolute bg-amber-300/40 ring-1 ring-amber-400/60 rounded-xs"
                />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
