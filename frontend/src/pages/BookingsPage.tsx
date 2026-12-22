import React, { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Eye, Plus, Search, Trash2 } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { invalidateQueries, useCachedQuery, useDebouncedValue } from "@/lib/queryCache";
import { formatCurrency, formatSourceLabel } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { BookingWizardModal } from "@/components/bookings/BookingWizardModal";

interface BookingRow {
  id: string;
  booking_reference: string;
  booking_source: string;
  external_reference?: string;
  check_in_date: string;
  check_out_date: string;
  nights: number;
  status: string;
  payment_status: string;
  total_amount?: string;
  outstanding_amount?: string;
  guest?: { full_name: string; phone: string };
  rooms: Array<{ room_number: string; room_name: string }>;
}

export function BookingsPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { can } = useAuth();
  const { toast } = useToast();

  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search.trim(), 300);
  const [sourceFilter, setSourceFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [wizardOpen, setWizardOpen] = useState(searchParams.get("action") === "new");
  const [deleteTarget, setDeleteTarget] = useState<BookingRow | null>(null);

  const qs = new URLSearchParams();
  if (debouncedSearch) qs.set("search", debouncedSearch);
  if (sourceFilter) qs.set("source", sourceFilter);
  if (statusFilter) qs.set("status", statusFilter);

  const {
    data: bookingsData,
    isLoading,
    isFetching,
    refetch,
  } = useCachedQuery<{ items: BookingRow[] }>(
    `bookings:${debouncedSearch}:${sourceFilter}:${statusFilter}`,
    () => apiRequest<{ items: BookingRow[] }>(`/bookings?${qs.toString()}`),
    { staleTime: 20_000, keepPreviousData: true }
  );

  const { data: propertiesData } = useCachedQuery<Array<{ id: string; currency_symbol: string }>>(
    "properties:list",
    () => apiRequest<Array<{ id: string; currency_symbol: string }>>("/properties"),
    { staleTime: 120_000 }
  );

  const bookings = bookingsData?.items || [];
  const propertyId = propertiesData?.[0]?.id || "";
  const currencySymbol = propertiesData?.[0]?.currency_symbol || "$";
  const loading = isLoading && !bookingsData;

  const handleDeleteBooking = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/bookings/${deleteTarget.id}`, { method: "DELETE" });
      toast({ title: "Booking deleted" });
      invalidateQueries(["bookings:", "dashboard:", "calendar:", "rooms:", "notifications:", "reports:"]);
      refetch();
    } catch (err) {
      toast({ variant: "error", title: "Could not delete booking", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Bookings & Reservations</h1>
          <p className="text-sm text-slate-500">
            Manually enter and manage Airbnb, Booking.com, WhatsApp, phone, and walk-in reservations.
          </p>
        </div>
        {can("bookings", "create") && propertyId && (
          <Button onClick={() => setWizardOpen(true)}>
            <Plus className="h-4 w-4" /> Add New Booking
          </Button>
        )}
      </div>

      {/* Filters */}
      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3 items-center">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-3" />
            <Input
              className="pl-9"
              placeholder="Search guest name, booking ref, or platform ref..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && refetch()}
            />
          </div>
          <Select className="w-44" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
            <option value="">All Sources</option>
            <option value="airbnb">Airbnb</option>
            <option value="booking_com">Booking.com</option>
            <option value="other_ota">Other OTA</option>
            <option value="direct_phone">Direct Phone</option>
            <option value="whatsapp">WhatsApp</option>
            <option value="walk_in">Walk-in</option>
          </Select>
          <Select className="w-44" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All Statuses</option>
            <option value="inquiry">Inquiry</option>
            <option value="confirmed">Confirmed</option>
            <option value="checked_in">Checked In</option>
            <option value="checked_out">Checked Out</option>
            <option value="cancelled">Cancelled</option>
            <option value="no_show">No Show</option>
          </Select>
          <Button variant="outline" onClick={() => refetch()}>
            {isFetching ? "Refreshing..." : "Search"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">Ref</th>
                <th className="py-3 px-4">Guest</th>
                <th className="py-3 px-4">Source</th>
                <th className="py-3 px-4">Room(s)</th>
                <th className="py-3 px-4">Stay Dates</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Payment</th>
                <th className="py-3 px-4 text-right">Total / Due</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {loading ? (
                Array.from({ length: 6 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 9 }).map((__, col) => (
                      <td key={col} className="py-3.5 px-4">
                        <Skeleton className={`h-4 ${col === 0 ? "w-24" : col === 8 ? "w-16 ml-auto" : "w-20"}`} />
                      </td>
                    ))}
                  </tr>
                ))
              ) : bookings.length === 0 ? (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-slate-500">
                    No bookings found. Click <strong>Add New Booking</strong> to create your first reservation.
                  </td>
                </tr>
              ) : (
                bookings.map((b) => (
                  <tr key={b.id} className="hover:bg-slate-50/80">
                    <td className="py-3 px-4 font-mono text-xs font-semibold text-[#0F2942]">
                      {b.booking_reference}
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-medium text-slate-900">{b.guest?.full_name}</div>
                      <div className="text-xs text-slate-500">{b.guest?.phone}</div>
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <span className="font-medium">{formatSourceLabel(b.booking_source)}</span>
                      {b.external_reference && (
                        <div className="text-slate-400 font-mono">{b.external_reference}</div>
                      )}
                    </td>
                    <td className="py-3 px-4 text-xs">
                      {b.rooms.map((r) => `Room ${r.room_number}`).join(", ")}
                    </td>
                    <td className="py-3 px-4 text-xs">
                      <div>{b.check_in_date} → {b.check_out_date}</div>
                      <div className="text-slate-500">{b.nights} night(s)</div>
                    </td>
                    <td className="py-3 px-4">
                      <Badge variant={statusBadgeVariant(b.status)}>{b.status.replace("_", " ")}</Badge>
                    </td>
                    <td className="py-3 px-4">
                      <Badge variant={statusBadgeVariant(b.payment_status)}>{b.payment_status}</Badge>
                    </td>
                    <td className="py-3 px-4 text-right text-xs">
                      {b.total_amount !== undefined ? (
                        <>
                          <div className="font-semibold text-slate-900">{formatCurrency(b.total_amount, currencySymbol)}</div>
                          {Number(b.outstanding_amount) > 0 && (
                            <div className="text-amber-700">Due: {formatCurrency(b.outstanding_amount, currencySymbol)}</div>
                          )}
                        </>
                      ) : (
                        <span className="text-slate-400">Restricted</span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-right whitespace-nowrap space-x-1">
                      <Button size="sm" variant="outline" onClick={() => navigate(`/bookings/${b.id}`)}>
                        <Eye className="h-3.5 w-3.5" /> Manage
                      </Button>
                      {can("bookings", "delete") && b.status !== "checked_in" && (
                        <Button size="sm" variant="ghost" title="Delete Booking" onClick={() => setDeleteTarget(b)}>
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

      {propertyId && (
        <BookingWizardModal
          open={wizardOpen}
          onOpenChange={setWizardOpen}
          propertyId={propertyId}
          currencySymbol={currencySymbol}
          onCreated={(id) => {
            invalidateQueries(["bookings:", "dashboard:", "calendar:", "rooms:", "notifications:", "reports:"]);
            navigate(`/bookings/${id}`);
          }}
        />
      )}

      <ConfirmDeleteDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title={`Delete booking ${deleteTarget?.booking_reference || ""}?`}
        description="This booking will be archived and removed from the calendar. Bookings with recorded payments or active invoices must have those cleared first."
        onConfirm={handleDeleteBooking}
      />
    </div>
  );
}
