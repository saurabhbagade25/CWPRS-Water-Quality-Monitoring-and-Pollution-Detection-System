import { createContext, useContext, useState } from "react";
import { clearSession, setToken, getToken } from "../api";

const AuthContext = createContext();

const readStoredUser = () => {
  try {
    const storedUser = localStorage.getItem("cwprs_user");
    // A user is only valid together with a token
    return storedUser && getToken() ? JSON.parse(storedUser) : null;
  } catch {
    return null;
  }
};

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(readStoredUser);

  const login = (userData, token) => {
    setToken(token);
    localStorage.setItem("cwprs_user", JSON.stringify(userData));
    setUser(userData);
  };

  const logout = () => {
    clearSession();
    setUser(null);
  };

  const isAuthenticated = !!user;
  const isAdmin = user?.role?.toUpperCase() === "ADMIN";

  return (
    <AuthContext.Provider
      value={{
        user,
        login,
        logout,
        isAuthenticated,
        isAdmin,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  return useContext(AuthContext);
};
