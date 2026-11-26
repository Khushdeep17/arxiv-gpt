import React from "react";
import { Compass } from "lucide-react";

const METRIC_PATTERN_SOURCE =
  "(?:\\b(?:F1|EM|ACC|BLEU|ROUGE|AUC|MRR@\\d+|MAP@\\d+|Hit@\\d+)\\s*(?:of|=|:)?\\s*\\d+(?:\\.\\d+)?\\b|\\+?-?\\d+(?:\\.\\d+)?%|\\+?-?\\d+(?:\\.\\d+)?[xX]\\b|\\+?-?\\d+(?:\\.\\d+)?\\s?(?:points?|pts|ms|GB|MB|tokens?\\/s|BLEU|ROUGE|F1|AUC)\\b)";
const METRIC_SPLIT_REGEX = new RegExp(`(${METRIC_PATTERN_SOURCE})`, "g");
const METRIC_MATCH_REGEX = new RegExp(`^${METRIC_PATTERN_SOURCE}$`);

export function buildBibtex(paper) {
  const authorsList = Array.isArray(paper.authors)
    ? paper.authors
    : paper.authors
    ? [paper.authors]
    : ["Unknown"];
  const firstAuthorLast =
    authorsList[0]
      .trim()
      .split(/\s+/)
      .pop()
      .replace(/[^a-zA-Z0-9]/g, "") || "author";
  const yearMatch = String(paper.published || "").match(/\d{4}/);
  const year = yearMatch ? yearMatch[0] : new Date().getFullYear();
  const firstWord =
    String(paper.title || "paper")
      .toLowerCase()
      .split(/\s+/)
      .find((w) => w.replace(/[^a-z0-9]/g, "").length > 3)
      ?.replace(/[^a-z0-9]/g, "") || "paper";
  const citeKey = `${firstAuthorLast.toLowerCase()}${year}${firstWord}`;
  const arxivMatch = String(paper.url || "").match(/(\d{4}\.\d{4,5}(?:v\d+)?)/);
  const journal = arxivMatch
    ? `arXiv preprint arXiv:${arxivMatch[1]}`
    : "arXiv preprint";
  const cleanTitle = String(paper.title || "").replace(/\s+/g, " ").trim();
  const cleanAuthors = authorsList.join(" and ");

  return `@article{${citeKey},\n  title={${cleanTitle}},\n  author={${cleanAuthors}},\n  journal={${journal}},\n  year={${year}}${
    paper.url ? `,\n  url={${paper.url}}` : ""
  }\n}`;
}

export function renderHighlightedMetricText(text) {
  const parts = String(text || "").split(METRIC_SPLIT_REGEX);
  return parts.map((part, idx) =>
    part && METRIC_MATCH_REGEX.test(part) ? (
      <span
        key={idx}
        className="font-semibold text-emerald-200 bg-emerald-500/15 px-1 py-0.5 rounded"
      >
        {part}
      </span>
    ) : (
      <React.Fragment key={idx}>{part}</React.Fragment>
    )
  );
}

export function renderRichInline(text, highlightMetrics = false) {
  const segments = String(text || "").split(/(\*\*[^*]+\*\*)/g);
  return segments.map((seg, idx) => {
    if (seg.startsWith("**") && seg.endsWith("**") && seg.length > 4) {
      const inner = seg.slice(2, -2);
      return (
        <strong key={idx} className="text-dark-primary font-semibold">
          {inner}
        </strong>
      );
    }
    return (
      <React.Fragment key={idx}>
        {highlightMetrics ? renderHighlightedMetricText(seg) : seg}
      </React.Fragment>
    );
  });
}

export function renderLeadInAndMetrics(text, highlightMetrics = false) {
  const raw = String(text || "").trim();

  const mdLeadMatch = raw.match(/^\*\*([^*:\n]{2,64}):?\*\*\s*:?\s*([\s\S]+)$/);
  if (mdLeadMatch) {
    const [, label, rest] = mdLeadMatch;
    const cleanLabel = label.replace(/:+$/, "").trim();
    return (
      <>
        <strong className="text-dark-primary font-semibold">{cleanLabel}:</strong>{" "}
        {renderRichInline(rest, highlightMetrics)}
      </>
    );
  }

  const plainLeadMatch = raw.match(/^([^:*\n]{2,60}):\s+([\s\S]+)$/);
  if (plainLeadMatch) {
    const [, label, rest] = plainLeadMatch;
    return (
      <>
        <strong className="text-dark-primary font-semibold">{label}:</strong>{" "}
        {renderRichInline(rest, highlightMetrics)}
      </>
    );
  }

  return renderRichInline(raw, highlightMetrics);
}

export function renderWhyItMattersCard(text) {
  const raw = String(text || "").trim();
  const caveatMatch = raw.match(
    /^(.*?)\s*(?:\*\*Limitations?\s*(?:&|and)?\s*Caveats?:?\*\*:?|\bLimitations?\s*(?:&|and)?\s*Caveats?:)\s*([\s\S]+)$/i
  );
  const mainText = caveatMatch ? caveatMatch[1].trim() : raw;
  const caveatsText = caveatMatch ? caveatMatch[2].trim() : "";

  return (
    <div className="p-4 rounded-xl bg-amber-950/20 border border-amber-500/30 space-y-3">
      <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-amber-300">
        <Compass className="w-3.5 h-3.5 text-amber-400 shrink-0" />
        <span>Why It Matters</span>
      </div>
      {mainText && (
        <p className="text-sm text-amber-100/95 leading-relaxed break-words max-w-[75ch]">
          {renderRichInline(mainText, false)}
        </p>
      )}
      {caveatsText && (
        <div className="pt-2.5 border-t border-amber-500/20">
          <p className="text-sm text-amber-100/90 leading-relaxed break-words max-w-[75ch]">
            <strong className="font-semibold text-amber-300">Limitations &amp; Caveats:</strong>{" "}
            {renderRichInline(caveatsText, false)}
          </p>
        </div>
      )}
    </div>
  );
}

export function renderInsightCard({
  title,
  items,
  icon: Icon,
  containerClass,
  headerClass,
  iconClass,
  dotClass,
  highlightMetrics = false,
}) {
  if (!items || !items.length) return null;

  return (
    <div className={`p-4 rounded-xl border ${containerClass}`}>
      <div className={`flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider mb-2.5 ${headerClass}`}>
        <Icon className={`w-3.5 h-3.5 shrink-0 ${iconClass}`} />
        <span>{title}</span>
      </div>
      <ul className="space-y-2.5 text-slate-200 text-sm">
        {items.map((item, idx) => (
          <li key={idx} className="flex items-start gap-2.5 leading-relaxed break-words">
            <span className={`w-1.5 h-1.5 rounded-full shrink-0 mt-2 ${dotClass}`} />
            <span>{renderLeadInAndMetrics(item, highlightMetrics)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
