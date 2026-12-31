# Copyright 2020 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class BudgetCommitForward(models.Model):
    _inherit = "budget.commit.forward"

    expense = fields.Boolean(
        default=True,
        help="If checked, click review budget commitment will pull expense commitment",
    )
    forward_expense_ids = fields.One2many(
        comodel_name="budget.commit.forward.line",
        inverse_name="forward_id",
        string="Expenses",
        domain=[("res_model", "=", "hr.expense")],
    )

    def _get_budget_docline_model(self):
        res = super()._get_budget_docline_model()
        if self.expense:
            res.append("hr.expense")
        return res

    def _get_document_number(self, doc):
        if doc._name == "hr.expense":
            return f"{doc._name},{doc.id}"
        return super()._get_document_number(doc)

    def _do_forward_commit(self, reverse=False):
        """The journal entry of an expense is created on approval, before the
        forward: carry it with the commitment."""
        expenses = (
            self.env["hr.expense"]
            .sudo()
            .browse(self.sudo().forward_expense_ids.mapped("res_id"))
        )
        distributions = {
            expense: expense.fwd_analytic_distribution or expense.analytic_distribution
            for expense in expenses
        }
        res = super()._do_forward_commit(reverse=reverse)
        for expense, distribution in distributions.items():
            expense._forward_draft_entry(distribution)
        return res


class BudgetCommitForwardLine(models.Model):
    _inherit = "budget.commit.forward.line"

    res_model = fields.Selection(
        selection_add=[("hr.expense", "Expense")],
        ondelete={"hr.expense": "cascade"},
    )
    document_id = fields.Reference(
        selection_add=[("hr.expense", "Expense")],
        ondelete={"hr.expense": "cascade"},
    )
    document_number = fields.Reference(
        selection_add=[("hr.expense", "Expense")],
        ondelete={"hr.expense": "cascade"},
    )
