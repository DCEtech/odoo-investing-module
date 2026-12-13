/** @odoo-module **/
// Copyright 2026 Daniel Cejudo Echeverry
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {Component, useEffect, useState} from "@odoo/owl";
import {_t} from "@web/core/l10n/translation";
import {registry} from "@web/core/registry";
import {useService} from "@web/core/utils/hooks";
import {formatFloat} from "@web/views/fields/formatters";
import {standardFieldProps} from "@web/views/fields/standard_field_props";

/**
 * Portfolio figure (value, profit or ROI) recomputed with the real-time price
 * when the asset has one; otherwise the stored value, unchanged.
 */
export class LiveMetricField extends Component {
    static template = "investing.LiveMetricField";
    static props = {...standardFieldProps, metric: {type: String, optional: true}};
    static defaultProps = {metric: "value"};

    setup() {
        const live = useService("investing_live_prices");
        this.live = useState(live.state);
        this.title = _t("Real-time price (Kraken)");
        useEffect(
            (symbol) =>
                symbol
                    ? live.subscribe(symbol, this.props.record.data.market_price)
                    : undefined,
            () => [this.props.record.data.live_symbol]
        );
    }

    get livePrice() {
        const symbol = this.props.record.data.live_symbol;
        return (symbol && this.live.prices[symbol]?.price) || null;
    }

    get value() {
        const data = this.props.record.data;
        const price = this.livePrice;
        if (!price) {
            return data[this.props.name];
        }
        const value = data.shares * price;
        const cost = data.shares * data.purchase_price;
        if (this.props.metric === "profit") {
            return value - cost;
        }
        if (this.props.metric === "roi") {
            return cost ? ((value - cost) / cost) * 100 : 0;
        }
        return value;
    }

    /** Profit/ROI colour from the live value (the row colour uses the stored one). */
    get signClass() {
        if (this.props.metric === "value") {
            return "";
        }
        return this.value >= 0 ? "text-success" : "text-danger";
    }

    get formattedValue() {
        const digits = this.props.record.fields[this.props.name].digits || [16, 2];
        return formatFloat(this.value, {digits});
    }
}

registry.category("fields").add("investing_live_metric", {
    component: LiveMetricField,
    displayName: _t("Live metric"),
    supportedTypes: ["float"],
    extractProps: ({options}) => ({metric: options.metric || "value"}),
});
