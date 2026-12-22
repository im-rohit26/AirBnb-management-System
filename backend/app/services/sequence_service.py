from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.invoice import DocumentSequence


def _max_existing_suffix(db: Session, model_col: Any, doc_key: str) -> int:
    pattern = f"{doc_key}-%"
    rows = db.query(model_col).filter(model_col.like(pattern)).all()
    max_num = 0
    prefix_dash = f"{doc_key}-"
    for (val,) in rows:
        if isinstance(val, str) and val.startswith(prefix_dash):
            tail = val[len(prefix_dash):]
            if tail.isdigit():
                num = int(tail)
                if num > max_num:
                    max_num = num
    return max_num


def next_sequence_number(
    db: Session,
    prefix: str,
    year: int | None = None,
    width: int = 4,
    model_col: Any = None,
) -> str:
    """Concurrency-safe sequential document number generator (e.g. BK-2026-0005, INV-2026-0001)."""
    yr = year or datetime.now(timezone.utc).year
    doc_key = f"{prefix}-{yr}"

    dialect = db.bind.dialect.name if db.bind else "sqlite"
    query = db.query(DocumentSequence).filter(DocumentSequence.doc_key == doc_key)
    if dialect == "postgresql":
        query = query.with_for_update()

    seq = query.first()
    existing_max = _max_existing_suffix(db, model_col, doc_key) if model_col is not None else 0

    if not seq:
        next_num = existing_max + 1
        seq = DocumentSequence(doc_key=doc_key, last_number=next_num)
        db.add(seq)
    else:
        next_num = max(seq.last_number, existing_max) + 1
        seq.last_number = next_num

    # Extra guard in case of any non-standard or concurrent pre-existing reference
    if model_col is not None:
        while db.query(model_col).filter(model_col == f"{doc_key}-{next_num:0{width}d}").first() is not None:
            next_num += 1
        seq.last_number = next_num

    db.flush()
    return f"{doc_key}-{seq.last_number:0{width}d}"
