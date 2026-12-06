"use client";

import React, { useEffect, useState, useCallback } from "react";
import Link from "next/link";
import { apiClient, refreshAccessToken, setAccessToken, ApiError } from "../lib/api-client";
import { MailAccountCard } from "../components/MailAccountCard";
import { MailAccountData } from "../components/DiscoveryStatusBadge";
import { SearchDegradationBanner } from "../components/SearchDegradationBanner";
type SearchHit = {
  id: string;
  subject: string | null;
  body_preview: string | null;
  sender?: { name?: string | null; email?: string | null } | null;
  sender_email?: string | null;
  received_date_time?: string | null;
  is_read?: boolean;
  has_attachments?: boolean;
};

export default function Home() {
  const [isAuthenticated, setIsAuthenticated] = useState<boolean | null>(null);
  const [accounts, setAccounts] = useState<MailAccountData[]>([]);
  const [loadingAccounts, setLoadingAccounts] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchDegraded, setSearchDegraded] = useState(false);
  const [results, setResults] = useState<SearchHit[] | null>(null);
  const [searchFailed, setSearchFailed] = useState(false);
  const [isSearching, setIsSearching] = useState(false);

  const loadAccounts = useCallback(async () => {
    try {
      setLoadingAccounts(true);
      const data = await apiClient<MailAccountData[]>("/mail/accounts");
      setAccounts(Array.isArray(data) ? data : []);
    } catch {
      // Non-fatal if accounts cannot be loaded initially
    } finally {
      setLoadingAccounts(false);
    }
  }, []);

  // Bootstrap authentication: transparently refresh token from HttpOnly cookie
  useEffect(() => {
    let mounted = true;
    async function initAuth() {
      const token = await refreshAccessToken();
      if (!mounted) return;
      if (token) {
        setIsAuthenticated(true);
        loadAccounts();
      } else {
        setIsAuthenticated(false);
      }
    }
    initAuth();
    return () => {
      mounted = false;
    };
  }, [loadAccounts]);

  const handleLogout = async () => {
    try {
      await apiClient("/auth/logout", {
        method: "POST",
      });
    } catch {
      // Best-effort logout
    } finally {
      setAccessToken(null);
      setIsAuthenticated(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) return;

    try {
      setIsSearching(true);
      setSearchDegraded(false);
      setSearchFailed(false);
      setResults(null);
      const response = await apiClient<{ items: SearchHit[] }>("/search/mail", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: searchQuery.trim() }),
      });
      setResults(response.items);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 503) {
        // ElasticSearch cluster degradation: clear results and display 503 banner
        setSearchDegraded(true);
      } else {
        setSearchFailed(true);
      }
    } finally {
      setIsSearching(false);
    }
  };

  if (isAuthenticated === null) {
    return (
      <main style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div style={{ textAlign: "center" }}>
          <div
            style={{
              width: "2.5rem",
              height: "2.5rem",
              border: "3px solid #2563eb",
              borderTopColor: "transparent",
              borderRadius: "50%",
              animation: "spin 1s linear infinite",
              margin: "0 auto 1rem",
            }}
          />
          <p style={{ color: "#6b7280", fontSize: "0.875rem" }}>Initializing Mail Intelligence Platform...</p>
        </div>
      </main>
    );
  }

  if (!isAuthenticated) {
    return (
      <main style={{ minHeight: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "2rem" }}>
        <div style={{ maxWidth: "28rem", width: "100%", textAlign: "center" }}>
          <h1 style={{ fontSize: "2rem", fontWeight: 700, color: "#111827", marginBottom: "0.5rem" }}>
            Mail Intelligence Platform
          </h1>
          <p style={{ color: "#4b5563", fontSize: "0.9375rem", marginBottom: "2rem" }}>
            V1 Product Experience with deterministic folder discovery &amp; resilient sync.
          </p>
          <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            <Link
              href="/auth/login"
              style={{
                display: "block",
                padding: "0.75rem 1.5rem",
                borderRadius: "0.375rem",
                backgroundColor: "#2563eb",
                color: "#ffffff",
                fontWeight: 600,
                textAlign: "center",
                textDecoration: "none",
              }}
            >
              Sign In with Microsoft 365
            </Link>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main style={{ minHeight: "100vh", backgroundColor: "#f9fafb", padding: "2rem 1rem" }}>
      <div style={{ maxWidth: "64rem", margin: "0 auto" }}>
        {/* Navigation Bar */}
        <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "2rem" }}>
          <div>
            <h1 style={{ fontSize: "1.5rem", fontWeight: 700, color: "#111827" }}>
              Mail Intelligence Platform
            </h1>
            <p style={{ fontSize: "0.875rem", color: "#6b7280" }}>
              Operations &amp; Observability V1
            </p>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            style={{
              padding: "0.5rem 1rem",
              borderRadius: "0.375rem",
              fontSize: "0.875rem",
              fontWeight: 500,
              backgroundColor: "#ffffff",
              border: "1px solid #d1d5db",
              color: "#374151",
              cursor: "pointer",
            }}
          >
            Sign Out
          </button>
        </header>

        {/* Search Degradation 503 Banner */}
        <SearchDegradationBanner
          isVisible={searchDegraded}
          onDismiss={() => setSearchDegraded(false)}
        />

        {/* Search & Synthesis Section */}
        <section style={{ backgroundColor: "#ffffff", padding: "1.5rem", borderRadius: "0.5rem", border: "1px solid #e5e7eb", marginBottom: "2rem" }}>
          <h2 style={{ fontSize: "1.125rem", fontWeight: 600, color: "#111827", marginBottom: "1rem" }}>
            Search &amp; RAG Intelligence
          </h2>
          <form onSubmit={handleSearch} style={{ display: "flex", gap: "0.75rem", marginBottom: "1rem" }}>
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search synced emails or ask a question..."
              style={{
                flex: 1,
                padding: "0.625rem 0.875rem",
                borderRadius: "0.375rem",
                border: "1px solid #d1d5db",
                fontSize: "0.875rem",
              }}
            />
            <button
              type="submit"
              disabled={isSearching}
              style={{
                padding: "0.625rem 1.25rem",
                borderRadius: "0.375rem",
                backgroundColor: "#2563eb",
                color: "#ffffff",
                fontWeight: 500,
                fontSize: "0.875rem",
                border: "none",
                cursor: isSearching ? "not-allowed" : "pointer",
              }}
            >
              {isSearching ? "Searching..." : "Search"}
            </button>
          </form>

          {searchFailed && (
            <p role="alert" style={{ color: "#b91c1c", fontSize: "0.875rem", marginTop: "0.5rem" }}>
              Search failed. Please try again.
            </p>
          )}
          {results?.length === 0 && (
            <p style={{ color: "#6b7280", fontSize: "0.875rem", marginTop: "0.5rem" }}>
              No matching messages.
            </p>
          )}
          {!!results?.length && (
            <ul style={{ listStyle: "none", display: "flex", flexDirection: "column", gap: "0.75rem", marginTop: "1rem" }}>
              {results.map((message) => {
                const senderLabel =
                  message.sender?.name || message.sender?.email || message.sender_email || "Unknown sender";
                const senderEmail = message.sender?.email || message.sender_email;
                const formattedDate = message.received_date_time
                  ? new Date(message.received_date_time).toLocaleString()
                  : null;
                return (
                  <li
                    key={message.id}
                    style={{
                      padding: "1rem",
                      borderRadius: "0.5rem",
                      border: "1px solid #e5e7eb",
                      backgroundColor: "#f9fafb",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "1rem", marginBottom: "0.25rem" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                        {message.is_read === false && (
                          <span
                            title="Unread"
                            style={{
                              width: "0.5rem",
                              height: "0.5rem",
                              borderRadius: "9999px",
                              backgroundColor: "#2563eb",
                              flexShrink: 0,
                            }}
                          />
                        )}
                        <strong style={{ fontSize: "0.9375rem", color: "#111827" }}>
                          {message.subject || "(No subject)"}
                        </strong>
                        {message.has_attachments && (
                          <span
                            style={{
                              fontSize: "0.75rem",
                              padding: "0.125rem 0.5rem",
                              borderRadius: "9999px",
                              backgroundColor: "#eff6ff",
                              color: "#1d4ed8",
                              fontWeight: 500,
                            }}
                          >
                            Attachment
                          </span>
                        )}
                      </div>
                      {formattedDate && (
                        <span style={{ fontSize: "0.75rem", color: "#6b7280", whiteSpace: "nowrap" }}>
                          {formattedDate}
                        </span>
                      )}
                    </div>
                    <p style={{ fontSize: "0.8125rem", color: "#4b5563", marginBottom: "0.375rem" }}>
                      From: {senderLabel}
                      {senderEmail && senderLabel !== senderEmail ? ` <${senderEmail}>` : ""}
                    </p>
                    {message.body_preview && (
                      <p style={{ fontSize: "0.875rem", color: "#374151", lineHeight: 1.5 }}>
                        {message.body_preview}
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Connected Mail Accounts Section */}
        <section>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
            <h2 style={{ fontSize: "1.125rem", fontWeight: 600, color: "#111827" }}>
              Connected Mail Accounts
            </h2>
            <button
              type="button"
              onClick={loadAccounts}
              disabled={loadingAccounts}
              style={{
                fontSize: "0.875rem",
                color: "#2563eb",
                background: "none",
                border: "none",
                cursor: "pointer",
              }}
            >
              {loadingAccounts ? "Refreshing..." : "Refresh Accounts"}
            </button>
          </div>

          {loadingAccounts && accounts.length === 0 ? (
            <div style={{ padding: "2rem", textAlign: "center", color: "#6b7280" }}>
              Loading connected accounts...
            </div>
          ) : accounts.length === 0 ? (
            <div
              style={{
                backgroundColor: "#ffffff",
                padding: "3rem",
                borderRadius: "0.5rem",
                border: "1px dashed #d1d5db",
                textAlign: "center",
              }}
            >
              <p style={{ color: "#6b7280", fontSize: "0.9375rem", marginBottom: "1rem" }}>
                No mail accounts connected yet.
              </p>
              <button
                type="button"
                onClick={() => {
                  const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
                  window.location.href = `${apiUrl}/auth/entra`;
                }}
                style={{
                  padding: "0.625rem 1.25rem",
                  borderRadius: "0.375rem",
                  backgroundColor: "#2563eb",
                  color: "#ffffff",
                  fontWeight: 500,
                  fontSize: "0.875rem",
                  border: "none",
                  cursor: "pointer",
                }}
              >
                Connect Microsoft 365 Account
              </button>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              {accounts.map((acc) => (
                <MailAccountCard
                  key={acc.id}
                  account={acc}
                  onSyncTriggered={() => loadAccounts()}
                />
              ))}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
