# Copyright 2027 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from freezegun import freeze_time
from lxml import etree

from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from odoo.addons.budget_control.models.analytic_plan import budget_row_key
from odoo.addons.budget_control.tests.common import get_budget_common_class


@tagged("post_install", "-at_install")
@freeze_time("2001-02-01")
class TestBudgetControlExpenseSheet(get_budget_common_class()):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.budget_control = cls.create_budget_control(cls, cls.costcenter1, 2400.0)
        cls.budget_control.line_ids.write({"amount": 200})
        cls.budget_control.action_submit()
        cls.budget_control.action_done()
        cls.budget_period.write({"control_budget": True, "control_level": "analytic"})
        (cls.product1 + cls.product2).write(
            {"can_be_expensed": True, "supplier_taxes_id": False}
        )
        cls.approver = new_test_user(
            cls.env,
            login="test_sheet_approver",
            groups="base.group_user,hr_expense.group_hr_expense_team_approver",
        )
        cls.accountant = new_test_user(
            cls.env,
            login="test_sheet_accountant",
            groups="base.group_user,account.group_account_user",
        )
        cls.budget_manager = new_test_user(
            cls.env,
            login="test_sheet_budget_manager",
            groups="base.group_user,hr_expense.group_hr_expense_user,"
            "budget_control.group_budget_control_manager",
        )
        cls.expense_employee = cls.env["hr.employee"].create(
            {
                "name": "Expense Employee",
                "user_id": cls.employee.id,
                "work_contact_id": cls.employee.partner_id.id,
                "expense_manager_id": cls.approver.id,
            }
        )

    def _as_user(self, user, records):
        """Records of a new request of ``user``: nothing is in cache"""
        self.env.invalidate_all()
        return records.with_user(user)

    def _create_expenses(self, *amounts, distribution=None):
        distribution = distribution or {str(self.costcenter1.id): 100}
        return self.env["hr.expense"].create(
            [
                {
                    "name": f"Expense {amount}",
                    "employee_id": self.expense_employee.id,
                    "product_id": self.product1.id,
                    "total_amount_currency": amount,
                    "analytic_distribution": distribution,
                }
                for amount in amounts
            ]
        )

    def _create_report(self, *amounts, **kwargs):
        """Report "Trip", from the button Create Report of the expenses"""
        expenses = self._create_expenses(*amounts, **kwargs)
        sheet = self._as_user(self.employee, expenses)._create_sheets_from_expense()
        sheet.name = "Trip"
        return sheet.with_env(self.env)

    def _approve_report(self, sheet):
        self._as_user(self.employee, sheet).action_submit()
        self._as_user(self.approver, sheet).action_approve()

    def assertBudget(self, commit, actual):
        """Amounts of the expenses and journal entries on costcenter1"""
        self.env.invalidate_all()
        self.assertAlmostEqual(self.budget_control.amount_expense, commit)
        self.assertAlmostEqual(self.budget_control.amount_actual, actual)

    def assertBudgetMoves(self, sheet, moves):
        """The report shows these ``[(expense, debit, credit)]``"""
        self.assertCountEqual(
            [
                (move.expense_id.name, move.debit, move.credit)
                for move in self._as_user(self.employee, sheet).budget_move_ids
            ],
            moves,
        )

    def test_01_report_to_journal_posting(self):
        """The report shows the commitment of all its expenses, from its
        approval to its journal entry, and back"""
        # The expenses are checked together: each one is within the budget
        sheet = self._create_report(1500, 1000)
        with self.assertRaisesRegex(UserError, "Budget not sufficient"):
            self._as_user(self.employee, sheet).action_submit()
        expense = sheet.expense_line_ids.filtered(lambda e: e.total_amount == 1000)
        expense.write({"name": "Expense 500", "total_amount_currency": 500})
        self._as_user(self.employee, sheet).action_submit()
        self.assertBudgetMoves(sheet, [])
        self._as_user(self.approver, sheet).action_approve()
        committed = [("Expense 1500", 1500.0, 0.0), ("Expense 500", 500.0, 0.0)]
        self.assertBudgetMoves(sheet, committed)
        self.assertBudget(2000.0, 0.0)
        self.assertEqual(set(sheet.budget_move_ids.mapped("reference")), {"Trip"})

        # Post the journal entry
        self._as_user(self.accountant, sheet).action_post()
        self.assertEqual(sheet.state, "posted")
        returned = [("Expense 1500", 0.0, 1500.0), ("Expense 500", 0.0, 500.0)]
        self.assertBudgetMoves(sheet, committed + returned)
        self.assertBudget(0.0, 2000.0)
        move = sheet.account_move_ids
        self.assertEqual(set(move.budget_move_ids.mapped("source_document")), {"Trip"})

        # And back
        move.button_draft()
        self.assertBudgetMoves(sheet, committed)
        self.assertBudget(2000.0, 0.0)
        sheet.action_reset()
        self.assertBudgetMoves(sheet, [])
        self.assertBudget(0.0, 0.0)

    def test_02_recompute_and_close_budget_move(self):
        """The buttons of the report apply to all its expenses, and only them"""
        alone = self._create_expenses(50)
        alone.action_submit()
        alone.action_approve()
        self.assertEqual(alone.budget_move_ids.reference, alone.display_name)
        self.assertFalse(alone.budget_move_ids.sheet_id)
        sheet = self._create_report(300, 200)
        self._approve_report(sheet)
        committed = [("Expense 300", 300.0, 0.0), ("Expense 200", 200.0, 0.0)]
        sheet.budget_move_ids.sudo().unlink()
        self._as_user(self.budget_manager, sheet).recompute_budget_move()
        self.assertBudgetMoves(sheet, committed)
        self.assertBudget(550.0, 0.0)
        self._as_user(self.budget_manager, sheet).close_budget_move()
        returned = [("Expense 300", 0.0, 300.0), ("Expense 200", 0.0, 200.0)]
        self.assertBudgetMoves(sheet, committed + returned)
        self.assertBudget(50.0, 0.0)

    def test_03_report_deleted(self):
        """An approved report can be deleted: its expenses stay approved, so
        they stay committed"""
        sheet = self._create_report(300, 200)
        self._approve_report(sheet)
        expenses = sheet.expense_line_ids
        sheet.unlink()
        self.assertEqual(expenses.mapped("state"), ["approved", "approved"])
        self.assertBudget(500.0, 0.0)
        self.assertEqual(len(expenses.budget_move_ids), 2)
        self.assertFalse(expenses.budget_move_ids.sheet_id)

    def test_04_report_forward(self):
        """A commitment forward shows the report, and carries its expenses,
        even if the report is deleted meanwhile"""
        analytic = self.Analytic.create(
            {
                "name": "Yearly",
                "plan_id": self.aa_plan1.id,
                "budget_period_id": self.budget_period.id,
            }
        )
        self.budget_period.control_budget = False
        sheet = self._create_report(30, 40, distribution={str(analytic.id): 100})
        self._approve_report(sheet)
        expenses = sheet.expense_line_ids
        period2 = self.env["budget.period"].create(
            {
                "name": "Next Budget",
                "template_id": self.template.id,
                "bm_date_from": f"{self.year + 1}-01-01",
                "bm_date_to": f"{self.year + 1}-12-31",
                "plan_date_range_type_id": self.date_range_type.id,
            }
        )
        forward = self.CommitForward.create(
            {"name": "Forward", "to_budget_period_id": period2.id}
        )
        forward.action_review_budget_commit()
        lines = forward.forward_expense_ids
        self.assertEqual(lines.mapped("document_number"), [sheet, sheet])
        self.assertEqual(lines.mapped("document_name"), ["Trip", "Trip"])
        action = forward.action_continue_analytics()
        wizard = self.env["budget.analytic.continue"].with_context(**action["context"])
        wizard.create({}).action_confirm()
        analytic2 = analytic.next_analytic_id

        def get_commitments():
            self.env.invalidate_all()
            moves = expenses.budget_move_ids
            return [
                sum(
                    move.debit - move.credit
                    for move in moves.filtered(
                        lambda m, analytic=analytic: m.analytic_account_id == analytic
                    )
                )
                for analytic in (analytic, analytic2)
            ]

        self.assertEqual(get_commitments(), [70.0, 0.0])
        forward.action_budget_commit_forward()
        self.assertEqual(get_commitments(), [0.0, 70.0])
        forward.action_draft()
        self.assertEqual(get_commitments(), [70.0, 0.0])
        forward.action_review_budget_commit()
        sheet.unlink()
        forward.action_budget_commit_forward()
        self.assertEqual(get_commitments(), [0.0, 70.0])

    def test_05_report_view(self):
        """The tab shows the other accounts of the analytic rows, e.g. a fund"""
        fund_plan = self.AnalyticPlan.create({"name": "Fund", "control_budget": False})
        fund = self.Analytic.create({"name": "Fund A", "plan_id": fund_plan.id})
        fname = fund_plan._budget_column_name()
        sheet = self._create_report(
            300, distribution={budget_row_key([self.costcenter1.id, fund.id]): 100}
        )
        self._approve_report(sheet)
        self.assertEqual(sheet.budget_move_ids[fname], fund)
        arch = etree.fromstring(
            sheet.with_user(self.budget_user).get_view(view_type="form")["arch"]
        )
        budget_list = "//page[@name='budget_commit']/field[@name='budget_move_ids']"
        self.assertTrue(arch.xpath(f"{budget_list}/list/field[@name='{fname}']"))
        self.assertTrue(
            arch.xpath(
                "//field[@name='expense_line_ids']/list"
                "/field[@name='json_budget_popover']"
            )
        )
