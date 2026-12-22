import React, { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Edit3, Plus, Trash2, UserCog } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { invalidateQueries, useCachedQuery } from "@/lib/queryCache";
import { formatCurrency } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

interface StaffRow {
  id: string;
  property_id: string;
  full_name: string;
  phone: string;
  email?: string;
  address?: string;
  job_role: string;
  joining_date: string;
  employment_status: string;
  daily_wage: string;
  payment_preference: string;
  bank_details?: string;
  emergency_contact?: string;
  notes?: string;
  total_days_worked: string;
  total_paid: string;
  latest_remaining_balance: string;
}

export function StaffPage() {
  const { can } = useAuth();
  const { toast } = useToast();
  const [searchParams] = useSearchParams();

  const [modalOpen, setModalOpen] = useState(searchParams.get("action") === "new");
  const [editing, setEditing] = useState<StaffRow | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<StaffRow | null>(null);

  const [form, setForm] = useState({
    full_name: "",
    phone: "",
    email: "",
    address: "",
    job_role: "housekeeper",
    joining_date: new Date().toISOString().slice(0, 10),
    employment_status: "active",
    daily_wage: "25.00",
    payment_preference: "monthly",
    bank_details: "",
    emergency_contact: "",
    notes: "",
  });

  const {
    data: staffData,
    isLoading,
    refetch,
  } = useCachedQuery<StaffRow[]>(
    "staff:list",
    () => apiRequest<StaffRow[]>("/staff"),
    { staleTime: 30_000 }
  );

  const { data: propertiesData } = useCachedQuery<Array<{ id: string; currency_symbol: string }>>(
    "properties:list",
    () => apiRequest<Array<{ id: string; currency_symbol: string }>>("/properties"),
    { staleTime: 120_000 }
  );

  const staff = staffData || [];
  const propertyId = propertiesData?.[0]?.id || "";
  const sym = propertiesData?.[0]?.currency_symbol || "$";
  const loading = isLoading && !staffData;

  const openModal = (row?: StaffRow) => {
    if (row) {
      setEditing(row);
      setForm({
        full_name: row.full_name,
        phone: row.phone,
        email: row.email || "",
        address: row.address || "",
        job_role: row.job_role,
        joining_date: row.joining_date,
        employment_status: row.employment_status,
        daily_wage: row.daily_wage,
        payment_preference: row.payment_preference,
        bank_details: row.bank_details || "",
        emergency_contact: row.emergency_contact || "",
        notes: row.notes || "",
      });
    } else {
      setEditing(null);
      setForm({
        full_name: "",
        phone: "",
        email: "",
        address: "",
        job_role: "housekeeper",
        joining_date: new Date().toISOString().slice(0, 10),
        employment_status: "active",
        daily_wage: "25.00",
        payment_preference: "monthly",
        bank_details: "",
        emergency_contact: "",
        notes: "",
      });
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const body = { ...form, property_id: propertyId };
      if (editing) {
        await apiRequest(`/staff/${editing.id}`, { method: "PATCH", body: JSON.stringify(body) });
        toast({ title: "Staff member updated" });
      } else {
        await apiRequest("/staff", { method: "POST", body: JSON.stringify(body) });
        toast({ title: "Staff member added" });
      }
      setModalOpen(false);
      invalidateQueries(["staff:", "attendance:", "staff-payments:", "notifications:", "dashboard:", "reports:"]);
      refetch();
    } catch (err) {
      toast({ variant: "error", title: "Could not save staff", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const handleDeleteStaff = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/staff/${deleteTarget.id}`, { method: "DELETE" });
      toast({ title: "Staff member archived" });
      invalidateQueries(["staff:", "attendance:", "staff-payments:", "notifications:", "dashboard:", "reports:"]);
      refetch();
    } catch (err) {
      toast({ variant: "error", title: "Could not delete staff member", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Staff & Employees</h1>
          <p className="text-sm text-slate-500">Manage employees, daily wage rates, and payment schedules.</p>
        </div>
        {can("staff", "create") && (
          <Button onClick={() => openModal()}><Plus className="h-4 w-4" /> Add Staff Member</Button>
        )}
      </div>

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Employee</th>
                <th className="py-3 px-4">Role</th>
                <th className="py-3 px-4">Schedule</th>
                <th className="py-3 px-4 text-right">Daily Wage</th>
                <th className="py-3 px-4 text-right">Days Worked</th>
                <th className="py-3 px-4 text-right">Total Paid</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                Array.from({ length: 5 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 8 }).map((__, col) => (
                      <td key={col} className="py-3.5 px-4">
                        <Skeleton className={`h-4 ${col === 7 ? "w-16 ml-auto" : "w-24"}`} />
                      </td>
                    ))}
                  </tr>
                ))
              ) : staff.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-slate-500">No staff members added yet.</td>
                </tr>
              ) : (
                staff.map((s) => (
                <tr key={s.id} className="hover:bg-slate-50/80">
                  <td className="py-3 px-4">
                    <div className="font-medium text-slate-900 flex items-center gap-2">
                      <UserCog className="h-4 w-4 text-[#0D6E6E]" />
                      {s.full_name}
                    </div>
                    <div className="text-xs text-slate-500">{s.phone}</div>
                  </td>
                  <td className="py-3 px-4 text-xs capitalize">{s.job_role.replace("_", " ")}</td>
                  <td className="py-3 px-4 text-xs capitalize">{s.payment_preference}</td>
                  <td className="py-3 px-4 text-right font-semibold text-[#0F2942]">{formatCurrency(s.daily_wage, sym)}/day</td>
                  <td className="py-3 px-4 text-right text-xs">{s.total_days_worked}</td>
                  <td className="py-3 px-4 text-right text-xs font-medium">{formatCurrency(s.total_paid, sym)}</td>
                  <td className="py-3 px-4"><Badge variant={statusBadgeVariant(s.employment_status)}>{s.employment_status}</Badge></td>
                  <td className="py-3 px-4 text-right space-x-1 whitespace-nowrap">
                    {can("staff", "edit") && (
                      <Button size="sm" variant="outline" onClick={() => openModal(s)}>
                        <Edit3 className="h-3.5 w-3.5" /> Edit
                      </Button>
                    )}
                    {can("staff", "delete") && (
                      <Button size="sm" variant="ghost" title="Delete Staff Member" onClick={() => setDeleteTarget(s)}>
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

      <Dialog open={modalOpen} onOpenChange={setModalOpen}>
        <DialogContent className="max-w-xl">
          <DialogHeader><DialogTitle>{editing ? "Edit Staff Member" : "Add Staff Member"}</DialogTitle></DialogHeader>
          <form onSubmit={handleSave} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1 sm:col-span-2"><Label>Full Name *</Label><Input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></div>
            <div className="space-y-1"><Label>Phone *</Label><Input required value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></div>
            <div className="space-y-1"><Label>Email</Label><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
            <div className="space-y-1">
              <Label>Job Role</Label>
              <Select value={form.job_role} onChange={(e) => setForm({ ...form, job_role: e.target.value })}>
                <option value="housekeeper">Housekeeper</option>
                <option value="cleaner">Cleaner</option>
                <option value="maintenance">Maintenance Worker</option>
                <option value="security">Security Staff</option>
                <option value="receptionist">Receptionist</option>
                <option value="other">Other</option>
              </Select>
            </div>
            <div className="space-y-1"><Label>Joining Date</Label><Input type="date" required value={form.joining_date} onChange={(e) => setForm({ ...form, joining_date: e.target.value })} /></div>
            <div className="space-y-1"><Label>Daily Wage ({sym}) *</Label><Input type="number" step="0.01" required value={form.daily_wage} onChange={(e) => setForm({ ...form, daily_wage: e.target.value })} /></div>
            <div className="space-y-1">
              <Label>Payment Preference</Label>
              <Select value={form.payment_preference} onChange={(e) => setForm({ ...form, payment_preference: e.target.value })}>
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
                <option value="custom">Custom</option>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Employment Status</Label>
              <Select value={form.employment_status} onChange={(e) => setForm({ ...form, employment_status: e.target.value })}>
                <option value="active">Active</option>
                <option value="on_leave">On Leave</option>
                <option value="inactive">Inactive</option>
                <option value="terminated">Terminated</option>
              </Select>
            </div>
            <div className="space-y-1"><Label>Emergency Contact</Label><Input value={form.emergency_contact} onChange={(e) => setForm({ ...form, emergency_contact: e.target.value })} /></div>
            <div className="space-y-1 sm:col-span-2"><Label>Bank / Payment Details (Optional)</Label><Input value={form.bank_details} onChange={(e) => setForm({ ...form, bank_details: e.target.value })} /></div>
            <div className="space-y-1 sm:col-span-2"><Label>Notes</Label><Textarea value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></div>
            <div className="sm:col-span-2 flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>Cancel</Button>
              <Button type="submit">Save Employee</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDeleteDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title={`Delete "${deleteTarget?.full_name || ""}"?`}
        description="This employee will be archived and marked inactive. Historical attendance and salary payment records remain preserved."
        onConfirm={handleDeleteStaff}
      />
    </div>
  );
}
