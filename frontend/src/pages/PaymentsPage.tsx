import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Banknote,
  Clock,
  CreditCard,
  Download,
  FileText,
  Hourglass,
  Landmark,
  Plus,
  Search,
  Trash2,
  Wallet,
} from "lucide-react";
import { apiRequest, ApiError, fetchAuthorizedBlob } from "@/lib/api";
import { fetchWithCache, invalidateQueries, useCachedQuery, useDebouncedValue } from "@/lib/queryCache";
import { formatCurrency, formatDisplayDate } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton, StatCardsSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { InvoicePreviewModal, type InvoiceRecord } from "@/components/invoices/InvoicePreviewModal";

interface PaymentHistoryRow {
  id: string;
  payment_date: string;
  booking_id: string;
  booking_reference: string;
  invoice_id?: string | null;
  invoice_number?: string | null;
  guest_id: string;
  guest_name: string;
  payment_method: string;
  reference_number?: string | null;
  amount: string;
  status: "completed" | "partial";
  notes?: string | null;
}

interface AwaitingPaymentRow {
  kind: "invoice" | "booking";
  invoice_id?: string | null;
  invoice_number?: string | null;
  booking_id: string;
  booking_reference: string;
  guest_name: string;
  issue_date: string;
  due_date: string;
  total_amount: string;
  amount_paid: string;
  outstanding_balance: string;
  payment_status: string;
}

interface PaymentsPayload {
  currency_symbol: string;
  summary: {
    collected_listed: string;
    still_outstanding: string;
    invoices_awaiting_count: number;
    total_awaiting_count: number;
  };
  payment_history: PaymentHistoryRow[];
  awaiting_payment: AwaitingPaymentRow[];
}

function methodLabel(m: string): string {
  const map: Record<string, string> = {
    cash: "Cash",
    bank_transfer: "Bank Transfer",
    card: "Card",
    ota_payout: "OTA Payout",
    other: "Other",
  };
  return map[m] || m;
}

function MethodIcon({ method }: { method: string }) {
  if (method === "bank_transfer") return <Landmark className="h-3.5 w-3.5 text-slate-500" />;
  if (method === "card") return <CreditCard className="h-3.5 w-3.5 text-slate-500" />;
  return <Banknote className="h-3.5 w-3.5 text-slate-500" />;
}

export function PaymentsPage() {
  const navigate = useNavigate();
  const { can } = useAuth();
  const { toast } = useToast();

  const [tab, setTab] = useState<"history" | "awaiting">("history");
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search.trim(), 300);
  const [methodFilter, setMethodFilter] = useState("");
  const [periodFilter, setPeriodFilter] = useState("all");

  // Record Payment modal
  const [payModalOpen, setPayModalOpen] = useState(false);
  const [selectedBookingId, setSelectedBookingId] = useState("");
  const [payAmount, setPayAmount] = useState("");
  const [payDate, setPayDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [payMethod, setPayMethod] = useState("cash");
  const [payRef, setPayRef] = useState("");
  const [payNotes, setPayNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Invoice preview
  const [previewInv, setPreviewInv] = useState<InvoiceRecord | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<PaymentHistoryRow | null>(null);

  const qs = new URLSearchParams();
  if (debouncedSearch) qs.set("search", debouncedSearch);
  if (methodFilter) qs.set("method", methodFilter);
  if (periodFilter) qs.set("period", periodFilter);

  const {
    data,
    isLoading,
    isFetching,
    refetch,
  } = useCachedQuery<PaymentsPayload>(
    `payments:${periodFilter}:${methodFilter}:${debouncedSearch}`,
    () => apiRequest<PaymentsPayload>(`/payments?${qs.toString()}`),
    { staleTime: 20_000, keepPreviousData: true }
  );

  const loading = isLoading && !data;

  const invalidatePaymentRelated = () => {
    invalidateQueries([
      "payments:",
      "invoices:",
      "bookings:",
      "booking:",
      "dashboard:",
      "notifications:",
      "reports:",
    ]);
    refetch();
  };

  const sym = data?.currency_symbol || "N$";
  const awaiting = data?.awaiting_payment || [];
  const history = data?.payment_history || [];

  const openRecordModal = (target?: AwaitingPaymentRow) => {
    if (target) {
      setSelectedBookingId(target.booking_id);
      setPayAmount(target.outstanding_balance);
    } else if (awaiting[0]) {
      setSelectedBookingId(awaiting[0].booking_id);
      setPayAmount(awaiting[0].outstanding_balance);
    } else {
      setSelectedBookingId("");
      setPayAmount("");
    }
    setPayRef("");
    setPayNotes("");
    setPayModalOpen(true);
  };

  const handleSelectTarget = (bookingId: string) => {
    setSelectedBookingId(bookingId);
    const match = awaiting.find((a) => a.booking_id === bookingId);
    if (match) setPayAmount(match.outstanding_balance);
  };

  const handleRecordPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedBookingId) return;
    setSubmitting(true);
    try {
      await apiRequest("/payments", {
        method: "POST",
        body: JSON.stringify({
          booking_id: selectedBookingId,
          amount: payAmount,
          payment_date: payDate,
          payment_method: payMethod,
          reference_number: payRef || null,
          notes: payNotes || null,
        }),
      });
      toast({ title: "Payment recorded", description: "Balances and invoice status updated." });
      setPayModalOpen(false);
      invalidatePaymentRelated();
    } catch (err) {
      toast({
        variant: "error",
        title: "Payment failed",
        description: err instanceof ApiError ? err.message : "Could not record payment.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const openInvoiceById = async (invoiceId: string) => {
    const inv = await fetchWithCache<InvoiceRecord>(
      `invoice:${invoiceId}`,
      () => apiRequest<InvoiceRecord>(`/invoices/${invoiceId}`),
      { staleTime: 30_000 }
    );
    setPreviewInv(inv);
    setPreviewOpen(true);
  };

  const handleExportCsv = async () => {
    const qs = new URLSearchParams();
    if (search.trim()) qs.set("search", search.trim());
    if (methodFilter) qs.set("method", methodFilter);
    if (periodFilter) qs.set("period", periodFilter);
    const blob = await fetchAuthorizedBlob(`/payments/export?${qs.toString()}`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "easystay_payments_history.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const canCreate = can("payments", "create") || can("invoices", "create") || can("bookings", "edit");
  const canDelete = can("payments", "delete") || can("invoices", "delete") || can("bookings", "delete");

  const handleDeletePayment = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/payments/${deleteTarget.id}`, { method: "DELETE" });
      toast({ title: "Payment deleted", description: "Booking and invoice balances recalculated." });
      invalidatePaymentRelated();
    } catch (err) {
      toast({
        variant: "error",
        title: "Delete failed",
        description: err instanceof ApiError ? err.message : "Could not delete payment.",
      });
      throw err;
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Payments</h1>
          <p className="text-sm text-slate-500">Record payments and track outstanding balances</p>
        </div>
        {canCreate && (
          <Button variant="secondary" className="bg-[#0D9488] hover:bg-[#0F766E]" onClick={() => openRecordModal()}>
            <Plus className="h-4 w-4" /> Record Payment
          </Button>
        )}
      </div>

      {/* 3 KPI Summary Cards */}
      {loading ? (
        <StatCardsSkeleton count={3} colsClass="grid-cols-1 md:grid-cols-3" />
      ) : (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card className="border-slate-200/90">
          <CardContent className="p-5 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                COLLECTED (LISTED)
              </div>
              <div className="text-2xl font-bold text-slate-900 mt-1.5">
                {formatCurrency(data?.summary.collected_listed, sym)}
              </div>
            </div>
            <div className="h-10 w-10 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center">
              <Wallet className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>

        <Card className="border-slate-200/90">
          <CardContent className="p-5 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                STILL OUTSTANDING
              </div>
              <div className="text-2xl font-bold text-slate-900 mt-1.5">
                {formatCurrency(data?.summary.still_outstanding, sym)}
              </div>
            </div>
            <div className="h-10 w-10 rounded-full bg-rose-50 text-rose-600 flex items-center justify-center">
              <Hourglass className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>

        <Card className="border-slate-200/90">
          <CardContent className="p-5 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                INVOICES AWAITING PAYMENT
              </div>
              <div className="text-2xl font-bold text-slate-900 mt-1.5">
                {data?.summary.invoices_awaiting_count ?? 0}
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                {data?.summary.total_awaiting_count ?? 0} total open balance(s)
              </div>
            </div>
            <div className="h-10 w-10 rounded-full bg-amber-50 text-amber-600 flex items-center justify-center">
              <FileText className="h-5 w-5" />
            </div>
          </CardContent>
        </Card>
      </div>
      )}

      {/* Tabs */}
      <div className="flex items-center gap-6 border-b border-slate-200">
        <button
          onClick={() => setTab("history")}
          className={`pb-3 text-sm font-medium flex items-center gap-2 border-b-2 transition-colors ${
            tab === "history"
              ? "border-[#0D9488] text-[#0F2942]"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <Wallet className="h-4 w-4 text-[#0D9488]" />
          Payment history
          <span className="rounded-full bg-emerald-50 text-emerald-700 px-2 py-0.5 text-xs font-semibold">
            {history.length}
          </span>
        </button>

        <button
          onClick={() => setTab("awaiting")}
          className={`pb-3 text-sm font-medium flex items-center gap-2 border-b-2 transition-colors ${
            tab === "awaiting"
              ? "border-[#0D9488] text-[#0F2942]"
              : "border-transparent text-slate-500 hover:text-slate-800"
          }`}
        >
          <Clock className="h-4 w-4 text-amber-600" />
          Awaiting payment
          <span className="rounded-full bg-amber-50 text-amber-700 px-2 py-0.5 text-xs font-semibold">
            {awaiting.length}
          </span>
        </button>
      </div>

      {/* Tab 1: Payment History */}
      {tab === "history" && (
        <Card className="overflow-hidden">
          <div className="p-4 border-b border-slate-100 flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <div className="w-1 h-5 rounded-full bg-[#0D9488]" />
              <span className="font-semibold text-slate-900">Payment history</span>
              <span className="rounded-full bg-emerald-50 text-emerald-700 px-2 py-0.5 text-xs font-semibold">
                {history.length}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <div className="relative min-w-[220px]">
                <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
                <Input
                  className="pl-9 h-9 text-xs"
                  placeholder="Invoice, guest or reference..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && refetch()}
                />
              </div>
              <Select
                className="w-36 h-9 text-xs"
                value={methodFilter}
                onChange={(e) => setMethodFilter(e.target.value)}
              >
                <option value="">All methods</option>
                <option value="cash">Cash</option>
                <option value="bank_transfer">Bank Transfer</option>
                <option value="card">Card</option>
                <option value="ota_payout">OTA Payout</option>
                <option value="other">Other</option>
              </Select>
              <Select
                className="w-32 h-9 text-xs"
                value={periodFilter}
                onChange={(e) => setPeriodFilter(e.target.value)}
              >
                <option value="all">All time</option>
                <option value="today">Today</option>
                <option value="week">This Week</option>
                <option value="month">This Month</option>
                <option value="year">This Year</option>
              </Select>
              <Button size="sm" variant="outline" onClick={() => refetch()}>
                {isFetching ? "Refreshing..." : "Filter"}
              </Button>
              <Button size="sm" variant="outline" onClick={handleExportCsv} title="Export CSV">
                <Download className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="bg-[#0D9488] text-white text-[11px] font-semibold uppercase tracking-wider">
                  <th className="py-3 px-4">DATE</th>
                  <th className="py-3 px-4">INVOICE</th>
                  <th className="py-3 px-4">GUEST</th>
                  <th className="py-3 px-4">METHOD</th>
                  <th className="py-3 px-4">REFERENCE</th>
                  <th className="py-3 px-4 text-right">AMOUNT</th>
                  <th className="py-3 px-4 text-right">STATUS</th>
                  {canDelete && <th className="py-3 px-4 text-right">ACTION</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {loading ? (
                  Array.from({ length: 6 }).map((_, idx) => (
                    <tr key={idx}>
                      {Array.from({ length: canDelete ? 8 : 7 }).map((__, col) => (
                        <td key={col} className="py-3.5 px-4">
                          <Skeleton className={`h-4 ${col === 6 ? "w-20 ml-auto" : "w-24"}`} />
                        </td>
                      ))}
                    </tr>
                  ))
                ) : history.length === 0 ? (
                  <tr>
                    <td colSpan={canDelete ? 8 : 7} className="py-10 text-center text-slate-500">
                      No recorded payments match the current filters.
                    </td>
                  </tr>
                ) : (
                  history.map((row) => (
                    <tr key={row.id} className="hover:bg-slate-50/80">
                      <td className="py-3 px-4 whitespace-nowrap text-slate-700">
                        {formatDisplayDate(row.payment_date)}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        {row.invoice_id && row.invoice_number ? (
                          <button
                            onClick={() => openInvoiceById(row.invoice_id!)}
                            className="font-mono font-semibold text-[#0D9488] hover:underline"
                          >
                            {row.invoice_number}
                          </button>
                        ) : (
                          <button
                            onClick={() => navigate(`/bookings/${row.booking_id}`)}
                            className="font-mono text-slate-500 hover:underline"
                            title="Booking not invoiced yet"
                          >
                            {row.booking_reference}
                          </button>
                        )}
                      </td>
                      <td className="py-3 px-4 font-medium text-slate-900">{row.guest_name}</td>
                      <td className="py-3 px-4">
                        <span className="inline-flex items-center gap-1.5 text-slate-700">
                          <MethodIcon method={row.payment_method} />
                          {methodLabel(row.payment_method)}
                        </span>
                      </td>
                      <td className="py-3 px-4 font-mono text-slate-500">
                        {row.reference_number || "—"}
                      </td>
                      <td className="py-3 px-4 text-right font-semibold text-slate-900">
                        {formatCurrency(row.amount, sym)}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <Badge variant={row.status === "completed" ? "success" : "warning"}>
                          {row.status === "completed" ? "Completed" : "Partial"}
                        </Badge>
                      </td>
                      {canDelete && (
                        <td className="py-3 px-4 text-right">
                          <Button
                            size="sm"
                            variant="ghost"
                            title="Delete Payment"
                            onClick={() => setDeleteTarget(row)}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-red-500" />
                          </Button>
                        </td>
                      )}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Tab 2: Awaiting Payment */}
      {tab === "awaiting" && (
        <Card className="overflow-hidden">
          <div className="p-4 border-b border-slate-100 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-1 h-5 rounded-full bg-amber-500" />
              <span className="font-semibold text-slate-900">Awaiting payment</span>
              <span className="rounded-full bg-amber-50 text-amber-700 px-2 py-0.5 text-xs font-semibold">
                {awaiting.length}
              </span>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="bg-[#0F2942] text-white text-[11px] font-semibold uppercase tracking-wider">
                  <th className="py-3 px-4">INVOICE / BOOKING</th>
                  <th className="py-3 px-4">GUEST</th>
                  <th className="py-3 px-4">DUE DATE</th>
                  <th className="py-3 px-4 text-right">TOTAL</th>
                  <th className="py-3 px-4 text-right">PAID</th>
                  <th className="py-3 px-4 text-right">OUTSTANDING</th>
                  <th className="py-3 px-4">STATUS</th>
                  <th className="py-3 px-4 text-right">ACTION</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {loading ? (
                  Array.from({ length: 5 }).map((_, idx) => (
                    <tr key={idx}>
                      {Array.from({ length: 8 }).map((__, col) => (
                        <td key={col} className="py-3.5 px-4">
                          <Skeleton className={`h-4 ${col === 7 ? "w-24 ml-auto" : "w-20"}`} />
                        </td>
                      ))}
                    </tr>
                  ))
                ) : awaiting.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="py-10 text-center text-slate-500">
                      All issued invoices and active bookings are fully paid!
                    </td>
                  </tr>
                ) : (
                  awaiting.map((row) => (
                    <tr key={row.invoice_id || row.booking_id} className="hover:bg-slate-50/80">
                      <td className="py-3 px-4">
                        {row.invoice_id && row.invoice_number ? (
                          <button
                            onClick={() => openInvoiceById(row.invoice_id!)}
                            className="font-mono font-semibold text-[#0D9488] hover:underline"
                          >
                            {row.invoice_number}
                          </button>
                        ) : (
                          <button
                            onClick={() => navigate(`/bookings/${row.booking_id}`)}
                            className="font-mono font-semibold text-[#0F2942] hover:underline"
                          >
                            {row.booking_reference} (No Invoice)
                          </button>
                        )}
                      </td>
                      <td className="py-3 px-4 font-medium text-slate-900">{row.guest_name}</td>
                      <td className="py-3 px-4 text-slate-600">{formatDisplayDate(row.due_date)}</td>
                      <td className="py-3 px-4 text-right">{formatCurrency(row.total_amount, sym)}</td>
                      <td className="py-3 px-4 text-right text-emerald-700">{formatCurrency(row.amount_paid, sym)}</td>
                      <td className="py-3 px-4 text-right font-bold text-rose-700">
                        {formatCurrency(row.outstanding_balance, sym)}
                      </td>
                      <td className="py-3 px-4">
                        <Badge variant={statusBadgeVariant(row.payment_status)}>{row.payment_status}</Badge>
                      </td>
                      <td className="py-3 px-4 text-right">
                        {canCreate && (
                          <Button size="sm" variant="secondary" onClick={() => openRecordModal(row)}>
                            Record Payment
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
      )}

      {/* Record Payment Modal */}
      <Dialog open={payModalOpen} onOpenChange={setPayModalOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Record Guest Payment</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleRecordPayment} className="space-y-3">
            <div className="space-y-1">
              <Label>Select Invoice / Booking *</Label>
              <Select
                required
                value={selectedBookingId}
                onChange={(e) => handleSelectTarget(e.target.value)}
              >
                <option value="">Select awaiting invoice or booking...</option>
                {awaiting.map((a) => (
                  <option key={a.booking_id} value={a.booking_id}>
                    {a.invoice_number ? `${a.invoice_number} — ` : `${a.booking_reference} — `}
                    {a.guest_name} (Due: {formatCurrency(a.outstanding_balance, sym)})
                  </option>
                ))}
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label>Amount ({sym}) *</Label>
                <Input
                  type="number"
                  step="0.01"
                  required
                  value={payAmount}
                  onChange={(e) => setPayAmount(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label>Payment Date *</Label>
                <Input
                  type="date"
                  required
                  value={payDate}
                  onChange={(e) => setPayDate(e.target.value)}
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label>Payment Method</Label>
                <Select value={payMethod} onChange={(e) => setPayMethod(e.target.value)}>
                  <option value="cash">Cash</option>
                  <option value="bank_transfer">Bank Transfer</option>
                  <option value="card">Card</option>
                  <option value="ota_payout">OTA Payout</option>
                  <option value="other">Other</option>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Transaction Reference</Label>
                <Input
                  value={payRef}
                  onChange={(e) => setPayRef(e.target.value)}
                  placeholder="e.g. TXN-740049"
                />
              </div>
            </div>
            <div className="space-y-1">
              <Label>Notes (Optional)</Label>
              <Input
                value={payNotes}
                onChange={(e) => setPayNotes(e.target.value)}
                placeholder="Payment remarks"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setPayModalOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="secondary" disabled={submitting || !selectedBookingId}>
                {submitting ? "Saving..." : "Confirm Payment"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <InvoicePreviewModal
        invoice={previewInv}
        open={previewOpen}
        onOpenChange={setPreviewOpen}
        onUpdated={(u) => {
          setPreviewInv(u);
          invalidatePaymentRelated();
        }}
        canEdit={can("invoices", "edit")}
      />

      <ConfirmDeleteDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title="Delete payment entry?"
        description={`Remove the ${formatCurrency(deleteTarget?.amount || 0, sym)} payment for ${deleteTarget?.guest_name || "this guest"}? Booking and invoice balances will be updated automatically.`}
        onConfirm={handleDeletePayment}
      />
    </div>
  );
}
