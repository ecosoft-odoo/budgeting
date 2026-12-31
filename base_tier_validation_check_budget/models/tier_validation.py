# Copyright 2023 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from contextlib import closing

from odoo import api, fields, models
from odoo.fields import Domain


class TierValidation(models.AbstractModel):
    _inherit = "tier.validation"

    check_budget = fields.Boolean(compute="_compute_check_budget")

    @api.depends_context("uid")
    @api.depends(
        "review_ids.check_budget", "review_ids.reviewer_ids", "review_ids.status"
    )
    def _compute_check_budget(self):
        for rec in self:
            check_budget = rec.review_ids.filtered(
                lambda r: (
                    r.status in ("waiting", "pending")
                    and (self.env.user in r.reviewer_ids)
                )
            ).mapped("check_budget")
            rec.check_budget = True in check_budget

    def _get_tier_budget_doclines(self):
        """Lines whose budget is checked. To override in models whose documents are
        not all checked when they are confirmed."""
        return self[self._docline_rel]

    def _check_tier_budget(self):
        """Raise if the budget is not sufficient to confirm the document now"""
        self.ensure_one()
        lines = getattr(self, "_docline_rel", None)
        line_type = getattr(self, "_docline_type", None)
        if not lines or not line_type:
            return
        doclines = self.sudo()._get_tier_budget_doclines()
        # Special case advance clearing
        if getattr(self, "advance", False):
            line_type = "advance"
        # Always rolled back: nothing done for the check may stay, e.g. the purchase
        # commitment that a vendor bill returns
        with closing(self.env.cr.savepoint()):
            self.env["budget.period"].check_budget_precommit(
                doclines, doc_type=line_type
            )

    def request_validation(self):
        """Check budget on request, for the requester to know before the reviewers
        that it is not sufficient. Checked before super(), that notifies the
        reviewers: what is sent at once, e.g. browser pushes, is not rolled back."""
        for rec in self.filtered("need_validation"):
            definitions = self.env["tier.definition"].search(
                Domain("model", "=", self._name)
                & Domain("company_id", "in", [False] + rec._get_company().ids)
                & Domain("check_budget", "=", True)
            )
            if any(rec.evaluate_tier(definition) for definition in definitions):
                rec._check_tier_budget()
        return super().request_validation()

    def validate_tier(self):
        """Check budget before validate tier: it may be consumed since the request"""
        self.ensure_one()
        if self.check_budget:
            self._check_tier_budget()
        return super().validate_tier()
