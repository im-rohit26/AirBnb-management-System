import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { apiRequest } from "@/lib/api";
import { prefetchQuery, useCachedQuery } from "@/lib/queryCache";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

interface CalendarRoom {
  id: string;
  room_number: string;
  room_name: string;
  room_type: string;
  status: string;
}

interface CalendarEvent {
  booking_id: string;
  booking_reference: string;
  guest_name: string;
  booking_source: string;
  status: string;
  check_in_date: string;
  check_out_date: string;
  room_ids: string[];
}

const STATUS_COLORS: Record<string, string> = {
  confirmed: "bg-blue-600 text-white",
  checked_in: "bg-emerald-600 text-white",
  checked_out: "bg-slate-500 text-white",
  cancelled: "bg-red-200 text-red-900 line-through",
  inquiry: "bg-amber-400 text-slate-900",
};

export function CalendarPage() {
  const navigate = useNavigate();
  const [startDate, setStartDate] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() - 2);
    return d;
  });

  const days = Array.from({ length: 14 }, (_, i) => {
    const d = new Date(startDate);
    d.setDate(d.getDate() + i);
    return d.toISOString().slice(0, 10);
  });

  const s = days[0];
  const e = days[days.length - 1];

  const { data, isLoading } = useCachedQuery<{ rooms: CalendarRoom[]; events: CalendarEvent[] }>(
    `calendar:${s}:${e}`,
    () =>
      apiRequest<{ rooms: CalendarRoom[]; events: CalendarEvent[] }>(
        `/bookings/calendar?start_date=${s}&end_date=${e}`
      ),
    { staleTime: 25_000, keepPreviousData: true }
  );

  useEffect(() => {
    const nextStart = new Date(startDate);
    nextStart.setDate(nextStart.getDate() + 7);
    const ns = nextStart.toISOString().slice(0, 10);
    const nextEnd = new Date(nextStart);
    nextEnd.setDate(nextEnd.getDate() + 13);
    const ne = nextEnd.toISOString().slice(0, 10);
    prefetchQuery(
      `calendar:${ns}:${ne}`,
      () => apiRequest(`/bookings/calendar?start_date=${ns}&end_date=${ne}`),
      25_000
    );
  }, [startDate]);

  const rooms = data?.rooms || [];
  const events = data?.events || [];
  const loading = isLoading && !data;

  const shiftDays = (delta: number) => {
    const d = new Date(startDate);
    d.setDate(d.getDate() + delta);
    setStartDate(d);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Booking Calendar</h1>
          <p className="text-sm text-slate-500">Visual room occupancy across 14-day windows.</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => shiftDays(-7)}>
            <ChevronLeft className="h-4 w-4" /> Prev Week
          </Button>
          <Button variant="outline" size="sm" onClick={() => setStartDate(new Date())}>Today</Button>
          <Button variant="outline" size="sm" onClick={() => shiftDays(7)}>
            Next Week <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap gap-3 text-xs">
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-blue-600" /> Confirmed</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-emerald-600" /> Checked In</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-slate-500" /> Checked Out</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-red-200 border border-red-400" /> Cancelled</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded bg-white border border-slate-300" /> Available</span>
      </div>

      <Card>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="bg-slate-50 border-b">
                <th className="p-3 text-left font-semibold text-slate-700 min-w-[160px] sticky left-0 bg-slate-50 z-10 border-r">
                  Room
                </th>
                {days.map((d) => (
                  <th key={d} className="p-2 text-center font-medium text-slate-600 min-w-[76px] border-r">
                    <div>{d.slice(5)}</div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {loading ? (
                Array.from({ length: 5 }).map((_, idx) => (
                  <tr key={idx}>
                    <td className="p-3 sticky left-0 bg-white border-r space-y-1.5">
                      <Skeleton className="h-4 w-20" />
                      <Skeleton className="h-3 w-28" />
                    </td>
                    {days.map((day) => (
                      <td key={day} className="p-1 border-r h-12">
                        <Skeleton className="h-9 w-full" />
                      </td>
                    ))}
                  </tr>
                ))
              ) : (
                rooms.map((rm) => (
                <tr key={rm.id}>
                  <td className="p-3 font-medium text-slate-900 sticky left-0 bg-white border-r">
                    <div>Room {rm.room_number}</div>
                    <div className="text-[11px] text-slate-500">{rm.room_name}</div>
                  </td>
                  {days.map((day) => {
                    const match = events.find(
                      (ev) =>
                        ev.room_ids.includes(rm.id) &&
                        ev.check_in_date <= day &&
                        ev.check_out_date > day &&
                        ev.status !== "cancelled"
                    ) || events.find(
                      (ev) =>
                        ev.room_ids.includes(rm.id) &&
                        ev.check_in_date <= day &&
                        ev.check_out_date > day
                    );
                    return (
                      <td key={day} className="p-1 border-r h-12 align-middle">
                        {match ? (
                          <button
                            onClick={() => navigate(`/bookings/${match.booking_id}`)}
                            title={`${match.guest_name} (${match.booking_reference})`}
                            className={`w-full h-9 rounded px-1.5 text-[10px] font-medium truncate ${
                              STATUS_COLORS[match.status] || "bg-slate-200"
                            }`}
                          >
                            {match.guest_name}
                          </button>
                        ) : (
                          <div className="h-9 rounded bg-emerald-50/40" />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  );
}
