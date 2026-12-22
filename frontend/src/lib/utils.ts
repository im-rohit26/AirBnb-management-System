import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatCurrency(amount: string | number | undefined | null, symbol = "N$"): string {
  const num = Number(amount ?? 0);
  if (Number.isNaN(num)) return `${symbol} 0.00`;
  const formatted = Math.abs(num).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const sep = symbol.length > 1 ? " " : "";
  return num < 0 ? `-${symbol}${sep}${formatted}` : `${symbol}${sep}${formatted}`;
}

export function formatDisplayDate(val: string | undefined | null): string {
  if (!val) return "—";
  const d = new Date(`${val.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return val;
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

export function formatSourceLabel(src: string): string {
  const map: Record<string, string> = {
    airbnb: "Airbnb",
    booking_com: "Booking.com",
    other_ota: "Other OTA",
    direct_phone: "Direct Phone",
    whatsapp: "WhatsApp",
    walk_in: "Walk-in",
    other: "Other",
  };
  return map[src] || src;
}
