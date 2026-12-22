from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models.auth import User
from app.models.operations import Expense
from app.services.audit_service import record_audit
from app.services.financial_service import money

router = APIRouter(prefix="/expenses", tags=["Expenses"])

VALID_CATEGORIES = {"utilities", "maintenance", "supplies", "marketing", "taxes", "other"}


class ExpenseCreateUpdate(BaseModel):
    property_id: str
    category: str = "other"
    description: str = Field(min_length=2, max_length=255)
    amount: Decimal = Field(gt=0)
    expense_date: date
    payment_method: str = "cash"
    vendor: Optional[str] = None
    reference_number: Optional[str] = None
    notes: Optional[str] = None


def _serialize_expense(e: Expense) -> dict:
    return {
        "id": e.id,
        "property_id": e.property_id,
        "category": e.category,
        "description": e.description,
        "amount": str(e.amount),
        "expense_date": e.expense_date.isoformat(),
        "payment_method": e.payment_method,
        "vendor": e.vendor,
        "reference_number": e.reference_number,
        "notes": e.notes,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


@router.get("")
def list_expenses(
    category: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(require_permission("expenses", "view")),
    db: Session = Depends(get_db),
):
    q = db.query(Expense).filter(Expense.deleted_at.is_(None))
    if category:
        q = q.filter(Expense.category == category)
    if date_from:
        q = q.filter(Expense.expense_date >= date_from)
    if date_to:
        q = q.filter(Expense.expense_date <= date_to)
    items = q.order_by(Expense.expense_date.desc(), Expense.created_at.desc()).all()
    return [_serialize_expense(e) for e in items]


@router.post("", status_code=201)
def create_expense(
    payload: ExpenseCreateUpdate,
    current_user: User = Depends(require_permission("expenses", "create")),
    db: Session = Depends(get_db),
):
    if payload.category not in VALID_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid expense category.")
    exp = Expense(
        **payload.model_dump(exclude={"amount"}),
        amount=money(payload.amount),
        recorded_by=current_user.id,
    )
    db.add(exp)
    record_audit(db, current_user.id, "CREATE_EXPENSE", "expense", exp.id, new_values={"amount": exp.amount, "category": exp.category})
    db.commit()
    db.refresh(exp)
    return _serialize_expense(exp)


@router.patch("/{expense_id}")
def update_expense(
    expense_id: str,
    payload: ExpenseCreateUpdate,
    current_user: User = Depends(require_permission("expenses", "edit")),
    db: Session = Depends(get_db),
):
    if payload.category not in VALID_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid expense category.")
    exp = db.query(Expense).filter(Expense.id == expense_id, Expense.deleted_at.is_(None)).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Expense not found.")
    for k, v in payload.model_dump(exclude={"amount"}).items():
        setattr(exp, k, v)
    exp.amount = money(payload.amount)
    record_audit(db, current_user.id, "UPDATE_EXPENSE", "expense", exp.id, new_values={"amount": exp.amount})
    db.commit()
    db.refresh(exp)
    return _serialize_expense(exp)


@router.delete("/{expense_id}")
def delete_expense(
    expense_id: str,
    current_user: User = Depends(require_permission("expenses", "delete")),
    db: Session = Depends(get_db),
):
    exp = db.query(Expense).filter(Expense.id == expense_id, Expense.deleted_at.is_(None)).first()
    if not exp:
        raise HTTPException(status_code=404, detail="Expense not found.")
    exp.deleted_at = datetime.now(timezone.utc)
    record_audit(db, current_user.id, "DELETE_EXPENSE", "expense", exp.id)
    db.commit()
    return {"message": "Expense deleted."}
