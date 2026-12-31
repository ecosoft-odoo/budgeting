# Copyright 2020 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def write(self, vals):
        """Uncommit budget for source expense document."""
        res = super().write(vals)
        if vals.get("state") in ("draft", "posted", "cancel"):
            # Sudo: an accountant may not have access to the expenses.
            # Those of the lines, not expense_ids: a reversal has no expense_ids.
            self.sudo().line_ids.expense_id._call_budget_method_guarded(
                "uncommit_expense_budget"
            )
        return res
