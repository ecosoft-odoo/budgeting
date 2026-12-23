# Copyright 2026 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models


class ValidateAccountMove(models.TransientModel):
    _inherit = "validate.account.move"

    def validate_move(self):
        Move = self.env["account.move"]
        if self._context.get("active_model") == "account.move":
            domain = [
                ("id", "in", self._context.get("active_ids", [])),
                ("state", "=", "draft"),
            ]
        elif self._context.get("active_model") == "account.journal":
            domain = [
                ("journal_id", "=", self._context.get("active_id")),
                ("state", "=", "draft"),
            ]
        else:
            domain = [("id", "=", 0)]
        moves = Move.search(domain).filtered("line_ids")
        res = super().validate_move()
        posted = moves.filtered(lambda move: move.state == "posted")
        posted.flush()
        BudgetPeriod = self.env["budget.period"]
        for move in posted._filtered_move_check_budget():
            BudgetPeriod.check_budget(move.line_ids)
        return res
