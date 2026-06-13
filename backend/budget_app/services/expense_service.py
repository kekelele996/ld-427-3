from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from budget_app.models import AuditLog, ExpenseRecord, ExpenseStatus
from budget_app.services.balance_calculator import BalanceCalculator


@dataclass
class OverrunWarning:
    budget_item_id: str
    budget_item_name: str
    budget_amount: Decimal
    current_spent: Decimal
    expense_amount: Decimal
    projected_spent: Decimal
    overrun_amount: Decimal
    overrun_ratio: Decimal

    @property
    def overrun_percentage(self) -> Decimal:
        if self.budget_amount == 0:
            return Decimal("0")
        return (self.overrun_amount / self.budget_amount * 100).quantize(Decimal("0.01"))


class ExpenseService:
    def __init__(self) -> None:
        self.calculator = BalanceCalculator()

    def check_overrun(self, expense: ExpenseRecord) -> OverrunWarning | None:
        item = expense.budget_item
        current_spent = item.spent_amount
        expense_amount = expense.amount
        projected_spent = current_spent + expense_amount
        budget_amount = item.budget_amount

        if projected_spent <= budget_amount:
            return None

        overrun_amount = projected_spent - budget_amount
        overrun_ratio = overrun_amount / budget_amount if budget_amount > 0 else Decimal("0")

        return OverrunWarning(
            budget_item_id=str(item.id),
            budget_item_name=item.subcategory_name,
            budget_amount=budget_amount,
            current_spent=current_spent,
            expense_amount=expense_amount,
            projected_spent=projected_spent,
            overrun_amount=overrun_amount,
            overrun_ratio=overrun_ratio,
        )

    @transaction.atomic
    def submit(self, expense: ExpenseRecord, actor_id: str) -> ExpenseRecord:
        if expense.status != ExpenseStatus.DRAFT:
            raise ValidationError("只有草稿支出可以提交审批。")
        return self._transition(expense, ExpenseStatus.SUBMITTED, actor_id, "expense.submit")

    @transaction.atomic
    def approve(
        self,
        expense: ExpenseRecord,
        actor_id: str,
        comment: str = "",
        confirm_overrun: bool = False,
    ) -> ExpenseRecord | OverrunWarning:
        if expense.status != ExpenseStatus.SUBMITTED:
            raise ValidationError("只有已提交支出可以审批。")

        warning = self.check_overrun(expense)
        if warning and not confirm_overrun:
            return warning

        expense.approver_id = actor_id
        expense.approval_comment = comment
        updated = self._transition(expense, ExpenseStatus.APPROVED, actor_id, "expense.approve")
        self.calculator.recalculate_item(updated.budget_item)
        self.calculator.recalculate_sheet(updated.budget_item.budget_sheet)
        return updated

    @transaction.atomic
    def pay(self, expense: ExpenseRecord, actor_id: str) -> ExpenseRecord:
        if expense.status != ExpenseStatus.APPROVED:
            raise ValidationError("只有已审批支出可以确认付款。")
        expense.paid_at = date.today()
        return self._transition(expense, ExpenseStatus.PAID, actor_id, "expense.pay")

    def _transition(self, expense: ExpenseRecord, status: str, actor_id: str, action: str) -> ExpenseRecord:
        before = {"status": expense.status}
        expense.status = status
        expense.save()
        self.calculator.recalculate_sheet(expense.budget_item.budget_sheet)
        AuditLog.objects.create(
            actor_id=actor_id,
            action=action,
            entity_type="ExpenseRecord",
            entity_id=str(expense.id),
            before=before,
            after={"status": expense.status},
        )
        return expense
