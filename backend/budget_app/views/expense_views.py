from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from budget_app.filters.expense_filter import ExpenseRecordFilter
from budget_app.models import ExpenseRecord
from budget_app.permissions import BudgetRBACPermission
from budget_app.serializers.expense_serializer import ExpenseRecordSerializer
from budget_app.services.expense_service import ExpenseService, OverrunWarning


def _strict_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return False


class ExpenseRecordViewSet(viewsets.ModelViewSet):
    queryset = ExpenseRecord.objects.select_related("budget_item", "supplier").all()
    serializer_class = ExpenseRecordSerializer
    permission_classes = [BudgetRBACPermission]
    filterset_class = ExpenseRecordFilter

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        expense = ExpenseService().submit(self.get_object(), str(request.user.id or "system"))
        return Response(self.get_serializer(expense).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        self.approval_action = True
        confirm_overrun_raw = request.data.get("confirm_overrun")
        confirm_overrun = _strict_bool(confirm_overrun_raw)
        result = ExpenseService().approve(
            self.get_object(),
            str(request.user.id or "system"),
            request.data.get("approval_comment", ""),
            confirm_overrun=confirm_overrun,
        )

        if isinstance(result, OverrunWarning):
            return Response(
                {
                    "detail": "该支出审批后将超出预算，请确认是否继续。",
                    "overrun_warning": {
                        "budget_item_id": result.budget_item_id,
                        "budget_item_name": result.budget_item_name,
                        "budget_amount": str(result.budget_amount),
                        "current_spent": str(result.current_spent),
                        "expense_amount": str(result.expense_amount),
                        "projected_spent": str(result.projected_spent),
                        "overrun_amount": str(result.overrun_amount),
                        "overrun_percentage": str(result.overrun_percentage),
                    },
                },
                status=status.HTTP_409_CONFLICT,
            )

        return Response(self.get_serializer(result).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        self.accounting_action = True
        expense = ExpenseService().pay(self.get_object(), str(request.user.id or "system"))
        return Response(self.get_serializer(expense).data, status=status.HTTP_200_OK)
