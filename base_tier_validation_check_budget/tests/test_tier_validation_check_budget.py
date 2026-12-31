# Copyright 2020 Ecosoft (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from unittest.mock import patch

from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.orm.model_classes import add_to_registry
from odoo.tests import tagged

from odoo.addons.base_tier_validation.tests.common import CommonTierValidation
from odoo.addons.budget_control.tests.common import get_budget_common_class


@tagged("post_install", "-at_install")
@freeze_time("2001-02-01")
class TestTierValidationCheckBudget(CommonTierValidation, get_budget_common_class()):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from .tier_validation_tester import TierValidationTester

        add_to_registry(cls.registry, TierValidationTester)
        model_names = ["tier.validation.tester"]
        cls.registry._setup_models__(cls.env.cr, model_names)
        cls.registry.init_models(cls.env.cr, model_names, {"models_to_check": True})

        # Budget of KPI1 = 100 x 4 quarters
        cls.budget_control = cls.create_budget_control(cls, cls.costcenter1, 400.0)
        cls.budget_control.line_ids.filtered(
            lambda line: line.kpi_id == cls.kpi1
        ).write({"amount": 100})
        cls.budget_control.action_submit()
        cls.budget_control.action_done()
        cls.budget_period.control_budget = True

    def setUp(self):
        super().setUp()
        self.tier_definition.check_budget = True

    def _create_bill(self, amount):
        return self._create_simple_bill(
            {str(self.costcenter1.id): 100}, self.account_kpi1, amount
        )

    def test_01_request_validation_check_budget_no_budget(self):
        """A document without budget lines is validated as usual"""
        self.assertFalse(self.test_record.review_ids)
        reviews = self.test_record.with_user(self.test_user_2).request_validation()
        self.assertTrue(reviews)
        record = self.test_record.with_user(self.test_user_1)
        self.assertTrue(record.check_budget)
        self.assertFalse(self.test_record.with_user(self.test_user_2).check_budget)
        record.validate_tier()
        self.assertEqual(record.validation_status, "validated")

    def test_02_check_budget_request_and_validate(self):
        """The budget is checked on request, and again on validation"""
        bill = self._create_bill(401.0)
        self.test_record.move_id = bill
        records = self.test_record | self.test_model.create({"test_field": 1.0})
        with (
            patch.object(type(records), "_notify_review_requested") as notify,
            self.assertRaisesRegex(UserError, "Budget not sufficient"),
        ):
            records.with_user(self.test_user_2).request_validation()
        self.assertFalse(records.review_ids)
        # Checked first: a notification already sent cannot be taken back
        notify.assert_not_called()

        bill.invoice_line_ids.price_unit = 400.0
        records.with_user(self.test_user_2).request_validation()
        self.assertEqual(records.mapped("validation_status"), ["pending", "pending"])
        # The check leaves no commitment on the document
        self.assertFalse(bill.budget_move_ids)
        self.assertFalse(bill.invoice_line_ids.date_commit)

        # The budget is consumed by another document since the request
        other_bill = self._create_bill(1.0)
        other_bill.action_post()
        record = self.test_record.with_user(self.test_user_1)
        with self.assertRaisesRegex(UserError, "Budget not sufficient"):
            record.validate_tier()
        self.assertEqual(record.validation_status, "pending")

        other_bill.button_draft()
        record.validate_tier()
        self.assertEqual(record.validation_status, "validated")
        self.assertFalse(bill.budget_move_ids)
        self.assertFalse(bill.invoice_line_ids.date_commit)

    def test_03_no_check_budget(self):
        """Not checked: definitions without Check Budget or for other documents,
        lines Not Affect Budget"""
        self.tier_definition.copy({"definition_domain": "[('test_field', '>', 100.0)]"})
        self.tier_definition.check_budget = False
        bill = self._create_bill(401.0)
        self.test_record.move_id = bill
        self.test_record.with_user(self.test_user_2).request_validation()
        record = self.test_record.with_user(self.test_user_1)
        record.validate_tier()
        self.assertEqual(record.validation_status, "validated")

        self.tier_definition.check_budget = True
        bill.not_affect_budget = True
        self.test_record.review_ids.unlink()
        self.test_record.with_user(self.test_user_2).request_validation()
        record.validate_tier()
        self.assertEqual(record.validation_status, "validated")

    def test_04_account_move_as_on_posting(self):
        """Once the budget is overspent, bills are blocked but vendor refunds, that
        return the budget, are not"""
        self.budget_period.control_budget = False
        overspent_bill = self._create_bill(500.0)
        overspent_bill.action_post()
        self.budget_period.control_budget = True

        bill = self._create_bill(50.0)
        self.assertEqual(bill._get_tier_budget_doclines(), bill.invoice_line_ids)
        with self.assertRaisesRegex(UserError, "Budget not sufficient"):
            bill.action_post()

        refund = overspent_bill._reverse_moves()
        refund.invoice_date = refund.date
        refund.invoice_line_ids.price_unit = 50.0
        self.assertEqual(refund.move_type, "in_refund")
        self.assertFalse(refund._get_tier_budget_doclines())
        refund.action_post()
        self.assertEqual(refund.state, "posted")
