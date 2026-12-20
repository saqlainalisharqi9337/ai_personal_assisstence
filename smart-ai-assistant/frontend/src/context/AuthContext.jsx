import { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  authApi,
  getStoredToken,
  setStoredToken,
  setUnauthorizedHandler,
} from "../services/api";

const AuthContext = createContext(null);
const GUEST_ID_KEY = "smart_ai_guest_id";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [sessionError, setSessionError] = useState("");

  const clearSession = useCallback(() => {
    setStoredToken(null);
    setUser(null);
  }, []);

  const startGuestSession = useCallback(async () => {
    let guestId = localStorage.getItem(GUEST_ID_KEY);
    if (!guestId) {
      guestId = window.crypto.randomUUID();
      localStorage.setItem(GUEST_ID_KEY, guestId);
    }

    try {
      const session = await authApi.guest(guestId);
      setStoredToken(session.access_token);
      setUser(session.user);
      setSessionError("");
      return session.user;
    } catch (error) {
      setSessionError(error.message || "Could not start a guest session.");
      throw error;
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(clearSession);
    const initializeSession = async () => {
      const token = getStoredToken();
      if (token) {
        try {
          setUser(await authApi.me());
          return;
        } catch {
          clearSession();
        }
      }
      await startGuestSession();
    };

    initializeSession()
      .catch((error) => {
        setSessionError(error.message || "Could not start a guest session.");
      })
      .finally(() => setLoading(false));
  }, [clearSession, startGuestSession]);

  const login = async (email, password) => {
    const res = await authApi.login({ email, password });
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  };

  const register = async (name, email, password) => {
    const res = await authApi.register({ name, email, password });
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  };

  const logout = async () => {
    try {
      await authApi.logout();
    } catch {
      // Ignore network error on stateless logout
    }
    clearSession();
  };

  const refreshProfile = async () => {
    const profile = await authApi.me();
    setUser(profile);
    return profile;
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        setUser,
        loading,
        sessionError,
        startGuestSession,
        login,
        register,
        logout,
        refreshProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
