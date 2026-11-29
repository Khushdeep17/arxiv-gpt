import React, {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
} from "react";
import {
  tokenStorage,
  loginUser,
  registerUser,
  fetchCurrentUser,
  logoutUser,
  googleAuth,
  fetchAuthConfig,
} from "../services/api";

// ----------------------------------------------------------------
// AuthContext — single source of truth for authentication state.
// ----------------------------------------------------------------
const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  // null = not yet determined; {} = guest; { id, email, ... } = authenticated
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(null);
  // loading=true while we validate an existing stored token on mount
  const [loading, setLoading] = useState(true);
  const [googleClientId, setGoogleClientId] = useState(
    process.env.REACT_APP_GOOGLE_CLIENT_ID || null
  );
  const [googleRedirectUri, setGoogleRedirectUri] = useState(
    typeof window !== "undefined"
      ? `${window.location.origin}/auth/google/callback`
      : "http://localhost:3000/auth/google/callback"
  );

  // ---------------------------------------------------------------
  // On mount: validate stored JWT + discover public OAuth config.
  // ---------------------------------------------------------------
  useEffect(() => {
    let active = true;

    if (typeof fetchAuthConfig === "function") {
      Promise.resolve(fetchAuthConfig())
        .then((res) => {
          if (!active || !res?.data) return;
          if (res.data.google_client_id) {
            setGoogleClientId(res.data.google_client_id);
          }
          if (res.data.google_redirect_uri) {
            setGoogleRedirectUri(res.data.google_redirect_uri);
          }
        })
        .catch(() => {
          // Optional config endpoint; ignore silently
        });
    }

    const stored = tokenStorage.get();
    if (!stored) {
      setLoading(false);
      return () => {
        active = false;
      };
    }

    setToken(stored);

    fetchCurrentUser()
      .then((res) => {
        if (active) setUser(res.data);
      })
      .catch(() => {
        // Token invalid or expired — clear everything
        tokenStorage.clear();
        if (active) {
          setToken(null);
          setUser(null);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  // Sync React auth state whenever Axios interceptor clears an expired/invalid token
  useEffect(() => {
    const handleUnauthorized = () => {
      setToken(null);
      setUser(null);
    };
    window.addEventListener("auth:unauthorized", handleUnauthorized);
    return () => window.removeEventListener("auth:unauthorized", handleUnauthorized);
  }, []);

  // ---------------------------------------------------------------
  // login — calls POST /auth/login, persists token, hydrates user.
  // ---------------------------------------------------------------
  const login = useCallback(async (email, password) => {
    const res = await loginUser(email, password);
    const { access_token, user: userData } = res.data;
    tokenStorage.set(access_token);
    setToken(access_token);
    setUser(userData);
    return { user: userData };
  }, []);

  // ---------------------------------------------------------------
  // loginWithGoogle — sends ID token or auth code to POST /auth/google.
  // ---------------------------------------------------------------
  const loginWithGoogle = useCallback(async (credentialOrPayload) => {
    const res = await googleAuth(credentialOrPayload);
    const { access_token, user: userData } = res.data;
    tokenStorage.set(access_token);
    setToken(access_token);
    setUser(userData);
    return { user: userData };
  }, []);

  // ---------------------------------------------------------------
  // register — calls POST /auth/register, persists token, hydrates user.
  // ---------------------------------------------------------------
  const register = useCallback(async (email, password, fullName) => {
    const res = await registerUser(email, password, fullName);
    const { access_token, user: userData } = res.data;
    tokenStorage.set(access_token);
    setToken(access_token);
    setUser(userData);
    return { user: userData };
  }, []);

  // ---------------------------------------------------------------
  // logout — clears token, user, and resets auth state.
  // ---------------------------------------------------------------
  const logout = useCallback(async () => {
    try {
      await logoutUser();
    } catch {
      // ignore
    } finally {
      tokenStorage.clear();
      setToken(null);
      setUser(null);
    }
  }, []);

  const updateUserData = useCallback((updatedFields) => {
    setUser((prev) => (prev ? { ...prev, ...updatedFields } : null));
  }, []);

  const isAuthenticated = Boolean(user && token);
  const isAdmin = user?.role === "admin";

  const value = {
    user,
    token,
    isAuthenticated,
    isAdmin,
    loading,
    googleClientId,
    googleRedirectUri,
    login,
    loginWithGoogle,
    register,
    logout,
    updateUserData,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// ---------------------------------------------------------------
// Convenience hook — throws if used outside AuthProvider.
// ---------------------------------------------------------------
export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
