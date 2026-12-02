import { Route, Routes } from 'react-router-dom';
import { RequireRole, RoleRedirect } from './auth/RequireRole';
import { AppLayout } from './components/layout/AppLayout';
import { AdminApplicationsPage } from './pages/admin/AdminApplicationsPage';
import { AdminClaimDetailPage, AdminClaimsPage } from './pages/admin/AdminClaimsPages';
import { AdminCustomersPage } from './pages/admin/AdminCustomersPage';
import { AdminDashboardPage } from './pages/admin/AdminDashboardPage';
import { AdminPaymentsPage } from './pages/admin/AdminPaymentsPage';
import { AdminUsersPage } from './pages/admin/AdminUsersPage';
import { AgentHomePage } from './pages/agent/AgentHomePage';
import { LoginPage } from './pages/auth/LoginPage';
import { RegisterPage } from './pages/auth/RegisterPage';
import { ClaimDetailPage, ClaimsPage, NewClaimPage } from './pages/client/ClaimsPages';
import { DashboardPage } from './pages/client/DashboardPage';
import { PayPage } from './pages/client/PayPage';
import { PaymentsPage } from './pages/client/PaymentsPage';
import { PoliciesPage, PolicyDetailPage } from './pages/client/PoliciesPage';
import { ProductsPage } from './pages/client/ProductsPage';
import { ProfilePage } from './pages/client/ProfilePage';
import { QuotesPage } from './pages/client/QuotesPage';
import { ChatPage } from './features/chat/ChatPage';
import { NotFoundPage } from './pages/NotFoundPage';

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/" element={<RoleRedirect />} />

      <Route
        element={
          <RequireRole roles={['CLIENT']}>
            <AppLayout />
          </RequireRole>
        }
      >
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/assistant" element={<ChatPage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/products" element={<ProductsPage />} />
        <Route path="/quotes" element={<QuotesPage />} />
        <Route path="/policies" element={<PoliciesPage />} />
        <Route path="/policies/:id" element={<PolicyDetailPage />} />
        <Route path="/policies/:id/pay" element={<PayPage />} />
        <Route path="/claims" element={<ClaimsPage />} />
        <Route path="/claims/new" element={<NewClaimPage />} />
        <Route path="/claims/:id" element={<ClaimDetailPage />} />
        <Route path="/payments" element={<PaymentsPage />} />
      </Route>

      <Route
        path="/admin"
        element={
          <RequireRole roles={['ADMIN']}>
            <AppLayout />
          </RequireRole>
        }
      >
        <Route index element={<AdminDashboardPage />} />
        <Route path="customers" element={<AdminCustomersPage />} />
        <Route path="applications" element={<AdminApplicationsPage />} />
        <Route path="claims" element={<AdminClaimsPage />} />
        <Route path="claims/:id" element={<AdminClaimDetailPage />} />
        <Route path="payments" element={<AdminPaymentsPage />} />
        <Route path="users" element={<AdminUsersPage />} />
        <Route path="assistant" element={<ChatPage />} />
      </Route>

      <Route
        path="/agent"
        element={
          <RequireRole roles={['AGENT']}>
            <AppLayout />
          </RequireRole>
        }
      >
        <Route index element={<AgentHomePage />} />
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
