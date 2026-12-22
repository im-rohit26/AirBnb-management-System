import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium border",
  {
    variants: {
      variant: {
        default: "bg-slate-100 text-slate-700 border-slate-200",
        navy: "bg-[#0F2942]/10 text-[#0F2942] border-[#0F2942]/20",
        teal: "bg-teal-50 text-teal-800 border-teal-200",
        success: "bg-emerald-50 text-emerald-700 border-emerald-200",
        warning: "bg-amber-50 text-amber-800 border-amber-200",
        danger: "bg-red-50 text-red-700 border-red-200",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export function statusBadgeVariant(status: string): BadgeProps["variant"] {
  const s = status.toLowerCase();
  if (["paid", "available", "checked_in", "active", "issued", "present"].includes(s)) return "success";
  if (["confirmed", "checked_out", "paid_leave"].includes(s)) return "navy";
  if (["partial", "cleaning", "inquiry", "half_day", "on_leave", "pending"].includes(s)) return "warning";
  if (["cancelled", "no_show", "unpaid", "void", "maintenance", "out_of_service", "absent", "terminated", "inactive"].includes(s))
    return "danger";
  return "default";
}
