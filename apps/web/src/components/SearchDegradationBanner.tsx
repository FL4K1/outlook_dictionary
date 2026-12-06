"use client";

import React from "react";

interface SearchDegradationBannerProps {
  isVisible: boolean;
  onDismiss?: () => void;
}

export const SearchDegradationBanner: React.FC<SearchDegradationBannerProps> = ({
  isVisible,
  onDismiss,
}) => {
  if (!isVisible) return null;

  return (
    <div
      role="alert"
      style={{
        backgroundColor: "#fffbeb",
        border: "1px solid #fef3c7",
        borderLeft: "4px solid #f59e0b",
        padding: "1rem",
        borderRadius: "0.375rem",
        margin: "1rem 0",
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
        boxShadow: "0 1px 2px 0 rgba(0, 0, 0, 0.05)",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
        <svg
          style={{ width: "1.25rem", height: "1.25rem", color: "#d97706", flexShrink: 0 }}
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth={2}
            d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
          />
        </svg>
        <div>
          <h4 style={{ fontSize: "0.875rem", fontWeight: 600, color: "#92400e" }}>
            Search unavailable — system degradation
          </h4>
          <p style={{ fontSize: "0.8125rem", color: "#b45309", marginTop: "0.125rem" }}>
            The search cluster is currently experiencing degradation (HTTP 503). Search results have been cleared to prevent displaying stale or inconsistent information.
          </p>
        </div>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          style={{
            color: "#92400e",
            background: "none",
            border: "none",
            cursor: "pointer",
            fontSize: "1.25rem",
            lineHeight: 1,
            padding: "0.25rem 0.5rem",
          }}
          aria-label="Dismiss warning"
        >
          &times;
        </button>
      )}
    </div>
  );
};
