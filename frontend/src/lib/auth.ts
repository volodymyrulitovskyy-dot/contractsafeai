/**
 * Auth state management using zustand.
 */

import { create } from "zustand";

interface AuthState {
  token: string | null;
  userId: string | null;
  tenantId: string | null;
  role: string | null;
  isAuthenticated: boolean;
  setAuth: (data: {
    token?: string | null;
    userId: string;
    tenantId: string;
    role: string;
  }) => void;
  logout: () => void;
  hydrate: () => void;
}

export const useAuth = create<AuthState>((set) => ({
  token: null,
  userId: null,
  tenantId: null,
  role: null,
  isAuthenticated: false,

  setAuth: (data) => {
    if (data.token) localStorage.setItem("token", data.token);
    else localStorage.removeItem("token");
    localStorage.setItem("userId", data.userId);
    localStorage.setItem("tenantId", data.tenantId);
    localStorage.setItem("role", data.role);
    set({
      token: data.token || null,
      userId: data.userId,
      tenantId: data.tenantId,
      role: data.role,
      isAuthenticated: true,
    });
  },

  logout: () => {
    localStorage.removeItem("token");
    localStorage.removeItem("userId");
    localStorage.removeItem("tenantId");
    localStorage.removeItem("role");
    set({
      token: null,
      userId: null,
      tenantId: null,
      role: null,
      isAuthenticated: false,
    });
  },

  hydrate: () => {
    if (typeof window === "undefined") return;
    const token = localStorage.getItem("token");
    const userId = localStorage.getItem("userId");
    const tenantId = localStorage.getItem("tenantId");
    const role = localStorage.getItem("role");
    const hasSession = Boolean(token || (userId && tenantId && role));
    if (token) {
      set({ token, userId, tenantId, role, isAuthenticated: true });
      return;
    }
    if (hasSession) {
      set({
        token: null,
        userId,
        tenantId,
        role,
        isAuthenticated: true,
      });
    }
  },
}));
