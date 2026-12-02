import { useEffect, useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import type { Role } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { Backdrop } from '../fx/Backdrop';
import { AnimatedOutlet, EASE } from '../fx/motion';
import { Icon, Logo, type IconName } from '../ui/Icon';

interface NavItem {
  to: string;
  label: string;
  icon: IconName;
}

const NAV: Record<Role, NavItem[]> = {
  CLIENT: [
    { to: '/dashboard', label: 'Dashboard', icon: 'dashboard' },
    { to: '/assistant', label: 'AI Assistant', icon: 'chat' },
    { to: '/products', label: 'Products', icon: 'products' },
    { to: '/quotes', label: 'Quotes', icon: 'quotes' },
    { to: '/policies', label: 'Policies', icon: 'policies' },
    { to: '/claims', label: 'Claims', icon: 'claims' },
    { to: '/payments', label: 'Payments', icon: 'payments' },
    { to: '/profile', label: 'Profile & KYC', icon: 'profile' },
  ],
  ADMIN: [
    { to: '/admin', label: 'Dashboard', icon: 'dashboard' },
    { to: '/admin/customers', label: 'KYC review', icon: 'review' },
    { to: '/admin/applications', label: 'Applications', icon: 'policies' },
    { to: '/admin/claims', label: 'Claims', icon: 'claims' },
    { to: '/admin/payments', label: 'Payments', icon: 'payments' },
    { to: '/admin/users', label: 'Users', icon: 'users' },
    { to: '/admin/assistant', label: 'AI Assistant', icon: 'chat' },
  ],
  AGENT: [{ to: '/agent', label: 'Home', icon: 'dashboard' }],
};

function initials(name: string | undefined): string {
  return (name ?? '?')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join('');
}

function NavLinks({ links, onNavigate, idPrefix }: { links: NavItem[]; onNavigate?: () => void; idPrefix: string }) {
  return (
    <ul className="space-y-1">
      {links.map((l) => (
        <li key={l.to}>
          <NavLink
            to={l.to}
            end={l.to === '/admin'}
            onClick={onNavigate}
            className={({ isActive }) =>
              `group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                isActive ? 'text-white' : 'text-fg-muted hover:text-fg'
              }`
            }
          >
            {({ isActive }) => (
              <>
                {isActive && (
                  <motion.span
                    layoutId={`${idPrefix}-nav-pill`}
                    className="absolute inset-0 rounded-xl bg-gradient-to-r from-indigo-500/25 to-violet-500/10 ring-1 ring-inset ring-indigo-400/30"
                    transition={{ type: 'spring', stiffness: 420, damping: 34 }}
                  />
                )}
                {isActive && (
                  <motion.span
                    layoutId={`${idPrefix}-nav-bar`}
                    className="absolute -left-4 top-2 bottom-2 w-1 rounded-full bg-gradient-to-b from-indigo-300 to-violet-400"
                    transition={{ type: 'spring', stiffness: 420, damping: 34 }}
                  />
                )}
                <Icon
                  name={l.icon}
                  className={`relative h-[18px] w-[18px] transition-transform duration-200 group-hover:scale-110 ${isActive ? 'text-accent' : ''}`}
                />
                <span className="relative">{l.label}</span>
              </>
            )}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

export function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const links = user ? NAV[user.role] : [];

  // Close the mobile drawer whenever the route changes.
  useEffect(() => setOpen(false), [location.pathname]);

  async function handleLogout() {
    await logout();
    navigate('/login', { replace: true });
  }

  const userCard = (
    <div className="rounded-2xl border border-white/[0.08] bg-white/[0.04] p-3">
      <div className="flex items-center gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-gradient-to-br from-indigo-400 to-violet-500 text-sm font-semibold text-white shadow-glow">
          {initials(user?.full_name)}
        </span>
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-fg">{user?.full_name}</p>
          <p className="truncate text-xs text-fg-muted">{user?.role === 'CLIENT' ? user.email : user?.role}</p>
        </div>
      </div>
      <button
        type="button"
        onClick={handleLogout}
        className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg border border-white/10 py-2 text-xs font-medium text-fg-muted transition hover:border-white/20 hover:bg-white/[0.06] hover:text-fg"
      >
        <Icon name="logout" className="h-4 w-4" />
        Sign out
      </button>
    </div>
  );

  return (
    <div className="relative min-h-screen">
      <Backdrop variant="subtle" />

      <div className="relative z-10 flex min-h-screen">
        {/* Desktop sidebar */}
        <aside className="sticky top-0 hidden h-screen w-72 shrink-0 flex-col border-r border-white/[0.06] bg-ink-950/80 p-5 lg:flex">
          <div className="px-1 pb-8 pt-1">
            <Logo />
          </div>
          <nav id="main-nav" aria-label="Main" className="flex-1 overflow-y-auto pl-4 pr-1">
            <NavLinks links={links} idPrefix="desktop" />
          </nav>
          {userCard}
        </aside>

        <div className="min-w-0 flex-1">
          {/* Mobile top bar */}
          <header className="sticky top-0 z-30 flex items-center justify-between border-b border-white/[0.06] bg-ink-950/95 px-4 py-3 lg:hidden">
            <Logo size={32} />
            <button
              type="button"
              aria-label="Open menu"
              aria-expanded={open}
              aria-controls="mobile-nav"
              onClick={() => setOpen(true)}
              className="grid h-10 w-10 place-items-center rounded-xl border border-white/10 bg-white/[0.05] text-fg-soft"
            >
              <span className="sr-only">Menu</span>
              <Icon name="menu" />
            </button>
          </header>

          <main className="mx-auto max-w-6xl px-4 py-8 sm:px-8 sm:py-10">
            <AnimatedOutlet />
          </main>
        </div>
      </div>

      {/* Mobile drawer */}
      <AnimatePresence>
        {open && (
          <>
            <motion.div
              key="scrim"
              className="fixed inset-0 z-40 bg-black/70 lg:hidden"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setOpen(false)}
            />
            <motion.aside
              key="drawer"
              id="mobile-nav"
              aria-label="Main"
              className="fixed inset-y-0 left-0 z-50 flex w-72 max-w-[85vw] flex-col border-r border-white/10 bg-ink-900 p-5 lg:hidden"
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ duration: 0.35, ease: EASE }}
            >
              <div className="mb-8 flex items-center justify-between">
                <Logo size={32} />
                <button
                  type="button"
                  aria-label="Close menu"
                  onClick={() => setOpen(false)}
                  className="grid h-9 w-9 place-items-center rounded-lg text-fg-muted hover:bg-white/10"
                >
                  <span className="sr-only">Close menu</span>
                  <Icon name="close" className="h-5 w-5" />
                </button>
              </div>
              <nav className="flex-1 overflow-y-auto pl-4">
                <NavLinks links={links} idPrefix="mobile" onNavigate={() => setOpen(false)} />
              </nav>
              {userCard}
            </motion.aside>
          </>
        )}
      </AnimatePresence>
    </div>
  );
}
