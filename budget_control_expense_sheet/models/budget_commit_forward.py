# Copyright 2027 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class BudgetCommitForward(models.Model):
    _inherit = "budget.commit.forward"

    def _get_document_number(self, doc):
        if doc._name == "hr.expense" and doc.sheet_id:
            return f"{doc.sheet_id._name},{doc.sheet_id.id}"
        return super()._get_document_number(doc)

    def _get_forward_documents(self):
        """The expenses, not their reports: since the review, a report may have
        been deleted, or an expense taken out of it."""
        documents = {
            doc
            for doc in super()._get_forward_documents()
            if doc._name != "hr.expense.sheet"
        }
        return list(documents.union(self.forward_expense_ids.mapped("document_id")))


class BudgetCommitForwardLine(models.Model):
    _inherit = "budget.commit.forward.line"

    document_number = fields.Reference(
        selection_add=[("hr.expense.sheet", "Expense Report")],
        ondelete={"hr.expense.sheet": "cascade"},
    )
