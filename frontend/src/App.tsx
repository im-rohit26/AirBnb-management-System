import React, { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "@/contexts/AuthContext";
import { ToastProvider } from "@/components/ui/toast";
import { AppLayout } from "@/components/layout/AppLayout";
import { pageLoaders } from "@/lib/routePrefetch";
import {
  AppShellSkeleton,
  CalendarGridSkeleton,
  DashboardSkeleton,
  DetailPageSkeleton,
  FinancialReportsSkeleton,
  LoginSkeleton,
  PropertiesRoomsSkeleton,
  SettingsSkeleton,
  TablePageSkeleton,
} from "@/components/ui/skeleton";

const LoginPage = lazy(pageLoaders.login);
const DashboardPage = lazy(pageLoaders.dashboard);
const BookingsPage = lazy(pageLoaders.bookings);
const BookingDetailPage = lazy(pageLoaders.bookingDetail);
const CalendarPage = lazy(pageLoaders.calendar);
const GuestsPage = lazy(pageLoaders.guests);
const PropertiesRoomsPage = lazy(pageLoaders.properties);
const InvoicesPage = lazy(pageLoaders.invoices);
const PaymentsPage = lazy(pageLoaders.payments);
const StaffPage = lazy(pageLoaders.staff);
const AttendancePage = lazy(pageLoaders.attendance);
const StaffPaymentsPage = lazy(pageLoaders.staffPayments);
const ExpensesPage = lazy(pageLoaders.expenses);
const FinancialReportsPage = lazy(pageLoaders.reports);
const UsersManagementPage = lazy(pageLoaders.users);
const SettingsPage = lazy(pageLoaders.settings);

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) {
    return <AppShellSkeleton />;
  }
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function PermissionGuard({
  module,
  ownerOnly,
  children,
}: {
  module: string;
  ownerOnly?: boolean;
  children: React.ReactNode;
}) {
  const { can, isOwner } = useAuth();
  if (ownerOnly && !isOwner) return <Navigate to="/" replace />;
  if (!ownerOnly && !can(module, "view")) return <Navigate to="/" replace />;
  return <>{children}</>;
}

function LazyRoute({
  fallback,
  children,
}: {
  fallback: React.ReactNode;
  children: React.ReactNode;
}) {
  return <Suspense fallback={fallback}>{children}</Suspense>;
}

export function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route
              path="/login"
              element={
                <LazyRoute fallback={<LoginSkeleton />}>
                  <LoginPage />
                </LazyRoute>
              }
            />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <AppLayout />
                </ProtectedRoute>
              }
            >
              <Route
                index
                element={
                  <LazyRoute fallback={<DashboardSkeleton />}>
                    <DashboardPage />
                  </LazyRoute>
                }
              />
              <Route
                path="bookings"
                element={
                  <PermissionGuard module="bookings">
                    <LazyRoute fallback={<TablePageSkeleton filterControls={4} columns={9} />}>
                      <BookingsPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="bookings/:id"
                element={
                  <PermissionGuard module="bookings">
                    <LazyRoute fallback={<DetailPageSkeleton />}>
                      <BookingDetailPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="calendar"
                element={
                  <PermissionGuard module="calendar">
                    <LazyRoute fallback={<CalendarGridSkeleton />}>
                      <CalendarPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="guests"
                element={
                  <PermissionGuard module="guests">
                    <LazyRoute fallback={<TablePageSkeleton filterControls={2} columns={6} />}>
                      <GuestsPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="properties"
                element={
                  <PermissionGuard module="rooms">
                    <LazyRoute fallback={<PropertiesRoomsSkeleton />}>
                      <PropertiesRoomsPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="invoices"
                element={
                  <PermissionGuard module="invoices">
                    <LazyRoute fallback={<TablePageSkeleton statCards={4} filterControls={5} columns={8} />}>
                      <InvoicesPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="payments"
                element={
                  <LazyRoute fallback={<TablePageSkeleton statCards={4} filterControls={4} columns={7} />}>
                    <PaymentsPage />
                  </LazyRoute>
                }
              />
              <Route
                path="staff"
                element={
                  <PermissionGuard module="staff">
                    <LazyRoute fallback={<TablePageSkeleton filterControls={0} columns={6} />}>
                      <StaffPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="attendance"
                element={
                  <PermissionGuard module="attendance">
                    <LazyRoute fallback={<TablePageSkeleton filterControls={3} columns={5} />}>
                      <AttendancePage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="staff-payments"
                element={
                  <PermissionGuard module="staff_payments">
                    <LazyRoute fallback={<TablePageSkeleton statCards={3} filterControls={0} columns={8} />}>
                      <StaffPaymentsPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="expenses"
                element={
                  <PermissionGuard module="expenses">
                    <LazyRoute fallback={<TablePageSkeleton statCards={3} filterControls={2} columns={6} />}>
                      <ExpensesPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="reports"
                element={
                  <PermissionGuard module="reports">
                    <LazyRoute fallback={<FinancialReportsSkeleton />}>
                      <FinancialReportsPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="users"
                element={
                  <PermissionGuard module="users" ownerOnly>
                    <LazyRoute fallback={<TablePageSkeleton filterControls={0} columns={5} />}>
                      <UsersManagementPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
              <Route
                path="settings"
                element={
                  <PermissionGuard module="settings">
                    <LazyRoute fallback={<SettingsSkeleton />}>
                      <SettingsPage />
                    </LazyRoute>
                  </PermissionGuard>
                }
              />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  );
}

export default App;
