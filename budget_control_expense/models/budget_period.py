# Copyright 2020 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class BudgetPeriod(models.Model):
    _inherit = "budget.period"

    expense = fields.Boolean(
        string="On Expense",
        compute="_compute_control_expense",
        store=True,
        readonly=False,
        help="Control budget on expense approved",
    )

    def _budget_info_query(self):
        query = super()._budget_info_query()
        query["info_cols"]["amount_expense"] = ("50_ex_commit", True)
        return query

    @api.depends("control_budget")
    def _compute_control_expense(self):
        for rec in self:
            rec.expense = rec.control_budget

    @api.model
    def _get_eligible_budget_period(self, date=False, doc_type=False):
        budget_period = super()._get_eligible_budget_period(date, doc_type)
        # Get period control budget.
        # if doctype is expense, check special control too.
        if doc_type == "expense":
            return budget_period.filtered("expense")
        return budget_period

    @api.model
    def _uncommit_origin_budget(self, doclines, doc_type):
        res = super()._uncommit_origin_budget(doclines, doc_type)
        if doc_type == "account":
            doclines.expense_id.uncommit_expense_budget()
        return res
