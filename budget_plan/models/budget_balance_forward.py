# Copyright 2025 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models
from odoo.exceptions import UserError


class BudgetBalanceForward(models.Model):
    _inherit = "budget.balance.forward"

    def _invalidate_forward_budget_records(self):
        """Plan totals include the forward balance of their period."""
        res = super()._invalidate_forward_budget_records()
        lines = self.mapped("forward_line_ids")
        if not lines:
            return res
        target_analytics = lines.mapped("to_analytic_account_id") + lines.mapped(
            "accumulate_analytic_account_id"
        )
        target_periods = self.mapped("to_budget_period_id")
        plan_lines = (
            self.env["budget.plan.line"]
            .sudo()
            .search(
                [
                    ("budget_period_id", "in", target_periods.ids),
                    ("analytic_account_id", "in", target_analytics.ids),
                ]
            )
        )
        plan_lines.invalidate_recordset(
            ["amount_forward_in", "allocated_amount", "amount_unallocated"]
        )
        plan_lines.mapped("plan_id").invalidate_recordset(["total_amount"])
        return res

    def _check_can_cancel(self):
        """A confirmed plan of the target period has taken the forward
        balance: its lines allocate it."""
        Plan = self.env["budget.plan"].sudo()
        for rec in self.filtered(lambda forward: forward.state == "done"):
            target_analytics = rec.forward_line_ids.mapped(
                "to_analytic_account_id"
            ) + rec.forward_line_ids.mapped("accumulate_analytic_account_id")
            plan = target_analytics and Plan.search(
                [
                    ("budget_period_id", "=", rec.to_budget_period_id.id),
                    ("line_ids.analytic_account_id", "in", target_analytics.ids),
                    ("state", "in", ["confirm", "done"]),
                ],
                limit=1,
            )
            if plan:
                raise UserError(
                    self.env._(
                        "You cannot cancel %(forward)s: Budget Plan %(plan)s "
                        "allocates its balance. Set the plan to draft first.",
                        forward=rec.display_name,
                        plan=plan.display_name,
                    )
                )
        return super()._check_can_cancel()
