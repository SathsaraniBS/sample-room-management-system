from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db  # Adjust import to match your database session dependency
from models.operator import Operator
from pydantic import BaseModel

router = APIRouter(prefix="/api/operators", tags=["Operators"])

class OperatorCreate(BaseModel):
    operatorName: str

@router.get("/")
def get_operators(db: Session = Depends(get_db)):
    return db.query(Operator).all()

@router.post("/")
def create_operator(data: OperatorCreate, db: Session = Depends(get_db)):
    existing = db.query(Operator).filter(Operator.operator_name == data.operatorName).first()
    if existing:
        raise HTTPException(status_code=400, detail="Operator already exists")
    
    new_op = Operator(operator_name=data.operatorName)
    db.add(new_op)
    db.commit()
    db.refresh(new_op)
    return new_op

@router.delete("/{id}")
def delete_operator(id: int, db: Session = Depends(get_db)):
    op = db.query(Operator).filter(Operator.id == id).first()
    if not op:
        raise HTTPException(status_code=404, detail="Operator not found")
    db.delete(op)
    db.commit()
    return {"message": "Operator deleted successfully"}