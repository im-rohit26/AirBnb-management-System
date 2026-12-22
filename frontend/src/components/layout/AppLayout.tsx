import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Bell,
  Building2,
  CalendarDays,
  CalendarRange,
  ClipboardCheck,
  CreditCard,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  PieChart,
  Receipt,
  Settings,
  ShieldCheck,
  Users,
  UserCog,
  Wallet,
  X,
} from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { apiRequest } from "@/lib/api";
import { useCachedQuery } from "@/lib/queryCache";
import { prefetchRoute } from "@/lib/routePrefetch";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

interface NavItem {
  label: string;
  to: string;
  icon: React.ComponentType<{ className?: string }>;
  module: string;
  ownerOnly?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", to: "/", icon: LayoutDashboard, module: "dashboard" },
  { label: "Bookings", to: "/bookings", icon: CalendarDays, module: "bookings" },
  { label: "Calendar", to: "/calendar", icon: CalendarRange, module: "calendar" },
  { label: "Guests", to: "/guests", icon: Users, module: "guests" },
  { label: "Properties & Rooms", to: "/properties", icon: Building2, module: "rooms" },
  { label: "Invoices", to: "/invoices", icon: FileText, module: "invoices" },
  { label: "Payments", to: "/payments", icon: CreditCard, module: "payments" },
  { label: "Staff", to: "/staff", icon: UserCog, module: "staff" },
  { label: "Attendance", to: "/attendance", icon: ClipboardCheck, module: "attendance" },
  { label: "Staff Payments", to: "/staff-payments", icon: Wallet, module: "staff_payments" },
  { label: "Expenses", to: "/expenses", icon: Receipt, module: "expenses" },
  { label: "Financial Reports", to: "/reports", icon: PieChart, module: "reports" },
  { label: "User Management", to: "/users", icon: ShieldCheck, module: "users", ownerOnly: true },
  { label: "Settings", to: "/settings", icon: Settings, module: "settings" },
];

interface NotificationItem {
  id: string;
  type: string;
  title: string;
  message: string;
  severity: "info" | "warning" | "urgent";
}

export function AppLayout() {
  const { user, logout, can, isOwner } = useAuth();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifEnabled, setNotifEnabled] = useState(false);

  useEffect(() => {
    const id = setTimeout(() => setNotifEnabled(true), 250);
    return () => clearTimeout(id);
  }, []);

  const { data: notifData } = useCachedQuery<{ items: NotificationItem[] }>(
    "notifications:list",
    () => apiRequest<{ items: NotificationItem[] }>("/notifications"),
    { enabled: notifEnabled, staleTime: 45_000 }
  );
  const notifications = notifData?.items || [];

  const visibleNav = NAV_ITEMS.filter((item) => {
    if (item.ownerOnly) return isOwner;
    if (item.module === "rooms") return can("rooms", "view") || can("properties", "view");
    if (item.module === "payments") {
      return can("payments", "view") || can("invoices", "view") || can("bookings", "view");
    }
    return can(item.module, "view");
  });

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  return (
    <div className="min-h-screen flex bg-slate-50">
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 bg-[#0F2942] text-slate-100 flex flex-col transition-transform duration-200 lg:static lg:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="h-16 px-4 flex items-center justify-between border-b border-white/10">
          <div className="flex items-center gap-3 min-w-0">
            <img
              src="/logo.jpeg"
              alt="EasyStay Namibia"
              className="h-9 w-9 rounded-lg object-cover bg-white p-0.5 shrink-0 shadow-sm"
            />
            <div className="min-w-0">
              <div className="text-sm font-bold tracking-tight text-white truncate">EasyStay Namibia</div>
              <div className="text-[11px] text-slate-300 truncate">Billing & Property PMS</div>
            </div>
          </div>
          <button onClick={() => setSidebarOpen(false)} className="lg:hidden text-slate-300 hover:text-white">
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
          {visibleNav.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                onMouseEnter={() => prefetchRoute(item.to)}
                onFocus={() => prefetchRoute(item.to)}
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-[#0D9488] text-white shadow-sm"
                      : "text-slate-300 hover:bg-white/10 hover:text-white"
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="p-4 border-t border-white/10">
          <div className="flex items-center gap-3 mb-3">
            <div className="h-9 w-9 rounded-full bg-white/15 flex items-center justify-center text-xs font-semibold text-white">
              {user?.full_name?.slice(0, 2).toUpperCase() || "AD"}
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-white truncate">{user?.full_name}</p>
              <p className="text-[11px] text-slate-300 truncate">{user?.role_display_name}</p>
            </div>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-2 rounded-lg bg-white/10 hover:bg-white/20 px-3 py-2 text-xs font-medium text-white transition"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 bg-white border-b border-slate-200 px-4 lg:px-8 flex items-center justify-between sticky top-0 z-30">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden p-2 rounded-lg text-slate-600 hover:bg-slate-100"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="text-xs font-medium text-slate-500 hidden sm:inline">
              EasyStay Namibia — Property, Invoicing & Payments Portal
            </span>
          </div>

          <div className="flex items-center gap-3 relative">
            <Button
              variant="outline"
              size="sm"
              className="relative"
              onClick={() => setNotifOpen((o) => !o)}
            >
              <Bell className="h-4 w-4" />
              <span className="hidden sm:inline">Reminders</span>
              {notifications.length > 0 && (
                <span className="ml-1 inline-flex items-center justify-center rounded-full bg-amber-500 text-white text-[10px] font-bold h-4 min-w-[16px] px-1">
                  {notifications.length}
                </span>
              )}
            </Button>

            {notifOpen && (
              <div className="absolute right-0 top-12 w-80 sm:w-96 rounded-xl border border-slate-200 bg-white shadow-xl z-50 p-3 max-h-96 overflow-y-auto">
                <div className="flex items-center justify-between pb-2 mb-2 border-b">
                  <span className="text-sm font-semibold text-slate-900">Notifications & Reminders</span>
                  <button onClick={() => setNotifOpen(false)} className="text-xs text-slate-400 hover:text-slate-700">
                    Close
                  </button>
                </div>
                {notifications.length === 0 ? (
                  <p className="text-xs text-slate-500 py-4 text-center">No active alerts right now.</p>
                ) : (
                  <div className="space-y-2">
                    {notifications.map((n) => (
                      <div key={n.id} className="rounded-lg border border-slate-100 bg-slate-50 p-2.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-slate-900">{n.title}</span>
                          <Badge
                            variant={
                              n.severity === "urgent" ? "danger" : n.severity === "warning" ? "warning" : "navy"
                            }
                          >
                            {n.severity}
                          </Badge>
                        </div>
                        <p className="text-xs text-slate-600 mt-1">{n.message}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-8 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
