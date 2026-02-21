"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import toast from "react-hot-toast";
import { auth0Login } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { handleAuth0Callback, isAuth0Enabled } from "@/lib/auth0";

export default function Auth0CallbackPage() {
  const router = useRouter();
  const { setAuth } = useAuth();

  useEffect(() => {
    const run = async () => {
      if (!isAuth0Enabled()) {
        router.replace("/login");
        return;
      }

      try {
        const idToken = await handleAuth0Callback();
        const organizationName = localStorage.getItem("pendingOrganizationName") || undefined;
        localStorage.removeItem("pendingOrganizationName");

        const res = await auth0Login(idToken, organizationName);
        setAuth({
          token: res.access_token,
          userId: res.user_id,
          tenantId: res.tenant_id,
          role: res.role,
        });
        router.replace("/contracts");
      } catch (err: any) {
        localStorage.removeItem("pendingOrganizationName");
        toast.error(err.message || "Auth0 login failed");
        router.replace("/login");
      }
    };

    run();
  }, [router, setAuth]);

  return (
    <div className="min-h-screen flex items-center justify-center">
      <div className="text-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
        <p className="mt-3 text-sm text-gray-600">Completing sign-in...</p>
      </div>
    </div>
  );
}

