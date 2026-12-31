# Copyright 2020 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from itertools import product
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.budget_control.tests.common import get_budget_common_class


@tagged("post_install", "-at_install")
class TestBudgetControlExpense(get_budget_common_class()):
    @classmethod
    @freeze_time("2001-02-01")
    def setUpClass(cls):
        super().setUpClass()
        cls.budget_control = cls.create_budget_control(cls, cls.costcenter1, 2400.0)
        # Test item created for 3 kpi x 4 quarters = 12 budget items
        assert len(cls.budget_control.line_ids) == 12
        # Assign budget.control amount: KPI1 = 100x4=400, KPI2=800, KPI3=1,200
        cls.budget_control.line_ids.filtered(lambda x: x.kpi_id == cls.kpi1).write(
            {"amount": 100}
        )
        cls.budget_control.line_ids.filtered(lambda x: x.kpi_id == cls.kpi2).write(
            {"amount": 200}
        )
        cls.budget_control.line_ids.filtered(lambda x: x.kpi_id == cls.kpi3).write(
            {"amount": 300}
        )

        # Test without tax
        (cls.product1 + cls.product2).write(
            {"can_be_expensed": True, "supplier_taxes_id": False}
        )
        cls.approver = new_test_user(
            cls.env,
            login="test_expense_approver",
            groups="base.group_user,hr_expense.group_hr_expense_team_approver",
        )
        # Posts the journal entries of expenses, without access to the expenses
        cls.accountant = new_test_user(
            cls.env,
            login="test_expense_accountant",
            groups="base.group_user,account.group_account_invoice",
        )
        cls.expense_employee = cls.env["hr.employee"].create(
            {
                "name": "Expense Employee",
                "user_id": cls.employee.id,
                "work_contact_id": cls.employee.partner_id.id,
                "expense_manager_id": cls.approver.id,
            }
        )

    @freeze_time("2001-02-01")
    def _create_expenses(self, ex_lines):
        """Expenses of the employee, with the rights of the tests"""
        Expense = self.env["hr.expense"].with_user(self.employee)
        view_id = "hr_expense.hr_expense_view_form"
        expenses = self.env["hr.expense"]
        for ex_line in ex_lines:
            with Form(Expense, view=view_id) as ex:
                ex.product_id = ex_line["product_id"]
                ex.total_amount_currency = (
                    ex_line["price_unit"] * ex_line["product_qty"]
                )
            expense = ex.save().with_env(self.env)
            # The employee does not see the analytic distribution
            expense.analytic_distribution = ex_line["analytic_distribution"]
            expenses |= expense
        return expenses

    def _as_user(self, user, records):
        """Records of a new request of ``user``, whose access is checked: nothing
        is in cache"""
        self.env.invalidate_all()
        return records.with_user(user)

    def _submit_expenses(self, expenses):
        self._as_user(self.employee, expenses).action_submit()

    def _approve_expenses(self, expenses):
        action = self._as_user(self.approver, expenses).action_approve()
        if action:  # Similar expenses are approved from a wizard
            Wizard = self.env[action["res_model"]].with_user(self.approver)
            Wizard.with_context(**action["context"]).create({}).action_approve()

    def _create_approved_expense(self, price_unit, **vals):
        """Approved expense on costcenter1"""
        expense = self._create_expenses(
            [
                {
                    "product_id": self.product1,
                    "product_qty": 1,
                    "price_unit": price_unit,
                    "analytic_distribution": {str(self.costcenter1.id): 100},
                }
            ]
        )
        expense.write(vals)
        self._submit_expenses(expense)
        self._approve_expenses(expense)
        return expense

    def _post_expenses(self, expenses):
        """Post the journal entries created on approval"""
        moves = self._as_user(self.accountant, expenses.account_move_id)
        # Expenses paid by the company have a payment, which posts its entry
        moves.origin_payment_id.action_post()
        moves.filtered(lambda move: move.state == "draft").action_post()
        return expenses.account_move_id

    def _create_period(self, year):
        return self.env["budget.period"].create(
            {
                "name": f"Budget for FY{year}",
                "template_id": self.template.id,
                "bm_date_from": f"{year}-01-01",
                "bm_date_to": f"{year}-12-31",
                "plan_date_range_type_id": self.date_range_type.id,
            }
        )

    def _forward_commitments(self, period):
        forward = self.CommitForward.create(
            {"name": f"Forward to {period.name}", "to_budget_period_id": period.id}
        )
        forward.action_review_budget_commit()
        return forward

    def _get_consumptions(self, analytics):
        """``{(period, analytic, amount type): amount}`` of the commitments and
        actuals of ``analytics``, but zero ones."""
        self.env.flush_all()
        groups = self.env["budget.monitor.report"]._read_group(
            [
                ("analytic_account_id", "in", analytics.ids),
                ("amount_type", "in", ("50_ex_commit", "80_actual")),
            ],
            ["budget_period_id", "analytic_account_id", "amount_type"],
            ["amount:sum"],
        )
        return {tuple(key): amount for *key, amount in groups if amount}

    def assertBudget(self, commit, actual):
        """Amounts of the expenses and journal entries on costcenter1"""
        self.assertAlmostEqual(self.budget_control.amount_expense, commit)
        self.assertAlmostEqual(self.budget_control.amount_actual, actual)
        self.assertAlmostEqual(
            self.budget_control.amount_balance, 2400.0 - commit - actual
        )

    @freeze_time("2001-02-01")
    def test_01_budget_expense(self):
        """
        On Expenses
        (1) Test case, no budget check -> OK
        (2) Check Budget with analytic_kpi -> Error amount exceed on kpi1
        (3) Check Budget with analytic -> OK
        (4) Check Budget with analytic -> Error amount exceed
        (5) Delete expenses, once reset
        """
        # Controlled budget
        self.budget_control.action_submit()
        self.budget_control.action_done()
        self.assertAlmostEqual(self.budget_control.amount_budget, 2400.0)

        # Prepare Expenses
        analytic_distribution = {str(self.costcenter1.id): 100}
        expenses = self._create_expenses(
            [
                {
                    "product_id": self.product1,  # KPI1 = 401 -> error
                    "product_qty": 1,
                    "price_unit": 401,
                    "analytic_distribution": analytic_distribution,
                },
                {
                    "product_id": self.product2,  # KPI2 = 798
                    "product_qty": 2,
                    "price_unit": 399,
                    "analytic_distribution": analytic_distribution,
                },
            ]
        )
        # (1) No budget check first
        self.budget_period.control_budget = False
        self.budget_period.control_level = "analytic_kpi"
        self._submit_expenses(expenses)  # No budget check no error
        self.assertEqual(expenses.mapped("state"), ["submitted", "submitted"])
        self.assertFalse(expenses.budget_move_ids)

        # (2) Check Budget with analytic_kpi -> Error
        expenses.action_reset()
        self.budget_period.control_budget = True  # Set to check budget
        # kpi 1 (kpi1) & CostCenter1, will result in $ -1.00
        with (
            patch.object(type(expenses), "_send_submitted_expenses_mail") as send_mail,
            self.assertRaisesRegex(UserError, "Budget not sufficient"),
        ):
            self._submit_expenses(expenses)
        send_mail.assert_not_called()

        # (3) Check Budget with analytic -> OK
        self.budget_period.control_level = "analytic"
        self._submit_expenses(expenses)
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        # The budget is checked again on approval
        self.budget_period.control_level = "analytic_kpi"
        with self.assertRaisesRegex(UserError, "Budget not sufficient"):
            self._approve_expenses(expenses)
        self.budget_period.control_level = "analytic"
        self._approve_expenses(expenses)  # commit budget
        self.assertEqual(expenses.mapped("state"), ["approved", "approved"])
        self.assertAlmostEqual(self.budget_control.amount_expense, 1199.0)
        self.assertAlmostEqual(self.budget_control.amount_balance, 1201.0)
        expenses.action_reset()
        self.assertEqual(expenses.mapped("date_commit"), [False, False])
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_balance, 2400.0)

        # (4) Amount exceed -> Error
        expenses.write({"total_amount_currency": 1200.5})
        # CostCenter1, will result in $ -1.00
        with self.assertRaisesRegex(UserError, "Budget not sufficient"):
            self._submit_expenses(expenses)

        # (5) Delete Expenses
        expenses.write({"total_amount_currency": 100.0})
        self._submit_expenses(expenses)
        self._approve_expenses(expenses)
        self.assertAlmostEqual(self.budget_control.amount_expense, 200.0)  # 2 lines
        self.assertAlmostEqual(self.budget_control.amount_balance, 2200.0)  # 2 lines
        expenses.action_reset()
        expenses.unlink()
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_balance, 2400.0)

    @freeze_time("2001-02-01")
    def test_02_budget_expense_to_journal_posting(self):
        """Expense to Journal Posting, commit and uncommit"""
        # Controlled budget
        self.budget_control.action_submit()
        self.budget_control.action_done()
        self.assertAlmostEqual(self.budget_control.amount_budget, 2400.0)

        # Prepare Expense on kpi1 with qty 3 and unit_price 10
        analytic_distribution = {str(self.costcenter1.id): 100}
        expense = self._create_expenses(
            [
                {
                    "product_id": self.product1,  # KPI1
                    "product_qty": 3,
                    "price_unit": 10,
                    "analytic_distribution": analytic_distribution,
                },
            ]
        )
        self.budget_period.control_budget = True
        self.budget_period.control_level = "analytic"
        self._submit_expenses(expense)
        self._approve_expenses(expense)
        # Expense = 30, JE Actual = 0, Balance = 2370
        self.assertAlmostEqual(self.budget_control.amount_expense, 30.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_balance, 2370.0)
        # Post the journal entry created on approval
        move = self._post_expenses(expense)
        self.assertEqual(move.state, "posted")
        # EX Commit = 0, JE Actual = 30, Balance = 2370
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 30.0)
        self.assertAlmostEqual(self.budget_control.amount_balance, 2370.0)
        # Set to draft
        move.button_draft()
        # Update budget info
        self.assertAlmostEqual(self.budget_control.amount_expense, 30.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_balance, 2370.0)
        # Cancel journal entry, expense no change
        move.button_cancel()
        self.assertEqual(expense.state, "approved")
        self.assertAlmostEqual(self.budget_control.amount_expense, 30.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_balance, 2370.0)

    @freeze_time("2001-02-01")
    def test_03_budget_recompute_and_close_budget_move(self):
        """EX to JE
        - Test recompute on both EX and JE
        - Test close on both EX and JE"""
        # Controlled budget
        self.budget_control.action_submit()
        self.budget_control.action_done()
        self.assertAlmostEqual(self.budget_control.amount_budget, 2400.0)

        # Prepare Expenses
        analytic_distribution = {str(self.costcenter1.id): 100}
        expenses = self._create_expenses(
            [
                {
                    "product_id": self.product1,
                    "product_qty": 2,
                    "price_unit": 15,
                    "analytic_distribution": analytic_distribution,
                },
                {
                    "product_id": self.product2,
                    "product_qty": 4,
                    "price_unit": 10,
                    "analytic_distribution": analytic_distribution,
                },
            ]
        )
        self.budget_period.control_budget = True
        self.budget_period.control_level = "analytic"
        self._submit_expenses(expenses)
        self._approve_expenses(expenses)
        # Expense = 70, JE Actual = 0
        self.assertAlmostEqual(self.budget_control.amount_expense, 70.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 0.0)
        # Post the journal entry, one for both expenses
        move = self._post_expenses(expenses)
        self.assertEqual(move.mapped("state"), ["posted"])
        # EX Commit = 0, JE Actual = 70
        self.budget_control.invalidate_recordset()
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 70.0)
        # Recompute
        expenses.recompute_budget_move()
        self.budget_control.invalidate_recordset()
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 70.0)
        move.recompute_budget_move()
        self.budget_control.invalidate_recordset()
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 70.0)
        # Close
        expenses.close_budget_move()
        self.budget_control.invalidate_recordset()
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 70.0)
        move.close_budget_move()
        self.budget_control.invalidate_recordset()
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)
        self.assertAlmostEqual(self.budget_control.amount_actual, 0.0)
        # A closed actual does not commit the expense again
        expenses.recompute_budget_move()
        self.assertAlmostEqual(self.budget_control.amount_expense, 0.0)

    @freeze_time("2001-02-01")
    def test_04_batch_precommit_and_reverse_period(self):
        """Batching keeps manual dates and resolves reversals from expense date."""
        self.budget_control.action_submit()
        self.budget_control.action_done()
        self.budget_period.control_budget = True
        self.budget_period.control_level = "analytic"

        analytic_distribution = {str(self.costcenter1.id): 100}
        expenses = self._create_expenses(
            [
                {
                    "product_id": self.product1,
                    "product_qty": 1,
                    "price_unit": 30,
                    "analytic_distribution": analytic_distribution,
                },
                {
                    "product_id": self.product2,
                    "product_qty": 1,
                    "price_unit": 40,
                    "analytic_distribution": analytic_distribution,
                },
            ]
        )
        expense = expenses[0]
        manual_date = fields.Date.to_date("2001-02-10")
        expense.date_commit = manual_date
        self.assertTrue(expenses._can_batch_budget_precommit())
        # Nothing is left from the check
        self._submit_expenses(expenses)
        self.assertEqual(expenses.mapped("date_commit"), [manual_date, False])
        self.assertFalse(expenses.budget_move_ids)

        self._approve_expenses(expenses)
        self.assertEqual(
            expenses.budget_move_ids.mapped("date"),
            [manual_date, fields.Date.to_date("2001-02-01")],
        )
        original_template_line = expense.budget_move_ids.template_line_id
        self.assertEqual(original_template_line, self.template_line1)

        move_line = expenses.account_move_id.invoice_line_ids.filtered(
            lambda line: line.expense_id == expense
        )
        move_line.date_commit = fields.Date.to_date("2002-01-01")
        self._post_expenses(expenses)

        reverse_move = expense.budget_move_ids.filtered("move_line_id")
        self.assertEqual(reverse_move.move_line_id, move_line)
        self.assertEqual(reverse_move.date, fields.Date.to_date("2002-01-01"))
        self.assertEqual(reverse_move.template_line_id, original_template_line)

    @freeze_time("2001-02-01")
    def test_05_approved_expense_changes(self):
        """An approved expense can still be changed and split, until its journal
        entry is posted: the budget is committed and checked again."""
        self.budget_control.action_submit()
        self.budget_control.action_done()
        self.budget_period.control_budget = True
        expense = self._create_approved_expense(100)
        self.assertBudget(100.0, 0.0)
        budget_move = expense.budget_move_ids
        expense = expense.with_user(self.approver)
        expense.description = "The budget does not depend on it"
        self.assertEqual(expense.sudo().budget_move_ids, budget_move)
        expense.total_amount_currency = 150
        self.assertBudget(150.0, 0.0)
        with self.assertRaisesRegex(UserError, "Budget not sufficient"):
            expense.total_amount_currency = 401  # KPI1 = 400
        self.assertBudget(150.0, 0.0)
        # Split, part of it to another KPI: by an administrator of expenses who
        # is an accountant too, nobody else can once it is approved
        self.approver.group_ids += self.env.ref(
            "hr_expense.group_hr_expense_manager"
        ) + self.env.ref("account.group_account_invoice")
        action = self._as_user(self.approver, expense).action_split_wizard()
        wizard = self.env[action["res_model"]].with_user(self.approver)
        wizard = wizard.browse(action["res_id"])
        line1, line2 = wizard.expense_split_line_ids
        line1.total_amount_currency = 50
        line2.write({"product_id": self.product2.id, "total_amount_currency": 801})
        with self.assertRaisesRegex(UserError, "Budget not sufficient"):
            wizard.action_split_expense()  # KPI2 = 800
        line2.total_amount_currency = 100
        wizard.action_split_expense()
        expenses = self.env["hr.expense"].search(
            [("split_expense_origin_id", "=", expense.id)], order="id"
        )
        self.assertEqual(expenses.mapped("state"), ["approved", "approved"])
        self.assertEqual(
            [(move.kpi_id, move.debit) for move in expenses.budget_move_ids],
            [(self.kpi1, 50.0), (self.kpi2, 100.0)],
        )
        self.assertBudget(150.0, 0.0)

    @freeze_time("2001-02-01")
    def test_06_journal_entry_changes(self):
        """An expense is committed until a journal entry records its actual, and
        again once that entry is reversed."""
        self.budget_control.action_submit()
        self.budget_control.action_done()
        # Deleted: the expense is to approve again, or to refuse
        expense = self._create_approved_expense(30)
        expense.account_move_id.unlink()
        self.assertEqual(expense.state, "submitted")
        self.assertBudget(0.0, 0.0)
        self._approve_expenses(expense)
        self.assertBudget(30.0, 0.0)
        expense.with_user(self.approver)._do_refuse("Refused")
        self.assertEqual(expense.state, "refused")
        self.assertBudget(0.0, 0.0)
        expense.action_reset()
        self._submit_expenses(expense)
        self._approve_expenses(expense)
        self.assertBudget(30.0, 0.0)
        # Changed by the accountant: its actual replaces the whole commitment
        move = expense.account_move_id
        move.invoice_line_ids = [
            Command.update(move.invoice_line_ids.id, {"price_unit": 10}),
            Command.create(
                {
                    "name": "Line without expense",
                    "account_id": self.account_kpi2.id,
                    "price_unit": 15,
                    "analytic_distribution": {str(self.costcenter1.id): 100},
                }
            ),
        ]
        self._post_expenses(expense)
        self.assertEqual(move.budget_move_ids.mapped("debit"), [10.0, 15.0])
        self.assertBudget(0.0, 25.0)
        # Reversed: from the posting of its refund
        Reversal = self.env["account.move.reversal"].with_context(
            active_model="account.move", active_ids=move.ids
        )
        reversal = Reversal.create({"journal_id": move.journal_id.id})
        refund = self.Move.browse(reversal.reverse_moves()["res_id"])
        self.assertFalse(expense.account_move_id)
        self.assertBudget(0.0, 25.0)
        refund.with_user(self.accountant).action_post()
        self.assertBudget(30.0, 0.0)
        # Reversed by the same wizard with a new entry, not linked to the expense
        expense = self._create_approved_expense(20)
        move = self._post_expenses(expense)
        self.assertBudget(30.0, 20.0)
        reversal = Reversal.with_context(active_ids=move.ids).create(
            {"journal_id": move.journal_id.id}
        )
        new_move = self.Move.browse(reversal.modify_moves()["res_id"])
        self.assertFalse(expense.account_move_id)
        self.assertBudget(50.0, 0.0)
        new_move.invoice_date = fields.Date.today()
        new_move.with_user(self.accountant).action_post()
        self.assertBudget(30.0, 20.0)
        # Refunded in part in the next period: returned in its period
        period2 = self._create_period(self.year + 1)
        with freeze_time(f"{self.year + 1}-02-01"):
            reversal = Reversal.with_context(active_ids=new_move.ids).create(
                {"journal_id": new_move.journal_id.id}
            )
            refund = self.Move.browse(reversal.reverse_moves()["res_id"])
            refund.invoice_line_ids.price_unit = 5
            refund.with_user(self.accountant).action_post()
        self.assertEqual(
            self._get_consumptions(self.costcenter1),
            {
                (self.budget_period, self.costcenter1, "50_ex_commit"): -30.0,
                (self.budget_period, self.costcenter1, "80_actual"): -20.0,
                (period2, self.costcenter1, "80_actual"): 5.0,
            },
        )

    @freeze_time("2001-02-01")
    def test_07_journal_entry_budget_check(self):
        """The budget of a journal entry is the one of its expenses: their
        commitment is returned first."""
        self.budget_control.action_submit()
        self.budget_control.action_done()
        self.budget_period.control_budget = True
        # KPI1 = 400
        expense = self._create_approved_expense(400)
        move = expense.account_move_id
        BudgetPeriod = self.env["budget.period"]
        BudgetPeriod.check_budget_precommit(move.invoice_line_ids)
        self.assertBudget(400.0, 0.0)
        move.invoice_line_ids.price_unit = 401
        for check in (
            lambda: BudgetPeriod.check_budget_precommit(move.invoice_line_ids),
            lambda: self._post_expenses(expense),
        ):
            with self.assertRaisesRegex(UserError, "Budget not sufficient"):
                check()
            self.assertBudget(400.0, 0.0)
        # Not an actual: still committed
        move.not_affect_budget = True
        self._post_expenses(expense)
        self.assertBudget(400.0, 0.0)
        move.button_draft()
        move.write(
            {
                "not_affect_budget": False,
                "invoice_line_ids": [
                    Command.update(move.invoice_line_ids.id, {"price_unit": 400})
                ],
            }
        )
        self._post_expenses(expense)
        self.assertBudget(0.0, 400.0)

    @freeze_time("2001-02-01")
    def test_08_expense_paid_by_company(self):
        """An expense paid by the company is paid once approved, and recorded at
        its own date: its commitment is returned from its approval."""
        self.budget_control.action_submit()
        self.budget_control.action_done()
        # A manager without expense rights loses access to it once approved
        approver_group = self.env.ref("hr_expense.group_hr_expense_team_approver")
        self.approver.group_ids -= approver_group
        expense = self._create_approved_expense(
            30, payment_mode="company_account", date="2001-01-15"
        )
        self.approver.group_ids += approver_group
        self.assertEqual(expense.state, "paid")
        self.assertBudget(30.0, 0.0)
        move = self._post_expenses(expense)
        self.assertEqual(move.origin_payment_id.state, "paid")
        for _i in range(2):
            self.assertBudget(0.0, 30.0)
            self.assertEqual(
                [(str(bm.date), bm.debit, bm.credit) for bm in expense.budget_move_ids],
                [("2001-02-01", 30.0, 0.0), ("2001-02-01", 0.0, 30.0)],
            )
            self.assertEqual(str(move.budget_move_ids.date), "2001-01-15")
            expense.recompute_budget_move()
        # The payment of an expense paid by the employee is not in the budget
        expense = self._create_approved_expense(20)
        move = self._post_expenses(expense)
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=move.ids
        ).create({})._create_payments()
        self.assertEqual(expense.state, "paid")
        self.assertBudget(0.0, 50.0)

    @freeze_time("2001-02-01")
    def test_09_expense_taxes(self):
        """The commitment and the actual of an expense include its taxes by the
        settings of the company, whether its price includes them or not."""
        self.budget_control.action_submit()
        self.budget_control.action_done()
        company = self.env.company
        company.budget_include_tax_method = "all"
        actual = 0.0
        for index, (price_include, analytic, payment_mode, include_tax) in enumerate(
            product(
                ("tax_included", "tax_excluded"),
                (False, True),  # Tax lines on the analytic of the expense
                ("own_account", "company_account"),
                (False, True),
            ),
            start=1,
        ):
            tax = self.env["account.tax"].create(
                {
                    "name": f"7% {index}",
                    "amount": 7,
                    "type_tax_use": "purchase",
                    "price_include_override": price_include,
                    "analytic": analytic,
                }
            )
            company.budget_include_tax = include_tax
            amount = 107.0 if include_tax else 100.0
            with self.subTest(
                price_include=price_include,
                analytic=analytic,
                payment_mode=payment_mode,
                include_tax=include_tax,
            ):
                expense = self._create_approved_expense(
                    107,
                    payment_mode=payment_mode,
                    tax_ids=[Command.set(tax.ids)],
                )
                self.assertBudget(amount, actual)
                self._post_expenses(expense)
                actual += amount
                self.assertBudget(0.0, actual)

    @freeze_time("2001-02-01")
    def test_10_expense_foreign_currency(self):
        """The commitment and the actual of an expense are at its own rate."""
        self.budget_control.action_submit()
        self.budget_control.action_done()
        currency = self.env["res.currency"].create({"name": "TST", "symbol": "T"})
        self.env["res.currency.rate"].create(
            {"currency_id": currency.id, "name": "2001-01-01", "rate": 0.5}
        )
        for payment_mode, actual in (
            ("own_account", 0.0),
            ("company_account", 160.0),
        ):
            expense = self._create_expenses(
                [
                    {
                        "product_id": self.product1,
                        "product_qty": 1,
                        "price_unit": 50,
                        "analytic_distribution": {str(self.costcenter1.id): 100},
                    }
                ]
            )
            expense.write({"payment_mode": payment_mode, "currency_id": currency.id})
            self.assertEqual(expense.total_amount, 100.0)
            expense.total_amount = 160.0
            self._submit_expenses(expense)
            self._approve_expenses(expense)
            self.assertEqual(expense.budget_move_ids.amount_currency, 50.0)
            self.assertBudget(160.0, actual)
            self._post_expenses(expense)
            self.assertBudget(0.0, actual + 160.0)

    @freeze_time("2001-02-01")
    def test_11_bill_sent_separately(self):
        """An expense whose bill is sent separately is in the budget by its
        bill: no commitment, no actual, no analytic required."""
        self.budget_control.action_submit()
        self.budget_control.action_done()
        users = self.employee | self.approver | self.accountant
        users.group_ids += self.env.ref("budget_control.group_required_analytic")
        with self.assertRaisesRegex(UserError, "fill analytic account"):
            self._create_approved_expense(30, analytic_distribution=False)
        for payment_mode in ("own_account", "company_account"):
            for analytic_distribution in (False, {str(self.costcenter1.id): 100}):
                expense = self._create_approved_expense(
                    30,
                    analytic_distribution=analytic_distribution,
                    payment_mode=payment_mode,
                    has_existing_bill=True,
                    vendor_id=self.vendor.id,
                )
                self._post_expenses(expense)
                self.assertEqual(expense.state, "paid")
                self.assertBudget(0.0, 0.0)
        for payment_mode, actual in (("own_account", 30.0), ("company_account", 60.0)):
            expense = self._create_approved_expense(30, payment_mode=payment_mode)
            self._post_expenses(expense)
            self.assertBudget(0.0, actual)

    @freeze_time("2001-02-01")
    def test_12_expense_forward_yearly_analytics(self):
        """The commitments of expenses on a yearly analytic are carried forward
        to the next one with their draft journal entries, and back."""
        analytic = self.Analytic.create(
            {
                "name": "Yearly",
                "code": "YEARLY",
                "plan_id": self.aa_plan1.id,
                "budget_period_id": self.budget_period.id,
            }
        )
        vals = {"analytic_distribution": {str(analytic.id): 100}}
        expense = self._create_approved_expense(30, **vals)
        expense2 = self._create_approved_expense(
            40, payment_mode="company_account", **vals
        )
        expenses = expense | expense2

        def get_entry_analytics():
            lines = expenses.account_move_id.line_ids.filtered("expense_id")
            return lines.distribution_analytic_account_ids

        period2 = self._create_period(self.year + 1)
        forward = self._forward_commitments(period2)
        self.assertCountEqual(
            forward.forward_expense_ids.mapped("document_number"), list(expenses)
        )
        action = forward.action_continue_analytics()
        wizard = self.env["budget.analytic.continue"].with_context(**action["context"])
        wizard.create({}).action_confirm()
        analytic2 = analytic.next_analytic_id
        analytics = analytic | analytic2
        committed = {(self.budget_period, analytic, "50_ex_commit"): -70.0}
        carried = {(period2, analytic2, "50_ex_commit"): -70.0}
        self.assertEqual(self._get_consumptions(analytics), committed)
        self.assertEqual(get_entry_analytics(), analytic)
        forward.action_budget_commit_forward()
        self.assertEqual(self._get_consumptions(analytics), carried)
        self.assertEqual(get_entry_analytics(), analytic2)
        # Back, but the analytics changed by an accountant
        move_line = expense2.account_move_id.line_ids.filtered("expense_id")
        move_line.analytic_distribution = {str(self.costcenterX.id): 100}
        forward.action_draft()
        self.assertEqual(self._get_consumptions(analytics), committed)
        self.assertEqual(get_entry_analytics(), analytic | self.costcenterX)
        move_line.analytic_distribution = expense2.analytic_distribution
        forward.action_review_budget_commit()
        forward.action_budget_commit_forward()
        # Approved again: its new journal entry follows the forward too
        expense.action_reset()
        self.assertEqual(sum(self._get_consumptions(analytics).values()), -40.0)
        self._submit_expenses(expense)
        self._approve_expenses(expense)
        self.assertEqual(self._get_consumptions(analytics), carried)
        self.assertEqual(get_entry_analytics(), analytic2)
        # The actuals are in the period of the analytic, whatever their date
        self._post_expenses(expenses)
        actual = {(period2, analytic2, "80_actual"): -70.0}
        self.assertEqual(self._get_consumptions(analytics), actual)
        expenses.recompute_budget_move()
        self.assertEqual(self._get_consumptions(analytics), actual)
        with self.assertRaisesRegex(UserError, "Cannot reverse"):
            forward.action_draft()

    @freeze_time("2001-02-01")
    def test_13_expense_forward_date(self):
        """A commitment carried forward on the same analytic is returned from
        the forward date only. An expense approved again after that date is
        committed at its new date."""
        expense = self._create_approved_expense(30)
        expense2 = self._create_approved_expense(40, payment_mode="company_account")
        expense3 = self._create_approved_expense(50)
        period2 = self._create_period(self.year + 1)
        self._forward_commitments(period2).action_budget_commit_forward()
        self.assertEqual(
            self._get_consumptions(self.costcenter1),
            {(period2, self.costcenter1, "50_ex_commit"): -120.0},
        )
        for exp in expense, expense2:
            with self.assertRaisesRegex(UserError, "is carried forward to"):
                self._post_expenses(exp)
        date = fields.Date.to_date(f"{self.year + 1}-02-01")
        with freeze_time(date):
            expense.account_move_id.write({"invoice_date": date, "date": date})
            # The entry of a payment keeps its date
            move_line = expense2.account_move_id.line_ids.filtered("expense_id")
            move_line.date_commit = date
            self._post_expenses(expense | expense2)
            expense3.action_reset()
            self._submit_expenses(expense3)
            self._approve_expenses(expense3)
        self.assertEqual(
            self._get_consumptions(self.costcenter1),
            {
                (period2, self.costcenter1, "50_ex_commit"): -50.0,
                (period2, self.costcenter1, "80_actual"): -70.0,
            },
        )
        self.assertEqual(
            [(move.date, move.debit) for move in expense3.budget_move_ids],
            [(date, 50.0)],
        )

    @freeze_time("2001-02-01")
    def test_14_expense_several_analytics(self):
        """Each analytic of an expense is committed at its percentage, and
        returned even if its journal entry is no longer on it."""
        analytics = self.costcenter1 | self.costcenterX
        expense = self._create_approved_expense(
            100,
            analytic_distribution={
                str(self.costcenter1.id): 60,
                str(self.costcenterX.id): 40,
            },
        )
        committed = {
            (self.budget_period, self.costcenter1, "50_ex_commit"): -60.0,
            (self.budget_period, self.costcenterX, "50_ex_commit"): -40.0,
        }
        self.assertEqual(self._get_consumptions(analytics), committed)
        move = self._post_expenses(expense)
        self.assertEqual(
            self._get_consumptions(analytics),
            {
                (self.budget_period, self.costcenter1, "80_actual"): -60.0,
                (self.budget_period, self.costcenterX, "80_actual"): -40.0,
            },
        )
        move.button_draft()
        self.assertEqual(self._get_consumptions(analytics), committed)
        move.invoice_line_ids.analytic_distribution = {str(self.costcenterX.id): 100}
        self._post_expenses(expense)
        self.assertEqual(
            self._get_consumptions(analytics),
            {(self.budget_period, self.costcenterX, "80_actual"): -100.0},
        )
