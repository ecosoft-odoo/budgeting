import {Component, computed, t, useProps} from "@odoo/owl";
import {_t} from "@web/core/l10n/translation";
import {registry} from "@web/core/registry";
import {standardFieldProps} from "@web/views/fields/standard_field_props";
import {usePopover} from "@web/core/popover/popover_hook";

export class BudgetPopover extends Component {
    static template = "base_budget.BudgetPopover";
    props = useProps({
        title: t.string().optional(),
        items: t.array().optional([]),
        labels: t.object(),
        close: t.function().optional(),
    });

    label(item, key) {
        return item.labels?.[key] || this.props.labels[key];
    }
}

/**
 * Budget figures of a document line, read from a JSON char field:
 * {"title": "...", "items": [{id, name, budget, consumed, balance,
 * overdrawn}, ...], "labels": {budget, consumed, balance}}. The amounts come
 * formatted; "overdrawn" shows the balance in red; "labels" is optional, also
 * on an item.
 * Budget Control names the list "analytic".
 */
export class BudgetPopoverField extends Component {
    static template = "base_budget.BudgetPopoverField";
    props = useProps(standardFieldProps);

    jsonValue = computed(() =>
        JSON.parse(this.props.record.data[this.props.name] || "{}")
    );

    items = computed(() => {
        const value = this.jsonValue();
        return value.items || value.analytic || [];
    });

    labels = computed(() => ({
        budget: _t("Planned"),
        consumed: _t("Used"),
        balance: _t("Available"),
        ...this.jsonValue().labels,
    }));

    setup() {
        this.popover = usePopover(BudgetPopover, {position: "top"});
    }

    showPopup(ev) {
        this.popover.open(ev.currentTarget, {
            title: this.jsonValue().title,
            items: this.items(),
            labels: this.labels(),
        });
    }
}

export const budgetPopoverField = {
    component: BudgetPopoverField,
    displayName: _t("Budget Figure"),
    supportedTypes: ["char"],
};

registry.category("fields").add("budget_popover", budgetPopoverField);
