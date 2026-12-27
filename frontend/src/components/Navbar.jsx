import { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext";

const linkClass = ({ isActive }) =>
  `block px-3 py-1.5 rounded transition-colors text-sm ${
    isActive ? "bg-brand-600 text-white font-semibold" : "hover:bg-brand-700 text-blue-100"
  }`;

export default function Navbar() {
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const onKeyDown = (e) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [menuOpen]);

  const closeMenu = () => setMenuOpen(false);

  return (
    <nav className="bg-brand-900 text-white shadow-md" aria-label="Main navigation">
      <div className="max-w-7xl mx-auto px-4 py-3 flex items-center justify-between">
        <div className="flex items-center gap-6">
          <span className="font-bold text-lg tracking-wide whitespace-nowrap">
            &#9881; Piping QA/QC
          </span>
          <div className="hidden md:flex gap-1 text-sm">
            <NavLink to="/" end className={linkClass}>
              Dashboard
            </NavLink>
            <NavLink to="/iso" className={linkClass}>
              ISO Upload
            </NavLink>
            <NavLink to="/linelist" className={linkClass}>
              Line List
            </NavLink>
            <NavLink to="/pms" className={linkClass}>
              PMS
            </NavLink>
            {user?.role === "admin" && (
              <>
                <NavLink to="/users" className={linkClass}>
                  Users
                </NavLink>
                <NavLink to="/audit-logs" className={linkClass}>
                  Audit Logs
                </NavLink>
              </>
            )}
          </div>
        </div>

        <div className="hidden md:flex items-center gap-3 text-sm">
          <NavLink to="/settings" className={linkClass}>
            Settings
          </NavLink>
          <span className="text-blue-200">
            {user?.username}{" "}
            <span className="text-blue-400 text-xs uppercase tracking-wide">
              ({user?.role})
            </span>
          </span>
          <button
            onClick={logout}
            className="bg-red-600 hover:bg-red-700 px-3 py-1.5 rounded text-white transition-colors"
          >
            Logout
          </button>
        </div>

        <button
          type="button"
          className="md:hidden p-2 rounded hover:bg-brand-700 focus:outline-none focus:ring-2 focus:ring-white"
          aria-label="Toggle navigation menu"
          aria-expanded={menuOpen}
          aria-controls="mobile-nav-drawer"
          onClick={() => setMenuOpen((open) => !open)}
        >
          <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
            {menuOpen ? (
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            ) : (
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
            )}
          </svg>
        </button>
      </div>

      {menuOpen && (
        <div id="mobile-nav-drawer" className="md:hidden px-4 pb-4 pt-1 border-t border-brand-700 space-y-1">
          <NavLink to="/" end className={linkClass} onClick={closeMenu}>
            Dashboard
          </NavLink>
          <NavLink to="/iso" className={linkClass} onClick={closeMenu}>
            ISO Upload
          </NavLink>
          <NavLink to="/linelist" className={linkClass} onClick={closeMenu}>
            Line List
          </NavLink>
          <NavLink to="/pms" className={linkClass} onClick={closeMenu}>
            PMS
          </NavLink>
          {user?.role === "admin" && (
            <>
              <NavLink to="/users" className={linkClass} onClick={closeMenu}>
                Users
              </NavLink>
              <NavLink to="/audit-logs" className={linkClass} onClick={closeMenu}>
                Audit Logs
              </NavLink>
            </>
          )}
          <NavLink to="/settings" className={linkClass} onClick={closeMenu}>
            Settings
          </NavLink>
          <div className="pt-2 border-t border-brand-700 flex items-center justify-between text-sm">
            <span className="text-blue-200">
              {user?.username} ({user?.role})
            </span>
            <button
              onClick={() => {
                closeMenu();
                logout();
              }}
              className="bg-red-600 hover:bg-red-700 px-3 py-1 rounded text-white"
            >
              Logout
            </button>
          </div>
        </div>
      )}
    </nav>
  );
}
