export enum BudgetStatus {
  Draft = 'Draft',
  Active = 'Active',
  Locked = 'Locked',
  Archived = 'Archived',
}

export enum ExpenseStatus {
  Draft = 'Draft',
  Submitted = 'Submitted',
  Approved = 'Approved',
  Rejected = 'Rejected',
  Paid = 'Paid',
}

export enum PaymentMethod {
  Cash = 'Cash',
  BankTransfer = 'BankTransfer',
  Credit = 'Credit',
  Company = 'Company',
}

export enum SupplierStatus {
  Active = 'Active',
  Suspended = 'Suspended',
  Blacklisted = 'Blacklisted',
}

export enum BudgetCategory {
  Design = 'Design',
  Material = 'Material',
  Labor = 'Labor',
  Furniture = 'Furniture',
  Appliance = 'Appliance',
  Contingency = 'Contingency',
  Other = 'Other',
}

export interface OverrunWarning {
  budget_item_id: string;
  budget_item_name: string;
  budget_amount: string;
  current_spent: string;
  expense_amount: string;
  projected_spent: string;
  overrun_amount: string;
  overrun_percentage: string;
}

export interface ApproveExpenseRequest {
  approval_comment?: string;
  confirm_overrun?: boolean;
}

export interface ApproveExpenseOverrunResponse {
  detail: string;
  overrun_warning: OverrunWarning;
}
