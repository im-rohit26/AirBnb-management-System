import { apiRequest, getAccessToken } from "@/lib/api";
import { prefetchQuery, setQueryData } from "@/lib/queryCache";

export const pageLoaders = {
  login: () => import("@/pages/LoginPage").then((m) => ({ default: m.LoginPage })),
  dashboard: () => import("@/pages/DashboardPage").then((m) => ({ default: m.DashboardPage })),
  bookings: () => import("@/pages/BookingsPage").then((m) => ({ default: m.BookingsPage })),
  bookingDetail: () => import("@/pages/BookingDetailPage").then((m) => ({ default: m.BookingDetailPage })),
  calendar: () => import("@/pages/CalendarPage").then((m) => ({ default: m.CalendarPage })),
  guests: () => import("@/pages/GuestsPage").then((m) => ({ default: m.GuestsPage })),
  properties: () => import("@/pages/PropertiesRoomsPage").then((m) => ({ default: m.PropertiesRoomsPage })),
  invoices: () => import("@/pages/InvoicesPage").then((m) => ({ default: m.InvoicesPage })),
  payments: () => import("@/pages/PaymentsPage").then((m) => ({ default: m.PaymentsPage })),
  staff: () => import("@/pages/StaffPage").then((m) => ({ default: m.StaffPage })),
  attendance: () => import("@/pages/AttendancePage").then((m) => ({ default: m.AttendancePage })),
  staffPayments: () => import("@/pages/StaffPaymentsPage").then((m) => ({ default: m.StaffPaymentsPage })),
  expenses: () => import("@/pages/ExpensesPage").then((m) => ({ default: m.ExpensesPage })),
  reports: () => import("@/pages/FinancialReportsPage").then((m) => ({ default: m.FinancialReportsPage })),
  users: () => import("@/pages/UsersManagementPage").then((m) => ({ default: m.UsersManagementPage })),
  settings: () => import("@/pages/SettingsPage").then((m) => ({ default: m.SettingsPage })),
};

const prefetchedRoutes = new Set<string>();

let bootstrapPromise: Promise<any | null> | null = null;
let bootstrapConsumed = false;

export function consumeBootUser(): Promise<any | null> | null {
  if (bootstrapConsumed || !bootstrapPromise) return null;
  bootstrapConsumed = true;
  return bootstrapPromise;
}

export function bootPrefetch(): void {
  if (!getAccessToken()) return;
  const path = typeof window !== "undefined" ? window.location.pathname : "/";
  prefetchRoute(path);

  if (!bootstrapPromise) {
    bootstrapPromise = apiRequest<{
      user?: any;
      properties?: any[];
      dashboard?: any;
      notifications?: { items: any[] };
    }>("/bootstrap")
      .then((res) => {
        if (res.user) {
          try {
            localStorage.setItem("pms_cached_user", JSON.stringify(res.user));
          } catch {
            // ignore storage errors
          }
        }
        if (res.properties) setQueryData("properties:list", res.properties);
        if (res.dashboard) setQueryData("dashboard:month::", res.dashboard);
        if (res.notifications) setQueryData("notifications:list", res.notifications);
        return res.user ?? null;
      })
      .catch(() => null);
  }
}

export function prefetchRoute(to: string): void {
  if (!prefetchedRoutes.has(to)) {
    prefetchedRoutes.add(to);
  }

  switch (to) {
    case "/":
      pageLoaders.dashboard();
      prefetchQuery("dashboard:month::", () => apiRequest("/dashboard/summary?period=month"), 30_000);
      break;
    case "/bookings":
      pageLoaders.bookings();
      prefetchQuery("bookings:::", () => apiRequest("/bookings?"), 20_000);
      prefetchQuery("properties:list", () => apiRequest("/properties"), 120_000);
      break;
    case "/calendar":
      pageLoaders.calendar();
      break;
    case "/guests":
      pageLoaders.guests();
      prefetchQuery("guests:", () => apiRequest("/guests"), 30_000);
      break;
    case "/properties":
      pageLoaders.properties();
      prefetchQuery("properties:list", () => apiRequest("/properties"), 120_000);
      break;
    case "/invoices":
      pageLoaders.invoices();
      prefetchQuery("invoices:::::", () => apiRequest("/invoices?"), 20_000);
      break;
    case "/payments":
      pageLoaders.payments();
      prefetchQuery("payments:all::::", () => apiRequest("/payments?period=all"), 20_000);
      break;
    case "/staff":
      pageLoaders.staff();
      prefetchQuery("staff:list", () => apiRequest("/staff"), 30_000);
      prefetchQuery("properties:list", () => apiRequest("/properties"), 120_000);
      break;
    case "/attendance":
      pageLoaders.attendance();
      prefetchQuery("staff:list", () => apiRequest("/staff"), 30_000);
      break;
    case "/staff-payments":
      pageLoaders.staffPayments();
      prefetchQuery("staff-payments:list", () => apiRequest("/staff-payments"), 30_000);
      prefetchQuery("staff:list", () => apiRequest("/staff"), 30_000);
      break;
    case "/expenses":
      pageLoaders.expenses();
      prefetchQuery("expenses:", () => apiRequest("/expenses"), 30_000);
      prefetchQuery("properties:list", () => apiRequest("/properties"), 120_000);
      break;
    case "/reports":
      pageLoaders.reports();
      break;
    case "/users":
      pageLoaders.users();
      prefetchQuery("users:list", () => apiRequest("/users"), 30_000);
      break;
    case "/settings":
      pageLoaders.settings();
      prefetchQuery("properties:list", () => apiRequest("/properties"), 120_000);
      break;
    default:
      break;
  }
}
