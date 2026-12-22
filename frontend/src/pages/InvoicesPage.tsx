import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  CreditCard,
  Download,
  Eye,
  FilePlus2,
  FileText,
  Search,
} from "lucide-react";
import { apiRequest, ApiError, fetchAuthorizedBlob } from "@/lib/api";
import { fetchWithCache, invalidateQueries, useCachedQuery, useDebouncedValue } from "@/lib/queryCache";
import { formatCurrency, formatDisplayDate } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton, StatCardsSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { InvoicePreviewModal, type InvoiceRecord } from "@/components/invoices/InvoicePreviewModal";

interface InvoiceSummary {
  total_invoiced: string;
  total_collected: string;
  total_outstanding: string;
  paid_count: number;
  awaiting_count: number;
}

interface BookingOption {
  id: string;
  booking_reference: string;
  check_in_date: string;
  check_out_date: string;
  total_amount?: string;
  status: string;
  guest?: { full_name: string };
}

export function InvoicesPage() {
  const navigate = useNavigate();
  const { can } = useAuth();
  const { toast } = useToast();

  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search.trim(), 300);
  const [statusFilter, setStatusFilter] = useState("");
  const [payFilter, setPayFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [selected, setSelected] = useState<InvoiceRecord | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);

  // Quick Generate Invoice from Invoices Page
  const [genOpen, setGenOpen] = useState(false);
  const [bookingsList, setBookingsList] = useState<BookingOption[]>([]);
  const [genBookingId, setGenBookingId] = useState("");
  const [genNotes, setGenNotes] = useState("");
  const [generating, setGenerating] = useState(false);

  // Quick Record Payment from Invoice Row
  const [payTarget, setPayTarget] = useState<InvoiceRecord | null>(null);
  const [payAmount, setPayAmount] = useState("");
  const [payMethod, setPayMethod] = useState("bank_transfer");
  const [payRef, setPayRef] = useState("");
  const [paying, setPaying] = useState(false);

  const qs = new URLSearchParams();
  if (debouncedSearch) qs.set("search", debouncedSearch);
  if (statusFilter) qs.set("status", statusFilter);
  if (payFilter) qs.set("payment_status", payFilter);
  if (dateFrom) qs.set("date_from", dateFrom);
  if (dateTo) qs.set("date_to", dateTo);

  const {
    data: invoicesData,
    isLoading,
    isFetching,
    refetch,
  } = useCachedQuery<{ items: InvoiceRecord[]; summary?: InvoiceSummary }>(
    `invoices:${debouncedSearch}:${statusFilter}:${payFilter}:${dateFrom}:${dateTo}`,
    () =>
      apiRequest<{ items: InvoiceRecord[]; summary?: InvoiceSummary }>(
        `/invoices?${qs.toString()}`
      ),
    { staleTime: 20_000, keepPreviousData: true }
  );

  const invoices = invoicesData?.items || [];
  const summary = invoicesData?.summary || null;
  const loading = isLoading && !invoicesData;

  const invalidateInvoiceRelated = () => {
    invalidateQueries([
      "invoices:",
      "payments:",
      "bookings:",
      "booking:",
      "dashboard:",
      "notifications:",
      "reports:",
    ]);
    refetch();
  };

  const openQuickGenerate = async () => {
    const res = await fetchWithCache<{ items: BookingOption[] }>(
      "bookings:options:200",
      () => apiRequest<{ items: BookingOption[] }>("/bookings?limit=200"),
      { staleTime: 30_000 }
    );
    const active = (res.items || []).filter((b) => b.status !== "cancelled" && b.status !== "no_show");
    setBookingsList(active);
    if (active[0]) setGenBookingId(active[0].id);
    setGenNotes("");
    setGenOpen(true);
  };

  const handleQuickGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!genBookingId || generating) return;
    setGenerating(true);
    try {
      const inv = await apiRequest<InvoiceRecord>(`/bookings/${genBookingId}/invoices`, {
        method: "POST",
        body: JSON.stringify({
          idempotency_key: `inv-${genBookingId}-${Date.now()}`,
          notes: genNotes || null,
        }),
      });
      toast({ title: "Invoice Generated", description: `Issued ${inv.invoice_number}` });
      setGenOpen(false);
      setSelected(inv);
      setPreviewOpen(true);
      invalidateInvoiceRelated();
    } catch (err) {
      toast({
        variant: "error",
        title: "Generation failed",
        description: err instanceof ApiError ? err.message : "Could not generate invoice.",
      });
    } finally {
      setGenerating(false);
    }
  };

  const openQuickPay = (inv: InvoiceRecord) => {
    setPayTarget(inv);
    setPayAmount(inv.outstanding_balance);
    setPayMethod("bank_transfer");
    setPayRef("");
  };

  const handleQuickPay = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!payTarget) return;
    setPaying(true);
    try {
      await apiRequest("/payments", {
        method: "POST",
        body: JSON.stringify({
          booking_id: payTarget.booking_id,
          invoice_id: payTarget.id,
          amount: payAmount,
          payment_date: new Date().toISOString().slice(0, 10),
          payment_method: payMethod,
          reference_number: payRef || null,
        }),
      });
      toast({ title: "Payment recorded", description: `Updated ${payTarget.invoice_number}` });
      setPayTarget(null);
      invalidateInvoiceRelated();
    } catch (err) {
      toast({
        variant: "error",
        title: "Payment failed",
        description: err instanceof ApiError ? err.message : "Could not record payment.",
      });
    } finally {
      setPaying(false);
    }
  };

  const downloadPdf = async (inv: InvoiceRecord) => {
    const blob = await fetchAuthorizedBlob(`/invoices/${inv.id}/pdf`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${inv.invoice_number}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const sym = invoices[0]?.currency_symbol || "N$";

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">All Invoices</h1>
          <p className="text-sm text-slate-500">
            Generate, preview, track payment balances, download PDFs, and manage revisions.
          </p>
        </div>
        {can("invoices", "create") && (
          <Button variant="secondary" onClick={openQuickGenerate}>
            <FilePlus2 className="h-4 w-4" /> Generate Invoice
          </Button>
        )}
      </div>

      {/* Summary Strip */}
      {loading ? (
        <StatCardsSkeleton count={5} colsClass="grid-cols-2 lg:grid-cols-5" />
      ) : summary && (
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <Card>
            <CardContent className="p-4">
              <div className="text-[11px] font-semibold uppercase text-slate-500">Total Invoiced</div>
              <div className="text-xl font-bold text-[#0F2942] mt-1">{formatCurrency(summary.total_invoiced, sym)}</div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="text-[11px] font-semibold uppercase text-slate-500">Collected</div>
              <div className="text-xl font-bold text-emerald-700 mt-1">{formatCurrency(summary.total_collected, sym)}</div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="text-[11px] font-semibold uppercase text-slate-500">Balance Outstanding</div>
              <div className="text-xl font-bold text-rose-700 mt-1">{formatCurrency(summary.total_outstanding, sym)}</div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="text-[11px] font-semibold uppercase text-slate-500">Paid Invoices</div>
              <div className="text-xl font-bold text-emerald-700 mt-1">{summary.paid_count}</div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="text-[11px] font-semibold uppercase text-slate-500">Awaiting Payment</div>
              <div className="text-xl font-bold text-amber-700 mt-1">{summary.awaiting_count}</div>
            </CardContent>
          </Card>
        </div>
      )}

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3 items-center">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-3" />
            <Input
              className="pl-9"
              placeholder="Search invoice #, guest name, phone, booking ref..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && refetch()}
            />
          </div>
          <Select className="w-36" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All Status</option>
            <option value="issued">Issued</option>
            <option value="void">Void</option>
          </Select>
          <Select className="w-40" value={payFilter} onChange={(e) => setPayFilter(e.target.value)}>
            <option value="">All Payment</option>
            <option value="paid">Paid</option>
            <option value="partial">Partial</option>
            <option value="unpaid">Unpaid</option>
          </Select>
          <Input type="date" className="w-36" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          <Input type="date" className="w-36" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          <Button variant="outline" onClick={() => refetch()}>
            {isFetching ? "Refreshing..." : "Filter"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Invoice #</th>
                <th className="py-3 px-4">Issued / Due</th>
                <th className="py-3 px-4">Guest & Contact</th>
                <th className="py-3 px-4">Stay & Room(s)</th>
                <th className="py-3 px-4 text-right">Billed / Paid / Due</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {loading ? (
                Array.from({ length: 6 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 7 }).map((__, col) => (
                      <td key={col} className="py-3.5 px-4">
                        <Skeleton className={`h-4 ${col === 6 ? "w-28 ml-auto" : "w-24"}`} />
                      </td>
                    ))}
                  </tr>
                ))
              ) : invoices.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-slate-500">
                    <FileText className="h-8 w-8 text-slate-300 mx-auto mb-2" />
                    No invoices found. Click <strong>Generate Invoice</strong> above or from any booking.
                  </td>
                </tr>
              ) : (
                invoices.map((inv) => {
                  const stay = inv.stay_snapshot || {};
                  const guest = inv.guest_snapshot || {};
                  const due = Number(inv.outstanding_balance || 0);
                  return (
                    <tr key={inv.id} className="hover:bg-slate-50/80">
                      <td className="py-3 px-4">
                        <button
                          onClick={() => { setSelected(inv); setPreviewOpen(true); }}
                          className="font-mono font-bold text-[#0F2942] hover:underline"
                        >
                          {inv.invoice_number}
                        </button>
                        <div className="text-[11px] text-slate-400 uppercase">{inv.invoice_type}</div>
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <div className="font-medium text-slate-800">{formatDisplayDate(inv.issue_date)}</div>
                        <div className="text-[11px] text-slate-500">
                          Due: {formatDisplayDate(inv.due_date || stay.check_in_date)}
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-medium text-slate-900">{guest.full_name}</div>
                        <div className="text-[11px] text-slate-500">{guest.phone || guest.email || "—"}</div>
                      </td>
                      <td className="py-3 px-4">
                        <button
                          onClick={() => navigate(`/bookings/${inv.booking_id}`)}
                          className="font-mono text-[#0D9488] hover:underline"
                        >
                          {inv.booking_reference}
                        </button>
                        <div className="text-[11px] text-slate-500">
                          {stay.room_summary || "Unit"} • {stay.nights || 1}n
                        </div>
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap">
                        <div className="font-bold text-slate-900">
                          {formatCurrency(inv.total_amount, inv.currency_symbol)}
                        </div>
                        <div className="text-[11px] text-emerald-700">
                          Paid: {formatCurrency(inv.amount_paid, inv.currency_symbol)}
                        </div>
                        {due > 0 && inv.status !== "void" && (
                          <div className="text-[11px] font-semibold text-rose-700">
                            Due: {formatCurrency(inv.outstanding_balance, inv.currency_symbol)}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 space-y-1">
                        <div><Badge variant={statusBadgeVariant(inv.status)}>{inv.status}</Badge></div>
                        <div><Badge variant={statusBadgeVariant(inv.payment_status)}>{inv.payment_status}</Badge></div>
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap space-x-1.5">
                        {due > 0 && inv.status === "issued" && (can("payments", "create") || can("bookings", "edit")) && (
                          <Button size="sm" variant="outline" onClick={() => openQuickPay(inv)}>
                            <CreditCard className="h-3.5 w-3.5 text-[#0D9488]" /> Pay
                          </Button>
                        )}
                        <Button size="sm" variant="outline" onClick={() => { setSelected(inv); setPreviewOpen(true); }}>
                          <Eye className="h-3.5 w-3.5" /> Preview
                        </Button>
                        <Button size="sm" variant="secondary" onClick={() => downloadPdf(inv)}>
                          <Download className="h-3.5 w-3.5" /> PDF
                        </Button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Quick Generate Invoice Dialog */}
      <Dialog open={genOpen} onOpenChange={setGenOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>Generate Accommodation Invoice</DialogTitle></DialogHeader>
          <form onSubmit={handleQuickGenerate} className="space-y-3">
            <div className="space-y-1">
              <Label>Select Booking *</Label>
              <Select required value={genBookingId} onChange={(e) => setGenBookingId(e.target.value)}>
                {bookingsList.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.booking_reference} — {b.guest?.full_name} ({b.check_in_date})
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Invoice Notes (Optional)</Label>
              <Input value={genNotes} onChange={(e) => setGenNotes(e.target.value)} placeholder="Optional remarks" />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setGenOpen(false)}>Cancel</Button>
              <Button type="submit" variant="secondary" disabled={generating || !genBookingId}>
                {generating ? "Generating..." : "Generate Invoice"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Quick Record Payment Dialog */}
      <Dialog open={Boolean(payTarget)} onOpenChange={(o) => !o && setPayTarget(null)}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Record Payment — {payTarget?.invoice_number}</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleQuickPay} className="space-y-3">
            <div className="space-y-1">
              <Label>Amount ({payTarget?.currency_symbol || "N$"}) *</Label>
              <Input type="number" step="0.01" required value={payAmount} onChange={(e) => setPayAmount(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Payment Method</Label>
              <Select value={payMethod} onChange={(e) => setPayMethod(e.target.value)}>
                <option value="bank_transfer">Bank Transfer</option>
                <option value="cash">Cash</option>
                <option value="card">Card</option>
                <option value="ota_payout">OTA Payout</option>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Reference Number</Label>
              <Input value={payRef} onChange={(e) => setPayRef(e.target.value)} placeholder="Optional ref" />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setPayTarget(null)}>Cancel</Button>
              <Button type="submit" variant="secondary" disabled={paying}>
                {paying ? "Saving..." : "Confirm Payment"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <InvoicePreviewModal
        invoice={selected}
        open={previewOpen}
        onOpenChange={setPreviewOpen}
        onUpdated={(u) => { setSelected(u); invalidateInvoiceRelated(); }}
        canEdit={can("invoices", "edit")}
      />
    </div>
  );
}
