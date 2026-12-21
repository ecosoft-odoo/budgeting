import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
} from "@web/../tests/web_test_helpers";
import {expect, test} from "@odoo/hoot";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";

const figures = (key, overdrawn, labels, itemLabels) =>
    JSON.stringify({
        title: "Budget Figure",
        labels,
        [key]: [
            {
                id: 1,
                labels: itemLabels,
                name: "Training",
                budget: "100.00",
                consumed: "120.00",
                balance: "-20.00",
                overdrawn,
            },
        ],
    });

class Line extends models.Model {
    _name = "budget.line";
    json_budget_popover = fields.Char();
    _records = [
        {id: 1, json_budget_popover: figures("items", true)},
        {id: 2, json_budget_popover: figures("analytic", false)},
        {
            id: 4,
            json_budget_popover: figures(
                "items",
                true,
                {budget: "Received", balance: "Left"},
                {balance: "Over"}
            ),
        },
        {id: 3, json_budget_popover: false},
    ];
}

// Mail is a dependency: its services need its models.
defineMailModels();
defineModels([Line]);

const arch = `
    <list>
        <field name="id"/>
        <field name="json_budget_popover" widget="budget_popover"/>
    </list>`;
const balance = ".o_popover .o_budget_popover_balance";

test("a line shows its budget figures, overdrawn in red", async () => {
    await mountView({type: "list", resModel: "budget.line", arch});
    expect(".o_data_row:eq(2) .o_field_budget_popover button").toHaveCount(0);
    await contains(".o_data_row:eq(0) .o_field_budget_popover button").click();
    expect(".o_popover").toHaveText(/Training/);
    expect(balance).toHaveText("= -20.00");
    expect(balance).toHaveClass("text-danger");
    expect(".o_popover").toHaveText(/Planned/);
    expect(".o_popover").toHaveText(/Available/);
});

test("Budget Control lists its figures as analytic", async () => {
    await mountView({type: "list", resModel: "budget.line", arch});
    await contains(".o_data_row:eq(1) .o_field_budget_popover button").click();
    expect(".o_popover").toHaveText(/Training/);
    expect(balance).toHaveClass("text-success");
});

test("a module names the figures its own way", async () => {
    await mountView({type: "list", resModel: "budget.line", arch});
    await contains(".o_data_row:eq(3) .o_field_budget_popover button").click();
    expect(".o_popover").toHaveText(/Received/);
    expect(".o_popover").toHaveText(/Used/);
    expect(".o_popover").toHaveText(/Over/);
    expect(".o_popover").not.toHaveText(/Left|Planned/);
});
