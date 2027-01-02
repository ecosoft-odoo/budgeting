# Copyright 2027 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class ExpenseBudgetMove(models.Model):
    _inherit = "expense.budget.move"

    # Never cascade: a deleted report leaves its approved expenses committed
    sheet_id = fields.Many2one(
        related="expense_id.sheet_id",
        store=True,
        index=True,
    )

    @api.depends("sheet_id")
    def _compute_reference(self):
        for rec in self:
            rec.reference = rec.reference or rec.sheet_id.display_name
        return super()._compute_reference()
