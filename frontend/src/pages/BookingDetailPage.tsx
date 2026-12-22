import React, { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Ban,
  CreditCard,
  FilePlus2,
  FileText,
  LogIn,
  LogOut,
  Trash2,
} from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { invalidateQueries, useCachedQuery } from "@/lib/queryCache";
import { formatCurrency, formatSourceLabel } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { DetailPageSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { InvoicePreviewModal, type InvoiceRecord } from "@/components/invoices/InvoicePreviewModal";

interface BookingDetail {
  id: string;
  booking_reference: string;
  booking_source: string;
  external_reference?: string;
  check_in_date: string;
  check_in_time: string;
  check_out_date: string;
  check_out_time: string;
  nights: number;
  adults: number;
  children: number;
  status: string;
  payment_status: string;
  price_per_night: string;
  accommodation_amount: string;
  additional_charges: string;
  extra_guest_charges: string;
  cleaning_charges: string;
  discount_amount: string;
  tax_amount: string;
  total_amount: string;
  amount_received: string;
  outstanding_amount: string;
  notes?: string;
  guest?: { id: string; full_name: string; phone: string; email?: string; address?: string };
  rooms: Array<{ id: string; room_number: string; room_name: string; room_type: string }>;
  commission?: {
    is_applicable: boolean;
    platform_name: string;
    commission_type: string;
    commission_rate: string;
    final_amount: string;
    net_amount_after_commission: string;
  };
  payments: Array<{
    id: string;
    amount: string;
    payment_date: string;
    payment_method: string;
    reference_number?: string;
  }>;
  invoices: Array<{
    id: string;
    invoice_number: string;
    invoice_type: string;
    issue_date: string;
    status: string;
    payment_status: string;
    total_amount: string;
  }>;
}

export function BookingDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { can } = useAuth();
  const { toast } = useToast();

  const [payOpen, setPayOpen] = useState(false);
  const [payAmount, setPayAmount] = useState("");
  const [payMethod, setPayMethod] = useState("card");
  const [payRef, setPayRef] = useState("");

  // Invoice generation & preview
  const [genOpen, setGenOpen] = useState(false);
  const [invNotes, setInvNotes] = useState("");
  const [generatingInv, setGeneratingInv] = useState(false);
  const [previewInvoice, setPreviewInvoice] = useState<InvoiceRecord | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [deleteBookingOpen, setDeleteBookingOpen] = useState(false);
  const [deletePaymentTarget, setDeletePaymentTarget] = useState<{ id: string; amount: string; payment_date: string } | null>(null);

  const {
    data: booking,
    isLoading,
    refetch,
  } = useCachedQuery<BookingDetail>(
    `booking:${id}`,
    () => apiRequest<BookingDetail>(`/bookings/${id}`),
    { enabled: Boolean(id), staleTime: 20_000 }
  );

  const { data: propertiesData } = useCachedQuery<Array<{ currency_symbol: string }>>(
    "properties:list",
    () => apiRequest<Array<{ currency_symbol: string }>>("/properties"),
    { staleTime: 120_000 }
  );

  const sym = propertiesData?.[0]?.currency_symbol || "$";
  const loading = isLoading && !booking;

  useEffect(() => {
    if (booking?.outstanding_amount !== undefined) {
      setPayAmount(booking.outstanding_amount || "0.00");
    }
  }, [booking?.outstanding_amount]);

  const invalidateBookingRelated = () => {
    invalidateQueries([
      `booking:${id}`,
      "bookings:",
      "dashboard:",
      "calendar:",
      "rooms:",
      "invoices:",
      "payments:",
      "notifications:",
      "reports:",
    ]);
    refetch();
  };

  const runTransition = async (action: "check-in" | "check-out" | "cancel") => {
    if (!booking) return;
    if (action === "cancel" && !window.confirm("Are you sure you want to cancel this booking?")) return;
    try {
      await apiRequest(`/bookings/${booking.id}/${action}`, {
        method: "POST",
        body: action === "cancel" ? JSON.stringify({ reason: "Cancelled by admin" }) : undefined,
      });
      toast({ title: "Booking updated" });
      invalidateBookingRelated();
    } catch (err) {
      toast({ variant: "error", title: "Action failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const handleRecordPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!booking) return;
    try {
      await apiRequest(`/bookings/${booking.id}/payments`, {
        method: "POST",
        body: JSON.stringify({
          amount: payAmount,
          payment_date: new Date().toISOString().slice(0, 10),
          payment_method: payMethod,
          reference_number: payRef || null,
        }),
      });
      toast({ title: "Payment recorded" });
      setPayOpen(false);
      invalidateBookingRelated();
    } catch (err) {
      toast({ variant: "error", title: "Failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const handleGenerateInvoice = async () => {
    if (!booking || generatingInv) return;
    setGeneratingInv(true);
    try {
      const idempKey = `inv-${booking.id}-${Date.now()}`;
      const inv = await apiRequest<InvoiceRecord>(`/bookings/${booking.id}/invoices`, {
        method: "POST",
        body: JSON.stringify({ idempotency_key: idempKey, notes: invNotes || null }),
      });
      toast({ title: "Invoice Generated", description: `Created ${inv.invoice_number} and saved PDF.` });
      setGenOpen(false);
      setInvNotes("");
      setPreviewInvoice(inv);
      setPreviewOpen(true);
      invalidateBookingRelated();
    } catch (err) {
      toast({
        variant: "error",
        title: "Invoice generation failed",
        description: err instanceof ApiError ? err.message : "Could not generate invoice.",
      });
    } finally {
      setGeneratingInv(false);
    }
  };

  const openInvoicePreview = async (invoiceId: string) => {
    const inv = await apiRequest<InvoiceRecord>(`/invoices/${invoiceId}`);
    setPreviewInvoice(inv);
    setPreviewOpen(true);
  };

  const handleDeleteBooking = async () => {
    if (!booking) return;
    try {
      await apiRequest(`/bookings/${booking.id}`, { method: "DELETE" });
      toast({ title: "Booking deleted" });
      invalidateQueries(["bookings:", "dashboard:", "calendar:", "rooms:", "notifications:", "reports:"]);
      navigate("/bookings");
    } catch (err) {
      toast({ variant: "error", title: "Could not delete booking", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  const handleDeletePayment = async () => {
    if (!deletePaymentTarget) return;
    try {
      await apiRequest(`/payments/${deletePaymentTarget.id}`, { method: "DELETE" });
      toast({ title: "Payment deleted", description: "Booking and invoice balances recalculated." });
      invalidateBookingRelated();
    } catch (err) {
      toast({ variant: "error", title: "Could not delete payment", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  const canDeletePayment = can("payments", "delete") || can("invoices", "delete") || can("bookings", "delete");

  if (loading || !booking) {
    return <DetailPageSkeleton />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Button variant="outline" size="icon" onClick={() => navigate("/bookings")}>
            <ArrowLeft className="h-4 w-4" />
          </Button>
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-2xl font-bold text-slate-900 font-mono">{booking.booking_reference}</h1>
              <Badge variant={statusBadgeVariant(booking.status)}>{booking.status.replace("_", " ")}</Badge>
              <Badge variant={statusBadgeVariant(booking.payment_status)}>{booking.payment_status}</Badge>
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              Source: {formatSourceLabel(booking.booking_source)} {booking.external_reference ? `(${booking.external_reference})` : ""}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {can("bookings", "edit") && booking.status === "confirmed" && (
            <Button size="sm" onClick={() => runTransition("check-in")}>
              <LogIn className="h-4 w-4" /> Check In
            </Button>
          )}
          {can("bookings", "edit") && booking.status === "checked_in" && (
            <Button size="sm" onClick={() => runTransition("check-out")}>
              <LogOut className="h-4 w-4" /> Check Out
            </Button>
          )}
          {can("bookings", "edit") && booking.status !== "cancelled" && booking.status !== "checked_out" && (
            <Button size="sm" variant="outline" onClick={() => runTransition("cancel")}>
              <Ban className="h-4 w-4 text-red-600" /> Cancel
            </Button>
          )}
          {can("bookings", "edit") && Number(booking.outstanding_amount) > 0 && booking.status !== "cancelled" && (
            <Button size="sm" variant="outline" onClick={() => setPayOpen(true)}>
              <CreditCard className="h-4 w-4" /> Record Payment
            </Button>
          )}
          {can("invoices", "create") && (
            <Button size="sm" variant="secondary" onClick={() => setGenOpen(true)}>
              <FilePlus2 className="h-4 w-4" /> Generate Invoice
            </Button>
          )}
          {can("bookings", "delete") && booking.status !== "checked_in" && (
            <Button size="sm" variant="destructive" onClick={() => setDeleteBookingOpen(true)}>
              <Trash2 className="h-4 w-4" /> Delete
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Stay & Guest Summary */}
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Reservation & Financial Summary</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 rounded-xl bg-slate-50 p-4 border text-xs">
              <div>
                <div className="text-slate-500">Guest</div>
                <div className="font-semibold text-slate-900 mt-0.5">{booking.guest?.full_name}</div>
                <div className="text-slate-500">{booking.guest?.phone}</div>
              </div>
              <div>
                <div className="text-slate-500">Check-in</div>
                <div className="font-semibold mt-0.5">{booking.check_in_date}</div>
                <div className="text-slate-500">{booking.check_in_time}</div>
              </div>
              <div>
                <div className="text-slate-500">Check-out</div>
                <div className="font-semibold mt-0.5">{booking.check_out_date}</div>
                <div className="text-slate-500">{booking.check_out_time}</div>
              </div>
              <div>
                <div className="text-slate-500">Room(s)</div>
                <div className="font-semibold mt-0.5">
                  {booking.rooms.map((r) => `Room ${r.room_number}`).join(", ")}
                </div>
                <div className="text-slate-500">{booking.nights} night(s) • {booking.adults}A/{booking.children}C</div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 text-sm">
              <div className="space-y-2 text-xs">
                <h4 className="font-semibold text-slate-800 uppercase tracking-wider">Charges Breakdown</h4>
                <div className="flex justify-between"><span>Room Charges</span><span>{formatCurrency(booking.accommodation_amount, sym)}</span></div>
                <div className="flex justify-between"><span>Additional Services</span><span>{formatCurrency(booking.additional_charges, sym)}</span></div>
                <div className="flex justify-between"><span>Extra Guest Charges</span><span>{formatCurrency(booking.extra_guest_charges, sym)}</span></div>
                <div className="flex justify-between"><span>Cleaning Charges</span><span>{formatCurrency(booking.cleaning_charges, sym)}</span></div>
                <div className="flex justify-between"><span>Discounts</span><span>-{formatCurrency(booking.discount_amount, sym)}</span></div>
                <div className="flex justify-between"><span>Taxes</span><span>{formatCurrency(booking.tax_amount, sym)}</span></div>
                <div className="flex justify-between font-bold text-sm border-t pt-2 text-[#0F2942]">
                  <span>Total Booking Amount</span><span>{formatCurrency(booking.total_amount, sym)}</span>
                </div>
                <div className="flex justify-between text-emerald-700 font-semibold">
                  <span>Amount Paid</span><span>{formatCurrency(booking.amount_received, sym)}</span>
                </div>
                <div className="flex justify-between text-amber-700 font-semibold">
                  <span>Outstanding Balance</span><span>{formatCurrency(booking.outstanding_amount, sym)}</span>
                </div>
              </div>

              <div className="space-y-3 text-xs">
                <h4 className="font-semibold text-slate-800 uppercase tracking-wider">Platform Commission</h4>
                {booking.commission?.is_applicable ? (
                  <div className="rounded-lg bg-amber-50/70 border border-amber-200 p-3 space-y-1.5">
                    <div className="flex justify-between"><span>Platform</span><strong>{booking.commission.platform_name}</strong></div>
                    <div className="flex justify-between"><span>Rate</span><span>{booking.commission.commission_rate} ({booking.commission.commission_type})</span></div>
                    <div className="flex justify-between"><span>Commission Deducted</span><strong>{formatCurrency(booking.commission.final_amount, sym)}</strong></div>
                    <div className="flex justify-between text-emerald-800 border-t border-amber-200 pt-1.5">
                      <span>Net After Commission</span><strong>{formatCurrency(booking.commission.net_amount_after_commission, sym)}</strong>
                    </div>
                  </div>
                ) : (
                  <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-emerald-800">
                    Direct booking — Zero platform commission ({formatCurrency(0, sym)}).
                  </div>
                )}

                <h4 className="font-semibold text-slate-800 uppercase tracking-wider pt-2">Payment History</h4>
                {booking.payments.length === 0 ? (
                  <p className="text-slate-400">No payments recorded yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {booking.payments.map((p) => (
                      <div key={p.id} className="flex items-center justify-between rounded border px-2.5 py-1.5">
                        <span>{p.payment_date} • {p.payment_method}</span>
                        <div className="flex items-center gap-2">
                          <strong>{formatCurrency(p.amount, sym)}</strong>
                          {canDeletePayment && (
                            <button
                              type="button"
                              title="Delete Payment"
                              onClick={() => setDeletePaymentTarget(p)}
                              className="text-red-500 hover:text-red-700 p-0.5 rounded"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Associated Invoices */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              <span>Invoices ({booking.invoices.length})</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {booking.invoices.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center space-y-3">
                <FileText className="h-8 w-8 text-slate-400 mx-auto" />
                <p className="text-xs text-slate-500">
                  No invoice has been generated yet. Invoices are only created when you click <strong>Generate Invoice</strong>.
                </p>
                {can("invoices", "create") && (
                  <Button size="sm" variant="secondary" onClick={() => setGenOpen(true)}>
                    <FilePlus2 className="h-4 w-4" /> Generate Invoice
                  </Button>
                )}
              </div>
            ) : (
              booking.invoices.map((inv) => (
                <div key={inv.id} className="rounded-xl border p-3 space-y-2 hover:bg-slate-50">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-bold text-[#0F2942]">{inv.invoice_number}</span>
                    <Badge variant={statusBadgeVariant(inv.status)}>{inv.status}</Badge>
                  </div>
                  <div className="flex justify-between text-xs text-slate-600">
                    <span>{inv.issue_date}</span>
                    <strong className="text-slate-900">{formatCurrency(inv.total_amount, sym)}</strong>
                  </div>
                  <Button size="sm" variant="outline" className="w-full" onClick={() => openInvoicePreview(inv.id)}>
                    Preview & Download PDF
                  </Button>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {/* Record Payment Dialog */}
      <Dialog open={payOpen} onOpenChange={setPayOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>Record Guest Payment</DialogTitle></DialogHeader>
          <form onSubmit={handleRecordPayment} className="space-y-4">
            <div className="space-y-1">
              <Label>Amount ({sym})</Label>
              <Input type="number" step="0.01" required value={payAmount} onChange={(e) => setPayAmount(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Payment Method</Label>
              <Select value={payMethod} onChange={(e) => setPayMethod(e.target.value)}>
                <option value="card">Card</option>
                <option value="cash">Cash</option>
                <option value="bank_transfer">Bank Transfer</option>
                <option value="ota_payout">OTA Payout</option>
                <option value="other">Other</option>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Reference Number</Label>
              <Input value={payRef} onChange={(e) => setPayRef(e.target.value)} placeholder="Receipt / TXN ID" />
            </div>
            <Button type="submit" className="w-full">Save Payment</Button>
          </form>
        </DialogContent>
      </Dialog>

      {/* Generate Invoice Confirmation Dialog */}
      <Dialog open={genOpen} onOpenChange={setGenOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Generate Invoice</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <p className="text-xs text-slate-600">
              This will issue an official sequential invoice for booking <strong>{booking.booking_reference}</strong> and store the A4 PDF securely.
            </p>
            <div className="space-y-1">
              <Label>Additional Invoice Notes (Optional)</Label>
              <Input value={invNotes} onChange={(e) => setInvNotes(e.target.value)} placeholder="e.g. Paid via Visa ending 4242" />
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setGenOpen(false)}>Cancel</Button>
              <Button variant="secondary" onClick={handleGenerateInvoice} disabled={generatingInv}>
                {generatingInv ? "Generating PDF..." : "Confirm & Generate"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <InvoicePreviewModal
        invoice={previewInvoice}
        open={previewOpen}
        onOpenChange={setPreviewOpen}
        onUpdated={(updated) => {
          setPreviewInvoice(updated);
          invalidateBookingRelated();
        }}
        canEdit={can("invoices", "edit")}
      />

      <ConfirmDeleteDialog
        open={deleteBookingOpen}
        onOpenChange={setDeleteBookingOpen}
        title={`Delete booking ${booking.booking_reference}?`}
        description="This booking will be archived and removed from the calendar. Any recorded payments or active invoices must be removed or voided first."
        onConfirm={handleDeleteBooking}
      />

      <ConfirmDeleteDialog
        open={Boolean(deletePaymentTarget)}
        onOpenChange={(v) => !v && setDeletePaymentTarget(null)}
        title="Delete payment entry?"
        description={`Remove the ${formatCurrency(deletePaymentTarget?.amount || 0, sym)} payment recorded on ${deletePaymentTarget?.payment_date || ""}? Booking and invoice balances will be updated automatically.`}
        onConfirm={handleDeletePayment}
      />
    </div>
  );
}
