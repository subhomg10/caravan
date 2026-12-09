from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

BudgetCategoryName = Literal["accommodation", "food", "transport", "activities", "shopping", "insurance", "other"]


class BudgetCategoryInput(BaseModel):
    category: BudgetCategoryName
    planned_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)


class BudgetUpdate(BaseModel):
    total_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(min_length=3, max_length=3, pattern=r"(?i)^[A-Z]{3}$")
    is_per_person: bool = False
    people_count: int = Field(default=1, ge=1, le=20)
    categories: list[BudgetCategoryInput] = Field(default_factory=list, max_length=7)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        return value.upper()


class ExpenseCreate(BaseModel):
    category: BudgetCategoryName = "other"
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(min_length=3, max_length=3, pattern=r"(?i)^[A-Z]{3}$")
    expense_date: date
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        return value.upper()

