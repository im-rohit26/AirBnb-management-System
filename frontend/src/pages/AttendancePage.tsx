import React, { useEffect, useState } from "react";
import { ClipboardCheck, History, Trash2 } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { invalidateQueries, useCachedQuery } from "@/lib/queryCache";
import { formatCurrency } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

interface StaffOption {
  id: string;
  full_name: string;
  job_role: string;
  daily_wage: string;
}

interface AttendanceRecord {
  id: string;
  staff_id: string;
  staff_name: string;
  attendance_date: string;
  status: string;
  work_units: string;
  notes?: string;
}

interface SummaryRow {
  staff_id: string;
  full_name: string;
  daily_wage: string;
  total_work_units: string;
  present_days: number;
  half_days: number;
  absent_days: number;
  paid_leave_days: number;
  earned_salary: string;
}

export function AttendancePage() {
  const { can } = useAuth();
  const { toast } = useToast();

  const todayStr = new Date().toISOString().slice(0, 10);
  const monthStartStr = `${todayStr.slice(0, 7)}-01`;

  const [staffId, setStaffId] = useState("");
  const [attDate, setAttDate] = useState(todayStr);
  const [status, setStatus] = useState("present");
  const [notes, setNotes] = useState("");

  const [auditOpen, setAuditOpen] = useState(false);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<AttendanceRecord | null>(null);

  const { data: staffData } = useCachedQuery<StaffOption[]>(
    "staff:list",
    () => apiRequest<StaffOption[]>("/staff"),
    { staleTime: 30_000 }
  );

  const {
    data: recordsData,
    isLoading: recLoading,
    refetch: refetchRecords,
  } = useCachedQuery<AttendanceRecord[]>(
    `attendance:records:${monthStartStr}:${todayStr}`,
    () => apiRequest<AttendanceRecord[]>(`/attendance?date_from=${monthStartStr}&date_to=${todayStr}`),
    { staleTime: 20_000 }
  );

  const {
    data: summaryData,
    isLoading: sumLoading,
    refetch: refetchSummary,
  } = useCachedQuery<SummaryRow[]>(
    `attendance:summary:${monthStartStr}:${todayStr}`,
    () => apiRequest<SummaryRow[]>(`/attendance/summary?date_from=${monthStartStr}&date_to=${todayStr}`),
    { staleTime: 20_000 }
  );

  const staff = staffData || [];
  const records = recordsData || [];
  const summary = summaryData || [];

  useEffect(() => {
    if (staff[0] && !staffId) setStaffId(staff[0].id);
  }, [staff, staffId]);

  const handleMark = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest("/attendance", {
        method: "POST",
        body: JSON.stringify({ staff_id: staffId, attendance_date: attDate, status, notes: notes || null }),
      });
      toast({ title: "Attendance saved", description: "Daily wage work units updated." });
      setNotes("");
      invalidateQueries(["attendance:", "staff:", "staff-payments:", "notifications:", "dashboard:", "reports:"]);
      refetchRecords();
      refetchSummary();
    } catch (err) {
      toast({ variant: "error", title: "Failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const viewAudit = async (attId: string) => {
    setAuditLogs([]);
    setAuditLoading(true);
    setAuditOpen(true);
    try {
      const logs = await apiRequest<any[]>(`/attendance/${attId}/audit`);
      setAuditLogs(logs);
    } finally {
      setAuditLoading(false);
    }
  };

  const handleDeleteAttendance = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/attendance/${deleteTarget.id}`, { method: "DELETE" });
      toast({ title: "Attendance record deleted" });
      invalidateQueries(["attendance:", "staff:", "staff-payments:", "notifications:", "dashboard:", "reports:"]);
      refetchRecords();
      refetchSummary();
    } catch (err) {
      toast({ variant: "error", title: "Could not delete attendance", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Staff Attendance & Daily Wages</h1>
        <p className="text-sm text-slate-500">
          Present = 1.0 day, Half Day = 0.5 day, Absent = 0.0 day. All edits are audit-logged.
        </p>
      </div>

      {can("attendance", "create") && (
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><ClipboardCheck className="h-5 w-5 text-[#0D6E6E]" /> Mark / Edit Attendance</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={handleMark} className="grid grid-cols-1 sm:grid-cols-5 gap-3 items-end">
              <div className="space-y-1">
                <Label>Employee</Label>
                <Select value={staffId} onChange={(e) => setStaffId(e.target.value)}>
                  {staff.map((s) => (
                    <option key={s.id} value={s.id}>{s.full_name} ({formatCurrency(s.daily_wage)}/day)</option>
                  ))}
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Date</Label>
                <Input type="date" required value={attDate} onChange={(e) => setAttDate(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label>Attendance Status</Label>
                <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                  <option value="present">Present (1.0 day)</option>
                  <option value="half_day">Half Day (0.5 day)</option>
                  <option value="absent">Absent (0.0 day)</option>
                  <option value="paid_leave">Paid Leave (1.0 day)</option>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Notes (Optional)</Label>
                <Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Shift / leave note" />
              </div>
              <Button type="submit">Save Attendance</Button>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Monthly Wage Summary */}
      <Card>
        <CardHeader><CardTitle>Month-to-Date Attendance & Earned Wages ({monthStartStr} to {todayStr})</CardTitle></CardHeader>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Employee</th>
                <th className="py-3 px-4 text-right">Daily Wage</th>
                <th className="py-3 px-4 text-right">Present</th>
                <th className="py-3 px-4 text-right">Half Days</th>
                <th className="py-3 px-4 text-right">Absent</th>
                <th className="py-3 px-4 text-right">Total Days Worked</th>
                <th className="py-3 px-4 text-right">Earned Salary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {sumLoading && !summaryData ? (
                Array.from({ length: 4 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 7 }).map((__, col) => (
                      <td key={col} className="py-3 px-4">
                        <Skeleton className={`h-4 ${col === 0 ? "w-28" : "w-16 ml-auto"}`} />
                      </td>
                    ))}
                  </tr>
                ))
              ) : (
                summary.map((row) => (
                <tr key={row.staff_id}>
                  <td className="py-3 px-4 font-medium">{row.full_name}</td>
                  <td className="py-3 px-4 text-right text-xs">{formatCurrency(row.daily_wage)}</td>
                  <td className="py-3 px-4 text-right text-xs">{row.present_days}</td>
                  <td className="py-3 px-4 text-right text-xs">{row.half_days}</td>
                  <td className="py-3 px-4 text-right text-xs">{row.absent_days}</td>
                  <td className="py-3 px-4 text-right font-semibold">{row.total_work_units}</td>
                  <td className="py-3 px-4 text-right font-bold text-emerald-700">{formatCurrency(row.earned_salary)}</td>
                </tr>
              ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Recent Attendance Log */}
      <Card>
        <CardHeader><CardTitle>Attendance Records</CardTitle></CardHeader>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Date</th>
                <th className="py-3 px-4">Employee</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Work Units</th>
                <th className="py-3 px-4">Notes</th>
                <th className="py-3 px-4 text-right">Audit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {recLoading && !recordsData ? (
                Array.from({ length: 5 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 6 }).map((__, col) => (
                      <td key={col} className="py-3 px-4">
                        <Skeleton className={`h-4 ${col === 5 ? "w-16 ml-auto" : "w-24"}`} />
                      </td>
                    ))}
                  </tr>
                ))
              ) : (
                records.map((r) => (
                <tr key={r.id}>
                  <td className="py-2.5 px-4 font-mono">{r.attendance_date}</td>
                  <td className="py-2.5 px-4 font-medium text-slate-900">{r.staff_name}</td>
                  <td className="py-2.5 px-4"><Badge variant={statusBadgeVariant(r.status)}>{r.status.replace("_", " ")}</Badge></td>
                  <td className="py-2.5 px-4 text-right font-semibold">{r.work_units}</td>
                  <td className="py-2.5 px-4 text-slate-500">{r.notes || "—"}</td>
                  <td className="py-2.5 px-4 text-right whitespace-nowrap space-x-1">
                    <Button size="sm" variant="ghost" onClick={() => viewAudit(r.id)}>
                      <History className="h-3.5 w-3.5" /> History
                    </Button>
                    {can("attendance", "delete") && (
                      <Button size="sm" variant="ghost" title="Delete Attendance" onClick={() => setDeleteTarget(r)}>
                        <Trash2 className="h-3.5 w-3.5 text-red-500" />
                      </Button>
                    )}
                  </td>
                </tr>
              ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      <Dialog open={auditOpen} onOpenChange={setAuditOpen}>
        <DialogContent>
          <DialogHeader><DialogTitle>Attendance Audit History</DialogTitle></DialogHeader>
          <div className="space-y-2 text-xs max-h-80 overflow-y-auto">
            {auditLoading ? (
              Array.from({ length: 3 }).map((_, idx) => (
                <Skeleton key={idx} className="h-16 w-full" />
              ))
            ) : auditLogs.length === 0 ? (
              <div className="text-slate-400 py-4 text-center">No audit entries found.</div>
            ) : (
              auditLogs.map((l) => (
                <div key={l.id} className="rounded-lg border p-3 bg-slate-50">
                  <div className="font-semibold text-slate-800">{l.action} • {l.created_at}</div>
                  {l.old_values && <div className="text-slate-500 mt-1">Old: {JSON.stringify(l.old_values)}</div>}
                  {l.new_values && <div className="text-slate-700 mt-0.5">New: {JSON.stringify(l.new_values)}</div>}
                </div>
              ))
            )}
          </div>
        </DialogContent>
      </Dialog>

      <ConfirmDeleteDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title="Delete attendance record?"
        description={`Remove the ${deleteTarget?.status.replace("_", " ") || ""} entry for ${deleteTarget?.staff_name || ""} on ${deleteTarget?.attendance_date || ""}?`}
        onConfirm={handleDeleteAttendance}
      />
    </div>
  );
}
