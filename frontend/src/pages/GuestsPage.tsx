import React, { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Eye, Plus, Search, Trash2, UserCheck } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { fetchWithCache, invalidateQueries, useCachedQuery, useDebouncedValue } from "@/lib/queryCache";
import { formatCurrency } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

interface GuestRow {
  id: string;
  full_name: string;
  email?: string;
  phone: string;
  country?: string;
  nationality?: string;
  id_type?: string;
  id_number?: string;
  address?: string;
  notes?: string;
  total_bookings: number;
  total_spent: string;
  total_paid: string;
}

interface GuestDetail {
  guest: GuestRow;
  upcoming_stays_count: number;
  previous_stays_count: number;
  bookings: Array<{
    id: string;
    booking_reference: string;
    booking_source: string;
    check_in_date: string;
    check_out_date: string;
    status: string;
    total_amount: string;
    payment_status: string;
  }>;
  invoices: Array<{
    id: string;
    invoice_number: string;
    issue_date: string;
    total_amount: string;
    status: string;
  }>;
}

const EMPTY_GUEST = {
  full_name: "",
  email: "",
  phone: "",
  country: "",
  nationality: "",
  id_type: "Passport",
  id_number: "",
  address: "",
  notes: "",
};

export function GuestsPage() {
  const { can } = useAuth();
  const { toast } = useToast();
  const [searchParams] = useSearchParams();

  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search.trim(), 300);
  const [formOpen, setFormOpen] = useState(searchParams.get("action") === "new");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState(EMPTY_GUEST);
  const [detail, setDetail] = useState<GuestDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<GuestRow | null>(null);

  const qs = debouncedSearch ? `?search=${encodeURIComponent(debouncedSearch)}` : "";
  const {
    data: guestsData,
    isLoading,
    isFetching,
    refetch,
  } = useCachedQuery<{ items: GuestRow[] }>(
    `guests:${debouncedSearch}`,
    () => apiRequest<{ items: GuestRow[] }>(`/guests${qs}`),
    { staleTime: 30_000, keepPreviousData: true }
  );

  const guests = guestsData?.items || [];
  const loading = isLoading && !guestsData;

  const openCreate = () => {
    setEditingId(null);
    setForm(EMPTY_GUEST);
    setFormOpen(true);
  };

  const openEdit = (g: GuestRow) => {
    setEditingId(g.id);
    setForm({
      full_name: g.full_name,
      email: g.email || "",
      phone: g.phone,
      country: g.country || "",
      nationality: g.nationality || "",
      id_type: g.id_type || "Passport",
      id_number: g.id_number || "",
      address: g.address || "",
      notes: g.notes || "",
    });
    setFormOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingId) {
        await apiRequest(`/guests/${editingId}`, { method: "PATCH", body: JSON.stringify(form) });
        toast({ title: "Guest updated" });
      } else {
        await apiRequest("/guests", { method: "POST", body: JSON.stringify(form) });
        toast({ title: "Guest profile created" });
      }
      setFormOpen(false);
      invalidateQueries(["guests:", "guest:", "bookings:", "dashboard:"]);
      refetch();
    } catch (err) {
      toast({ variant: "error", title: "Could not save guest", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const viewDetail = async (id: string) => {
    setDetail(null);
    setDetailLoading(true);
    setDetailOpen(true);
    try {
      const d = await fetchWithCache<GuestDetail>(
        `guest:${id}`,
        () => apiRequest<GuestDetail>(`/guests/${id}`),
        { staleTime: 30_000 }
      );
      setDetail(d);
    } finally {
      setDetailLoading(false);
    }
  };

  const handleDeleteGuest = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/guests/${deleteTarget.id}`, { method: "DELETE" });
      toast({ title: "Guest archived" });
      invalidateQueries(["guests:", "guest:", "bookings:", "dashboard:"]);
      refetch();
    } catch (err) {
      toast({ variant: "error", title: "Could not delete guest", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Guest Profiles</h1>
          <p className="text-sm text-slate-500">Centralized guest directory with stay history, spending, and invoices.</p>
        </div>
        {can("guests", "create") && (
          <Button onClick={openCreate}><Plus className="h-4 w-4" /> Add New Guest</Button>
        )}
      </div>

      <Card>
        <CardContent className="p-4 flex gap-3">
          <div className="relative flex-1">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-3" />
            <Input
              className="pl-9"
              placeholder="Search by guest name, phone, or email..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && refetch()}
            />
          </div>
          <Button variant="outline" onClick={() => refetch()}>
            {isFetching ? "Refreshing..." : "Search"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Guest Name</th>
                <th className="py-3 px-4">Contact</th>
                <th className="py-3 px-4">Country / ID</th>
                <th className="py-3 px-4 text-right">Bookings</th>
                <th className="py-3 px-4 text-right">Total Spent</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                Array.from({ length: 6 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 6 }).map((__, col) => (
                      <td key={col} className="py-3.5 px-4">
                        <Skeleton className={`h-4 ${col === 5 ? "w-20 ml-auto" : "w-28"}`} />
                      </td>
                    ))}
                  </tr>
                ))
              ) : guests.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-slate-500">No guests found.</td>
                </tr>
              ) : (
                guests.map((g) => (
                <tr key={g.id} className="hover:bg-slate-50/80">
                  <td className="py-3 px-4 font-medium text-slate-900">{g.full_name}</td>
                  <td className="py-3 px-4 text-xs">
                    <div>{g.phone}</div>
                    <div className="text-slate-500">{g.email || "—"}</div>
                  </td>
                  <td className="py-3 px-4 text-xs">
                    <div>{g.country || "—"}</div>
                    <div className="text-slate-500">{g.id_type ? `${g.id_type}: ${g.id_number || "N/A"}` : ""}</div>
                  </td>
                  <td className="py-3 px-4 text-right font-medium">{g.total_bookings}</td>
                  <td className="py-3 px-4 text-right font-semibold text-[#0F2942]">{formatCurrency(g.total_spent)}</td>
                  <td className="py-3 px-4 text-right space-x-1.5 whitespace-nowrap">
                    <Button size="sm" variant="outline" onClick={() => viewDetail(g.id)}>
                      <Eye className="h-3.5 w-3.5" /> Profile
                    </Button>
                    {can("guests", "edit") && (
                      <Button size="sm" variant="ghost" onClick={() => openEdit(g)}>Edit</Button>
                    )}
                    {can("guests", "delete") && (
                      <Button size="sm" variant="ghost" title="Delete Guest" onClick={() => setDeleteTarget(g)}>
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

      {/* Add/Edit Guest Modal */}
      <Dialog open={formOpen} onOpenChange={setFormOpen}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>{editingId ? "Edit Guest Profile" : "Add New Guest"}</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleSave} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1 sm:col-span-2">
              <Label>Full Name *</Label>
              <Input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
            </div>
            <div className="space-y-1">
              <Label>Phone Number *</Label>
              <Input required value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
            </div>
            <div className="space-y-1">
              <Label>Email Address</Label>
              <Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            </div>
            <div className="space-y-1">
              <Label>Country</Label>
              <Input value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })} />
            </div>
            <div className="space-y-1">
              <Label>Nationality</Label>
              <Input value={form.nationality} onChange={(e) => setForm({ ...form, nationality: e.target.value })} />
            </div>
            <div className="space-y-1">
              <Label>ID Type</Label>
              <Input value={form.id_type} onChange={(e) => setForm({ ...form, id_type: e.target.value })} />
            </div>
            <div className="space-y-1">
              <Label>ID Number</Label>
              <Input value={form.id_number} onChange={(e) => setForm({ ...form, id_number: e.target.value })} />
            </div>
            <div className="space-y-1 sm:col-span-2">
              <Label>Address</Label>
              <Input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
            </div>
            <div className="space-y-1 sm:col-span-2">
              <Label>Notes</Label>
              <Textarea value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
            </div>
            <div className="sm:col-span-2 flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setFormOpen(false)}>Cancel</Button>
              <Button type="submit">Save Guest</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Guest History Modal */}
      <Dialog open={detailOpen} onOpenChange={setDetailOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <UserCheck className="h-5 w-5 text-[#0D6E6E]" />
              {detail?.guest.full_name || "Guest Profile"}
            </DialogTitle>
          </DialogHeader>
          {detailLoading && !detail ? (
            <div className="space-y-4 py-2">
              <div className="grid grid-cols-3 gap-3">
                <Skeleton className="h-16" />
                <Skeleton className="h-16" />
                <Skeleton className="h-16" />
              </div>
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-20 w-full" />
            </div>
          ) : detail && (
            <div className="space-y-4 text-sm">
              <div className="grid grid-cols-3 gap-3 rounded-xl bg-slate-50 border p-3 text-xs">
                <div><div className="text-slate-500">Total Spent</div><strong className="text-base text-[#0F2942]">{formatCurrency(detail.guest.total_spent)}</strong></div>
                <div><div className="text-slate-500">Upcoming Stays</div><strong className="text-base">{detail.upcoming_stays_count}</strong></div>
                <div><div className="text-slate-500">Previous Stays</div><strong className="text-base">{detail.previous_stays_count}</strong></div>
              </div>
              <div>
                <h4 className="font-semibold text-xs uppercase text-slate-600 mb-2">Booking History</h4>
                <div className="space-y-2 max-h-48 overflow-y-auto">
                  {detail.bookings.map((b) => (
                    <div key={b.id} className="flex items-center justify-between border rounded-lg p-2.5 text-xs">
                      <div>
                        <span className="font-mono font-semibold">{b.booking_reference}</span> • {b.check_in_date} → {b.check_out_date}
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant={statusBadgeVariant(b.status)}>{b.status}</Badge>
                        <strong>{formatCurrency(b.total_amount)}</strong>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
              <div>
                <h4 className="font-semibold text-xs uppercase text-slate-600 mb-2">Invoices</h4>
                {detail.invoices.length === 0 ? (
                  <p className="text-xs text-slate-400">No invoices issued for this guest.</p>
                ) : (
                  <div className="space-y-1.5">
                    {detail.invoices.map((i) => (
                      <div key={i.id} className="flex justify-between border rounded-lg p-2 text-xs">
                        <span className="font-mono font-semibold">{i.invoice_number} ({i.issue_date})</span>
                        <span>{formatCurrency(i.total_amount)} • {i.status}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDeleteDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title={`Delete guest "${deleteTarget?.full_name || ""}"?`}
        description="This guest profile will be archived and removed from the directory. Past bookings and invoices remain preserved."
        onConfirm={handleDeleteGuest}
      />
    </div>
  );
}
