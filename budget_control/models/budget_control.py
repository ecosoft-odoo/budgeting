# Copyright 2020 Ecosoft Co., Ltd. (http://ecosoft.co.th)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, format_amount


class BudgetControl(models.Model):
    _name = "budget.control"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Budget Control"
    _order = "analytic_account_id"

    name = fields.Char(
        compute="_compute_name",
        store=True,
        readonly=False,
        precompute=True,
        required=True,
        tracking=True,
    )
    assignee_ids = fields.Many2many(
        comodel_name="res.users",
        relation="budget_control_assignee_rel",
        column1="budget_control_id",
        column2="user_id",
        string="Assigned To",
        domain=lambda self: [
            (
                "group_ids",
                "in",
                [self.env.ref("budget_control.group_budget_control_user").id],
            )
        ],
        default=lambda self: self._default_assignee_ids(),
        tracking=True,
        copy=False,
    )
    budget_period_id = fields.Many2one(
        comodel_name="budget.period",
        help="Budget Period that inline with date from/to",
        ondelete="restrict",
    )
    budget_scope = fields.Selection(
        related="budget_period_id.budget_scope",
    )
    date_from = fields.Date(related="budget_period_id.bm_date_from")
    date_to = fields.Date(related="budget_period_id.bm_date_to")
    active = fields.Boolean(default=True)
    analytic_account_id = fields.Many2one(
        comodel_name="account.analytic.account",
        required=True,
        tracking=True,
        ondelete="restrict",
    )
    analytic_plan = fields.Many2one(
        comodel_name="account.analytic.plan",
        related="analytic_account_id.plan_id",
        store=True,
    )
    line_ids = fields.One2many(
        comodel_name="budget.control.line",
        inverse_name="budget_control_id",
        string="Budget Lines",
        copy=True,
        context={"active_test": False},
    )
    plan_date_range_type_id = fields.Many2one(
        comodel_name="date.range.type",
        string="Plan Date Range",
        compute="_compute_plan_date_range_type_id",
        store=True,
        readonly=False,
        precompute=True,
        required=True,
    )
    company_ids = fields.Many2many(
        comodel_name="res.company",
        relation="budget_control_company_rel",
        column1="budget_control_id",
        column2="company_id",
        string="Allowed Companies",
        compute="_compute_company_ids",
        store=True,
        readonly=False,
        tracking=True,
        help="Companies, with their branches, that may consume this budget: "
        "the company of the analytic account, or for an analytic account "
        "without company, the companies sharing it (empty: all companies).",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        default=lambda self: self.env.company.currency_id,
        required=True,
        tracking=True,
    )
    allocated_amount = fields.Monetary(
        string="Allocated",
        help="Initial total amount for plan",
        tracking=True,
    )
    released_amount = fields.Monetary(
        string="Released",
        compute="_compute_allocated_released_amount",
        store=True,
        tracking=True,
        help="Total amount for transfer current",
    )
    diff_amount = fields.Monetary(
        string="To Plan",
        compute="_compute_diff_amount",
        help="What the plan tables do not plan yet: Released - Budget, and "
        "Balance Carried In - its plan.",
    )
    carried_line_ids = fields.One2many(
        comodel_name="budget.control.line",
        inverse_name="budget_control_id",
        string="Carried Plan",
        help="The plan table of the balance carried in, by KPI and date range.",
    )
    amount_carried_in = fields.Monetary(
        string="Balance Carried In",
        compute="_compute_amount_carried_in",
        help="Balance carried in to the analytic in the period by done balance "
        "forwards: the plan table of the balance carried in plans it, by KPI "
        "and date range, before it is available.",
    )
    amount_carried_planned = fields.Monetary(
        string="Carried Planned",
        compute="_compute_amount_carried_in",
        help="Sum of the plan table of the balance carried in.",
    )
    amount_budget = fields.Monetary(
        string="Budget",
        compute="_compute_budget_info",
        help="Sum of amount plan: the new budget of the period.",
    )
    amount_forward_in = fields.Monetary(
        string="Forward In",
        compute="_compute_budget_info",
        help="Budget carried in from another period, on top of the budget of "
        "the period: the balance of done balance forwards and the commitments "
        "of done commitment forwards.",
    )
    amount_forward_unplanned = fields.Monetary(
        string="Not Planned",
        compute="_compute_budget_info",
        help="Balance carried in that the plan table of the balance carried in "
        "does not plan yet: it is not available until planned.",
    )
    amount_net_budget = fields.Monetary(
        string="Net Budget",
        compute="_compute_budget_info",
        help="Net Budget = Budget + Forward In - Not Planned - Forward Out.",
    )
    amount_forward_out = fields.Monetary(
        string="Forward Out",
        compute="_compute_budget_info",
        help="Budget carried to another period, shown as a positive amount.",
    )
    amount_actual = fields.Monetary(
        string="Actual",
        compute="_compute_budget_info",
        help="Sum of actual amount",
    )
    amount_commit = fields.Monetary(
        string="Commit",
        compute="_compute_budget_info",
        help="Total Commit = Sum of PR / PO / EX / AV commit (extension module)",
    )
    amount_consumed = fields.Monetary(
        string="Consumed",
        compute="_compute_budget_info",
        help="Consumed = Total Commitments + Actual",
    )
    amount_balance = fields.Monetary(
        string="Available",
        compute="_compute_budget_info",
        help="Available Balance = Net Budget - Consumed.",
    )
    template_id = fields.Many2one(
        comodel_name="budget.template",
        related="budget_period_id.template_id",
        readonly=True,
    )
    use_all_kpis = fields.Boolean(
        string="Use All KPIs",
    )
    template_line_ids = fields.Many2many(
        string="KPIs",  # Template line = 1 KPI, name for users
        comodel_name="budget.template.line",
        relation="budget_template_line_budget_contol_rel",
        column1="budget_control_id",
        column2="template_line_id",
        compute="_compute_template_line_ids",
        store=True,
    )
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("submit", "Submitted"),
            ("done", "Controlled"),
            ("cancel", "Cancelled"),
        ],
        string="Status",
        readonly=True,
        copy=False,
        index=True,
        default="draft",
        tracking=True,
    )
    transfer_item_ids = fields.Many2many(
        comodel_name="budget.transfer.item",
        string="Transfers",
        compute="_compute_transfer_item_ids",
    )
    transferred_amount = fields.Monetary(
        compute="_compute_transferred_amount",
    )

    @api.model
    def _default_assignee_ids(self):
        """A Budget User manages the sheets they create."""
        user = self.env.user
        if user.has_group(
            "budget_control.group_budget_control_user"
        ) and not user.has_group("budget_control.group_budget_control_manager"):
            return user
        return user.browse()

    @api.depends("budget_period_id", "analytic_account_id")
    def _compute_name(self):
        for rec in self.filtered(
            lambda r: r.budget_period_id and r.analytic_account_id
        ):
            rec.name = f"{rec.budget_period_id.name} :: {rec.analytic_account_id.name}"

    @api.depends("budget_period_id")
    def _compute_plan_date_range_type_id(self):
        for rec in self.filtered("budget_period_id.plan_date_range_type_id"):
            rec.plan_date_range_type_id = rec.budget_period_id.plan_date_range_type_id

    @api.constrains("active", "state", "analytic_account_id", "budget_period_id")
    def _check_budget_control_unique(self):
        """Not allow multiple active budget control on same period"""
        analytic_ids = self.mapped("analytic_account_id").ids
        period_ids = self.mapped("budget_period_id").ids
        if not analytic_ids or not period_ids:
            return  # Nothing to check if no data

        query = """
            SELECT analytic_account_id, budget_period_id, COUNT(*)
            FROM budget_control
            WHERE active = TRUE AND state != 'cancel'
                AND analytic_account_id IN %s
                AND budget_period_id IN %s
            GROUP BY analytic_account_id, budget_period_id
            HAVING COUNT(*) > 1
        """
        params = (tuple(analytic_ids), tuple(period_ids))

        self.env.cr.execute(query, params)
        res = self.env.cr.dictfetchall()
        if not res:
            return  # No duplicates found

        analytic_ids = [x["analytic_account_id"] for x in res]
        analytics = self.env["account.analytic.account"].browse(analytic_ids)
        raise UserError(
            self.env._(
                "Multiple budget control on the same period for: %(analytics)s",
                analytics=", ".join(analytics.mapped("name")),
            )
        )

    @api.constrains("analytic_account_id")
    def _check_analytic_control_budget(self):
        self.analytic_account_id._check_control_budget_plan()

    @api.depends("analytic_account_id")
    def _compute_company_ids(self):
        for rec in self:
            rec.company_ids = rec.analytic_account_id.company_id or rec.company_ids

    @api.constrains("analytic_account_id", "company_ids")
    def _check_companies_vs_analytic(self):
        """A company analytic only serves its company and branches."""
        for rec in self:
            company = rec.analytic_account_id.company_id
            if company and any(
                company not in allowed.parent_ids for allowed in rec.company_ids
            ):
                raise ValidationError(
                    self.env._(
                        "The allowed companies of %(budget)s must be %(company)s "
                        "or its branches, as its analytic account belongs to it.",
                        budget=rec.display_name,
                        company=company.display_name,
                    )
                )

    def _is_company_allowed(self, company):
        """Whether ``company`` may consume this budget."""
        self.ensure_one()
        return not self.company_ids or bool(company.parent_ids & self.company_ids)

    @api.constrains("currency_id", "company_ids")
    def _check_currency_vs_companies(self):
        """All companies sharing this budget must use the same currency."""
        for rec in self:
            if not rec.currency_id or not rec.company_ids:
                continue
            bad = rec.company_ids.filtered(
                lambda c, rec=rec: c.currency_id != rec.currency_id
            )
            if bad:
                names = ", ".join(bad.mapped("name"))
                raise ValidationError(
                    self.env._(
                        "Companies %(names)s use a different currency than "
                        "this budget control (%(currency)s). All companies "
                        "sharing a budget must use the same currency.",
                        names=names,
                        currency=rec.currency_id.name,
                    )
                )

    @api.constrains("analytic_account_id", "budget_period_id", "active", "state")
    def _check_budget_scope_matches_analytic(self):
        for control in self.filtered(lambda rec: rec.active and rec.state != "cancel"):
            analytic = control.analytic_account_id
            if control.budget_scope == "lifetime":
                if (
                    analytic.budget_control_scope != "lifetime"
                    or analytic.budget_period_id != control.budget_period_id
                ):
                    raise ValidationError(
                        self.env._(
                            "Lifetime Budget Control %(control)s must use "
                            "the dedicated period of analytic %(analytic)s.",
                            control=control.display_name,
                            analytic=analytic.display_name,
                        )
                    )
            elif analytic.budget_control_scope == "lifetime":
                raise ValidationError(
                    self.env._(
                        "Lifetime analytic %(analytic)s cannot use Fiscal "
                        "Period Budget Control %(control)s.",
                        analytic=analytic.display_name,
                        control=control.display_name,
                    )
                )

    @api.constrains("line_ids")
    def _check_budget_control_over_consumed(self):
        if self.env.context.get("edit_amount", False):
            return
        BudgetPeriod = self.env["budget.period"]
        MonitorReport = self.env["budget.monitor.report"]
        query = BudgetPeriod._budget_info_query()
        self.env.flush_all()
        for rec in self.filtered(
            lambda control: control.budget_period_id.control_level == "analytic_kpi"
        ):
            # One query per sheet, split by KPI (lines without KPI included)
            control = rec.with_context(
                filter_kpi_ids=list({line.kpi_id.id for line in rec.line_ids})
            )
            dataset_by_kpi = defaultdict(list)
            for data in MonitorReport.with_context(
                **control._get_context_monitoring()
            )._read_group_dataset(
                control._get_domain_dataset_all(),
                query["fields"] + ["kpi_id"],
                query["groupby"] + ["kpi_id"],
            ):
                dataset_by_kpi[data["kpi_id"] and data["kpi_id"][0]].append(data)
            for line in rec.line_ids:
                budget_info = BudgetPeriod.get_budget_info_from_dataset(
                    query, dataset_by_kpi[line.kpi_id.id]
                )
                if budget_info["amount_balance"] < 0:
                    raise UserError(
                        self.env._(
                            "Total amount in KPI %(kpi)s will result in %(balance)s",
                            kpi=line.kpi_id.name,
                            balance=f"{budget_info['amount_balance']:,.2f}",
                        )
                    )

    @api.depends("use_all_kpis")
    def _compute_template_line_ids(self):
        for rec in self:
            rec.template_line_ids = False
            if rec.use_all_kpis:
                rec.template_line_ids = rec.template_id.line_ids

    def action_confirm_state(self):
        return {
            "name": self.env._("Confirmation"),
            "type": "ir.actions.act_window",
            "res_model": "budget.state.confirmation",
            "view_mode": "form",
            "target": "new",
            "context": self.env.context,
        }

    @api.depends("allocated_amount")
    def _compute_allocated_released_amount(self):
        for rec in self:
            rec.released_amount = rec.allocated_amount + rec.transferred_amount

    @api.depends(
        "released_amount",
        "amount_budget",
        "amount_carried_in",
        "line_ids.amount_carried",
    )
    def _compute_diff_amount(self):
        for rec in self:
            rec.diff_amount = (
                rec.released_amount
                - rec.amount_budget
                + rec.amount_carried_in
                - rec.amount_carried_planned
            )

    @api.depends("analytic_account_id", "budget_period_id", "line_ids.amount_carried")
    def _compute_amount_carried_in(self):
        carried = self.env["budget.balance.forward.line"]._get_forward_balance_map(
            self.mapped("budget_period_id").ids,
            self.mapped("analytic_account_id").ids,
        )
        for rec in self:
            rec.amount_carried_in = carried[
                (rec.budget_period_id.id, rec.analytic_account_id.id)
            ]
            rec.amount_carried_planned = sum(rec.line_ids.mapped("amount_carried"))

    def _filter_by_budget_control(self, val):
        return (
            val["analytic_account_id"][0] == self.analytic_account_id.id
            and val["budget_period_id"][0] == self.budget_period_id.id
        )

    def _get_domain_dataset_all(self):
        """Retrieve budgeting data for a list of budget_control"""
        analytic_ids = self.mapped("analytic_account_id").ids
        budget_period_ids = self.mapped("budget_period_id").ids
        domain = [
            ("analytic_account_id", "in", analytic_ids),
            ("budget_period_id", "in", budget_period_ids),
        ]
        # Optional filters by context
        if self.env.context.get("filter_kpi_ids"):
            domain.append(("kpi_id", "in", self.env.context.get("filter_kpi_ids")))
        return domain

    def _get_context_monitoring(self):
        """Support for add context in monitoring"""
        return self.env.context.copy()

    def _get_query_dataset_all(self):
        # Refresh data up to date
        self.env.flush_all()

        BudgetPeriod = self.env["budget.period"]
        MonitorReport = self.env["budget.monitor.report"]
        ctx = self._get_context_monitoring()
        query = BudgetPeriod._budget_info_query()
        domain = self._get_domain_dataset_all()
        dataset_all = MonitorReport.with_context(**ctx)._read_group_dataset(
            domain, query["fields"], query["groupby"]
        )
        return query, dataset_all

    @api.depends(
        "line_ids.amount",
        "line_ids.amount_carried",
        "line_ids.analytic_account_id",
        "analytic_account_id",
        "budget_period_id",
    )
    def _compute_budget_info(self):
        BudgetPeriod = self.env["budget.period"]
        query, dataset_all = self._get_query_dataset_all()
        dataset_map = defaultdict(list)
        for data in dataset_all:
            key = (data["budget_period_id"][0], data["analytic_account_id"][0])
            dataset_map[key].append(data)
        for rec in self:
            # Get data from dataset
            key = (rec.budget_period_id.id, rec.analytic_account_id.id)
            dataset = [
                data for data in dataset_map[key] if rec._filter_by_budget_control(data)
            ]
            rec.update(BudgetPeriod.get_budget_info_from_dataset(query, dataset))

    def _check_budget_amount(self):
        for rec in self:
            # Check plan vs released
            if (
                float_compare(
                    rec.amount_budget,
                    rec.released_amount,
                    precision_rounding=rec.currency_id.rounding,
                )
                != 0
            ):
                raise UserError(
                    self.env._(
                        "Planning amount should equal to the "
                        "released amount %(amount)s %(symbol)s",
                        amount=f"{rec.released_amount:,.2f}",
                        symbol=rec.currency_id.symbol,
                    )
                )
            # The balance carried in is planned too
            if rec.currency_id.compare_amounts(
                rec.amount_carried_planned, rec.amount_carried_in
            ):
                raise UserError(
                    self.env._(
                        "%(control)s plans %(planned)s of the balance carried in: "
                        "plan all its %(amount)s in the plan table of the balance "
                        "carried in.",
                        control=rec.display_name,
                        planned=format_amount(
                            self.env, rec.amount_carried_planned, rec.currency_id
                        ),
                        amount=format_amount(
                            self.env, rec.amount_carried_in, rec.currency_id
                        ),
                    )
                )

    def write(self, vals):
        if "analytic_account_id" in vals or "budget_period_id" in vals:
            self._check_plan_table_unchanged(vals)
        return super().write(vals)

    def _check_plan_table_unchanged(self, vals):
        """The plan table holds the analytic and dates of its sheet."""
        for rec in self.filtered("line_ids"):
            if vals.get("analytic_account_id", rec.analytic_account_id.id) != (
                rec.analytic_account_id.id
            ) or vals.get("budget_period_id", rec.budget_period_id.id) != (
                rec.budget_period_id.id
            ):
                raise UserError(
                    self.env._(
                        "Budget Control %(control)s has a plan table: its analytic "
                        "account and budget period cannot change. Create another "
                        "sheet instead.",
                        control=rec.display_name,
                    )
                )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_not_draft(self):
        if any(rec.state not in ("draft", "cancel") for rec in self):
            raise UserError(
                self.env._(
                    "Only draft or cancelled budget control sheets can be deleted."
                )
            )

    def action_draft(self):
        return self.write({"state": "draft"})

    def action_submit(self):
        self._check_budget_amount()
        return self.write({"state": "submit"})

    def action_done(self):
        self._check_budget_amount()
        return self.write({"state": "done"})

    def action_cancel(self):
        return self.write({"state": "cancel"})

    def _domain_template_line(self):
        return [("id", "in", self.template_line_ids.ids)]

    def _get_dict_budget_lines(self, date_range, template_line):
        date_from = date_range.date_start
        date_to = date_range.date_end
        if self.budget_scope == "lifetime":
            date_from = max(date_from, self.date_from)
            date_to = min(date_to, self.date_to)
        return {
            "template_line_id": template_line.id,
            "date_range_id": date_range.id,
            "date_from": date_from,
            "date_to": date_to,
            "analytic_account_id": self.analytic_account_id.id,
            "budget_control_id": self.id,
        }

    def _get_budget_lines(self, date_range, template_line):
        self.ensure_one()
        dict_value = self._get_dict_budget_lines(date_range, template_line)
        if self.env.context.get("keep_item_amount", False):
            # convert dict to list
            domain_item = [(k, "=", v) for k, v in dict_value.items()]
            line_amount = self.line_ids.search_read(
                domain=domain_item, fields=["amount", "amount_carried"], limit=1
            )
            if line_amount:
                dict_value["amount"] = line_amount[0].get("amount", 0.0)
                dict_value["amount_carried"] = line_amount[0].get("amount_carried", 0.0)
        return dict_value

    def _check_date_range_coverage(self, date_ranges):
        """Avoid silently creating an incomplete planning matrix."""
        self.ensure_one()
        next_date = self.date_from
        for date_range in date_ranges:
            range_start = max(date_range.date_start, self.date_from)
            range_end = min(date_range.date_end, self.date_to)
            if range_start > next_date:
                break
            if range_end >= next_date:
                next_date = range_end + timedelta(days=1)
            if next_date > self.date_to:
                return
        raise UserError(
            self.env._(
                "Plan Date Range %(range)s does not cover the complete period "
                "of %(budget)s. Generate the missing range starting on %(date)s "
                "first.",
                range=self.plan_date_range_type_id.display_name,
                budget=self.display_name,
                date=next_date,
            )
        )

    def prepare_budget_control_matrix(self):
        BudgetTemplateLine = self.env["budget.template.line"]
        DateRange = self.env["date.range"]
        items = []
        for bc in self:
            if not bc.plan_date_range_type_id:
                raise UserError(self.env._("Please select range"))

            template_lines = BudgetTemplateLine.search(bc._domain_template_line())
            date_domain = [("type_id", "=", bc.plan_date_range_type_id.id)]
            if bc.budget_scope == "lifetime":
                date_domain += [
                    ("date_start", "<=", bc.date_to),
                    ("date_end", ">=", bc.date_from),
                ]
            else:
                date_domain += [
                    ("date_start", ">=", bc.date_from),
                    ("date_end", "<=", bc.date_to),
                ]
            date_ranges = DateRange.search(date_domain, order="date_start, id")
            if bc.date_from and bc.date_to:
                bc._check_date_range_coverage(date_ranges)
            items += [
                bc._get_budget_lines(date_range, template_line)
                for date_range in date_ranges  # Loop1
                for template_line in template_lines  # Loop2
            ]

        # Delete the existing budget lines
        self.mapped("line_ids").unlink()

        # Create the new budget lines
        self.env["budget.control.line"].create(items)

    def _get_domain_budget_monitoring(self):
        return [
            ("analytic_account_id", "=", self.analytic_account_id.id),
            ("budget_period_id", "=", self.budget_period_id.id),
        ]

    def _get_context_budget_monitoring(self):
        ctx = {"group_by": ["budget_period_id", "analytic_account_id"]}
        return ctx

    def action_view_monitoring(self):
        self.ensure_one()
        ctx = self._get_context_budget_monitoring()
        domain = self._get_domain_budget_monitoring()
        return {
            "name": self.env._("Budget Monitoring"),
            "res_model": "budget.monitor.report",
            "view_mode": "pivot,list,graph",
            "domain": domain,
            "context": ctx,
            "type": "ir.actions.act_window",
        }

    def _get_domain_transfer_item_ids(self):
        self.ensure_one()
        return [
            ("state", "=", "transfer"),
            "|",
            ("budget_control_from_id", "=", self.id),
            ("budget_control_to_id", "=", self.id),
        ]

    def _compute_transfer_item_ids(self):
        TransferItem = self.env["budget.transfer.item"]
        for rec in self:
            items = TransferItem.search(rec._get_domain_transfer_item_ids())
            rec.transfer_item_ids = items

    @api.depends("transfer_item_ids")
    def _compute_transferred_amount(self):
        result = defaultdict(float)
        all_control_ids = self.ids
        # Fetch only necessary fields instead of full records
        transfer_items = self.env["budget.transfer.item"].search_read(
            domain=[
                ("state", "=", "transfer"),
                "|",
                ("budget_control_from_id", "in", all_control_ids),
                ("budget_control_to_id", "in", all_control_ids),
            ],
            fields=["budget_control_from_id", "budget_control_to_id", "amount"],
        )

        # Process all transfers in one loop
        for item in transfer_items:
            amount = item.get("amount", 0.0)
            result[item.get("budget_control_to_id")[0]] += amount
            result[item.get("budget_control_from_id")[0]] -= amount

        # Update computed fields
        for rec in self:
            rec.transferred_amount = result[rec.id]  # Will be 0.0 if not found

    def action_open_budget_transfer_item(self):
        self.ensure_one()
        ctx = self.env.context.copy()
        ctx.update({"create": False, "edit": False, "show_transfer": 1})
        return {
            "name": self.env._("Budget Transfer Items"),
            "type": "ir.actions.act_window",
            "res_model": "budget.transfer.item",
            "view_mode": "list,form",
            "context": ctx,
            "domain": [("id", "in", self.transfer_item_ids.ids)],
        }


class BudgetControlLine(models.Model):
    _name = "budget.control.line"
    _description = "Budget Control Lines"
    _order = "date_range_id, kpi_id"

    budget_control_id = fields.Many2one(
        comodel_name="budget.control",
        ondelete="cascade",
        index=True,
        required=True,
    )
    date_range_id = fields.Many2one(
        comodel_name="date.range",
    )
    date_from = fields.Date(required=True, string="From")
    date_to = fields.Date(required=True, string="To")
    analytic_account_id = fields.Many2one(comodel_name="account.analytic.account")
    amount = fields.Float(
        digits="Budget Precision",
    )
    amount_carried = fields.Float(
        string="Balance Carried In",
        digits="Budget Precision",
        help="Part of the balance carried in to the period that the line plans.",
    )
    template_line_id = fields.Many2one(
        comodel_name="budget.template.line",
        index=True,
    )
    kpi_id = fields.Many2one(
        comodel_name="budget.kpi",
        related="template_line_id.kpi_id",
        store=True,
    )
    active = fields.Boolean(
        compute="_compute_active",
        readonly=True,
        store=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        related="budget_control_id.currency_id",
        index=True,
    )
    state = fields.Selection(related="budget_control_id.state", store=True)

    @api.depends("budget_control_id.active")
    def _compute_active(self):
        for rec in self:
            rec.active = rec.budget_control_id.active if rec.budget_control_id else True
