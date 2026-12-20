import type { ReactNode } from "react";
import { getShortDocLabel } from "@/lib/documents";

interface AnswerMarkdownProps {
  answer: string;
  onCitationClick: (source: string, page: number) => void;
}

const INLINE_TOKEN_REGEX =
  /(\*\*[^*\n]+?\*\*|\*[^*\n]+?\*|\[[^\[\]\n]+?\.pdf,\s*p\.?\s*\d+\])/g;
const CITATION_CAPTURE_REGEX = /^\[([^,\[\]\n]+?\.pdf),\s*p\.?\s*(\d+)\]$/i;

function renderCitationOrText(
  segment: string,
  prefix: string,
  onCitationClick: (source: string, page: number) => void
): ReactNode[] {
  return segment
    .split(/(\[[^\[\]\n]+?\.pdf,\s*p\.?\s*\d+\])/g)
    .map((sub, i) => {
      const match = sub.match(CITATION_CAPTURE_REGEX);
      if (match) {
        const source = match[1].trim();
        const page = Number.parseInt(match[2], 10);
        const label = getShortDocLabel(source);
        return (
          <button
            key={`${prefix}-cit-${i}`}
            type="button"
            onClick={() => onCitationClick(source, page)}
            title={`Jump to ${source}, page ${page}`}
            className="mx-1 inline-flex items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 align-baseline font-mono text-[11px] font-medium text-[#2563EB] transition hover:border-blue-300 hover:bg-blue-100"
          >
            <span>p.{page}</span>
            <span className="text-blue-300">&middot;</span>
            <span className="font-sans font-medium">{label}</span>
          </button>
        );
      }
      return <span key={`${prefix}-txt-${i}`}>{sub}</span>;
    });
}

function renderInline(
  text: string,
  prefix: string,
  onCitationClick: (source: string, page: number) => void
): ReactNode[] {
  return text.split(INLINE_TOKEN_REGEX).map((part, idx) => {
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={`${prefix}-b-${idx}`} className="font-semibold text-[#0F172A]">
          {renderCitationOrText(part.slice(2, -2), `${prefix}-b-${idx}`, onCitationClick)}
        </strong>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return (
        <em key={`${prefix}-i-${idx}`} className="italic text-[#334155]">
          {renderCitationOrText(part.slice(1, -1), `${prefix}-i-${idx}`, onCitationClick)}
        </em>
      );
    }
    if (CITATION_CAPTURE_REGEX.test(part)) {
      return renderCitationOrText(part, `${prefix}-c-${idx}`, onCitationClick);
    }
    return <span key={`${prefix}-t-${idx}`}>{part}</span>;
  });
}

export function AnswerMarkdown({ answer, onCitationClick }: AnswerMarkdownProps) {
  const lines = answer.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let paragraphLines: string[] = [];
  let bulletItems: string[] = [];
  let orderedItems: string[] = [];

  const flushParagraph = () => {
    if (paragraphLines.length === 0) return;
    const key = `p-${blocks.length}`;
    blocks.push(
      <p key={key} className="text-[15px] leading-relaxed text-[#334155]">
        {renderInline(paragraphLines.join(" "), key, onCitationClick)}
      </p>
    );
    paragraphLines = [];
  };

  const flushBullets = () => {
    if (bulletItems.length === 0) return;
    const key = `ul-${blocks.length}`;
    blocks.push(
      <ul key={key} className="list-disc space-y-2 pl-5 text-[15px] text-[#334155]">
        {bulletItems.map((item, idx) => (
          <li key={`${key}-li-${idx}`} className="leading-relaxed">
            {renderInline(item, `${key}-li-${idx}`, onCitationClick)}
          </li>
        ))}
      </ul>
    );
    bulletItems = [];
  };

  const flushOrdered = () => {
    if (orderedItems.length === 0) return;
    const key = `ol-${blocks.length}`;
    blocks.push(
      <ol key={key} className="list-decimal space-y-2 pl-5 text-[15px] text-[#334155]">
        {orderedItems.map((item, idx) => (
          <li key={`${key}-li-${idx}`} className="leading-relaxed">
            {renderInline(item, `${key}-li-${idx}`, onCitationClick)}
          </li>
        ))}
      </ol>
    );
    orderedItems = [];
  };

  for (const rawLine of lines) {
    const bulletMatch = rawLine.match(/^\s*[-*•]\s+(.*)$/);
    const orderedMatch = rawLine.match(/^\s*\d+\.\s+(.*)$/);

    if (bulletMatch) {
      flushParagraph();
      flushOrdered();
      bulletItems.push(bulletMatch[1]);
    } else if (orderedMatch) {
      flushParagraph();
      flushBullets();
      orderedItems.push(orderedMatch[1]);
    } else if (!rawLine.trim()) {
      flushParagraph();
      flushBullets();
      flushOrdered();
    } else {
      flushBullets();
      flushOrdered();
      paragraphLines.push(rawLine.trim());
    }
  }

  flushParagraph();
  flushBullets();
  flushOrdered();

  return <div className="space-y-3">{blocks}</div>;
}
