from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Optional

from fastapi import HTTPException, status

DIRECT_SOURCES = {"direct_phone", "whatsapp", "walk_in"}


def money(value: Decimal | int | float | str | None) -> Decimal:
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_nights(check_in_date: date, check_out_date: date) -> int:
    if check_out_date <= check_in_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Check-out date must be strictly after check-in date.",
        )
    return (check_out_date - check_in_date).days


def calculate_booking_financials(
    nights: int,
    price_per_night: Decimal,
    num_rooms: int = 1,
    additional_charges: Decimal = Decimal("0.00"),
    extra_guest_charges: Decimal = Decimal("0.00"),
    cleaning_charges: Decimal = Decimal("0.00"),
    discount_amount: Decimal = Decimal("0.00"),
    tax_amount: Decimal = Decimal("0.00"),
    amount_received: Decimal = Decimal("0.00"),
) -> Dict[str, Decimal | str]:
    accommodation_amount = money(money(price_per_night) * Decimal(nights) * Decimal(max(1, num_rooms)))
    additional = money(additional_charges)
    extra_guest = money(extra_guest_charges)
    cleaning = money(cleaning_charges)
    discount = money(discount_amount)
    tax = money(tax_amount)
    received = money(amount_received)

    subtotal_before_discount = accommodation_amount + additional + extra_guest + cleaning
    if discount < Decimal("0.00"):
        raise HTTPException(status_code=422, detail="Discount cannot be negative.")
    if discount > subtotal_before_discount:
        raise HTTPException(
            status_code=422,
            detail="Discount cannot exceed accommodation and service charges.",
        )

    total_amount = money(subtotal_before_discount - discount + tax)
    outstanding_amount = max(Decimal("0.00"), money(total_amount - received))

    if total_amount == Decimal("0.00"):
        payment_status = "paid" if received >= Decimal("0.00") else "unpaid"
    elif received <= Decimal("0.00"):
        payment_status = "unpaid"
    elif received < total_amount:
        payment_status = "partial"
    else:
        payment_status = "paid"

    return {
        "accommodation_amount": accommodation_amount,
        "additional_charges": additional,
        "extra_guest_charges": extra_guest,
        "cleaning_charges": cleaning,
        "discount_amount": discount,
        "tax_amount": tax,
        "total_amount": total_amount,
        "amount_received": received,
        "outstanding_amount": outstanding_amount,
        "payment_status": payment_status,
    }


def calculate_commission(
    booking_source: str,
    total_amount: Decimal,
    is_applicable: Optional[bool],
    platform_name: Optional[str],
    commission_type: str,
    commission_rate: Decimal,
    manual_final_amount: Optional[Decimal] = None,
) -> Dict[str, Decimal | bool | str | None]:
    if is_applicable is None:
        is_applicable = booking_source not in DIRECT_SOURCES

    if not is_applicable:
        return {
            "is_applicable": False,
            "platform_name": platform_name or ("Direct" if booking_source in DIRECT_SOURCES else booking_source),
            "commission_type": "percentage",
            "commission_rate": Decimal("0.00"),
            "calculated_amount": Decimal("0.00"),
            "final_amount": Decimal("0.00"),
            "is_overridden": False,
            "net_amount_after_commission": money(total_amount),
        }

    rate = money(commission_rate)
    if commission_type == "fixed":
        calculated = rate
    else:
        calculated = money(money(total_amount) * (rate / Decimal("100.00")))

    is_overridden = False
    final_amount = calculated
    if manual_final_amount is not None:
        manual_val = money(manual_final_amount)
        if manual_val < Decimal("0.00"):
            raise HTTPException(status_code=422, detail="Commission amount cannot be negative.")
        if manual_val != calculated:
            is_overridden = True
        final_amount = manual_val

    net_after = money(money(total_amount) - final_amount)

    return {
        "is_applicable": True,
        "platform_name": platform_name or booking_source.replace("_", " ").title(),
        "commission_type": commission_type,
        "commission_rate": rate,
        "calculated_amount": calculated,
        "final_amount": final_amount,
        "is_overridden": is_overridden,
        "net_amount_after_commission": net_after,
    }
