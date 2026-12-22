import React, { useEffect, useMemo, useState } from "react";
import { Check, ChevronLeft, ChevronRight } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { fetchWithCache } from "@/lib/queryCache";
import { formatCurrency, formatSourceLabel } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

interface GuestOption {
  id: string;
  full_name: string;
  phone: string;
  email?: string;
}

interface RoomOption {
  id: string;
  room_number: string;
  room_name: string;
  room_type: string;
  max_occupancy: number;
  default_price_per_night: string;
  is_available?: boolean;
  unavailable_reason?: string | null;
}

interface Props {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  propertyId: string;
  currencySymbol?: string;
  onCreated: (bookingId: string) => void;
}

const STEPS = [
  "Guest Details",
  "Booking Details",
  "Room Allocation",
  "Payment & Commission",
  "Review & Save",
];

const DIRECT_SOURCES = new Set(["direct_phone", "whatsapp", "walk_in"]);

export function BookingWizardModal({
  open,
  onOpenChange,
  propertyId,
  currencySymbol = "$",
  onCreated,
}: Props) {
  const { toast } = useToast();
  const [step, setStep] = useState(0);
  const [submitting, setSubmitting] = useState(false);

  // Guests
  const [guests, setGuests] = useState<GuestOption[]>([]);
  const [guestMode, setGuestMode] = useState<"existing" | "new">("existing");
  const [guestId, setGuestId] = useState("");
  const [guestSearch, setGuestSearch] = useState("");
  const [newGuestName, setNewGuestName] = useState("");
  const [newGuestPhone, setNewGuestPhone] = useState("");
  const [newGuestEmail, setNewGuestEmail] = useState("");
  const [newGuestCountry, setNewGuestCountry] = useState("");

  // Booking Details
  const [bookingSource, setBookingSource] = useState("airbnb");
  const [externalRef, setExternalRef] = useState("");
  const [checkInDate, setCheckInDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [checkInTime, setCheckInTime] = useState("15:00");
  const [checkOutDate, setCheckOutDate] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 2);
    return d.toISOString().slice(0, 10);
  });
  const [checkOutTime, setCheckOutTime] = useState("11:00");
  const [adults, setAdults] = useState(2);
  const [children, setChildren] = useState(0);
  const [status, setStatus] = useState("confirmed");

  // Room Allocation
  const [availableRooms, setAvailableRooms] = useState<RoomOption[]>([]);
  const [selectedRoomIds, setSelectedRoomIds] = useState<string[]>([]);
  const [loadingRooms, setLoadingRooms] = useState(false);

  // Financials & Commission
  const [pricePerNight, setPricePerNight] = useState("150.00");
  const [additionalCharges, setAdditionalCharges] = useState("0.00");
  const [extraGuestCharges, setExtraGuestCharges] = useState("0.00");
  const [cleaningCharges, setCleaningCharges] = useState("0.00");
  const [discountAmount, setDiscountAmount] = useState("0.00");
  const [taxAmount, setTaxAmount] = useState("0.00");
  const [amountReceived, setAmountReceived] = useState("0.00");
  const [paymentMethod, setPaymentMethod] = useState("card");
  const [notes, setNotes] = useState("");

  const [isCommissionApplicable, setIsCommissionApplicable] = useState(true);
  const [platformName, setPlatformName] = useState("Airbnb");
  const [commissionType, setCommissionType] = useState<"percentage" | "fixed">("percentage");
  const [commissionRate, setCommissionRate] = useState("15.00");
  const [manualCommission, setManualCommission] = useState("");

  useEffect(() => {
    if (open) {
      setStep(0);
      fetchWithCache<{ items: GuestOption[] }>(
        "guests:wizard:200",
        () => apiRequest<{ items: GuestOption[] }>("/guests?limit=200"),
        { staleTime: 30_000 }
      )
        .then((res) => {
          setGuests(res.items || []);
          if (res.items?.length && !guestId) setGuestId(res.items[0].id);
        })
        .catch(() => {});
    }
  }, [open]);

  // Sync commission defaults when booking source changes
  useEffect(() => {
    if (DIRECT_SOURCES.has(bookingSource)) {
      setIsCommissionApplicable(false);
      setCommissionRate("0.00");
      setPlatformName("Direct");
    } else {
      setIsCommissionApplicable(true);
      if (bookingSource === "airbnb") {
        setPlatformName("Airbnb");
        setCommissionRate("15.00");
      } else if (bookingSource === "booking_com") {
        setPlatformName("Booking.com");
        setCommissionRate("18.00");
      } else {
        setPlatformName(formatSourceLabel(bookingSource));
      }
    }
    setManualCommission("");
  }, [bookingSource]);

  // Fetch live room availability when dates change or step enters Room Allocation
  useEffect(() => {
    if (!open || !checkInDate || !checkOutDate || checkOutDate <= checkInDate) return;
    setLoadingRooms(true);
    apiRequest<RoomOption[]>(
      `/rooms/availability?check_in_date=${checkInDate}&check_out_date=${checkOutDate}&property_id=${propertyId}`
    )
      .then((rms) => setAvailableRooms(rms))
      .catch(() => {})
      .finally(() => setLoadingRooms(false));
  }, [open, checkInDate, checkOutDate, propertyId]);

  const nights = useMemo(() => {
    const a = new Date(checkInDate);
    const b = new Date(checkOutDate);
    const diff = Math.round((b.getTime() - a.getTime()) / (1000 * 60 * 60 * 24));
    return diff > 0 ? diff : 0;
  }, [checkInDate, checkOutDate]);

  const calc = useMemo(() => {
    const roomCount = Math.max(1, selectedRoomIds.length);
    const accom = Number(pricePerNight || 0) * nights * roomCount;
    const extras =
      Number(additionalCharges || 0) + Number(extraGuestCharges || 0) + Number(cleaningCharges || 0);
    const disc = Number(discountAmount || 0);
    const tax = Number(taxAmount || 0);
    const total = Math.max(0, accom + extras - disc + tax);
    const rec = Number(amountReceived || 0);
    const out = Math.max(0, total - rec);

    let calcComm = 0;
    if (isCommissionApplicable) {
      calcComm =
        commissionType === "fixed"
          ? Number(commissionRate || 0)
          : total * (Number(commissionRate || 0) / 100);
    }
    const finalComm = manualCommission !== "" ? Number(manualCommission) : calcComm;
    const netAfterComm = total - finalComm;
    return { accom, total, out, calcComm, finalComm, netAfterComm };
  }, [
    nights,
    selectedRoomIds.length,
    pricePerNight,
    additionalCharges,
    extraGuestCharges,
    cleaningCharges,
    discountAmount,
    taxAmount,
    amountReceived,
    isCommissionApplicable,
    commissionType,
    commissionRate,
    manualCommission,
  ]);

  const toggleRoom = (rm: RoomOption) => {
    if (!rm.is_available) return;
    setSelectedRoomIds((prev) => {
      const next = prev.includes(rm.id) ? prev.filter((id) => id !== rm.id) : [...prev, rm.id];
      if (next.length === 1) {
        const picked = availableRooms.find((r) => r.id === next[0]);
        if (picked) setPricePerNight(picked.default_price_per_night);
      }
      return next;
    });
  };

  const filteredGuests = guests.filter((g) => {
    const q = guestSearch.trim().toLowerCase();
    if (!q) return true;
    return (
      g.full_name.toLowerCase().includes(q) ||
      g.phone.toLowerCase().includes(q) ||
      (g.email || "").toLowerCase().includes(q)
    );
  });

  const canNext = () => {
    if (step === 0) {
      return guestMode === "existing" ? Boolean(guestId) : Boolean(newGuestName.trim() && newGuestPhone.trim());
    }
    if (step === 1) return nights > 0;
    if (step === 2) return selectedRoomIds.length > 0;
    return true;
  };

  const handleSubmit = async () => {
    setSubmitting(true);
    try {
      const body: Record<string, unknown> = {
        property_id: propertyId,
        booking_source: bookingSource,
        external_reference: externalRef || null,
        check_in_date: checkInDate,
        check_in_time: checkInTime,
        check_out_date: checkOutDate,
        check_out_time: checkOutTime,
        adults: Number(adults),
        children: Number(children),
        room_ids: selectedRoomIds,
        status,
        price_per_night: pricePerNight,
        additional_charges: additionalCharges,
        extra_guest_charges: extraGuestCharges,
        cleaning_charges: cleaningCharges,
        discount_amount: discountAmount,
        tax_amount: taxAmount,
        amount_received: amountReceived,
        payment_method: paymentMethod,
        notes: notes || null,
        is_commission_applicable: isCommissionApplicable,
        platform_name: platformName,
        commission_type: commissionType,
        commission_rate: commissionRate,
      };
      if (manualCommission !== "") {
        body.manual_commission_amount = manualCommission;
      }
      if (guestMode === "existing") {
        body.guest_id = guestId;
      } else {
        body.new_guest = {
          full_name: newGuestName.trim(),
          phone: newGuestPhone.trim(),
          email: newGuestEmail.trim() || null,
          country: newGuestCountry.trim() || null,
        };
      }

      const created = await apiRequest<{ id: string; booking_reference: string }>("/bookings", {
        method: "POST",
        body: JSON.stringify(body),
      });
      toast({
        title: "Booking saved",
        description: `Reservation ${created.booking_reference} has been created.`,
      });
      onOpenChange(false);
      onCreated(created.id);
    } catch (err) {
      toast({
        variant: "error",
        title: "Could not save booking",
        description: err instanceof ApiError ? err.message : "Validation failed.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const selectedGuest = guests.find((g) => g.id === guestId);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>New Reservation Wizard</DialogTitle>
          <div className="flex items-center gap-1 pt-2 overflow-x-auto">
            {STEPS.map((label, idx) => (
              <div key={label} className="flex items-center gap-1.5 shrink-0">
                <div
                  className={`h-6 w-6 rounded-full text-xs font-semibold flex items-center justify-center ${
                    idx < step
                      ? "bg-emerald-600 text-white"
                      : idx === step
                      ? "bg-[#0F2942] text-white"
                      : "bg-slate-100 text-slate-500"
                  }`}
                >
                  {idx < step ? <Check className="h-3.5 w-3.5" /> : idx + 1}
                </div>
                <span className={`text-xs ${idx === step ? "font-semibold text-slate-900" : "text-slate-500"}`}>
                  {label}
                </span>
                {idx < STEPS.length - 1 && <div className="w-4 h-px bg-slate-200 mx-1" />}
              </div>
            ))}
          </div>
        </DialogHeader>

        {/* Step 1: Guest Details */}
        {step === 0 && (
          <div className="space-y-4">
            <div className="flex gap-2">
              <Button
                type="button"
                variant={guestMode === "existing" ? "default" : "outline"}
                size="sm"
                onClick={() => setGuestMode("existing")}
              >
                Select Existing Guest
              </Button>
              <Button
                type="button"
                variant={guestMode === "new" ? "default" : "outline"}
                size="sm"
                onClick={() => setGuestMode("new")}
              >
                Add New Guest
              </Button>
            </div>

            {guestMode === "existing" ? (
              <div className="space-y-3">
                <Input
                  placeholder="Search guest by name, phone, or email..."
                  value={guestSearch}
                  onChange={(e) => setGuestSearch(e.target.value)}
                />
                <div className="max-h-56 overflow-y-auto border rounded-lg divide-y">
                  {filteredGuests.map((g) => (
                    <label
                      key={g.id}
                      className={`flex items-center justify-between p-3 cursor-pointer hover:bg-slate-50 ${
                        guestId === g.id ? "bg-slate-50" : ""
                      }`}
                    >
                      <div className="flex items-center gap-3">
                        <input
                          type="radio"
                          name="guestId"
                          checked={guestId === g.id}
                          onChange={() => setGuestId(g.id)}
                        />
                        <div>
                          <div className="text-sm font-medium text-slate-900">{g.full_name}</div>
                          <div className="text-xs text-slate-500">
                            {g.phone} {g.email ? `• ${g.email}` : ""}
                          </div>
                        </div>
                      </div>
                    </label>
                  ))}
                  {filteredGuests.length === 0 && (
                    <div className="p-4 text-center text-xs text-slate-500">
                      No matching guests found. Switch to "Add New Guest".
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label>Guest Full Name *</Label>
                  <Input value={newGuestName} onChange={(e) => setNewGuestName(e.target.value)} placeholder="Jane Doe" />
                </div>
                <div className="space-y-1">
                  <Label>Phone Number *</Label>
                  <Input value={newGuestPhone} onChange={(e) => setNewGuestPhone(e.target.value)} placeholder="+1 555-0199" />
                </div>
                <div className="space-y-1">
                  <Label>Email Address</Label>
                  <Input type="email" value={newGuestEmail} onChange={(e) => setNewGuestEmail(e.target.value)} placeholder="jane@example.com" />
                </div>
                <div className="space-y-1">
                  <Label>Country</Label>
                  <Input value={newGuestCountry} onChange={(e) => setNewGuestCountry(e.target.value)} placeholder="United States" />
                </div>
              </div>
            )}
          </div>
        )}

        {/* Step 2: Booking Details */}
        {step === 1 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1">
              <Label>Booking Source</Label>
              <Select value={bookingSource} onChange={(e) => setBookingSource(e.target.value)}>
                <option value="airbnb">Airbnb</option>
                <option value="booking_com">Booking.com</option>
                <option value="other_ota">Other OTA</option>
                <option value="direct_phone">Direct Phone Call</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="walk_in">Walk-in Guest</option>
                <option value="other">Other</option>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>External Platform Reference</Label>
              <Input
                value={externalRef}
                onChange={(e) => setExternalRef(e.target.value)}
                placeholder="e.g. HM8291042"
              />
            </div>
            <div className="space-y-1">
              <Label>Check-in Date</Label>
              <Input type="date" value={checkInDate} onChange={(e) => setCheckInDate(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Check-in Time</Label>
              <Input type="time" value={checkInTime} onChange={(e) => setCheckInTime(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Check-out Date</Label>
              <Input type="date" value={checkOutDate} onChange={(e) => setCheckOutDate(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Check-out Time</Label>
              <Input type="time" value={checkOutTime} onChange={(e) => setCheckOutTime(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Adults</Label>
              <Input type="number" min={1} value={adults} onChange={(e) => setAdults(Number(e.target.value))} />
            </div>
            <div className="space-y-1">
              <Label>Children</Label>
              <Input type="number" min={0} value={children} onChange={(e) => setChildren(Number(e.target.value))} />
            </div>
            <div className="space-y-1">
              <Label>Booking Status</Label>
              <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="inquiry">Inquiry</option>
                <option value="confirmed">Confirmed</option>
                <option value="checked_in">Checked In</option>
              </Select>
            </div>
            <div className="flex items-end">
              <div className="w-full rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-sm">
                Calculated Nights: <strong className="text-[#0F2942]">{nights}</strong>
              </div>
            </div>
          </div>
        )}

        {/* Step 3: Room Allocation */}
        {step === 2 && (
          <div className="space-y-3">
            <p className="text-xs text-slate-500">
              Showing availability for {checkInDate} to {checkOutDate} ({nights} nights). Overlapping or maintenance rooms are disabled.
            </p>
            {loadingRooms ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {Array.from({ length: 4 }).map((_, idx) => (
                  <Skeleton key={idx} className="h-20 rounded-xl" />
                ))}
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 max-h-72 overflow-y-auto">
                {availableRooms.map((rm) => {
                  const selected = selectedRoomIds.includes(rm.id);
                  return (
                    <div
                      key={rm.id}
                      onClick={() => toggleRoom(rm)}
                      className={`rounded-xl border p-3.5 transition ${
                        !rm.is_available
                          ? "bg-slate-50 opacity-60 cursor-not-allowed border-slate-200"
                          : selected
                          ? "border-[#0F2942] bg-[#0F2942]/5 cursor-pointer ring-1 ring-[#0F2942]"
                          : "border-slate-200 hover:border-slate-300 cursor-pointer"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-sm text-slate-900">
                          Room {rm.room_number} — {rm.room_name}
                        </span>
                        <Badge variant={rm.is_available ? (selected ? "navy" : "success") : "danger"}>
                          {rm.is_available ? (selected ? "Selected" : "Available") : rm.unavailable_reason || "Unavailable"}
                        </Badge>
                      </div>
                      <div className="text-xs text-slate-500 mt-1">
                        {rm.room_type} • Max {rm.max_occupancy} guests • {formatCurrency(rm.default_price_per_night, currencySymbol)}/night
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* Step 4: Payment & Commission */}
        {step === 3 && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              <div className="space-y-1">
                <Label>Price Per Night ({currencySymbol})</Label>
                <Input type="number" step="0.01" value={pricePerNight} onChange={(e) => setPricePerNight(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label>Additional Charges</Label>
                <Input type="number" step="0.01" value={additionalCharges} onChange={(e) => setAdditionalCharges(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label>Extra Guest Charges</Label>
                <Input type="number" step="0.01" value={extraGuestCharges} onChange={(e) => setExtraGuestCharges(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label>Cleaning Charges</Label>
                <Input type="number" step="0.01" value={cleaningCharges} onChange={(e) => setCleaningCharges(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label>Discount</Label>
                <Input type="number" step="0.01" value={discountAmount} onChange={(e) => setDiscountAmount(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label>Taxes</Label>
                <Input type="number" step="0.01" value={taxAmount} onChange={(e) => setTaxAmount(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label>Amount Received</Label>
                <Input type="number" step="0.01" value={amountReceived} onChange={(e) => setAmountReceived(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label>Payment Method</Label>
                <Select value={paymentMethod} onChange={(e) => setPaymentMethod(e.target.value)}>
                  <option value="card">Card</option>
                  <option value="cash">Cash</option>
                  <option value="bank_transfer">Bank Transfer</option>
                  <option value="ota_payout">OTA Payout</option>
                  <option value="other">Other</option>
                </Select>
              </div>
              <div className="flex items-end">
                <div className="w-full rounded-lg bg-slate-50 border p-2 text-xs">
                  <div>Total: <strong>{formatCurrency(calc.total, currencySymbol)}</strong></div>
                  <div className="text-amber-700">Outstanding: <strong>{formatCurrency(calc.out, currencySymbol)}</strong></div>
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                  Platform Commission
                </span>
                <label className="flex items-center gap-2 text-xs font-medium cursor-pointer">
                  <input
                    type="checkbox"
                    checked={isCommissionApplicable}
                    onChange={(e) => setIsCommissionApplicable(e.target.checked)}
                  />
                  Commission Applicable?
                </label>
              </div>

              {isCommissionApplicable && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="space-y-1">
                    <Label>Platform Name</Label>
                    <Input value={platformName} onChange={(e) => setPlatformName(e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <Label>Type</Label>
                    <Select value={commissionType} onChange={(e) => setCommissionType(e.target.value as "percentage" | "fixed")}>
                      <option value="percentage">Percentage (%)</option>
                      <option value="fixed">Fixed Amount</option>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label>Rate / Value</Label>
                    <Input type="number" step="0.01" value={commissionRate} onChange={(e) => setCommissionRate(e.target.value)} />
                  </div>
                  <div className="space-y-1">
                    <Label>Manual Override (opt.)</Label>
                    <Input
                      type="number"
                      step="0.01"
                      placeholder={calc.calcComm.toFixed(2)}
                      value={manualCommission}
                      onChange={(e) => setManualCommission(e.target.value)}
                    />
                  </div>
                </div>
              )}

              <div className="flex justify-between text-xs pt-1 border-t border-slate-200">
                <span>Commission Deduction: <strong>{formatCurrency(calc.finalComm, currencySymbol)}</strong></span>
                <span>Net After Commission: <strong className="text-emerald-700">{formatCurrency(calc.netAfterComm, currencySymbol)}</strong></span>
              </div>
            </div>

            <div className="space-y-1">
              <Label>Booking Notes</Label>
              <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Special arrival requests, flight details, etc." />
            </div>
          </div>
        )}

        {/* Step 5: Review & Save */}
        {step === 4 && (
          <div className="space-y-3 text-sm">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 grid grid-cols-2 gap-3">
              <div>
                <div className="text-xs text-slate-500">Guest</div>
                <div className="font-semibold">
                  {guestMode === "existing" ? selectedGuest?.full_name : newGuestName}
                </div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Source & Status</div>
                <div className="font-semibold">
                  {formatSourceLabel(bookingSource)} • {status.replace("_", " ").toUpperCase()}
                </div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Stay Dates</div>
                <div className="font-semibold">
                  {checkInDate} → {checkOutDate} ({nights} nights)
                </div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Assigned Rooms</div>
                <div className="font-semibold">
                  {selectedRoomIds
                    .map((id) => availableRooms.find((r) => r.id === id)?.room_number)
                    .join(", ")}
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 p-4 space-y-1.5 text-xs">
              <div className="flex justify-between"><span>Accommodation ({nights} nights)</span><span>{formatCurrency(calc.accom, currencySymbol)}</span></div>
              <div className="flex justify-between"><span>Cleaning + Additional + Extra Guest</span><span>{formatCurrency(Number(cleaningCharges) + Number(additionalCharges) + Number(extraGuestCharges), currencySymbol)}</span></div>
              <div className="flex justify-between"><span>Discount</span><span>-{formatCurrency(discountAmount, currencySymbol)}</span></div>
              <div className="flex justify-between"><span>Taxes</span><span>{formatCurrency(taxAmount, currencySymbol)}</span></div>
              <div className="flex justify-between font-bold text-sm pt-2 border-t text-[#0F2942]">
                <span>Total Booking Amount</span><span>{formatCurrency(calc.total, currencySymbol)}</span>
              </div>
              <div className="flex justify-between"><span>Amount Received Now</span><span>{formatCurrency(amountReceived, currencySymbol)}</span></div>
              <div className="flex justify-between text-amber-700 font-semibold"><span>Outstanding Balance</span><span>{formatCurrency(calc.out, currencySymbol)}</span></div>
              <div className="flex justify-between pt-2 border-t"><span>Platform Commission</span><span>{formatCurrency(calc.finalComm, currencySymbol)}</span></div>
              <div className="flex justify-between text-emerald-700 font-semibold"><span>Net Revenue After Commission</span><span>{formatCurrency(calc.netAfterComm, currencySymbol)}</span></div>
            </div>
          </div>
        )}

        <div className="flex items-center justify-between pt-4 border-t mt-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            disabled={step === 0 || submitting}
          >
            <ChevronLeft className="h-4 w-4" /> Back
          </Button>
          {step < STEPS.length - 1 ? (
            <Button type="button" onClick={() => setStep((s) => s + 1)} disabled={!canNext()}>
              Next <ChevronRight className="h-4 w-4" />
            </Button>
          ) : (
            <Button type="button" variant="secondary" onClick={handleSubmit} disabled={submitting}>
              {submitting ? "Saving Booking..." : "Confirm & Save Booking"}
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
