import React, { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { invalidateQueries, useCachedQuery } from "@/lib/queryCache";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Textarea } from "@/components/ui/input";
import { SettingsSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

export function SettingsPage() {
  const { toast } = useToast();
  const [form, setForm] = useState({
    invoice_prefix: "INV",
    receipt_prefix: "RCP",
    booking_prefix: "BK",
    default_checkin_time: "14:00",
    default_checkout_time: "11:00",
    invoice_terms: "",
    invoice_footer_note: "",
    paid_leave_days_per_month: "0.00",
    session_inactivity_days: 7,
    email_notifications_enabled: false,
  });

  const { data: propertiesData, isLoading } = useCachedQuery<any[]>(
    "properties:list",
    () => apiRequest<any[]>("/properties"),
    { staleTime: 120_000 }
  );

  const propertyId = propertiesData?.[0]?.id || "";

  useEffect(() => {
    if (propertiesData?.[0]?.settings) {
      setForm(propertiesData[0].settings);
    }
  }, [propertiesData]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!propertyId) return;
    try {
      await apiRequest(`/properties/${propertyId}/settings`, {
        method: "PUT",
        body: JSON.stringify(form),
      });
      invalidateQueries(["properties:"]);
      toast({ title: "Settings saved" });
    } catch (err) {
      toast({ variant: "error", title: "Failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  if (isLoading && !propertiesData) {
    return <SettingsSkeleton />;
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">System & Property Settings</h1>
        <p className="text-sm text-slate-500">Configure document prefixes, check-in/out defaults, paid leave rules, and invoice terms.</p>
      </div>

      <Card>
        <CardHeader><CardTitle>General & Document Settings</CardTitle></CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1"><Label>Invoice Prefix</Label><Input value={form.invoice_prefix} onChange={(e) => setForm({ ...form, invoice_prefix: e.target.value })} /></div>
            <div className="space-y-1"><Label>Receipt Prefix</Label><Input value={form.receipt_prefix} onChange={(e) => setForm({ ...form, receipt_prefix: e.target.value })} /></div>
            <div className="space-y-1"><Label>Booking Prefix</Label><Input value={form.booking_prefix} onChange={(e) => setForm({ ...form, booking_prefix: e.target.value })} /></div>
            <div className="space-y-1"><Label>Paid Leave Days / Month</Label><Input type="number" step="0.5" value={form.paid_leave_days_per_month} onChange={(e) => setForm({ ...form, paid_leave_days_per_month: e.target.value })} /></div>
            <div className="space-y-1"><Label>Default Check-in Time</Label><Input type="time" value={form.default_checkin_time} onChange={(e) => setForm({ ...form, default_checkin_time: e.target.value })} /></div>
            <div className="space-y-1"><Label>Default Check-out Time</Label><Input type="time" value={form.default_checkout_time} onChange={(e) => setForm({ ...form, default_checkout_time: e.target.value })} /></div>
            <div className="space-y-1 sm:col-span-2"><Label>Invoice Terms & Conditions</Label><Textarea value={form.invoice_terms} onChange={(e) => setForm({ ...form, invoice_terms: e.target.value })} /></div>
            <div className="space-y-1 sm:col-span-2"><Label>Invoice Footer Note</Label><Input value={form.invoice_footer_note} onChange={(e) => setForm({ ...form, invoice_footer_note: e.target.value })} /></div>
            <div className="sm:col-span-2 flex items-center gap-2">
              <input type="checkbox" checked={form.email_notifications_enabled} onChange={(e) => setForm({ ...form, email_notifications_enabled: e.target.checked })} />
              <span className="text-xs text-slate-700">Enable optional SMTP email reminders</span>
            </div>
            <div className="sm:col-span-2 pt-2">
              <Button type="submit"><Save className="h-4 w-4" /> Save Settings</Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
