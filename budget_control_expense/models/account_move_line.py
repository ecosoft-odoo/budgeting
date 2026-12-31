# Copyright 2020 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    @api.depends("tax_line_id", "move_id.line_ids.expense_id")
    def _compute_can_commit(self):
        """The settings of the company include the taxes of an expense in the
        budget of its line, as on bills: never their own lines."""
        res = super()._compute_can_commit()
        for line in self:
            if line.tax_line_id and line.move_id.line_ids.expense_id:
                line.can_commit = False
        return res

    def _check_required_analytic(self):
        """The entries of an expense whose bill is sent separately only move the
        debt of the bill: the analytic is on the bill."""
        if self.sudo().expense_id.has_existing_bill:
            return False
        return super()._check_required_analytic()

    def _init_docline_budget_vals(self, budget_vals, analytic_id):
        self.ensure_one()
        res = super()._init_docline_budget_vals(budget_vals, analytic_id)
        if self.expense_id:
            # The price of an expense includes its taxes: take its untaxed amount
            percent_analytic = self._get_budget_analytic_percent(analytic_id)
            res["amount_currency"] = self.amount_currency * (percent_analytic / 100)
        return res

    def _budget_include_tax(self, budget_vals):
        docline = self
        if self.expense_id:
            docline = self.with_context(force_price_include=False)
        return super(AccountMoveLine, docline)._budget_include_tax(budget_vals)

    def _get_amount_convert_currency(
        self, amount_currency, currency, company, date_commit
    ):
        if self.expense_id and self.amount_currency:
            # At the rate of the expense, which may be edited
            return company.currency_id.round(
                amount_currency * self.balance / self.amount_currency
            )
        return super()._get_amount_convert_currency(
            amount_currency, currency, company, date_commit
        )
