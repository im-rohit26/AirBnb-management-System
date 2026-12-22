import React, { useState } from "react";
import { Download } from "lucide-react";
import { apiRequest, fetchAuthorizedBlob } from "@/lib/api";
import { useCachedQuery } from "@/lib/queryCache";
import { formatCurrency } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton, StatCardsSkeleton } from "@/components/ui/skeleton";

interface ReportResponse {
  report_type: string;
  date_from: string;
  date_to: string;
  overview: {
    gross_booking_revenue: string;
    platform_commission: string;
    net_booking_revenue: string;
    direct_booking_revenue: string;
    ota_booking_revenue: string;
    staff_expenses: string;
    additional_expenses: string;
    total_collected_payments: string;
    outstanding_guest_payments: string;
    net_profit: string;
  };
  columns: string[];
  rows: string[][];
}

const REPORT_TYPES = [
  { id: "daily_revenue", label: "1. Daily Revenue Report" },
  { id: "weekly_revenue", label: "2. Weekly Revenue Report" },
  { id: "monthly_revenue", label: "3. Monthly Revenue Report" },
  { id: "yearly_revenue", label: "4. Yearly Revenue Report" },
  { id: "booking_source_performance", label: "5. Booking Source Performance" },
  { id: "platform_commission", label: "6. Platform Commission Report" },
  { id: "room_occupancy", label: "7. Room Occupancy Report" },
  { id: "staff_salary", label: "8. Staff Salary Report" },
  { id: "outstanding_payments", label: "9. Outstanding Payment Report" },
  { id: "invoices", label: "10. Invoice Report" },
];

export function FinancialReportsPage() {
  const { can } = useAuth();
  const [reportType, setReportType] = useState("booking_source_performance");
  const todayStr = new Date().toISOString().slice(0, 10);
  const yearStart = `${todayStr.slice(0, 4)}-01-01`;
  const [dateFrom, setDateFrom] = useState(yearStart);
  const [dateTo, setDateTo] = useState(todayStr);
  const [appliedRange, setAppliedRange] = useState({ from: yearStart, to: todayStr });

  const { data, isLoading, isFetching, refetch } = useCachedQuery<ReportResponse>(
    `reports:${reportType}:${appliedRange.from}:${appliedRange.to}`,
    () =>
      apiRequest<ReportResponse>(
        `/reports/${reportType}?date_from=${appliedRange.from}&date_to=${appliedRange.to}`
      ),
    { staleTime: 30_000, keepPreviousData: true }
  );

  const loading = isLoading && !data;

  const runReport = () => {
    if (appliedRange.from === dateFrom && appliedRange.to === dateTo) {
      refetch();
    } else {
      setAppliedRange({ from: dateFrom, to: dateTo });
    }
  };

  const exportFile = async (fmt: "csv" | "pdf") => {
    const blob = await fetchAuthorizedBlob(
      `/reports/${reportType}/export?format=${fmt}&date_from=${dateFrom}&date_to=${dateTo}`
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${reportType}_${dateFrom}_${dateTo}.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const ov = data?.overview;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Financial Reports & Exports</h1>
          <p className="text-sm text-slate-500">
            Clear separation of gross booking value, cash collected, platform commissions, and net profit.
          </p>
        </div>
        {can("reports", "export") && (
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={() => exportFile("csv")}>
              <Download className="h-4 w-4" /> Export CSV
            </Button>
            <Button size="sm" variant="secondary" onClick={() => exportFile("pdf")}>
              <Download className="h-4 w-4" /> Export PDF
            </Button>
          </div>
        )}
      </div>

      {/* Filters */}
      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3 items-center">
          <Select className="w-72" value={reportType} onChange={(e) => setReportType(e.target.value)}>
            {REPORT_TYPES.map((r) => (
              <option key={r.id} value={r.id}>{r.label}</option>
            ))}
          </Select>
          <Input type="date" className="w-40" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          <span className="text-xs text-slate-500">to</span>
          <Input type="date" className="w-40" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          <Button variant="outline" onClick={runReport}>
            {isFetching ? "Running..." : "Run Report"}
          </Button>
        </CardContent>
      </Card>

      {/* Financial Overview Strip */}
      {loading ? (
        <StatCardsSkeleton count={10} colsClass="grid-cols-2 md:grid-cols-5" />
      ) : ov && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          {[
            ["Gross Booking Value", ov.gross_booking_revenue, "text-[#0F2942]"],
            ["Cash Collected", ov.total_collected_payments, "text-emerald-700"],
            ["Platform Commission", ov.platform_commission, "text-amber-700"],
            ["Net Booking Revenue", ov.net_booking_revenue, "text-[#0D6E6E]"],
            ["Outstanding Guest Due", ov.outstanding_guest_payments, "text-orange-700"],
            ["Direct Booking Rev", ov.direct_booking_revenue, "text-slate-800"],
            ["OTA Booking Rev", ov.ota_booking_revenue, "text-slate-800"],
            ["Staff Wages Paid", ov.staff_expenses, "text-red-700"],
            ["Other Expenses", ov.additional_expenses, "text-red-700"],
            ["Net Profit", ov.net_profit, "text-emerald-800"],
          ].map(([label, val, cls]) => (
            <Card key={label}>
              <CardContent className="p-3.5">
                <div className="text-[11px] text-slate-500">{label}</div>
                <div className={`text-lg font-bold mt-1 ${cls}`}>{formatCurrency(val)}</div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Report Table */}
      <Card>
        <CardHeader>
          <CardTitle>{REPORT_TYPES.find((r) => r.id === reportType)?.label}</CardTitle>
        </CardHeader>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                {(data?.columns.length ? data.columns : ["Column 1", "Column 2", "Column 3", "Column 4", "Column 5"]).map((col) => (
                  <th key={col} className="py-3 px-4">{col}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {loading ? (
                Array.from({ length: 6 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 5 }).map((__, col) => (
                      <td key={col} className="py-3 px-4">
                        <Skeleton className="h-4 w-24" />
                      </td>
                    ))}
                  </tr>
                ))
              ) : data?.rows.length ? (
                data.rows.map((row, idx) => (
                  <tr key={idx} className="hover:bg-slate-50/70">
                    {row.map((cell, ci) => (
                      <td key={ci} className="py-2.5 px-4">{cell}</td>
                    ))}
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={data?.columns.length || 4} className="py-8 text-center text-slate-400">
                    No records found for this date range.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
