import React, { useEffect, useState } from "react";
import { api, getToken, setToken } from "./api.js";
import Console from "./pages/Console.jsx";
import CustomerChat from "./pages/CustomerChat.jsx";
import Login from "./pages/Login.jsx";

export default function App() {
  const path = window.location.pathname;
  const chatMatch = path.match(/^\/chat\/([^/]+)$/);
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(!chatMatch);

  useEffect(() => {
    if (chatMatch) return;
    if (!getToken()) {
      setChecking(false);
      return;
    }
    api.me()
      .then((u) => setUser(u))
      .catch(() => setToken(""))
      .finally(() => setChecking(false));
  }, []);

  if (chatMatch) return <CustomerChat convId={chatMatch[1]} />;
  if (checking) return <div className="empty-state">Loading...</div>;
  if (!user) return <Login onLogin={setUser} />;

  return (
    <Console
      user={user}
      onLogout={() => {
        setToken("");
        setUser(null);
      }}
    />
  );
}
