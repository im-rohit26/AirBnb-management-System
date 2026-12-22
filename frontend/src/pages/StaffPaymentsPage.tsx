import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Download, FileCheck2, Plus, Trash2, Wallet } from "lucide-react";
import { apiRequest, ApiError, fetchAuthorizedBlob } from "@/lib/api";
import { invalidateQueries, useCachedQuery } from "@/lib/queryCache";
import { formatCurrency } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

interface StaffPaymentRow {
  id: string;
  payment_reference: string;
  staff_id: string;
  staff_name: string;
  job_role: string;
  payment_date: string;
  period_start: string;
  period_end: string;
  days_worked: string;
  daily_wage_snapshot: string;
  gross_salary: string;
  previous_outstanding: string;
  advance_deducted: string;
  advance_paid: string;
  amount_paid: string;
  remaining_balance: string;
  payment_method: string;
  transaction_reference?: string;
  has_receipt: boolean;
  receipt?: {
    id: string;
    receipt_number: string;
    issue_date: string;
  };
}

export function StaffPaymentsPage() {
  const { can } = useAuth();
  const { toast } = useToast();
  const [searchParams] = useSearchParams();

  const todayStr = new Date().toISOString().slice(0, 10);
  const monthStartStr = `${todayStr.slice(0, 7)}-01`;

  const [payOpen, setPayOpen] = useState(searchParams.get("action") === "new");
  const [staffId, setStaffId] = useState("");
  const [periodStart, setPeriodStart] = useState(monthStartStr);
  const [periodEnd, setPeriodEnd] = useState(todayStr);
  const [paymentDate, setPaymentDate] = useState(todayStr);
  const [previewCalc, setPreviewCalc] = useState<{
    days_worked: string;
    daily_wage: string;
    gross_salary: string;
    previous_outstanding: string;
    total_payable: string;
  } | null>(null);
  const [calcLoading, setCalcLoading] = useState(false);
  const [advanceDeducted, setAdvanceDeducted] = useState("0.00");
  const [advancePaid, setAdvancePaid] = useState("0.00");
  const [amountPaid, setAmountPaid] = useState("0.00");
  const [method, setMethod] = useState("cash");
  const [txRef, setTxRef] = useState("");
  const [notes, setNotes] = useState("");

  const [receiptModal, setReceiptModal] = useState<StaffPaymentRow | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<StaffPaymentRow | null>(null);

  const {
    data: paymentsData,
    isLoading,
    refetch,
  } = useCachedQuery<StaffPaymentRow[]>(
    "staff-payments:list",
    () => apiRequest<StaffPaymentRow[]>("/staff-payments"),
    { staleTime: 30_000 }
  );

  const { data: staffData } = useCachedQuery<Array<{ id: string; full_name: string; daily_wage: string }>>(
    "staff:list",
    () => apiRequest<Array<{ id: string; full_name: string; daily_wage: string }>>("/staff"),
    { staleTime: 30_000 }
  );

  const { data: propertiesData } = useCachedQuery<Array<{ currency_symbol: string }>>(
    "properties:list",
    () => apiRequest<Array<{ currency_symbol: string }>>("/properties"),
    { staleTime: 120_000 }
  );

  const payments = paymentsData || [];
  const staffList = staffData || [];
  const sym = propertiesData?.[0]?.currency_symbol || "$";
  const loading = isLoading && !paymentsData;

  useEffect(() => {
    if (staffList[0] && !staffId) setStaffId(staffList[0].id);
  }, [staffList, staffId]);

  useEffect(() => {
    if (!payOpen || !staffId || !periodStart || !periodEnd || periodEnd < periodStart) return;
    setCalcLoading(true);
    apiRequest<any>(
      `/staff-payments/calculate?staff_id=${staffId}&period_start=${periodStart}&period_end=${periodEnd}`
    )
      .then((res) => {
        setPreviewCalc(res);
        setAmountPaid(res.total_payable || "0.00");
      })
      .catch(() => {})
      .finally(() => setCalcLoading(false));
  }, [payOpen, staffId, periodStart, periodEnd]);

  const invalidateStaffPay = () => {
    invalidateQueries(["staff-payments:", "staff:", "notifications:", "dashboard:", "reports:"]);
    refetch();
  };

  const handleRecordPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest("/staff-payments", {
        method: "POST",
        body: JSON.stringify({
          staff_id: staffId,
          payment_date: paymentDate,
          period_start: periodStart,
          period_end: periodEnd,
          advance_deducted: advanceDeducted,
          advance_paid: advancePaid,
          amount_paid: amountPaid,
          payment_method: method,
          transaction_reference: txRef || null,
          idempotency_key: `sp-${staffId}-${Date.now()}`,
          notes: notes || null,
        }),
      });
      toast({ title: "Staff payment recorded" });
      setPayOpen(false);
      invalidateStaffPay();
    } catch (err) {
      toast({ variant: "error", title: "Could not save payment", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const handleGenerateReceipt = async (row: StaffPaymentRow) => {
    try {
      const updated = await apiRequest<StaffPaymentRow>(`/staff-payments/${row.id}/receipt`, {
        method: "POST",
      });
      toast({ title: "Payment Receipt Generated", description: `Issued ${updated.receipt?.receipt_number}` });
      setReceiptModal(updated);
      invalidateStaffPay();
    } catch (err) {
      toast({ variant: "error", title: "Receipt generation failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const downloadReceiptPdf = async (row: StaffPaymentRow) => {
    const blob = await fetchAuthorizedBlob(`/staff-payments/${row.id}/receipt/pdf`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${row.receipt?.receipt_number || row.payment_reference}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDeletePayment = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/staff-payments/${deleteTarget.id}`, { method: "DELETE" });
      toast({ title: "Staff payment deleted" });
      invalidateStaffPay();
    } catch (err) {
      toast({ variant: "error", title: "Could not delete payment", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Staff Payments & Receipts</h1>
          <p className="text-sm text-slate-500">
            Salaries are calculated strictly from attendance days × daily wage. Generate official wage receipts on demand.
          </p>
        </div>
        {can("staff_payments", "create") && (
          <Button onClick={() => setPayOpen(true)}><Plus className="h-4 w-4" /> Record Staff Payment</Button>
        )}
      </div>

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Ref</th>
                <th className="py-3 px-4">Employee</th>
                <th className="py-3 px-4">Period</th>
                <th className="py-3 px-4 text-right">Days × Rate</th>
                <th className="py-3 px-4 text-right">Gross</th>
                <th className="py-3 px-4 text-right">Paid</th>
                <th className="py-3 px-4 text-right">Balance</th>
                <th className="py-3 px-4 text-right">Receipt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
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
              ) : payments.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-slate-500">
                    <Wallet className="h-8 w-8 text-slate-300 mx-auto mb-2" />
                    No staff payments recorded yet.
                  </td>
                </tr>
              ) : (
                payments.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50/80">
                    <td className="py-3 px-4 font-mono text-xs font-bold text-[#0F2942]">{p.payment_reference}</td>
                    <td className="py-3 px-4">
                      <div className="font-medium text-slate-900">{p.staff_name}</div>
                      <div className="text-xs text-slate-500 capitalize">{p.job_role}</div>
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <div>{p.period_start} → {p.period_end}</div>
                      <div className="text-slate-400">Paid on {p.payment_date}</div>
                    </td>
                    <td className="py-3 px-4 text-right text-xs">
                      {p.days_worked} × {formatCurrency(p.daily_wage_snapshot, sym)}
                    </td>
                    <td className="py-3 px-4 text-right text-xs font-medium">{formatCurrency(p.gross_salary, sym)}</td>
                    <td className="py-3 px-4 text-right font-semibold text-emerald-700">{formatCurrency(p.amount_paid, sym)}</td>
                    <td className="py-3 px-4 text-right font-semibold text-amber-700">{formatCurrency(p.remaining_balance, sym)}</td>
                    <td className="py-3 px-4 text-right">
                      <div className="flex justify-end items-center gap-1.5">
                        {p.has_receipt ? (
                          <>
                            <Button size="sm" variant="outline" onClick={() => setReceiptModal(p)}>
                              Preview
                            </Button>
                            <Button size="sm" variant="secondary" onClick={() => downloadReceiptPdf(p)}>
                              <Download className="h-3.5 w-3.5" /> PDF
                            </Button>
                          </>
                        ) : (
                          can("staff_payments", "create") && (
                            <Button size="sm" variant="secondary" onClick={() => handleGenerateReceipt(p)}>
                              <FileCheck2 className="h-3.5 w-3.5" /> Generate Receipt
                            </Button>
                          )
                        )}
                        {can("staff_payments", "delete") && (
                          <Button size="sm" variant="ghost" title="Delete Staff Payment" onClick={() => setDeleteTarget(p)}>
                            <Trash2 className="h-3.5 w-3.5 text-red-500" />
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Record Staff Payment Modal */}
      <Dialog open={payOpen} onOpenChange={setPayOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>Record Staff Salary / Wage Payment</DialogTitle></DialogHeader>
          <form onSubmit={handleRecordPayment} className="space-y-3">
            <div className="space-y-1">
              <Label>Employee</Label>
              <Select value={staffId} onChange={(e) => setStaffId(e.target.value)}>
                {staffList.map((s) => (
                  <option key={s.id} value={s.id}>{s.full_name} ({formatCurrency(s.daily_wage, sym)}/day)</option>
                ))}
              </Select>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div className="space-y-1"><Label>Period Start</Label><Input type="date" value={periodStart} onChange={(e) => setPeriodStart(e.target.value)} /></div>
              <div className="space-y-1"><Label>Period End</Label><Input type="date" value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} /></div>
              <div className="space-y-1"><Label>Payment Date</Label><Input type="date" value={paymentDate} onChange={(e) => setPaymentDate(e.target.value)} /></div>
            </div>

            {calcLoading && !previewCalc ? (
              <Skeleton className="h-24 w-full rounded-xl" />
            ) : previewCalc && (
              <div className="rounded-xl bg-slate-50 border p-3 text-xs space-y-1">
                <div className="flex justify-between"><span>Days Worked (Attendance):</span><strong>{previewCalc.days_worked} days</strong></div>
                <div className="flex justify-between"><span>Gross Salary ({previewCalc.days_worked} × {formatCurrency(previewCalc.daily_wage, sym)}):</span><strong>{formatCurrency(previewCalc.gross_salary, sym)}</strong></div>
                <div className="flex justify-between"><span>Previous Outstanding Balance:</span><strong>{formatCurrency(previewCalc.previous_outstanding, sym)}</strong></div>
                <div className="flex justify-between text-sm font-bold text-[#0F2942] border-t pt-1">
                  <span>Total Payable:</span><span>{formatCurrency(previewCalc.total_payable, sym)}</span>
                </div>
              </div>
            )}

            <div className="grid grid-cols-3 gap-3">
              <div className="space-y-1"><Label>Advance Deducted</Label><Input type="number" step="0.01" value={advanceDeducted} onChange={(e) => setAdvanceDeducted(e.target.value)} /></div>
              <div className="space-y-1"><Label>Extra Advance Paid</Label><Input type="number" step="0.01" value={advancePaid} onChange={(e) => setAdvancePaid(e.target.value)} /></div>
              <div className="space-y-1"><Label>Amount Paid Now *</Label><Input type="number" step="0.01" required value={amountPaid} onChange={(e) => setAmountPaid(e.target.value)} /></div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label>Payment Method</Label>
                <Select value={method} onChange={(e) => setMethod(e.target.value)}>
                  <option value="cash">Cash</option>
                  <option value="bank_transfer">Bank Transfer</option>
                  <option value="upi">UPI / Instant</option>
                  <option value="cheque">Cheque</option>
                </Select>
              </div>
              <div className="space-y-1"><Label>Transaction Ref</Label><Input value={txRef} onChange={(e) => setTxRef(e.target.value)} placeholder="Optional ref" /></div>
            </div>
            <div className="space-y-1"><Label>Notes</Label><Input value={notes} onChange={(e) => setNotes(e.target.value)} /></div>
            <Button type="submit" className="w-full">Save Payment Record</Button>
          </form>
        </DialogContent>
      </Dialog>

      {/* Receipt Preview Modal */}
      <Dialog open={Boolean(receiptModal)} onOpenChange={(o) => !o && setReceiptModal(null)}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center justify-between pr-6">
              <span>Wage Payment Receipt — {receiptModal?.receipt?.receipt_number}</span>
            </DialogTitle>
          </DialogHeader>
          {receiptModal && (
            <div className="space-y-4 text-sm">
              <div className="rounded-xl border bg-slate-50 p-4 space-y-2 text-xs">
                <div className="flex justify-between"><span>Employee:</span><strong>{receiptModal.staff_name}</strong></div>
                <div className="flex justify-between"><span>Payment Reference:</span><span className="font-mono">{receiptModal.payment_reference}</span></div>
                <div className="flex justify-between"><span>Period:</span><span>{receiptModal.period_start} to {receiptModal.period_end}</span></div>
                <div className="flex justify-between"><span>Days Worked × Daily Wage:</span><span>{receiptModal.days_worked} × {formatCurrency(receiptModal.daily_wage_snapshot, sym)}</span></div>
                <div className="flex justify-between"><span>Gross Salary:</span><span>{formatCurrency(receiptModal.gross_salary, sym)}</span></div>
                <div className="flex justify-between"><span>Previous Outstanding:</span><span>{formatCurrency(receiptModal.previous_outstanding, sym)}</span></div>
                <div className="flex justify-between font-bold text-emerald-700 border-t pt-2">
                  <span>Amount Paid:</span><span>{formatCurrency(receiptModal.amount_paid, sym)}</span>
                </div>
                <div className="flex justify-between font-semibold text-amber-700">
                  <span>Remaining Balance:</span><span>{formatCurrency(receiptModal.remaining_balance, sym)}</span>
                </div>
                <div className="pt-2 text-[11px] text-slate-500">
                  Note: Wage statement / payment receipt (non-tax receipt).
                </div>
              </div>
              <Button className="w-full" variant="secondary" onClick={() => downloadReceiptPdf(receiptModal)}>
                <Download className="h-4 w-4" /> Download Receipt PDF
              </Button>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDeleteDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title={`Delete staff payment ${deleteTarget?.payment_reference || ""}?`}
        description={`Remove the ${formatCurrency(deleteTarget?.amount_paid || 0, sym)} salary payment for ${deleteTarget?.staff_name || "this employee"}?`}
        onConfirm={handleDeletePayment}
      />
    </div>
  );
}
