# Copyright 2026 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": "Base Budget",
    "summary": "Budget periods and budget figures shared by budget applications",
    "version": "20.0.1.1.0",
    "category": "Accounting",
    "license": "AGPL-3",
    "author": "Ecosoft, Odoo Community Association (OCA)",
    "website": "https://github.com/ecosoft-odoo/budgeting",
    "depends": ["mail"],
    "data": [
        "security/ir.access.csv",
        "views/budget_period_view.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "base_budget/static/src/components/**/*",
        ],
        "web.assets_unit_tests": [
            "base_budget/static/tests/**/*",
        ],
    },
    "installable": True,
    "maintainers": ["Saran440"],
    "development_status": "Alpha",
}
