import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { Bell, BookOpen, LogOut, Menu, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext.jsx';
import { Button } from '../components/ui/Button.jsx';

function navLinkClass({ isActive }) {
  return `inline-flex h-9 items-center whitespace-nowrap rounded-lg px-3.5 text-sm font-medium transition-colors duration-150 ${
    isActive
      ? 'bg-[#F2F2F2] text-[#111111]'
      : 'text-[#666666] hover:bg-[#F7F7F7] hover:text-[#111111]'
  }`;
}

function mobileNavLinkClass({ isActive }) {
  return `flex items-center justify-between rounded-lg px-3.5 py-2.5 text-sm font-medium transition-colors duration-150 ${
    isActive
      ? 'bg-[#F2F2F2] text-[#111111]'
      : 'text-[#666666] hover:bg-[#F7F7F7] hover:text-[#111111]'
  }`;
}

export function PublicLayout({ children }) {
  const { isAuthenticated, user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    setMenuOpen(false);
    navigate('/');
  }

  const initials = (user?.full_name || 'U')
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join('');

  return (
    <div className="flex min-h-screen flex-col bg-white text-[#111111]">
      <header className="sticky top-0 z-40 border-b border-[#E5E5E5] bg-white/95 backdrop-blur-sm">
        <div className="flex w-full items-center justify-between gap-4 px-3 py-3 sm:px-5 lg:gap-8 lg:px-6">
          {/* Left: Brand */}
          <Link to="/" className="group flex shrink-0 items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-black text-white transition-opacity duration-150 group-hover:opacity-85">
              <BookOpen className="h-4 w-4 stroke-[2.25]" aria-hidden="true" />
            </span>
            <span className="font-display text-base font-bold tracking-tight text-[#111111]">
              SyllabusSync
            </span>
          </Link>

          {/* Center: Primary Navigation */}
          <nav
            className="hidden items-center gap-3 lg:flex xl:gap-6"
            aria-label="Main navigation"
          >
            {isAuthenticated && (
              <>
                <NavLink to="/dashboard" className={navLinkClass}>
                  Dashboard
                </NavLink>
                <NavLink to="/syllabi" className={navLinkClass}>
                  Syllabus
                </NavLink>
                <NavLink to="/planner" className={navLinkClass}>
                  Planner
                </NavLink>
                {user?.role === 'admin' && (
                  <NavLink to="/admin" className={navLinkClass}>
                    Admin
                  </NavLink>
                )}
              </>
            )}
          </nav>

          {/* Right: Auth / Account Actions */}
          <div className="hidden shrink-0 items-center gap-3 lg:flex">
            {isAuthenticated ? (
              <>
                <NavLink
                  to="/notifications"
                  className={({ isActive }) =>
                    `inline-flex h-9 w-9 items-center justify-center rounded-lg border transition-colors ${
                      isActive
                        ? 'border-black bg-[#F7F7F7] text-[#111111]'
                        : 'border-[#E5E5E5] bg-white text-[#666666] hover:border-[#999999] hover:text-[#111111]'
                    }`
                  }
                  aria-label="Notifications"
                >
                  <Bell className="h-4 w-4" aria-hidden="true" />
                </NavLink>
                <NavLink
                  to="/profile"
                  className={({ isActive }) =>
                    `inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-sm transition-colors ${
                      isActive
                        ? 'border-black bg-[#F7F7F7] text-[#111111]'
                        : 'border-[#E5E5E5] bg-white text-[#111111] hover:border-[#999999]'
                    }`
                  }
                >
                  <span className="flex h-6 w-6 items-center justify-center rounded-md bg-black text-[11px] font-semibold text-white">
                    {initials}
                  </span>
                  <span className="max-w-[130px] truncate text-xs font-medium">
                    {user?.full_name || 'Profile'}
                  </span>
                </NavLink>
                <Button variant="outline" size="sm" onClick={handleLogout} aria-label="Logout">
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  Logout
                </Button>
              </>
            ) : (
              <>
                <Link to="/login">
                  <Button variant="ghost" size="sm">
                    Sign In
                  </Button>
                </Link>
                <Link to="/register">
                  <Button variant="primary" size="sm">
                    Get Started
                  </Button>
                </Link>
              </>
            )}
          </div>

          {/* Mobile Controls */}
          <div className="flex items-center gap-2 lg:hidden">
            {isAuthenticated && (
              <NavLink
                to="/notifications"
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[#E5E5E5] bg-white text-[#666666] transition-colors hover:text-[#111111]"
                aria-label="Notifications"
              >
                <Bell className="h-4 w-4" aria-hidden="true" />
              </NavLink>
            )}
            <button
              type="button"
              onClick={() => setMenuOpen((prev) => !prev)}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[#E5E5E5] bg-white text-[#111111] transition-colors hover:bg-[#F7F7F7]"
              aria-label="Toggle navigation menu"
              aria-expanded={menuOpen}
            >
              {menuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {menuOpen && (
          <div className="border-t border-[#E5E5E5] bg-white px-4 py-4 lg:hidden">
            <div className="mx-auto flex max-w-lg flex-col gap-1">
              {isAuthenticated && (
                <>
                  <NavLink
                    to="/dashboard"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Dashboard
                  </NavLink>
                  <NavLink
                    to="/syllabi"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Syllabus
                  </NavLink>
                  <NavLink
                    to="/planner"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Planner
                  </NavLink>
                  {user?.role === 'admin' && (
                    <NavLink
                      to="/admin"
                      onClick={() => setMenuOpen(false)}
                      className={mobileNavLinkClass}
                    >
                      Admin
                    </NavLink>
                  )}
                  <NavLink
                    to="/notifications"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Notifications
                  </NavLink>
                </>
              )}

              <div className="mt-3 flex flex-col gap-2 border-t border-[#E5E5E5] pt-3">
                {isAuthenticated ? (
                  <>
                    <NavLink
                      to="/profile"
                      onClick={() => setMenuOpen(false)}
                      className={mobileNavLinkClass}
                    >
                      <span className="flex items-center gap-2.5">
                        <span className="flex h-6 w-6 items-center justify-center rounded-md bg-black text-[11px] font-semibold text-white">
                          {initials}
                        </span>
                        <span className="truncate">{user?.full_name || 'Profile'}</span>
                      </span>
                    </NavLink>
                    <Button variant="outline" size="sm" onClick={handleLogout} className="w-full">
                      <LogOut className="h-4 w-4" aria-hidden="true" />
                      Logout
                    </Button>
                  </>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    <Link to="/login" onClick={() => setMenuOpen(false)}>
                      <Button variant="outline" size="sm" className="w-full">
                        Sign In
                      </Button>
                    </Link>
                    <Link to="/register" onClick={() => setMenuOpen(false)}>
                      <Button variant="primary" size="sm" className="w-full">
                        Get Started
                      </Button>
                    </Link>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </header>

      <main className="min-w-0 flex-1 overflow-x-hidden bg-white">{children}</main>

      <footer className="border-t border-[#E5E5E5] bg-[#F7F7F7]">
        <div className="flex w-full flex-col justify-between gap-6 px-4 py-8 sm:px-6 md:flex-row md:items-center lg:px-8">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className="flex h-6 w-6 items-center justify-center rounded-md bg-black text-white">
                <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
              <span className="font-display text-sm font-bold text-[#111111]">SyllabusSync</span>
            </div>
            <p className="text-xs text-[#666666]">
              Your Syllabus. Your Resources. Your Learning Path.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-[#666666]">
            {isAuthenticated && (
              <>
                <Link to="/dashboard" className="transition-colors hover:text-[#111111]">
                  Dashboard
                </Link>
                <Link to="/syllabi" className="transition-colors hover:text-[#111111]">
                  Syllabus
                </Link>
                <Link to="/planner" className="transition-colors hover:text-[#111111]">
                  Planner
                </Link>
                {user?.role === 'admin' && (
                  <Link to="/admin" className="transition-colors hover:text-[#111111]">
                    Admin
                  </Link>
                )}
              </>
            )}
          </div>
        </div>
      </footer>
    </div>
  );
}
