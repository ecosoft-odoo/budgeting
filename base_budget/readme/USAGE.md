Other modules find the fiscal period of a date and company with:

``` python
period = env["budget.period"]._get_fiscal_period(date, company)
```

The `budget_popover` widget shows the budget figures of a document line under
an info icon. It reads a char field holding JSON, whose amounts come formatted:

``` python
line.json_budget_popover = json.dumps({
    "title": "Budget Figure",
    "items": [{
        "id": 1,
        "name": "Training",
        "budget": "100.00",
        "consumed": "120.00",
        "balance": "-20.00",
        "overdrawn": True,  # the balance shows in red
        "labels": {"balance": _("Over")},  # Optional: this item's own names
    }],
    # Optional: names of the figures, Planned, Used and Available by default.
    "labels": {"budget": _("Received"), "consumed": _("Spent"), "balance": _("Left")},
})
```

``` xml
<field name="json_budget_popover" widget="budget_popover" nolabel="1" />
```
