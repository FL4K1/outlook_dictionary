"use client";

import React from "react";

export interface MailAccountData {
  id: string;
  email_address: string;
  provider_type: string;
  status: string;
  connected_at: string;
  last_sync_at: string | null;
  sync_error: string | null;
  discovery_completed_at: string | null;
  discovery_attempt_count?: number;
  folders_count?: number;
}

interface DiscoveryStatusBadgeProps {
  account: MailAccountData;
  currentTime?: number;
}

const emptySubscribe = () => () => {};

export const DiscoveryStatusBadge: React.FC<DiscoveryStatusBadgeProps> = ({ account, currentTime }) => {
  const systemNow = React.useSyncExternalStore(
    emptySubscribe,
    () => Date.now(),
    () => null
  );

  const now = currentTime ?? systemNow;

  // 1. Reauthorization Required when status is disconnected
  if (account.status === "disconnected") {
    return (
      <span
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: "0.375rem",
          padding: "0.25rem 0.625rem",
          borderRadius: "9999px",
          fontSize: "0.75rem",
          fontWeight: 600,
          backgroundColor: "#fee2e2",
          color: "#991b1b",
          border: "1px solid #f87171",
        }}
      >
        <span style={{ width: "6px", height: "6px", borderRadius: "50%", backgroundColor: "#dc2626" }} />
        Reauthorization Required
      </span>
    );
  }

  // 2. Discovery Pending vs Excessive Delay
  if (account.discovery_completed_at === null && !account.sync_error) {
    const connectedTime = new Date(account.connected_at).getTime();
    const isExcessiveDelay =
      now !== null &&
      account.last_sync_at === null &&
      !isNaN(connectedTime) &&
      now - connectedTime > 2 * 3600 * 1000;

    if (isExcessiveDelay) {
      return (
        <span
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: "0.375rem",
            padding: "0.25rem 0.625rem",
            borderRadius: "9999px",
            fontSize: "0.75rem",
            fontWeight: 600,
            backgroundColor: "#fef3c7",
            color: "#92400e",
            border: "1px solid #fcd34d",
          }}
        >
          <span style={{ width: "6px", height: "6px", borderRadius: "50%", backgroundColor: "#d97706" }} />
          Excessive Delay (Discovery Pending &gt;2h)
        </span>
      );
    }

    return (
      <span
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: "0.375rem",
          padding: "0.25rem 0.625rem",
          borderRadius: "9999px",
          fontSize: "0.75rem",
          fontWeight: 600,
          backgroundColor: "#eff6ff",
          color: "#1e40af",
          border: "1px solid #93c5fd",
        }}
      >
        <span
          style={{
            width: "8px",
            height: "8px",
            border: "2px solid #2563eb",
            borderTopColor: "transparent",
            borderRadius: "50%",
            display: "inline-block",
            animation: "spin 1s linear infinite",
          }}
        />
        Discovery Pending
      </span>
    );
  }

  // 3. Sync error state
  if (account.sync_error) {
    return (
      <span
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: "0.375rem",
          padding: "0.25rem 0.625rem",
          borderRadius: "9999px",
          fontSize: "0.75rem",
          fontWeight: 600,
          backgroundColor: "#fef2f2",
          color: "#b91c1c",
          border: "1px solid #fca5a5",
        }}
      >
        <span style={{ width: "6px", height: "6px", borderRadius: "50%", backgroundColor: "#ef4444" }} />
        Error: {account.sync_error}
      </span>
    );
  }

  // 4. Discovery Completed with 0 folders (Explicit PR-3.5 specification: "No folders discovered", NOT "Inbox Empty")
  if (account.discovery_completed_at !== null && account.folders_count === 0) {
    return (
      <span
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: "0.375rem",
          padding: "0.25rem 0.625rem",
          borderRadius: "9999px",
          fontSize: "0.75rem",
          fontWeight: 600,
          backgroundColor: "#f3f4f6",
          color: "#374151",
          border: "1px solid #d1d5db",
        }}
      >
        <span style={{ width: "6px", height: "6px", borderRadius: "50%", backgroundColor: "#9ca3af" }} />
        No folders discovered
      </span>
    );
  }

  // 5. Discovery Completed with folders
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: "0.375rem",
        padding: "0.25rem 0.625rem",
        borderRadius: "9999px",
        fontSize: "0.75rem",
        fontWeight: 600,
        backgroundColor: "#ecfdf5",
        color: "#065f46",
        border: "1px solid #6ee7b7",
      }}
    >
      <span style={{ width: "6px", height: "6px", borderRadius: "50%", backgroundColor: "#10b981" }} />
      Discovery Complete{account.folders_count !== undefined && ` (${account.folders_count} folders)`}
    </span>
  );
};
