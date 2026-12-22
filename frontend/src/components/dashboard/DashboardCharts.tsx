import React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export interface DashboardChartsData {
  can_view_financials: boolean;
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

const PIE_COLORS = ["#0F2942", "#0D6E6E", "#2563EB", "#D97706", "#059669", "#7C3AED"];

export function DashboardCharts({ data }: { data?: DashboardChartsData }) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      {data?.can_view_financials && (
        <Card>
          <CardHeader>
            <CardTitle>Monthly Revenue vs Platform Commission</CardTitle>
          </CardHeader>
          <CardContent className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.monthly_charts}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="month" fontSize={12} />
                <YAxis fontSize={12} />
                <Tooltip />
                <Bar dataKey="revenue" name="Revenue" fill="#0F2942" radius={[4, 4, 0, 0]} />
                <Bar dataKey="commission" name="Commission" fill="#D97706" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Booking Source Distribution</CardTitle>
        </CardHeader>
        <CardContent className="h-72">
          {data?.source_distribution?.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data.source_distribution}
                  dataKey="bookings"
                  nameKey="source"
                  cx="50%"
                  cy="50%"
                  outerRadius={90}
                  label={(e) => `${e.source} (${e.bookings})`}
                >
                  {data.source_distribution.map((_, idx) => (
                    <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          ) : (
            <div className="h-full flex items-center justify-center text-sm text-slate-400">
              No bookings recorded in this period.
            </div>
          )}
        </CardContent>
      </Card>

      {data?.can_view_financials && (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Monthly Booking Trends & Occupancy Rate (%)</CardTitle>
            </CardHeader>
            <CardContent className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.monthly_charts}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="month" fontSize={12} />
                  <YAxis fontSize={12} />
                  <Tooltip />
                  <Line type="monotone" dataKey="bookings" name="Bookings" stroke="#0F2942" strokeWidth={2.5} />
                  <Line type="monotone" dataKey="occupancy_rate" name="Occupancy %" stroke="#0D6E6E" strokeWidth={2.5} />
                </LineChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Monthly Staff Expenditure</CardTitle>
            </CardHeader>
            <CardContent className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.monthly_charts}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="month" fontSize={12} />
                  <YAxis fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="staff_cost" name="Staff Wages Paid" fill="#0D6E6E" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
