import React, { useState } from "react";
import { Download, ExternalLink, FileCheck2, RefreshCw, Ban } from "lucide-react";
import { apiRequest, ApiError, fetchAuthorizedBlob } from "@/lib/api";
import { formatCurrency, formatDisplayDate } from "@/lib/utils";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";

export interface InvoiceRecord {
  id: string;
  invoice_number: string;
  booking_id: string;
  booking_reference?: string;
  invoice_type: string;
  issue_date: string;
  due_date?: string | null;
  status: string;
  payment_status: string;
  currency: string;
  currency_symbol: string;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  total_amount: string;
  amount_paid: string;
  outstanding_balance: string;
  payment_method?: string;
  payment_reference?: string;
  property_snapshot: Record<string, any>;
  guest_snapshot: Record<string, any>;
  stay_snapshot: Record<string, any>;
  notes?: string;
  terms_and_conditions?: string;
  void_reason?: string;
  items: Array<{
    id: string;
    description: string;
    quantity: string;
    unit_price: string;
    amount: string;
    item_type?: string;
  }>;
}

interface Props {
  invoice: InvoiceRecord | null;
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onUpdated?: (updated: InvoiceRecord) => void;
  canEdit?: boolean;
}

export function InvoicePreviewModal({ invoice, open, onOpenChange, onUpdated, canEdit }: Props) {
  const { toast } = useToast();
  const [downloading, setDownloading] = useState(false);
  const [actionMode, setActionMode] = useState<"none" | "void" | "revise">("none");
  const [reason, setReason] = useState("");
  const [processing, setProcessing] = useState(false);

  if (!invoice) return null;
  const sym = invoice.currency_symbol || "N$";
  const prop = invoice.property_snapshot || {};
  const guest = invoice.guest_snapshot || {};
  const stay = invoice.stay_snapshot || {};
  const nightsCount = Number(stay.nights || 1);
  const totalGuests = Number(stay.adults || 1) + Number(stay.children || 0);
  const nightsLabel = `${nightsCount} ${nightsCount === 1 ? "night" : "nights"}`;
  const guestsLabel = `${totalGuests} ${totalGuests === 1 ? "guest" : "guests"}`;
  const stayPeriod = `${formatDisplayDate(stay.check_in_date)} – ${formatDisplayDate(stay.check_out_date)}`;
  const propName = prop.name || "EasyStay Namibia";
  const payStatusUpper =
    invoice.payment_status === "paid"
      ? "PAID"
      : invoice.payment_status === "partial"
      ? "PARTIAL"
      : "DUE";
  const stampLabel =
    invoice.payment_status === "paid"
      ? "PAID"
      : invoice.payment_status === "partial"
      ? "PARTIAL"
      : "UNPAID";
  const stampColorClass =
    invoice.payment_status === "paid"
      ? "border-[#15803D] text-[#15803D]"
      : invoice.payment_status === "partial"
      ? "border-[#C26B22] text-[#C26B22]"
      : "border-[#DC2626] text-[#DC2626]";
  const isPaid = invoice.payment_status === "paid";

  const handleDownloadPdf = async () => {
    setDownloading(true);
    try {
      const blob = await fetchAuthorizedBlob(`/invoices/${invoice.id}/pdf`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${invoice.invoice_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      toast({
        variant: "error",
        title: "Download failed",
        description: err instanceof ApiError ? err.message : "Could not download PDF.",
      });
    } finally {
      setDownloading(false);
    }
  };

  const handleOpenSignedUrl = async () => {
    try {
      const res = await apiRequest<{ signed_url: string }>(`/invoices/${invoice.id}/download-url`);
      window.open(res.signed_url, "_blank", "noopener,noreferrer");
    } catch {
      handleDownloadPdf();
    }
  };

  const handleVoidOrRevise = async () => {
    if (!reason.trim()) return;
    setProcessing(true);
    try {
      const endpoint = actionMode === "void" ? `/invoices/${invoice.id}/void` : `/invoices/${invoice.id}/revise`;
      const res = await apiRequest<InvoiceRecord>(endpoint, {
        method: "POST",
        body: JSON.stringify({ reason }),
      });
      toast({
        title: actionMode === "void" ? "Invoice voided" : "Revised invoice issued",
        description: actionMode === "revise" ? `Issued ${res.invoice_number}` : `Voided ${invoice.invoice_number}`,
      });
      setActionMode("none");
      setReason("");
      onUpdated?.(res);
    } catch (err) {
      toast({
        variant: "error",
        title: "Action failed",
        description: err instanceof ApiError ? err.message : "Failed to process invoice.",
      });
    } finally {
      setProcessing(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl">
        <DialogHeader>
          <div className="flex flex-wrap items-center justify-between gap-3 pr-6">
            <DialogTitle className="flex items-center gap-2">
              <FileCheck2 className="h-5 w-5 text-[#0D9488]" />
              Invoice Preview — {invoice.invoice_number}
            </DialogTitle>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={statusBadgeVariant(invoice.status)}>{invoice.status.toUpperCase()}</Badge>
              <Badge variant={statusBadgeVariant(invoice.payment_status)}>
                {invoice.payment_status.toUpperCase()}
              </Badge>
              <Button size="sm" variant="secondary" onClick={handleDownloadPdf} disabled={downloading}>
                <Download className="h-4 w-4" />
                {downloading ? "Downloading..." : "Download A4 PDF"}
              </Button>
              <Button size="sm" variant="outline" onClick={handleOpenSignedUrl}>
                <ExternalLink className="h-4 w-4" />
                Signed Link
              </Button>
            </div>
          </div>
        </DialogHeader>

        {/* EasyStay Namibia Accommodation Invoice Template Preview */}
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden shadow-sm text-sm">
          <div className="h-3 bg-[#163459] w-full" />
          <div className="p-6 sm:p-8 space-y-6">
            {/* Header */}
            <div className="flex flex-col sm:flex-row justify-between gap-4 pb-4 border-b-2 border-[#B87D24]">
              <div className="flex items-start gap-4">
                <img
                  src="/logo.jpeg"
                  alt={propName}
                  className="h-16 w-16 rounded-lg object-cover border border-slate-200 shrink-0"
                />
                <div className="space-y-0.5 text-xs text-slate-500">
                  <h3 className="text-lg font-bold text-[#163459]">{propName}</h3>
                  <p>{prop.address || "1366 Ombika Street, Wild Olive Complex, 2nd Floor, Unit 93"}</p>
                  <p>{prop.city || "Windhoek"}, {prop.country || "Namibia"}</p>
                  <p>{prop.contact_number || "+264 81 723 9999"} | {prop.email || "bookings@easystaynamibia.com"}</p>
                  <p>
                    Registration No. {prop.registration_no || "16657091"} | VAT No.: {prop.tax_id || "N/A"}
                  </p>
                </div>
              </div>
              <div className="sm:text-right space-y-1">
                <div className="text-xl font-bold tracking-tight text-[#163459] leading-tight">
                  {invoice.invoice_type === "revised" ? "REVISED" : "ACCOMMODATION"}
                  <br />
                  INVOICE {invoice.status === "void" ? "(VOID)" : ""}
                </div>
                <div className="text-xs text-slate-500 pt-1">
                  Invoice No.: <span className="font-mono">{invoice.invoice_number}</span>
                </div>
                <div className="text-xs text-slate-500">
                  Invoice date: {formatDisplayDate(invoice.issue_date)}
                </div>
              </div>
            </div>

            {/* Billed To & Stay Details Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="rounded-xl bg-[#F2F5F8] p-4 space-y-1 text-xs">
                <div className="font-bold uppercase tracking-wider text-[#0D6E6E] text-[11px] mb-1.5">
                  BILLED TO
                </div>
                <div className="text-sm font-bold text-slate-900">{guest.full_name}</div>
                <div className="text-slate-500">{guest.address || "Address on file"}</div>
                <div className="text-slate-500">
                  {guest.email || "—"} &nbsp;|&nbsp; {guest.phone || "—"}
                </div>
              </div>

              <div className="rounded-xl bg-[#F2F5F8] p-4 space-y-1.5 text-xs">
                <div className="font-bold uppercase tracking-wider text-[#0D6E6E] text-[11px]">
                  STAY DETAILS
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Property</span>
                  <strong className="text-slate-900 text-right">{propName}</strong>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Room / Unit</span>
                  <strong className="text-slate-900 text-right">{stay.room_summary || "Assigned"}</strong>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Check-in</span>
                  <strong className="text-slate-900 text-right">{formatDisplayDate(stay.check_in_date)}</strong>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Check-out</span>
                  <strong className="text-slate-900 text-right">{formatDisplayDate(stay.check_out_date)}</strong>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Nights / guests</span>
                  <strong className="text-slate-900 text-right">
                    {nightsLabel} / {guestsLabel}
                  </strong>
                </div>
              </div>
            </div>

            {/* Line Items Table */}
            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-[#163459] text-white text-xs">
                    <th className="py-2.5 px-3">Description</th>
                    <th className="py-2.5 px-3">Period</th>
                    <th className="py-2.5 px-3 text-right">Qty</th>
                    <th className="py-2.5 px-3 text-right">Rate</th>
                    <th className="py-2.5 px-3 text-right">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 text-xs">
                  {invoice.items.map((item, idx) => (
                    <tr key={item.id} className={idx % 2 === 1 ? "bg-[#F2F5F8]/70" : "bg-white"}>
                      <td className="py-3 px-3 text-slate-900">
                        <div className="font-semibold">{item.description}</div>
                        {idx === 0 && (
                          <div className="text-[11px] text-slate-500 mt-0.5">
                            Booking reference: {stay.booking_reference}
                            {invoice.notes ? ` • ${invoice.notes}` : ""}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-3 text-slate-500 whitespace-nowrap">
                        {item.item_type === "room" || idx === 0 ? stayPeriod : "—"}
                      </td>
                      <td className="py-3 px-3 text-right">{Number(item.quantity)}</td>
                      <td className="py-3 px-3 text-right whitespace-nowrap">{formatCurrency(item.unit_price, sym)}</td>
                      <td className="py-3 px-3 text-right font-semibold whitespace-nowrap">{formatCurrency(item.amount, sym)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Banking Details & Totals */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 items-start">
              <div className="text-xs text-slate-500 space-y-1">
                <div className="font-bold uppercase tracking-wider text-[#163459] text-[11px] mb-1">
                  BANKING DETAILS
                </div>
                <div>{prop.bank_name || "FNB Namibia"}</div>
                <div>Account name: {prop.bank_account_name || "EasyStay Homes"}</div>
                <div>Account number: {prop.bank_account_number || "64291630943"}</div>
              </div>

              <div className="rounded-xl bg-[#F2F5F8] p-4 space-y-2 text-xs">
                <div className="flex justify-between text-slate-500">
                  <span>Subtotal</span>
                  <span>{formatCurrency(invoice.subtotal, sym)}</span>
                </div>
                {Number(invoice.discount_amount) > 0 && (
                  <div className="flex justify-between text-slate-500">
                    <span>Discount</span>
                    <span>-{formatCurrency(invoice.discount_amount, sym)}</span>
                  </div>
                )}
                <div className="flex justify-between text-slate-500">
                  <span>VAT / tax (if applicable)</span>
                  <span>{formatCurrency(invoice.tax_amount, sym)}</span>
                </div>
                <div className="flex justify-between text-base font-bold text-[#163459] border-t-2 border-[#B87D24] pt-2">
                  <span>TOTAL</span>
                  <span>{formatCurrency(invoice.total_amount, sym)}</span>
                </div>
              </div>
            </div>

            {/* Payment Status Banner */}
            <div
              className={`border-l-4 px-4 py-3 text-xs space-y-1 ${
                isPaid
                  ? "bg-[#F0FDF4] border-[#0D6E6E]"
                  : "bg-[#FDF8EC] border-[#B87D24]"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold text-[#163459]">
                  PAYMENT STATUS: {payStatusUpper}
                </span>
                <span className="text-slate-700">
                  Amount paid: {formatCurrency(invoice.amount_paid, sym)}
                </span>
                <span className={`font-bold ${isPaid ? "text-emerald-800" : "text-[#0D6E6E]"}`}>
                  BALANCE DUE &nbsp;{formatCurrency(invoice.outstanding_balance, sym)}
                </span>
              </div>
              <div className="text-[11px] text-slate-500">
                Payment due: {formatDisplayDate(invoice.due_date || stay.check_in_date)} &nbsp;|&nbsp;{" "}
                {invoice.terms_and_conditions || "Payment due upon check-in unless otherwise agreed."}
              </div>
              {invoice.void_reason && (
                <div className="text-red-700 pt-1">
                  <strong>Void Reason:</strong> {invoice.void_reason}
                </div>
              )}
            </div>

            {/* Your Stay At A Glance Card */}
            <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-4 sm:p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold uppercase tracking-wider text-[#163459] text-xs">
                  YOUR STAY AT A GLANCE
                </span>
                <span className="text-[11px] text-slate-500">
                  Booking reference {stay.booking_reference || "—"}
                </span>
              </div>

              <div className="space-y-1.5 px-1">
                <div className="flex justify-between text-[11px] font-bold uppercase text-[#163459]">
                  <span>CHECK-IN</span>
                  <span>CHECK-OUT</span>
                </div>
                <div className="relative flex items-center py-1">
                  <span className="h-3 w-3 rounded-full bg-[#0D6E6E] shrink-0" />
                  <div className="flex-1 h-[1.5px] bg-slate-300 relative mx-0.5">
                    <span className="absolute -top-4 left-1/2 -translate-x-1/2 text-[11px] text-slate-500 whitespace-nowrap">
                      {nightsLabel}
                    </span>
                  </div>
                  <span className="h-3 w-3 rounded-full bg-[#0D6E6E] shrink-0" />
                </div>
                <div className="flex justify-between text-sm font-bold text-[#163459]">
                  <span>{formatDisplayDate(stay.check_in_date)}</span>
                  <span>{formatDisplayDate(stay.check_out_date)}</span>
                </div>
              </div>

              <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase text-[#0D6E6E]">
                    NEED HELP WITH YOUR STAY OR INVOICE?
                  </span>
                  <span className="text-xs text-slate-700">
                    {prop.contact_number || "+264 81 723 9999"} &nbsp;|&nbsp;{" "}
                    {prop.email || "bookings@easystaynamibia.com"}
                  </span>
                </div>
                <div className="text-[11px] text-slate-500">
                  Please quote invoice {invoice.invoice_number} when making your payment or contacting us.
                </div>
              </div>
            </div>

            {/* Payment Status Stamp */}
            <div className="flex justify-end py-2 pr-2">
              <div
                className={`-rotate-[9deg] rounded-lg border-2 bg-white/95 p-1 shadow-xs select-none ${stampColorClass}`}
              >
                <div className={`rounded-md border px-5 py-2 text-center ${stampColorClass}`}>
                  <div className="text-[10px] font-bold tracking-wider uppercase leading-none">
                    PAYMENT STATUS
                  </div>
                  <div className="text-2xl font-extrabold tracking-wide leading-tight my-0.5">
                    {stampLabel}
                  </div>
                  <div className="text-[9px] font-bold whitespace-nowrap leading-none">
                    PAID: {formatCurrency(invoice.amount_paid, sym)} &nbsp;|&nbsp; DUE:{" "}
                    {formatCurrency(invoice.outstanding_balance, sym)}
                  </div>
                </div>
              </div>
            </div>

            {/* Footer */}
            <div className="border-t pt-4 text-xs space-y-1">
              <div className="font-bold text-[#163459]">Thank you for choosing {propName}.</div>
              <div className="text-slate-500">
                We appreciate your booking. &nbsp;|&nbsp; {prop.website || "www.easystaynamibia.com"}
              </div>
            </div>
          </div>
        </div>

        {/* Controlled Correction Workflow */}
        {canEdit && invoice.status === "issued" && (
          <div className="border-t pt-4 space-y-3">
            {actionMode === "none" ? (
              <div className="flex flex-wrap gap-2 justify-end">
                <Button size="sm" variant="outline" onClick={() => setActionMode("revise")}>
                  <RefreshCw className="h-3.5 w-3.5" /> Issue Revised Invoice
                </Button>
                <Button size="sm" variant="destructive" onClick={() => setActionMode("void")}>
                  <Ban className="h-3.5 w-3.5" /> Void Invoice
                </Button>
              </div>
            ) : (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2">
                <Label>
                  {actionMode === "void" ? "Reason for voiding invoice:" : "Reason for issuing revised invoice:"}
                </Label>
                <Input
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Enter audit reason..."
                />
                <div className="flex justify-end gap-2">
                  <Button size="sm" variant="outline" onClick={() => setActionMode("none")}>Cancel</Button>
                  <Button
                    size="sm"
                    variant={actionMode === "void" ? "destructive" : "default"}
                    disabled={!reason.trim() || processing}
                    onClick={handleVoidOrRevise}
                  >
                    {processing ? "Processing..." : "Confirm"}
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
