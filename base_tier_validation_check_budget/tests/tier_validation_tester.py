# Copyright 2025 Ecosoft (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class TierValidationTester(models.Model):
    """Document under validation whose budget lines are those of a vendor bill"""

    _inherit = "tier.validation.tester"
    _docline_rel = "docline_ids"
    _docline_type = "account"

    move_id = fields.Many2one(comodel_name="account.move")
    docline_ids = fields.One2many(related="move_id.invoice_line_ids")
