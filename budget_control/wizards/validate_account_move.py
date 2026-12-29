# Copyright 2026 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class ValidateAccountMove(models.TransientModel):
    _inherit = "validate.account.move"

    def validate_move(self):
        draft_moves = self.move_ids.filtered(lambda move: move.state == "draft")
        res = super().validate_move()
        posted_moves = draft_moves.filtered(lambda move: move.state == "posted")
        BudgetPeriod = self.env["budget.period"].with_context(_budget_avail_shared={})
        for move in posted_moves._filtered_move_check_budget():
            BudgetPeriod.check_budget(move.line_ids)
        return res
