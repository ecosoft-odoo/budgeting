# Copyright 2026 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _get_tier_budget_doclines(self):
        """Same moves and lines as on posting, e.g. vendor refunds return the budget
        and are not checked. No super(): moves inherit tier.validation only with
        account_move_tier_validation."""
        return self._filtered_move_check_budget().invoice_line_ids
