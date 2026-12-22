import React, { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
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

interface ExpenseRow {
  id: string;
  category: string;
  description: string;
  amount: string;
  expense_date: string;
  payment_method: string;
  vendor?: string;
}

export function ExpensesPage() {
  const { can } = useAuth();
  const { toast } = useToast();
  const [open, setOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ExpenseRow | null>(null);

  const [form, setForm] = useState({
    category: "utilities",
    description: "",
    amount: "",
    expense_date: new Date().toISOString().slice(0, 10),
    payment_method: "card",
    vendor: "",
  });

  const {
    data: expensesData,
    isLoading,
    refetch,
  } = useCachedQuery<ExpenseRow[]>(
    "expenses:list",
    () => apiRequest<ExpenseRow[]>("/expenses"),
    { staleTime: 30_000 }
  );

  const { data: propertiesData } = useCachedQuery<Array<{ id: string; currency_symbol: string }>>(
    "properties:list",
    () => apiRequest<Array<{ id: string; currency_symbol: string }>>("/properties"),
    { staleTime: 120_000 }
  );

  const expenses = expensesData || [];
  const propertyId = propertiesData?.[0]?.id || "";
  const sym = propertiesData?.[0]?.currency_symbol || "$";
  const loading = isLoading && !expensesData;

  const invalidateExpenseRelated = () => {
    invalidateQueries(["expenses:", "dashboard:", "reports:"]);
    refetch();
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest("/expenses", {
        method: "POST",
        body: JSON.stringify({ ...form, property_id: propertyId }),
      });
      toast({ title: "Expense recorded" });
      setOpen(false);
      setForm({ ...form, description: "", amount: "", vendor: "" });
      invalidateExpenseRelated();
    } catch (err) {
      toast({ variant: "error", title: "Failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/expenses/${deleteTarget.id}`, { method: "DELETE" });
      toast({ title: "Expense deleted" });
      invalidateExpenseRelated();
    } catch (err) {
      toast({ variant: "error", title: "Could not delete expense", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Operating Expenses</h1>
          <p className="text-sm text-slate-500">Track utilities, maintenance, supplies, and property overheads.</p>
        </div>
        {can("expenses", "create") && (
          <Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Add Expense</Button>
        )}
      </div>

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Date</th>
                <th className="py-3 px-4">Category</th>
                <th className="py-3 px-4">Description</th>
                <th className="py-3 px-4">Vendor</th>
                <th className="py-3 px-4">Method</th>
                <th className="py-3 px-4 text-right">Amount</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                Array.from({ length: 5 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 7 }).map((__, col) => (
                      <td key={col} className="py-3.5 px-4">
                        <Skeleton className={`h-4 ${col === 6 ? "w-12 ml-auto" : "w-24"}`} />
                      </td>
                    ))}
                  </tr>
                ))
              ) : expenses.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-slate-500">No operating expenses recorded yet.</td>
                </tr>
              ) : (
                expenses.map((ex) => (
                <tr key={ex.id}>
                  <td className="py-3 px-4 font-mono text-xs">{ex.expense_date}</td>
                  <td className="py-3 px-4"><Badge>{ex.category}</Badge></td>
                  <td className="py-3 px-4 font-medium">{ex.description}</td>
                  <td className="py-3 px-4 text-xs text-slate-500">{ex.vendor || "—"}</td>
                  <td className="py-3 px-4 text-xs capitalize">{ex.payment_method}</td>
                  <td className="py-3 px-4 text-right font-semibold text-red-700">{formatCurrency(ex.amount, sym)}</td>
                  <td className="py-3 px-4 text-right">
                    {can("expenses", "delete") && (
                      <Button size="sm" variant="ghost" title="Delete Expense" onClick={() => setDeleteTarget(ex)}>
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

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>Record Operating Expense</DialogTitle></DialogHeader>
          <form onSubmit={handleSave} className="space-y-3">
            <div className="space-y-1">
              <Label>Category</Label>
              <Select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
                <option value="utilities">Utilities</option>
                <option value="maintenance">Maintenance</option>
                <option value="supplies">Supplies</option>
                <option value="marketing">Marketing</option>
                <option value="taxes">Taxes</option>
                <option value="other">Other</option>
              </Select>
            </div>
            <div className="space-y-1"><Label>Description *</Label><Input required value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1"><Label>Amount ({sym}) *</Label><Input type="number" step="0.01" required value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></div>
              <div className="space-y-1"><Label>Date *</Label><Input type="date" required value={form.expense_date} onChange={(e) => setForm({ ...form, expense_date: e.target.value })} /></div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <Label>Payment Method</Label>
                <Select value={form.payment_method} onChange={(e) => setForm({ ...form, payment_method: e.target.value })}>
                  <option value="card">Card</option>
                  <option value="cash">Cash</option>
                  <option value="bank_transfer">Bank Transfer</option>
                </Select>
              </div>
              <div className="space-y-1"><Label>Vendor</Label><Input value={form.vendor} onChange={(e) => setForm({ ...form, vendor: e.target.value })} /></div>
            </div>
            <Button type="submit" className="w-full">Save Expense</Button>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDeleteDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title="Delete expense record?"
        description={`Remove "${deleteTarget?.description || ""}" (${formatCurrency(deleteTarget?.amount || 0, sym)}) from operating expenses?`}
        onConfirm={handleDelete}
      />
    </div>
  );
}
