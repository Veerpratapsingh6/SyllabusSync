import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { Bell, BookOpen, LogOut, Menu, Shield, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext.jsx';
import { Button } from '../components/ui/Button.jsx';

function navLinkClass({ isActive }) {
  return `inline-flex items-center whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium transition-all duration-150 ${
    isActive
      ? 'bg-electric/15 text-ivory ring-1 ring-inset ring-electric/35'
      : 'text-muted hover:bg-elevated hover:text-ivory'
  }`;
}

function mobileNavLinkClass({ isActive }) {
  return `flex items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors ${
    isActive
      ? 'bg-electric/15 text-ivory ring-1 ring-inset ring-electric/35'
      : 'text-ivory-dim hover:bg-elevated hover:text-ivory'
  }`;
}

export function PublicLayout({ children }) {
  const { isAuthenticated, isAdmin, user, logout } = useAuth();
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
    <div className="flex min-h-screen flex-col bg-obsidian bg-ambient-mesh text-ivory">
      <header className="sticky top-0 z-40 border-b border-line/80 bg-obsidian/85 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
          {/* Left: Brand */}
          <Link to="/" className="group flex shrink-0 items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-electric to-electric-deep text-obsidian shadow-glow-violet transition-transform duration-150 group-hover:scale-105">
              <BookOpen className="h-4 w-4 stroke-[2.25]" aria-hidden="true" />
            </span>
            <div className="flex flex-col leading-none">
              <span className="font-display text-base font-bold tracking-tight text-ivory">
                Syllabus<span className="text-electric-soft">Sync</span>
              </span>
              <span className="hidden text-[10px] font-medium tracking-wider text-muted sm:block">
                FREE &amp; EVIDENCE-BASED
              </span>
            </div>
          </Link>

          {/* Center: Primary Navigation */}
          <nav
            className="hidden items-center gap-1 rounded-xl border border-line bg-surface/80 p-1 lg:flex"
            aria-label="Main navigation"
          >
            <NavLink to="/universities" className={navLinkClass}>
              Universities
            </NavLink>
            <NavLink to="/resources" className={navLinkClass}>
              Resources
            </NavLink>
            <NavLink to="/compare" className={navLinkClass}>
              Compare
            </NavLink>
            {isAuthenticated && (
              <>
                <span className="mx-1 h-4 w-px bg-line-strong" aria-hidden="true" />
                <NavLink to="/dashboard" className={navLinkClass}>
                  Dashboard
                </NavLink>
                <NavLink to="/planner" className={navLinkClass}>
                  Planner
                </NavLink>
                <NavLink to="/syllabi" className={navLinkClass}>
                  Syllabi
                </NavLink>
                <NavLink to="/contribute" className={navLinkClass}>
                  Contribute
                </NavLink>
              </>
            )}
          </nav>

          {/* Right: Actions */}
          <div className="hidden shrink-0 items-center gap-2 lg:flex">
            {isAuthenticated ? (
              <>
                {isAdmin && (
                  <NavLink
                    to="/admin"
                    className={({ isActive }) =>
                      `inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                        isActive
                          ? 'border-lime/50 bg-lime/15 text-lime'
                          : 'border-lime/30 bg-lime/10 text-lime hover:bg-lime/20'
                      }`
                    }
                  >
                    <Shield className="h-3.5 w-3.5" aria-hidden="true" />
                    Admin
                  </NavLink>
                )}
                <NavLink
                  to="/notifications"
                  className={({ isActive }) =>
                    `inline-flex h-9 w-9 items-center justify-center rounded-xl border transition-colors ${
                      isActive
                        ? 'border-electric/40 bg-electric/15 text-ivory'
                        : 'border-line bg-surface text-muted hover:border-line-strong hover:text-ivory'
                    }`
                  }
                  aria-label="Notifications"
                >
                  <Bell className="h-4 w-4" aria-hidden="true" />
                </NavLink>
                <NavLink
                  to="/profile"
                  className={({ isActive }) =>
                    `inline-flex items-center gap-2 rounded-xl border px-2.5 py-1.5 text-sm transition-colors ${
                      isActive
                        ? 'border-electric/40 bg-electric/15 text-ivory'
                        : 'border-line bg-surface text-ivory-dim hover:border-line-strong hover:text-ivory'
                    }`
                  }
                >
                  <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-ivory text-[11px] font-bold text-obsidian">
                    {initials}
                  </span>
                  <span className="max-w-[120px] truncate text-xs font-medium">
                    {user?.full_name}
                  </span>
                </NavLink>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={handleLogout}
                  aria-label="Sign out"
                  className="px-2.5"
                >
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                </Button>
              </>
            ) : (
              <>
                <Link to="/login">
                  <Button variant="ghost" size="sm">
                    Sign in
                  </Button>
                </Link>
                <Link to="/register">
                  <Button variant="primary" size="sm">
                    Get Started Free
                  </Button>
                </Link>
              </>
            )}
          </div>

          {/* Mobile Menu Toggle */}
          <div className="flex items-center gap-2 lg:hidden">
            {isAuthenticated && (
              <NavLink
                to="/notifications"
                className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-surface text-muted hover:text-ivory"
                aria-label="Notifications"
              >
                <Bell className="h-4 w-4" aria-hidden="true" />
              </NavLink>
            )}
            <button
              type="button"
              onClick={() => setMenuOpen((prev) => !prev)}
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-surface text-ivory-dim transition-colors hover:border-electric/50 hover:text-ivory"
              aria-label="Toggle navigation menu"
              aria-expanded={menuOpen}
            >
              {menuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {menuOpen && (
          <div className="border-t border-line bg-surface/95 px-4 py-4 backdrop-blur-xl lg:hidden">
            <div className="mx-auto flex max-w-lg flex-col gap-1">
              <NavLink
                to="/universities"
                onClick={() => setMenuOpen(false)}
                className={mobileNavLinkClass}
              >
                Universities
              </NavLink>
              <NavLink
                to="/resources"
                onClick={() => setMenuOpen(false)}
                className={mobileNavLinkClass}
              >
                Resources
              </NavLink>
              <NavLink
                to="/compare"
                onClick={() => setMenuOpen(false)}
                className={mobileNavLinkClass}
              >
                Compare Playlists
              </NavLink>
              {isAuthenticated && (
                <>
                  <div className="my-2 border-t border-line" />
                  <NavLink
                    to="/dashboard"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Dashboard
                  </NavLink>
                  <NavLink
                    to="/planner"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Study Planner
                  </NavLink>
                  <NavLink
                    to="/syllabi"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Upload Syllabus
                  </NavLink>
                  <NavLink
                    to="/contribute"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Contribute
                  </NavLink>
                  <NavLink
                    to="/notifications"
                    onClick={() => setMenuOpen(false)}
                    className={mobileNavLinkClass}
                  >
                    Notifications
                  </NavLink>
                </>
              )}
              {isAdmin && (
                <NavLink
                  to="/admin"
                  onClick={() => setMenuOpen(false)}
                  className="mt-1 flex items-center gap-2 rounded-xl border border-lime/30 bg-lime/10 px-3.5 py-2.5 text-sm font-semibold text-lime"
                >
                  <Shield className="h-4 w-4" aria-hidden="true" />
                  Admin Console
                </NavLink>
              )}

              <div className="mt-3 flex flex-col gap-2 border-t border-line pt-3">
                {isAuthenticated ? (
                  <>
                    <NavLink
                      to="/profile"
                      onClick={() => setMenuOpen(false)}
                      className={mobileNavLinkClass}
                    >
                      <span className="flex items-center gap-2.5">
                        <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-ivory text-[11px] font-bold text-obsidian">
                          {initials}
                        </span>
                        <span className="truncate">{user?.full_name}</span>
                      </span>
                    </NavLink>
                    <Button variant="outline" size="sm" onClick={handleLogout} className="w-full">
                      <LogOut className="h-4 w-4" aria-hidden="true" />
                      Sign out
                    </Button>
                  </>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    <Link to="/login" onClick={() => setMenuOpen(false)}>
                      <Button variant="outline" size="sm" className="w-full">
                        Sign in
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

      <main className="min-w-0 flex-1 overflow-x-hidden">{children}</main>

      <footer className="border-t border-line bg-surface/70">
        <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
          <div className="flex flex-col justify-between gap-6 md:flex-row md:items-center">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-electric/20 text-electric-soft">
                  <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                </span>
                <span className="font-display text-sm font-bold text-ivory">
                  Syllabus<span className="text-electric-soft">Sync</span>
                </span>
                <span className="rounded-full border border-lime/35 bg-lime/10 px-2 py-0.5 text-[10px] font-semibold text-lime">
                  100% Free
                </span>
              </div>
              <p className="text-xs text-muted">
                Your Syllabus. Your Resources. Your Learning Path.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted">
              <Link to="/universities" className="transition-colors hover:text-ivory">
                Universities
              </Link>
              <Link to="/resources" className="transition-colors hover:text-ivory">
                Resources
              </Link>
              <Link to="/compare" className="transition-colors hover:text-ivory">
                Compare
              </Link>
              <Link to="/planner" className="transition-colors hover:text-ivory">
                Study Planner
              </Link>
              <Link to="/contribute" className="transition-colors hover:text-ivory">
                Contribute
              </Link>
            </div>
          </div>

          <div className="mt-6 flex flex-col justify-between gap-2 border-t border-line/70 pt-5 text-[11px] text-muted sm:flex-row">
            <p>No subscriptions, no paywalls, no fabricated coverage claims.</p>
            <p>Evidence-based coverage verified separately from student progress.</p>
          </div>
        </div>
      </footer>
    </div>
  );
}
