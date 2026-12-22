import React, { useEffect, useState } from "react";
import { BedDouble, Building2, Edit3, Plus, Trash2, Upload } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { invalidateQueries, useCachedQuery } from "@/lib/queryCache";
import { formatCurrency } from "@/lib/utils";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { PropertiesRoomsSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

interface PropertyItem {
  id: string;
  name: string;
  address: string;
  country: string;
  city: string;
  contact_number: string;
  email: string;
  currency: string;
  currency_symbol: string;
  tax_id?: string;
  registration_no?: string;
  website?: string;
  bank_name?: string;
  bank_account_name?: string;
  bank_account_number?: string;
  default_tax_rate: string;
  logo_url?: string;
  timezone: string;
}

interface RoomItem {
  id: string;
  property_id: string;
  room_number: string;
  room_name: string;
  room_type: string;
  description?: string;
  max_occupancy: number;
  default_price_per_night: string;
  amenities: string[];
  status: string;
}

export function PropertiesRoomsPage() {
  const { can } = useAuth();
  const { toast } = useToast();

  const [propOpen, setPropOpen] = useState(false);
  const [roomOpen, setRoomOpen] = useState(false);
  const [editingRoom, setEditingRoom] = useState<RoomItem | null>(null);
  const [deleteRoomTarget, setDeleteRoomTarget] = useState<RoomItem | null>(null);

  const [propForm, setPropForm] = useState({
    name: "",
    address: "",
    country: "",
    city: "",
    contact_number: "",
    email: "",
    currency: "NAD",
    currency_symbol: "N$",
    tax_id: "",
    registration_no: "16657091",
    website: "www.easystaynamibia.com",
    bank_name: "FNB Namibia",
    bank_account_name: "EasyStay Homes",
    bank_account_number: "64291630943",
    default_tax_rate: "0.00",
    timezone: "Africa/Windhoek",
  });

  const [roomForm, setRoomForm] = useState({
    room_number: "",
    room_name: "",
    room_type: "Deluxe Room",
    description: "",
    max_occupancy: 2,
    default_price_per_night: "120.00",
    amenities_text: "Wi-Fi, AC, Smart TV",
    status: "available",
  });

  const {
    data: propertiesData,
    isLoading: propLoading,
    refetch: refetchProps,
  } = useCachedQuery<PropertyItem[]>(
    "properties:list",
    () => apiRequest<PropertyItem[]>("/properties"),
    { staleTime: 120_000 }
  );

  const property = propertiesData?.[0] || null;

  const {
    data: roomsData,
    isLoading: roomsLoading,
    refetch: refetchRooms,
  } = useCachedQuery<RoomItem[]>(
    `rooms:${property?.id || "none"}`,
    () => apiRequest<RoomItem[]>(`/rooms?property_id=${property!.id}`),
    { enabled: Boolean(property?.id), staleTime: 60_000 }
  );

  const rooms = roomsData || [];
  const loading = (propLoading && !property) || (Boolean(property) && roomsLoading && !roomsData);

  useEffect(() => {
    if (property) {
      setPropForm({
        name: property.name,
        address: property.address,
        country: property.country,
        city: property.city,
        contact_number: property.contact_number,
        email: property.email,
        currency: property.currency,
        currency_symbol: property.currency_symbol,
        tax_id: property.tax_id || "",
        registration_no: property.registration_no || "16657091",
        website: property.website || "www.easystaynamibia.com",
        bank_name: property.bank_name || "FNB Namibia",
        bank_account_name: property.bank_account_name || "EasyStay Homes",
        bank_account_number: property.bank_account_number || "64291630943",
        default_tax_rate: property.default_tax_rate,
        timezone: property.timezone,
      });
    }
  }, [property]);

  const reloadAll = () => {
    invalidateQueries(["properties:", "rooms:", "dashboard:", "calendar:", "notifications:"]);
    refetchProps();
    if (property?.id) refetchRooms();
  };

  const handleSaveProperty = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!property) return;
    try {
      await apiRequest(`/properties/${property.id}`, { method: "PATCH", body: JSON.stringify(propForm) });
      toast({ title: "Property details updated" });
      setPropOpen(false);
      reloadAll();
    } catch (err) {
      toast({ variant: "error", title: "Failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const handleLogoUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !property) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      await apiRequest(`/properties/${property.id}/logo`, { method: "POST", body: fd });
      toast({ title: "Property logo uploaded" });
      reloadAll();
    } catch (err) {
      toast({ variant: "error", title: "Upload failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const openRoomModal = (rm?: RoomItem) => {
    if (rm) {
      setEditingRoom(rm);
      setRoomForm({
        room_number: rm.room_number,
        room_name: rm.room_name,
        room_type: rm.room_type,
        description: rm.description || "",
        max_occupancy: rm.max_occupancy,
        default_price_per_night: rm.default_price_per_night,
        amenities_text: (rm.amenities || []).join(", "),
        status: rm.status,
      });
    } else {
      setEditingRoom(null);
      setRoomForm({
        room_number: "",
        room_name: "",
        room_type: "Deluxe Room",
        description: "",
        max_occupancy: 2,
        default_price_per_night: "120.00",
        amenities_text: "Wi-Fi, AC, Smart TV",
        status: "available",
      });
    }
    setRoomOpen(true);
  };

  const handleSaveRoom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!property) return;
    const payload = {
      property_id: property.id,
      room_number: roomForm.room_number,
      room_name: roomForm.room_name,
      room_type: roomForm.room_type,
      description: roomForm.description,
      max_occupancy: Number(roomForm.max_occupancy),
      default_price_per_night: roomForm.default_price_per_night,
      amenities: roomForm.amenities_text.split(",").map((s) => s.trim()).filter(Boolean),
      status: roomForm.status,
    };
    try {
      if (editingRoom) {
        await apiRequest(`/rooms/${editingRoom.id}`, { method: "PATCH", body: JSON.stringify(payload) });
        toast({ title: "Room updated" });
      } else {
        await apiRequest("/rooms", { method: "POST", body: JSON.stringify(payload) });
        toast({ title: "Room added" });
      }
      setRoomOpen(false);
      reloadAll();
    } catch (err) {
      toast({ variant: "error", title: "Could not save room", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const changeRoomStatus = async (roomId: string, status: string) => {
    try {
      await apiRequest(`/rooms/${roomId}/status`, { method: "PATCH", body: JSON.stringify({ status }) });
      toast({ title: "Room status updated" });
      reloadAll();
    } catch (err) {
      toast({ variant: "error", title: "Update failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const handleDeleteRoom = async () => {
    if (!deleteRoomTarget) return;
    try {
      await apiRequest(`/rooms/${deleteRoomTarget.id}`, { method: "DELETE" });
      toast({ title: "Room deleted" });
      reloadAll();
    } catch (err) {
      toast({ variant: "error", title: "Delete failed", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  if (loading) {
    return <PropertiesRoomsSkeleton />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Properties & Rooms</h1>
          <p className="text-sm text-slate-500">Manage property branding, currency, tax details, and visual room status.</p>
        </div>
        {can("rooms", "create") && (
          <Button onClick={() => openRoomModal()}><Plus className="h-4 w-4" /> Add Room</Button>
        )}
      </div>

      {/* Property Details Card */}
      {property && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div className="flex items-center gap-3">
              <img
                src={property.logo_url || "/logo.jpeg"}
                alt={property.name}
                className="h-12 w-12 rounded-lg object-cover border p-0.5 bg-white"
              />
              <div>
                <CardTitle>{property.name}</CardTitle>
                <p className="text-xs text-slate-500 mt-1">
                  {property.address}, {property.city}, {property.country} • {property.contact_number}
                </p>
              </div>
            </div>
            <div className="flex gap-2">
              {can("properties", "edit") && (
                <>
                  <label className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50">
                    <Upload className="h-3.5 w-3.5" /> Logo
                    <input type="file" accept="image/*" className="hidden" onChange={handleLogoUpload} />
                  </label>
                  <Button size="sm" variant="outline" onClick={() => setPropOpen(true)}>
                    <Edit3 className="h-3.5 w-3.5" /> Edit Property
                  </Button>
                </>
              )}
            </div>
          </CardHeader>
          <CardContent className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs border-t pt-4">
            <div><span className="text-slate-500">Currency:</span> <strong>{property.currency} ({property.currency_symbol})</strong></div>
            <div><span className="text-slate-500">Reg No:</span> <strong>{property.registration_no || "16657091"}</strong></div>
            <div><span className="text-slate-500">Bank:</span> <strong>{property.bank_name || "FNB Namibia"} ({property.bank_account_number || "64291630943"})</strong></div>
            <div><span className="text-slate-500">Timezone:</span> <strong>{property.timezone}</strong></div>
          </CardContent>
        </Card>
      )}

      {/* Visual Room Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {rooms.map((rm) => (
          <Card key={rm.id} className="hover:shadow-md transition-shadow">
            <CardContent className="p-5 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <BedDouble className="h-4 w-4 text-[#0D6E6E]" />
                    <span className="font-bold text-slate-900">Room {rm.room_number}</span>
                  </div>
                  <div className="text-sm font-medium text-slate-700">{rm.room_name}</div>
                  <div className="text-xs text-slate-500">{rm.room_type} • Max {rm.max_occupancy} guests</div>
                </div>
                <Badge variant={statusBadgeVariant(rm.status)}>{rm.status.replace("_", " ")}</Badge>
              </div>

              <div className="text-lg font-bold text-[#0F2942]">
                {formatCurrency(rm.default_price_per_night, property?.currency_symbol || "$")}
                <span className="text-xs font-normal text-slate-500"> / night</span>
              </div>

              <div className="flex flex-wrap gap-1">
                {(rm.amenities || []).map((a) => (
                  <span key={a} className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
                    {a}
                  </span>
                ))}
              </div>

              {(can("rooms", "edit") || can("rooms", "delete")) && (
                <div className="pt-2 border-t flex items-center gap-2">
                  {can("rooms", "edit") && (
                    <>
                      <Select
                        className="h-8 text-xs flex-1"
                        value={rm.status}
                        onChange={(e) => changeRoomStatus(rm.id, e.target.value)}
                      >
                        <option value="available">Available</option>
                        <option value="occupied">Occupied</option>
                        <option value="cleaning">Cleaning</option>
                        <option value="maintenance">Maintenance</option>
                        <option value="out_of_service">Out of Service</option>
                      </Select>
                      <Button size="sm" variant="outline" onClick={() => openRoomModal(rm)}>Edit</Button>
                    </>
                  )}
                  {can("rooms", "delete") && (
                    <Button
                      size="sm"
                      variant="ghost"
                      title="Delete Room"
                      onClick={() => setDeleteRoomTarget(rm)}
                    >
                      <Trash2 className="h-3.5 w-3.5 text-red-500" />
                    </Button>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Edit Property Modal */}
      <Dialog open={propOpen} onOpenChange={setPropOpen}>
        <DialogContent className="max-w-xl">
          <DialogHeader><DialogTitle>Edit Property Details</DialogTitle></DialogHeader>
          <form onSubmit={handleSaveProperty} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1 sm:col-span-2">
              <Label>Property Name</Label>
              <Input required value={propForm.name} onChange={(e) => setPropForm({ ...propForm, name: e.target.value })} />
            </div>
            <div className="space-y-1 sm:col-span-2">
              <Label>Address</Label>
              <Input required value={propForm.address} onChange={(e) => setPropForm({ ...propForm, address: e.target.value })} />
            </div>
            <div className="space-y-1"><Label>City</Label><Input required value={propForm.city} onChange={(e) => setPropForm({ ...propForm, city: e.target.value })} /></div>
            <div className="space-y-1"><Label>Country</Label><Input required value={propForm.country} onChange={(e) => setPropForm({ ...propForm, country: e.target.value })} /></div>
            <div className="space-y-1"><Label>Contact Number</Label><Input required value={propForm.contact_number} onChange={(e) => setPropForm({ ...propForm, contact_number: e.target.value })} /></div>
            <div className="space-y-1"><Label>Email</Label><Input type="email" required value={propForm.email} onChange={(e) => setPropForm({ ...propForm, email: e.target.value })} /></div>
            <div className="space-y-1"><Label>Currency Code</Label><Input required value={propForm.currency} onChange={(e) => setPropForm({ ...propForm, currency: e.target.value })} /></div>
            <div className="space-y-1"><Label>Currency Symbol</Label><Input required value={propForm.currency_symbol} onChange={(e) => setPropForm({ ...propForm, currency_symbol: e.target.value })} /></div>
            <div className="space-y-1"><Label>Tax / VAT No.</Label><Input value={propForm.tax_id} onChange={(e) => setPropForm({ ...propForm, tax_id: e.target.value })} /></div>
            <div className="space-y-1"><Label>Registration No.</Label><Input value={propForm.registration_no} onChange={(e) => setPropForm({ ...propForm, registration_no: e.target.value })} /></div>
            <div className="space-y-1"><Label>Website</Label><Input value={propForm.website} onChange={(e) => setPropForm({ ...propForm, website: e.target.value })} /></div>
            <div className="space-y-1"><Label>Default Tax Rate (%)</Label><Input type="number" step="0.01" value={propForm.default_tax_rate} onChange={(e) => setPropForm({ ...propForm, default_tax_rate: e.target.value })} /></div>
            <div className="space-y-1"><Label>Bank Name</Label><Input value={propForm.bank_name} onChange={(e) => setPropForm({ ...propForm, bank_name: e.target.value })} /></div>
            <div className="space-y-1"><Label>Account Name</Label><Input value={propForm.bank_account_name} onChange={(e) => setPropForm({ ...propForm, bank_account_name: e.target.value })} /></div>
            <div className="space-y-1 sm:col-span-2"><Label>Account Number</Label><Input value={propForm.bank_account_number} onChange={(e) => setPropForm({ ...propForm, bank_account_number: e.target.value })} /></div>
            <div className="sm:col-span-2 flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setPropOpen(false)}>Cancel</Button>
              <Button type="submit">Save Property</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Add/Edit Room Modal */}
      <Dialog open={roomOpen} onOpenChange={setRoomOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{editingRoom ? "Edit Room" : "Add New Room"}</DialogTitle></DialogHeader>
          <form onSubmit={handleSaveRoom} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1"><Label>Room Number *</Label><Input required value={roomForm.room_number} onChange={(e) => setRoomForm({ ...roomForm, room_number: e.target.value })} /></div>
            <div className="space-y-1"><Label>Room Name *</Label><Input required value={roomForm.room_name} onChange={(e) => setRoomForm({ ...roomForm, room_name: e.target.value })} /></div>
            <div className="space-y-1"><Label>Room Type *</Label><Input required value={roomForm.room_type} onChange={(e) => setRoomForm({ ...roomForm, room_type: e.target.value })} /></div>
            <div className="space-y-1"><Label>Max Occupancy</Label><Input type="number" min={1} value={roomForm.max_occupancy} onChange={(e) => setRoomForm({ ...roomForm, max_occupancy: Number(e.target.value) })} /></div>
            <div className="space-y-1"><Label>Price Per Night *</Label><Input type="number" step="0.01" required value={roomForm.default_price_per_night} onChange={(e) => setRoomForm({ ...roomForm, default_price_per_night: e.target.value })} /></div>
            <div className="space-y-1">
              <Label>Status</Label>
              <Select value={roomForm.status} onChange={(e) => setRoomForm({ ...roomForm, status: e.target.value })}>
                <option value="available">Available</option>
                <option value="occupied">Occupied</option>
                <option value="cleaning">Cleaning</option>
                <option value="maintenance">Maintenance</option>
                <option value="out_of_service">Out of Service</option>
              </Select>
            </div>
            <div className="space-y-1 sm:col-span-2"><Label>Amenities (comma-separated)</Label><Input value={roomForm.amenities_text} onChange={(e) => setRoomForm({ ...roomForm, amenities_text: e.target.value })} /></div>
            <div className="space-y-1 sm:col-span-2"><Label>Description</Label><Textarea value={roomForm.description} onChange={(e) => setRoomForm({ ...roomForm, description: e.target.value })} /></div>
            <div className="sm:col-span-2 flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setRoomOpen(false)}>Cancel</Button>
              <Button type="submit">Save Room</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDeleteDialog
        open={Boolean(deleteRoomTarget)}
        onOpenChange={(v) => !v && setDeleteRoomTarget(null)}
        title={`Delete Room ${deleteRoomTarget?.room_number || ""}?`}
        description="This room will be archived and hidden from future bookings. Historical stays and invoices remain intact."
        onConfirm={handleDeleteRoom}
      />
    </div>
  );
}
