"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";

export default function Home() {
  const router = useRouter();
  const { user, loading } = useAuth();
  useEffect(() => {
    if (!loading) router.replace(user ? (user.onboarding_completed ? "/dashboard" : "/onboarding") : "/login");
  }, [loading, router, user]);
  return <div className="min-h-screen grid place-items-center text-sm muted">Loading JobPilot AI...</div>;
}
