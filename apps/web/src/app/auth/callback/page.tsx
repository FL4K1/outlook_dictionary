"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { exchangeEntraCallback } from "@/lib/api-client";

function CallbackHandler() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const code = searchParams.get("code");
  const state = searchParams.get("state");
  const error = searchParams.get("error");
  const errorDescription = searchParams.get("error_description");

  // Derive URL validation error synchronously without triggering effect cascade
  const urlError = error
    ? errorDescription || error || "Authentication request was denied."
    : !code || !state
    ? "Missing authorization code or state in callback URL."
    : null;

  const [exchangeError, setExchangeError] = useState<string | null>(null);
  const [isExchanging, setIsExchanging] = useState<boolean>(!urlError);
  const hasExecutedRef = useRef(false);

  useEffect(() => {
    if (urlError || hasExecutedRef.current || !code || !state) {
      return;
    }

    hasExecutedRef.current = true;

    async function handleExchange(authCode: string, authState: string) {
      try {
        await exchangeEntraCallback(authCode, authState);
        router.push("/");
      } catch (err: unknown) {
        setIsExchanging(false);
        const message =
          err instanceof Error
            ? err.message
            : "Failed to exchange authorization code with identity provider.";
        setExchangeError(message);
      }
    }

    void handleExchange(code, state);
  }, [code, state, urlError, router]);

  const displayedError = urlError || exchangeError;
  const isProcessing = isExchanging && !displayedError;

  if (isProcessing) {
    return (
      <div className="flex flex-col items-center justify-center space-y-4">
        <div className="h-10 w-10 animate-spin rounded-full border-4 border-blue-600 border-t-transparent" />
        <h2 className="text-xl font-semibold text-neutral-800">
          Authenticating with Microsoft 365...
        </h2>
        <p className="text-sm text-neutral-500">
          Please wait while we establish your secure session.
        </p>
      </div>
    );
  }

  if (displayedError) {
    return (
      <div className="flex flex-col items-center justify-center space-y-4 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-red-100 text-red-600">
          <svg className="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </div>
        <h2 className="text-xl font-semibold text-neutral-900">Authentication Failed</h2>
        <p className="max-w-md text-sm text-red-600 bg-red-50 p-3 rounded-md border border-red-200">
          {displayedError}
        </p>
        <div className="pt-2">
          <Link
            href="/auth/login"
            className="inline-flex items-center justify-center rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
          >
            Return to Sign In
          </Link>
        </div>
      </div>
    );
  }

  return null;
}

export default function AuthCallbackPage() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-neutral-50 py-12 px-4 sm:px-6 lg:px-8">
      <div className="w-full max-w-md rounded-lg bg-white p-8 shadow-md">
        <Suspense
          fallback={
            <div className="flex flex-col items-center justify-center space-y-4">
              <div className="h-10 w-10 animate-spin rounded-full border-4 border-blue-600 border-t-transparent" />
              <p className="text-sm text-neutral-500">Loading callback details...</p>
            </div>
          }
        >
          <CallbackHandler />
        </Suspense>
      </div>
    </div>
  );
}
