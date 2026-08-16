export const TOKEN_KEY = "fuelwatch:token";
export const USER_KEY = "fuelwatch:user";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
}

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t: string) => localStorage.setItem(TOKEN_KEY, t);
export const clearAuth = () => {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
};

export const setUser = (u: AuthUser) => localStorage.setItem(USER_KEY, JSON.stringify(u));
export const getUser = (): AuthUser | null => {
  const raw = localStorage.getItem(USER_KEY);
  return raw ? (JSON.parse(raw) as AuthUser) : null;
};

export const isAuthenticated = () => !!getToken();
export const canEdit = () => {
  const role = getUser()?.role;
  return role === "admin" || role === "manager";
};
