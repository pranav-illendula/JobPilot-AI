"use client";

import { Suspense, useEffect, useState, useSyncExternalStore } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { setToken } from "@/lib/api";

const errorMessages: Record<string, string> = {
  OAUTH_NOT_CONFIGURED: "This sign-in provider is not configured. Add its OAuth client credentials to the server environment, then restart the backend.",
  OAUTH_EMAIL_UNVERIFIED: "The provider did not verify your email address.",
  OAUTH_EMAIL_UNAVAILABLE: "The provider did not share a verified email address. Check the account's privacy settings and try again.",
  OAUTH_PROVIDER_CANCELLED: "Sign-in was cancelled at the provider.",
  OAUTH_EXCHANGE_FAILED: "The provider could not complete sign-in. Check the OAuth callback URL and client credentials.",
  OAUTH_STATE_INVALID: "The sign-in request expired or could not be verified. Start again from the sign-in page.",
  OAUTH_STATE_MISMATCH: "The sign-in request could not be verified. Start again from the sign-in page.",
};

export default function OAuthCallbackPage() {
  return <Suspense fallback={<CallbackMessage message="Completing sign-in..." />}><OAuthCallbackContent /></Suspense>;
}

function OAuthCallbackContent() {
  const [sessionError, setSessionError] = useState("");
  const router = useRouter();
  const search = useSearchParams();
  const hash = useSyncExternalStore(subscribeToHash, getHashSnapshot, () => "");
  const { refreshUser } = useAuth();
  const providerError = search.get("error");
  const token = new URLSearchParams(hash.slice(1)).get("access_token");
  const message = sessionError || (providerError
    ? errorMessages[providerError] || "Sign-in could not be completed. Please try again."
    : token ? "Completing sign-in..." : "No sign-in token was returned. Start again from the sign-in page.");

  useEffect(() => {
    if (providerError || !token) return;
    setToken(token);
    window.history.replaceState(null, "", window.location.pathname);
    refreshUser().then(user => {
      if (user) router.replace(user.onboarding_completed ? "/dashboard" : "/onboarding");
      else setSessionError("The session could not be opened. Please try again.");
    }).catch(() => {
      setSessionError("The session could not be opened. Please try again.");
    });
  }, [providerError, refreshUser, router, token]);

  return <CallbackMessage message={message} onBack={() => router.replace("/login")} />;
}

function getHashSnapshot() {
  return window.location.hash;
}

function subscribeToHash(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

function CallbackMessage({message,onBack}:{message:string;onBack?:()=>void}) {
  return <main className="min-h-screen grid place-items-center p-6">
    <div className="card w-full max-w-lg p-7">
      <div className="eyebrow">Account sign-in</div>
      <h1 className="display mt-3 text-4xl">{message.includes("Completing") ? "One moment." : "Sign-in needs attention."}</h1>
      <p className="muted mt-4 text-sm leading-6">{message}</p>
      {!message.includes("Completing")&&onBack&&<button className="btn primary mt-6" onClick={onBack}>Back to sign in</button>}
    </div>
  </main>;
}
