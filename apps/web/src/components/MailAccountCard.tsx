"use client";

import React, { useState } from "react";
import { DiscoveryStatusBadge, MailAccountData } from "./DiscoveryStatusBadge";
import { apiClient } from "../lib/api-client";

interface MailAccountCardProps {
  account: MailAccountData;
  onSyncTriggered?: (accountId: string) => void;
}

export const MailAccountCard: React.FC<MailAccountCardProps> = ({ account, onSyncTriggered }) => {
  const [isSyncing, setIsSyncing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const isDiscoveryPending = account.discovery_completed_at === null;
  const isDisconnected = account.status === "disconnected";

  const handleManualSync = async () => {
    if (isDiscoveryPending) return;

    try {
      setIsSyncing(true);
      setActionError(null);
      await apiClient(`/mail/accounts/${account.id}/sync`, {
        method: "POST",
      });
      if (onSyncTriggered) {
        onSyncTriggered(account.id);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Manual sync request failed";
      setActionError(msg);
    } finally {
      setIsSyncing(false);
    }
  };

  const handleReconnect = () => {
    // Initiate Entra authorization flow
    const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
    window.location.href = `${apiUrl}/auth/entra`;
  };

  return (
    <div
      style={{
        backgroundColor: "#ffffff",
        border: "1px solid #e5e7eb",
        borderRadius: "0.5rem",
        padding: "1.25rem",
        boxShadow: "0 1px 3px 0 rgba(0, 0, 0, 0.05)",
        display: "flex",
        flexDirection: "column",
        gap: "1rem",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <h3 style={{ fontSize: "1.125rem", fontWeight: 600, color: "#111827" }}>
            {account.email_address}
          </h3>
          <p style={{ fontSize: "0.875rem", color: "#6b7280" }}>
            Provider: <span style={{ textTransform: "capitalize" }}>{account.provider_type}</span>
          </p>
        </div>
        <DiscoveryStatusBadge account={account} />
      </div>

      <div
        style={{
          fontSize: "0.8125rem",
          color: "#4b5563",
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
          gap: "0.5rem",
          backgroundColor: "#f9fafb",
          padding: "0.75rem",
          borderRadius: "0.375rem",
        }}
      >
        <div>
          <span style={{ color: "#9ca3af" }}>Connected: </span>
          {new Date(account.connected_at).toLocaleString()}
        </div>
        <div>
          <span style={{ color: "#9ca3af" }}>Last Sync: </span>
          {account.last_sync_at ? new Date(account.last_sync_at).toLocaleString() : "Never"}
        </div>
        <div>
          <span style={{ color: "#9ca3af" }}>Discovery Finished: </span>
          {account.discovery_completed_at
            ? new Date(account.discovery_completed_at).toLocaleString()
            : "In progress"}
        </div>
      </div>

      {actionError && (
        <div
          style={{
            padding: "0.5rem 0.75rem",
            backgroundColor: "#fef2f2",
            border: "1px solid #fecaca",
            borderRadius: "0.375rem",
            color: "#991b1b",
            fontSize: "0.8125rem",
          }}
        >
          {actionError}
        </div>
      )}

      <div style={{ display: "flex", gap: "0.75rem", marginTop: "0.25rem", alignItems: "center" }}>
        {isDisconnected ? (
          <button
            type="button"
            onClick={handleReconnect}
            style={{
              padding: "0.5rem 1rem",
              borderRadius: "0.375rem",
              fontSize: "0.875rem",
              fontWeight: 500,
              backgroundColor: "#dc2626",
              color: "#ffffff",
              border: "none",
              cursor: "pointer",
            }}
          >
            Reconnect Account
          </button>
        ) : (
          <div style={{ display: "inline-flex", flexDirection: "column", gap: "0.25rem" }}>
            <button
              type="button"
              disabled={isDiscoveryPending || isSyncing}
              onClick={handleManualSync}
              title={
                isDiscoveryPending
                  ? "Manual sync is disabled until initial discovery completes."
                  : "Trigger immediate sync"
              }
              style={{
                padding: "0.5rem 1rem",
                borderRadius: "0.375rem",
                fontSize: "0.875rem",
                fontWeight: 500,
                backgroundColor: isDiscoveryPending ? "#e5e7eb" : "#2563eb",
                color: isDiscoveryPending ? "#9ca3af" : "#ffffff",
                border: "none",
                cursor: isDiscoveryPending ? "not-allowed" : "pointer",
                transition: "background-color 0.15s ease",
              }}
            >
              {isSyncing ? "Triggering Sync..." : "Manual Sync"}
            </button>
            {isDiscoveryPending && (
              <span style={{ fontSize: "0.75rem", color: "#6b7280" }}>
                Manual sync disabled until discovery completes
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
