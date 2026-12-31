# Copyright 2020 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date


class HRExpense(models.Model):
    _name = "hr.expense"
    _inherit = ["hr.expense", "budget.docline.mixin"]
    _docline_type = "expense"
    _budget_date_commit_fields = ["approval_date"]
    _budget_move_model = "expense.budget.move"
    _no_date_commit_states = ["draft", "submitted", "refused"]

    budget_move_ids = fields.One2many(
        comodel_name="expense.budget.move",
        inverse_name="expense_id",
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

    @api.depends("analytic_distribution", "has_existing_bill")
    def _compute_can_commit(self):
        """An expense whose bill is sent separately is in the budget by its bill."""
        res = super()._compute_can_commit()
        self.filtered("has_existing_bill").can_commit = False
        return res

    def _check_required_analytic(self):
        return not self.has_existing_bill and super()._check_required_analytic()

    @api.model_create_multi
    def create(self, vals_list):
        """Splitting an approved expense creates approved expenses."""
        expenses = super().create(vals_list)
        approved = expenses.filtered(lambda exp: exp._valid_commit_state())
        if approved:
            approved.recompute_budget_move()
            approved._check_budget()
        return expenses

    def write(self, vals):
        """
        - Commit budget when the expense is approved
        - Commit again when an approved expense changes, and check its budget
        - Delete all budget commitment when the expense is no longer approved
        """
        old_values = {exp: exp._get_budget_commit_values() for exp in self}
        res = super().write(vals)
        changed = self.filtered(
            lambda exp: exp._get_budget_commit_values() != old_values[exp]
        )
        if changed:
            approved = changed.filtered(lambda exp: exp._valid_commit_state())
            (changed - approved).date_commit = False
            changed.recompute_budget_move()
            # On approval, once all expenses are committed: see _do_approve()
            approved.filtered(lambda exp: old_values[exp])._check_budget()
        return res

    def _get_budget_commit_values(self):
        """What the commitment of the expense depends on, False if not approved."""
        self.ensure_one()
        return self._valid_commit_state() and (
            self.company_id,
            self.account_id,
            self.product_id,
            self.analytic_distribution,
            self.currency_id,
            self.untaxed_amount_currency,
            self.untaxed_amount,
            self.tax_ids,
            self.has_existing_bill,
        )

    def _check_budget(self):
        # The expenses are all committed: their checks read each analytic once
        BudgetPeriod = self.env["budget.period"].with_context(_budget_avail_shared={})
        for expense in self:
            BudgetPeriod.check_budget(expense, doc_type="expense")

    def action_submit(self):
        # Before the submission, which sends a mail to the approver
        self.env["budget.period"].check_budget_precommit(self, doc_type="expense")
        return super().action_submit()

    def _do_approve(self):
        # Sudo: the approver may not have access to the journal entries, nor to
        # an expense paid by the company once approved
        expenses = self.sudo().filtered(lambda exp: exp.state in ("draft", "submitted"))
        res = super()._do_approve()
        for expense in expenses.filtered("budget_move_ids.fwd_commit"):
            expense._forward_draft_entry(expense.analytic_distribution)
        expenses._check_budget()
        return res

    def recompute_budget_move(self):
        approved = self.filtered(lambda exp: exp._valid_commit_state())
        (self - approved).sudo()[self._budget_field()].unlink()
        approved.recompute_budget_move_batch()
        approved.forward_commit()
        approved.uncommit_expense_budget()

    def uncommit_expense_budget(self):
        """Return the commitment of the expenses whose journal entries record an
        actual in the budget: it replaces the commitment, whatever the lines and
        the amounts of the entries, until they are canceled or reversed."""
        self.sudo()[self._budget_field()].filtered("move_line_id").unlink()
        actual_moves = (
            self.env["account.budget.move"]
            .sudo()
            .search(
                [
                    ("move_line_id.expense_id", "in", self.ids),
                    ("adj_commit", "=", False),
                ],
                order="date, id",
            )
            .grouped(lambda move: move.move_line_id.expense_id)
        )
        budget_vals = []
        # The forwards and the budget controls are looked up once
        for expense in self._with_budget_forward_lines_cache().with_context(
            use_amount_commit=True, _budget_control_cache={}
        ):
            # First actual since the expense has one: not the one of an entry
            # reversed since, nor of the refund of a part of it
            actual_move = False
            actual = 0.0
            for move in actual_moves.get(expense, []):
                if expense.company_currency_id.is_zero(actual):
                    actual_move = move
                actual += move.debit - move.credit
            rows = {
                key: 0.0
                for key, amount in (expense.amount_commit or {}).items()
                if amount
            }
            if not rows or expense.company_currency_id.is_zero(actual):
                continue
            # Not before the commitment: an expense paid by the company is
            # recorded at its own date, often before its approval
            date = max(actual_move.date, expense.date_commit)
            expense._check_budget_forward_date(date)
            budget_vals += (
                expense._prepare_commit_budget(
                    reverse=True,
                    analytic_distribution=rows,
                    move_line_id=actual_move.move_line_id.id,
                    date=date,
                )
                or []
            )
        budget_moves = self.env[self._budget_model()].sudo().create(budget_vals)
        # The KPI is the one of the period of the expense commitment
        self._update_template_line_batch(
            budget_moves,
            period_dates={
                move.id: move.expense_id.date_commit for move in budget_moves
            },
        )
        # Totals already read do not depend on the budget moves
        self.env["budget.control"].invalidate_model()

    def _check_budget_forward_date(self, date):
        """A commitment carried forward is returned from the forward date:
        earlier, it is no longer there."""
        self.ensure_one()
        forward_date = self._get_budget_forward_date()
        if forward_date and date < forward_date:
            raise UserError(
                self.env._(
                    "%(expense)s is carried forward to %(date)s: date its journal "
                    "entry, or the commitment of its line, from then, or reverse "
                    "the forward.",
                    expense=self.display_name,
                    date=format_date(self.env, forward_date),
                )
            )

    def _forward_draft_entry(self, distribution):
        """The draft journal entry of the expense follows its commitment carried
        forward, except lines no longer on the analytic ``distribution``: an
        accountant changed them."""
        self.ensure_one()
        move = self.account_move_id.filtered(lambda move: move.state == "draft")
        move.line_ids.filtered(
            lambda line: (
                line.expense_id == self and line.analytic_distribution == distribution
            )
        ).analytic_distribution = self.fwd_analytic_distribution

    def _can_batch_budget_precommit(self):
        return True

    def _get_budget_date_commit(self, docline):
        """An expense not approved yet is checked in the budget of today."""
        date_commit = docline._valid_commit_state() and super()._get_budget_date_commit(
            docline
        )
        return date_commit or fields.Date.context_today(docline)

    def _init_docline_budget_vals(self, budget_vals, analytic_id):
        self.ensure_one()
        if not budget_vals.get("amount_currency", False):
            # The percentage of the analytic row being committed
            percent_analytic = self._get_budget_analytic_percent(analytic_id)
            budget_vals["amount_currency"] = self.untaxed_amount_currency * (
                percent_analytic / 100
            )
            budget_vals["tax_ids"] = self.tax_ids.ids
        # Document specific vals
        budget_vals.update({"expense_id": self.id})
        return super()._init_docline_budget_vals(budget_vals, analytic_id)

    def _budget_include_tax(self, budget_vals):
        """The amount is untaxed, even when the taxes are included in prices."""
        docline = self.with_context(force_price_include=False)
        return super(HRExpense, docline)._budget_include_tax(budget_vals)

    def _get_amount_convert_currency(
        self, amount_currency, currency, company, date_commit
    ):
        """At the rate of the expense, which may be edited."""
        if not self.untaxed_amount_currency:
            return super()._get_amount_convert_currency(
                amount_currency, currency, company, date_commit
            )
        return company.currency_id.round(
            amount_currency * self.untaxed_amount / self.untaxed_amount_currency
        )

    def _valid_commit_state(self):
        return self.approval_state == "approved"

    def _get_included_tax(self):
        return self._get_budget_company().budget_include_tax_expense
