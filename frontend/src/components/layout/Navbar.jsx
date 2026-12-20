import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ChevronDown, LogIn, LogOut, UserRound } from "lucide-react";
import { useAuth } from "../../context/AuthContext";

const pageNames = {
  "/dashboard": "Dashboard",
  "/map": "Map",
  "/ml": "ML Analysis",
  "/camera": "Camera Monitoring",
  "/history": "History",
  "/reports": "Reports",
  "/profile": "Profile",
  "/settings": "Settings",
};

const Navbar = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    const closeOnOutsideClick = (event) => {
      if (!menuRef.current?.contains(event.target)) setMenuOpen(false);
    };
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("pointerdown", closeOnOutsideClick);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutsideClick);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, []);

  const pageTitle = pageNames[location.pathname] || "Dashboard";
  const handleLogout = () => {
    logout();
    setMenuOpen(false);
    navigate("/dashboard", { replace: true });
  };

  return (
    <header className="navbar">
      <div>
        <h2>{pageTitle}</h2>
        <p>Integrated Water Quality & Pollution Detection System</p>
      </div>

      <div className="navbar-right">
        <span className="system-status">
          <span className="status-dot"></span>
          System Online
        </span>

        <div className="navbar-account" ref={menuRef}>
          {user ? (
            <>
              <button
                type="button"
                className="navbar-user"
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                aria-label="Open account menu"
                onClick={() => setMenuOpen((open) => !open)}
              >
                <span className="user-avatar" aria-hidden="true">
                  {user.name?.charAt(0)?.toUpperCase() || "U"}
                </span>
                <span className="navbar-user-name">{user.name || "User"}</span>
                <ChevronDown size={16} aria-hidden="true" />
              </button>

              {menuOpen && (
                <div className="account-menu" role="menu" aria-label="Account">
                  <Link
                    className="account-menu-item"
                    to="/profile"
                    role="menuitem"
                    onClick={() => setMenuOpen(false)}
                  >
                    <UserRound size={17} />
                    <span>Profile</span>
                  </Link>
                  <button
                    type="button"
                    className="account-menu-item account-menu-logout"
                    role="menuitem"
                    onClick={handleLogout}
                  >
                    <LogOut size={17} />
                    <span>Logout</span>
                  </button>
                </div>
              )}
            </>
          ) : (
            <Link className="navbar-user navbar-login" to="/login" aria-label="Login">
              <LogIn size={17} aria-hidden="true" />
              <span className="navbar-user-name">Login</span>
            </Link>
          )}
        </div>
      </div>
    </header>
  );
};

export default Navbar;
