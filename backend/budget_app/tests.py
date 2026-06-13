from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from budget_app.models import (
    BudgetCategory,
    BudgetItem,
    BudgetSheet,
    BudgetStatus,
    ExpenseRecord,
    ExpenseStatus,
    PaymentMethod,
    Role,
    Supplier,
    SupplierCategory,
    SupplierStatus,
    UserRole,
)
from budget_app.services.expense_service import ExpenseService, OverrunWarning
from budget_app.views.expense_views import _strict_bool

User = get_user_model()


def _make_approver():
    user = User.objects.create_user(username="approver", password="testpass")
    UserRole.objects.create(user=user, role=Role.FINANCE_MANAGER)
    return user


def _make_budget_sheet():
    return BudgetSheet.objects.create(
        project_id="TEST-PROJ-001",
        name="测试预算表",
        total_amount=Decimal("100000.00"),
        status=BudgetStatus.ACTIVE,
        created_by_id="1",
    )


def _make_budget_item(sheet, budget_amount, spent_amount=Decimal("0.00")):
    item = BudgetItem.objects.create(
        budget_sheet=sheet,
        category=BudgetCategory.MATERIAL,
        subcategory_name="瓷砖材料",
        budget_amount=budget_amount,
        spent_amount=spent_amount,
        variance_amount=budget_amount - spent_amount,
    )
    return item


def _make_supplier():
    return Supplier.objects.create(
        name="测试供应商",
        category=SupplierCategory.MATERIAL,
        contact_name="张三",
        phone="13800000000",
        status=SupplierStatus.ACTIVE,
    )


def _make_expense(item, supplier, amount, status_value=ExpenseStatus.SUBMITTED):
    return ExpenseRecord.objects.create(
        budget_item=item,
        amount=amount,
        expense_date=date.today(),
        payment_method=PaymentMethod.BANK_TRANSFER,
        supplier=supplier,
        description="测试支出",
        status=status_value,
        applicant_id="1",
    )


class StrictBoolParsingTests(TestCase):
    def test_bool_true_returns_true(self):
        self.assertTrue(_strict_bool(True))

    def test_bool_false_returns_false(self):
        self.assertFalse(_strict_bool(False))

    def test_string_true_returns_true(self):
        self.assertTrue(_strict_bool("true"))

    def test_string_true_uppercase_returns_true(self):
        self.assertTrue(_strict_bool("TRUE"))

    def test_string_true_with_spaces_returns_true(self):
        self.assertTrue(_strict_bool("  True  "))

    def test_string_false_returns_false(self):
        self.assertFalse(_strict_bool("false"))

    def test_string_zero_returns_false(self):
        self.assertFalse(_strict_bool("0"))

    def test_string_one_returns_false(self):
        self.assertFalse(_strict_bool("1"))

    def test_string_yes_returns_false(self):
        self.assertFalse(_strict_bool("yes"))

    def test_empty_string_returns_false(self):
        self.assertFalse(_strict_bool(""))

    def test_none_returns_false(self):
        self.assertFalse(_strict_bool(None))

    def test_int_zero_returns_false(self):
        self.assertFalse(_strict_bool(0))

    def test_int_one_returns_false(self):
        self.assertFalse(_strict_bool(1))


class OverrunDetectionServiceTests(TestCase):
    def setUp(self):
        self.service = ExpenseService()
        self.sheet = _make_budget_sheet()
        self.supplier = _make_supplier()

    def test_no_overrun_when_projected_within_budget(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("5000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("4000.00"))
        warning = self.service.check_overrun(expense)
        self.assertIsNone(warning)

    def test_no_overrun_when_exactly_equals_budget(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("5000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("5000.00"))
        warning = self.service.check_overrun(expense)
        self.assertIsNone(warning)

    def test_overrun_detected_when_projected_exceeds_budget(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        warning = self.service.check_overrun(expense)
        self.assertIsInstance(warning, OverrunWarning)
        self.assertEqual(warning.budget_item_id, str(item.id))
        self.assertEqual(warning.budget_item_name, "瓷砖材料")
        self.assertEqual(warning.budget_amount, Decimal("10000.00"))
        self.assertEqual(warning.current_spent, Decimal("8000.00"))
        self.assertEqual(warning.expense_amount, Decimal("3000.00"))
        self.assertEqual(warning.projected_spent, Decimal("11000.00"))
        self.assertEqual(warning.overrun_amount, Decimal("1000.00"))
        self.assertAlmostEqual(float(warning.overrun_ratio), 0.1, places=2)
        self.assertEqual(warning.overrun_percentage, Decimal("10.00"))

    def test_approve_no_overrun_directly_passes(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("2000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"), status_value=ExpenseStatus.SUBMITTED)
        result = self.service.approve(expense, "approver-1", "ok", confirm_overrun=False)
        self.assertIsInstance(result, ExpenseRecord)
        self.assertEqual(result.status, ExpenseStatus.APPROVED)

    def test_approve_overrun_without_confirm_returns_warning(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"), status_value=ExpenseStatus.SUBMITTED)
        result = self.service.approve(expense, "approver-1", "", confirm_overrun=False)
        self.assertIsInstance(result, OverrunWarning)
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)

    def test_approve_overrun_with_explicit_confirm_passes(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"), status_value=ExpenseStatus.SUBMITTED)
        result = self.service.approve(expense, "approver-1", "同意超支", confirm_overrun=True)
        self.assertIsInstance(result, ExpenseRecord)
        self.assertEqual(result.status, ExpenseStatus.APPROVED)


class ApproveExpenseAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = _make_approver()
        self.client.force_authenticate(user=self.user)
        self.sheet = _make_budget_sheet()
        self.supplier = _make_supplier()

    def test_approve_no_overrun_returns_200(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("1000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("2000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], ExpenseStatus.APPROVED)

    def test_approve_overrun_no_param_returns_409(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("overrun_warning", resp.data)
        warn = resp.data["overrun_warning"]
        self.assertEqual(warn["budget_item_name"], "瓷砖材料")
        self.assertEqual(warn["budget_amount"], "10000.00")
        self.assertEqual(warn["current_spent"], "8000.00")
        self.assertEqual(warn["expense_amount"], "3000.00")
        self.assertEqual(warn["projected_spent"], "11000.00")
        self.assertEqual(warn["overrun_amount"], "1000.00")
        self.assertEqual(warn["overrun_percentage"], "10.00")
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)

    def test_approve_overrun_confirm_false_returns_409(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {"confirm_overrun": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("overrun_warning", resp.data)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)

    def test_approve_overrun_string_false_returns_409(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {"confirm_overrun": "false"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("overrun_warning", resp.data)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)

    def test_approve_overrun_string_zero_returns_409(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {"confirm_overrun": "0"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("overrun_warning", resp.data)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)

    def test_approve_overrun_confirm_true_returns_200(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(
            url,
            {"confirm_overrun": True, "approval_comment": "同意超支"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], ExpenseStatus.APPROVED)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.APPROVED)
        self.assertEqual(expense.approval_comment, "同意超支")

    def test_approve_overrun_string_true_returns_200(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {"confirm_overrun": "true"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], ExpenseStatus.APPROVED)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.APPROVED)

    def test_approve_overrun_STRING_TRUE_uppercase_returns_200(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {"confirm_overrun": "TRUE"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], ExpenseStatus.APPROVED)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.APPROVED)

    def test_approve_overrun_multipart_false_returns_409(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {"confirm_overrun": "false"})
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("overrun_warning", resp.data)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)

    def test_approve_overrun_multipart_zero_returns_409(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {"confirm_overrun": "0"})
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("overrun_warning", resp.data)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)

    def test_approve_overrun_multipart_true_returns_200(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(
            url,
            {"confirm_overrun": "true", "approval_comment": "表单超支确认"},
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], ExpenseStatus.APPROVED)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.APPROVED)
        self.assertEqual(expense.approval_comment, "表单超支确认")

    def test_approve_overrun_multipart_no_param_returns_409(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {})
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("overrun_warning", resp.data)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)

    def test_approve_no_overrun_multipart_returns_200(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("1000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("2000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], ExpenseStatus.APPROVED)

    def test_approve_overrun_json_false_still_returns_409(self):
        item = _make_budget_item(self.sheet, budget_amount=Decimal("10000.00"), spent_amount=Decimal("8000.00"))
        expense = _make_expense(item, self.supplier, amount=Decimal("3000.00"))
        url = reverse("expense-approve", kwargs={"pk": expense.id})
        resp = self.client.post(url, {"confirm_overrun": False}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("overrun_warning", resp.data)
        expense.refresh_from_db()
        self.assertEqual(expense.status, ExpenseStatus.SUBMITTED)
