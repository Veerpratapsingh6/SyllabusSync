import { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  BookOpen,
  Building2,
  FileSpreadsheet,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldAlert,
  X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext.jsx';

const NAV_ITEMS = [
  { to: '/admin', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/admin/universities', label: 'Universities', icon: Building2 },
  { to: '/admin/syllabi', label: 'Syllabi & Versions', icon: FileSpreadsheet },
  { to: '/admin/moderation', label: 'Moderation Queue', icon: ShieldAlert },
];

export function AdminLayout({ children }) {
  const { user, logout } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    navigate('/login');
  }

  const navContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 border-b border-line px-5 py-4">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-electric to-electric-deep text-obsidian shadow-glow-violet">
          <BookOpen className="h-4 w-4 stroke-[2.25]" aria-hidden="true" />
        </span>
        <div>
          <p className="font-display text-sm font-bold text-ivory">
            Syllabus<span className="text-electric-soft">Sync</span>
          </p>
          <p className="text-[10px] font-semibold uppercase tracking-wider text-lime">
            Admin Console
          </p>
        </div>
      </div>

      <nav className="flex-1 space-y-1 p-3" aria-label="Admin navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={() => setSidebarOpen(false)}
            className={({ isActive }) =>
              `relative flex items-center gap-2.5 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all duration-150 ${
                isActive
                  ? 'bg-electric/15 text-ivory ring-1 ring-inset ring-electric/35'
                  : 'text-muted hover:bg-elevated hover:text-ivory'
              }`
            }
          >
            {({ isActive }) => (
              <>
                {isActive && (
                  <span
                    className="absolute left-0 top-2 bottom-2 w-1 rounded-r-full bg-electric"
                    aria-hidden="true"
                  />
                )}
                <Icon
                  className={`h-4 w-4 shrink-0 ${isActive ? 'text-electric-soft' : ''}`}
                  aria-hidden="true"
                />
                {label}
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="space-y-1.5 border-t border-line p-3">
        <Link
          to="/dashboard"
          className="flex items-center gap-2.5 rounded-xl px-3.5 py-2 text-sm text-muted transition-colors hover:bg-elevated hover:text-ivory"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Student Workspace
        </Link>
        <button
          type="button"
          onClick={handleLogout}
          className="flex w-full items-center gap-2.5 rounded-xl px-3.5 py-2 text-left text-sm text-muted transition-colors hover:bg-elevated hover:text-ivory"
        >
          <LogOut className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="truncate">Sign out ({user?.full_name})</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-obsidian bg-ambient-mesh text-ivory">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-line bg-surface/95 lg:block">
        {navContent}
      </aside>

      {sidebarOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64 border-r border-line bg-surface shadow-card-hover">{navContent}</div>
          <button
            type="button"
            className="flex-1 bg-obsidian/75 backdrop-blur-sm"
            aria-label="Close admin sidebar"
            onClick={() => setSidebarOpen(false)}
          />
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-obsidian/85 px-4 py-3 backdrop-blur-xl lg:hidden">
          <button
            type="button"
            onClick={() => setSidebarOpen((p) => !p)}
            className="rounded-xl border border-line bg-surface p-2 text-ivory-dim hover:text-ivory"
            aria-label="Toggle admin navigation"
          >
            {sidebarOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
          <span className="font-display text-sm font-bold text-ivory">
            Admin <span className="text-lime">Console</span>
          </span>
          <span className="w-9" aria-hidden="true" />
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 overflow-x-hidden px-4 py-8 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
