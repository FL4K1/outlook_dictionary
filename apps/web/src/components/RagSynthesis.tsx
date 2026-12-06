"use client";

import React from "react";

interface RagCitation {
  id: number;
  title: string;
  sender?: string;
  snippet?: string;
}

interface RagSynthesisProps {
  synthesisText: string;
  citations?: RagCitation[];
  onCitationClick?: (citationId: number) => void;
}

/**
 * Safely renders NLP RAG synthesis text without using dangerouslySetInnerHTML.
 * Parses citation markers like [1], [2] into interactive badge components while
 * neutralizing arbitrary HTML payloads.
 */
export const RagSynthesis: React.FC<RagSynthesisProps> = ({
  synthesisText,
  citations = [],
  onCitationClick,
}) => {
  if (!synthesisText) return null;

  // Split by citation references like [1], [2]
  const citationRegex = /\[(\d+)\]/g;

  // Render paragraphs securely
  const paragraphs = synthesisText.split("\n\n").filter(Boolean);

  const renderSegmentWithCitations = (text: string) => {
    const elements: React.ReactNode[] = [];
    let lastIndex = 0;
    let match: RegExpExecArray | null;

    // Reset regex index
    citationRegex.lastIndex = 0;

    while ((match = citationRegex.exec(text)) !== null) {
      const matchIndex = match.index;
      if (matchIndex > lastIndex) {
        elements.push(text.slice(lastIndex, matchIndex));
      }

      const citationNum = parseInt(match[1], 10);
      const citationData = citations.find((c) => c.id === citationNum);

      elements.push(
        <button
          key={`cite-${matchIndex}-${citationNum}`}
          type="button"
          onClick={() => onCitationClick && onCitationClick(citationNum)}
          title={citationData ? `${citationData.title} (${citationData.sender || "Unknown"})` : `Citation ${citationNum}`}
          style={{
            display: "inline-flex",
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: "#e0e7ff",
            color: "#3730a3",
            fontSize: "0.75rem",
            fontWeight: 600,
            borderRadius: "0.25rem",
            padding: "0.1rem 0.35rem",
            margin: "0 0.15rem",
            border: "1px solid #c7d2fe",
            cursor: "pointer",
            verticalAlign: "super",
            lineHeight: 1,
          }}
        >
          {citationNum}
        </button>
      );

      lastIndex = citationRegex.lastIndex;
    }

    if (lastIndex < text.length) {
      elements.push(text.slice(lastIndex));
    }

    return elements;
  };

  return (
    <div
      style={{
        backgroundColor: "#ffffff",
        border: "1px solid #e5e7eb",
        borderRadius: "0.5rem",
        padding: "1.25rem",
        boxShadow: "0 1px 3px 0 rgba(0, 0, 0, 0.05)",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem" }}>
        <svg
          style={{ width: "1.25rem", height: "1.25rem", color: "#6366f1" }}
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth={2}
            d="M13 10V3L4 14h7v7l9-11h-7z"
          />
        </svg>
        <h3 style={{ fontSize: "1rem", fontWeight: 600, color: "#111827" }}>
          AI Synthesis &amp; Intelligence
        </h3>
      </div>

      <div style={{ fontSize: "0.9375rem", lineHeight: 1.6, color: "#374151" }}>
        {paragraphs.map((p, idx) => (
          <p key={idx} style={{ marginBottom: idx < paragraphs.length - 1 ? "0.75rem" : 0 }}>
            {renderSegmentWithCitations(p)}
          </p>
        ))}
      </div>

      {citations.length > 0 && (
        <div
          style={{
            marginTop: "1.25rem",
            paddingTop: "0.75rem",
            borderTop: "1px solid #f3f4f6",
          }}
        >
          <h4 style={{ fontSize: "0.75rem", fontWeight: 700, color: "#6b7280", textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: "0.5rem" }}>
            Sources &amp; Citations
          </h4>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.375rem" }}>
            {citations.map((cite) => (
              <div
                key={cite.id}
                style={{
                  fontSize: "0.8125rem",
                  color: "#4b5563",
                  display: "flex",
                  alignItems: "baseline",
                  gap: "0.5rem",
                }}
              >
                <span
                  style={{
                    backgroundColor: "#e0e7ff",
                    color: "#3730a3",
                    fontSize: "0.7rem",
                    fontWeight: 600,
                    borderRadius: "0.2rem",
                    padding: "0.05rem 0.3rem",
                  }}
                >
                  [{cite.id}]
                </span>
                <span style={{ fontWeight: 500, color: "#1f2937" }}>{cite.title}</span>
                {cite.sender && <span style={{ color: "#9ca3af" }}>&mdash; {cite.sender}</span>}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
