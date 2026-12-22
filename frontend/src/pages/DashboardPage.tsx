import React, { Suspense, lazy, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  BedDouble,
  CalendarPlus,
  ClipboardCheck,
  DollarSign,
  FilePlus2,
  LogIn,
  LogOut,
  Percent,
  TrendingUp,
  UserPlus,
  Users,
  Wallet,
} from "lucide-react";
import { apiRequest } from "@/lib/api";
import { useCachedQuery } from "@/lib/queryCache";
import { formatCurrency } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ChartCardSkeleton, StatCardsSkeleton } from "@/components/ui/skeleton";

const DashboardCharts = lazy(() =>
  import("@/components/dashboard/DashboardCharts").then((m) => ({ default: m.DashboardCharts }))
);

interface DashboardSummary {
  period: string;
  date_from: string;
  date_to: string;
  currency_symbol: string;
  can_view_financials: boolean;
  stats: {
    total_bookings: number;
    active_guests: number;
    todays_checkins: number;
    todays_checkouts: number;
    available_rooms: number;
    occupied_rooms: number;
    total_rooms: number;
    total_revenue: string | null;
    total_platform_commission: string | null;
    total_staff_payments: string | null;
    net_revenue: string | null;
  };
  monthly_charts: Array<{
    month: string;
    revenue: number;
    commission: number;
    staff_cost: number;
    bookings: number;
    occupancy_rate: number;
  }>;
  source_distribution: Array<{
    source: string;
    raw_source: string;
    bookings: number;
    revenue: number;
  }>;
}

export function DashboardPage() {
  const navigate = useNavigate();
  const { can } = useAuth();
  const [period, setPeriod] = useState("month");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [appliedRange, setAppliedRange] = useState<{ from: string; to: string }>({ from: "", to: "" });

  const effectiveFrom = period === "custom" ? appliedRange.from : "";
  const effectiveTo = period === "custom" ? appliedRange.to : "";
  const canQuery = period !== "custom" || Boolean(effectiveFrom && effectiveTo);

  const qs = new URLSearchParams({ period });
  if (period === "custom" && effectiveFrom && effectiveTo) {
    qs.set("date_from", effectiveFrom);
    qs.set("date_to", effectiveTo);
  }

  const { data, isLoading, isFetching } = useCachedQuery<DashboardSummary>(
    `dashboard:${period}:${effectiveFrom}:${effectiveTo}`,
    () => apiRequest<DashboardSummary>(`/dashboard/summary?${qs.toString()}`),
    { enabled: canQuery, staleTime: 30_000, keepPreviousData: true }
  );
  const loading = isLoading && !data;

  const sym = data?.currency_symbol || "$";
  const s = data?.stats;

  const statCards = [
    { label: "Total Bookings", value: s?.total_bookings ?? 0, icon: CalendarPlus, tone: "text-[#0F2942]" },
    { label: "Active Guests", value: s?.active_guests ?? 0, icon: Users, tone: "text-[#0D6E6E]" },
    { label: "Today's Check-ins", value: s?.todays_checkins ?? 0, icon: LogIn, tone: "text-emerald-600" },
    { label: "Today's Check-outs", value: s?.todays_checkouts ?? 0, icon: LogOut, tone: "text-amber-600" },
    { label: "Available Rooms", value: s?.available_rooms ?? 0, icon: BedDouble, tone: "text-emerald-700" },
    { label: "Occupied Rooms", value: s?.occupied_rooms ?? 0, icon: BedDouble, tone: "text-blue-700" },
  ];

  const financialCards = data?.can_view_financials
    ? [
        { label: "Total Revenue", value: formatCurrency(s?.total_revenue, sym), icon: DollarSign, tone: "text-[#0F2942]" },
        { label: "Platform Commission", value: formatCurrency(s?.total_platform_commission, sym), icon: Percent, tone: "text-amber-700" },
        { label: "Staff Payments", value: formatCurrency(s?.total_staff_payments, sym), icon: Wallet, tone: "text-red-600" },
        { label: "Net Revenue", value: formatCurrency(s?.net_revenue, sym), icon: TrendingUp, tone: "text-emerald-700" },
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Property Overview</h1>
          <p className="text-sm text-slate-500">
            Track bookings, room occupancy, revenue, commissions, and staff costs at a glance.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {[
            { id: "today", label: "Today" },
            { id: "week", label: "This Week" },
            { id: "month", label: "This Month" },
            { id: "year", label: "This Year" },
            { id: "custom", label: "Custom Range" },
          ].map((opt) => (
            <Button
              key={opt.id}
              size="sm"
              variant={period === opt.id ? "default" : "outline"}
              onClick={() => setPeriod(opt.id)}
            >
              {opt.label}
            </Button>
          ))}
        </div>
      </div>

      {period === "custom" && (
        <div className="flex flex-wrap items-center gap-3 bg-white p-3 rounded-xl border border-slate-200">
          <Input type="date" value={customFrom} onChange={(e) => setCustomFrom(e.target.value)} className="w-44" />
          <span className="text-xs text-slate-500">to</span>
          <Input type="date" value={customTo} onChange={(e) => setCustomTo(e.target.value)} className="w-44" />
          <Button
            size="sm"
            onClick={() => setAppliedRange({ from: customFrom, to: customTo })}
            disabled={!customFrom || !customTo}
          >
            Apply Filter
          </Button>
          {isFetching && data && (
            <span className="text-xs text-slate-400 ml-auto">Updating...</span>
          )}
        </div>
      )}

      {/* Quick Actions */}
      <Card>
        <CardContent className="p-4 flex flex-wrap gap-2.5 items-center">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 mr-2">Quick Actions</span>
          {can("bookings", "create") && (
            <Button size="sm" onClick={() => navigate("/bookings?action=new")}>
              <CalendarPlus className="h-4 w-4" /> Add New Booking
            </Button>
          )}
          {can("guests", "create") && (
            <Button size="sm" variant="outline" onClick={() => navigate("/guests?action=new")}>
              <UserPlus className="h-4 w-4" /> Add New Guest
            </Button>
          )}
          {can("invoices", "create") && (
            <Button size="sm" variant="secondary" onClick={() => navigate("/bookings")}>
              <FilePlus2 className="h-4 w-4" /> Generate Invoice
            </Button>
          )}
          {can("staff", "create") && (
            <Button size="sm" variant="outline" onClick={() => navigate("/staff?action=new")}>
              <UserPlus className="h-4 w-4" /> Add Staff Member
            </Button>
          )}
          {can("attendance", "create") && (
            <Button size="sm" variant="outline" onClick={() => navigate("/attendance")}>
              <ClipboardCheck className="h-4 w-4" /> Record Attendance
            </Button>
          )}
          {can("staff_payments", "create") && (
            <Button size="sm" variant="outline" onClick={() => navigate("/staff-payments?action=new")}>
              <Wallet className="h-4 w-4" /> Record Staff Payment
            </Button>
          )}
        </CardContent>
      </Card>

      {/* Stat Cards */}
      {loading ? (
        <StatCardsSkeleton count={10} colsClass="grid-cols-2 sm:grid-cols-3 lg:grid-cols-5" />
      ) : (
        <div className={`grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4 transition-opacity ${isFetching ? "opacity-80" : ""}`}>
          {[...statCards, ...financialCards].map((c) => {
            const Icon = c.icon;
            return (
              <Card key={c.label} className="hover:shadow-md transition-shadow">
                <CardContent className="p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium text-slate-500">{c.label}</span>
                    <Icon className={`h-4 w-4 ${c.tone}`} />
                  </div>
                  <div className={`mt-2 text-2xl font-bold ${c.tone}`}>{c.value}</div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* Charts (lazy-loaded separately from KPI cards) */}
      {loading ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <ChartCardSkeleton />
          <ChartCardSkeleton />
          <ChartCardSkeleton />
          <ChartCardSkeleton />
        </div>
      ) : (
        <Suspense
          fallback={
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <ChartCardSkeleton />
              <ChartCardSkeleton />
            </div>
          }
        >
          <DashboardCharts data={data} />
        </Suspense>
      )}
    </div>
  );
}
