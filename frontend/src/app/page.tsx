"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Spinner } from "@/components/ui";
import { useToken } from "@/lib/auth";

/** "/" goes to Live, or to the login page first. */
export default function Home() {
  const token = useToken();
  const router = useRouter();
  useEffect(() => {
    if (token !== undefined) router.replace(token ? "/live/" : "/login/");
  }, [token, router]);
  return (
    <div className="flex min-h-screen items-center justify-center">
      <Spinner />
    </div>
  );
}
