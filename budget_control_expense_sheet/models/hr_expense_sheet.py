# Copyright 2027 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class HrExpenseSheet(models.Model):
    """Only shows the budget of the expenses: they commit, return and check it
    themselves when the report submits, approves, posts, refuses or resets them."""

    _inherit = "hr.expense.sheet"

    budget_move_ids = fields.One2many(
        comodel_name="expense.budget.move",
        inverse_name="sheet_id",
        string="Expense Budget Moves",
    )

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "form":
            for node in arch.iterfind('.//field[@name="budget_move_ids"]/list'):
                self.env["account.analytic.plan"]._patch_budget_plan_view(
                    node, "list", "expense.budget.move"
                )
        return arch, view

    def recompute_budget_move(self):
        self.expense_line_ids.recompute_budget_move()

    def close_budget_move(self):
        self.expense_line_ids.close_budget_move()
