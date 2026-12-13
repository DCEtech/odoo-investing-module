/** @odoo-module **/
// Copyright 2026 Daniel Cejudo Echeverry
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
/* global Chart */
import {Component, onWillStart, useEffect, useRef, useState} from "@odoo/owl";
import {loadBundle} from "@web/core/assets";
import {_t} from "@web/core/l10n/translation";
import {deserializeDate, formatDate} from "@web/core/l10n/dates";
import {registry} from "@web/core/registry";
import {useService} from "@web/core/utils/hooks";
import {formatFloat} from "@web/views/fields/formatters";
import {standardActionServiceProps} from "@web/webclient/actions/action_service";

export const CONTRIBUTED_COLOR = "#008a17"; // Green
export const INVESTED_COLOR = "#f47230"; // Orange

export class PerformanceChart extends Component {
    static template = "investing.PerformanceChart";
    static props = {...standardActionServiceProps};

    setup() {
        this.orm = useService("orm");
        this.canvasRef = useRef("canvas");
        this.state = useState({period: "all"});
        this.periods = [
            {key: "1m", label: _t("1M"), months: 1},
            {key: "6m", label: _t("6M"), months: 6},
            {key: "1y", label: _t("1Y"), months: 12},
            {key: "all", label: _t("All"), months: null},
        ];
        this.colors = {contributed: CONTRIBUTED_COLOR, invested: INVESTED_COLOR};
        this.chart = null;
        const liveService = useService("investing_live_prices");
        this.live = useState(liveService.state);
        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            this.series = await this.orm.call(
                "investing.performance",
                "get_series",
                []
            );
        });
        useEffect(
            () => {
                const stops = this.series.live.map((pos) =>
                    liveService.subscribe(pos.symbol, pos.price)
                );
                return () => stops.forEach((stop) => stop());
            },
            () => []
        );
        useEffect(
            () => {
                this.renderChart();
                return () => this.chart?.destroy();
            },
            () => [this.state.period]
        );
        // Live price: move only the last point, without rebuilding the chart.
        useEffect(
            (delta) => {
                const dataset = this.chart?.data.datasets[1];
                if (!dataset?.data.length) {
                    return;
                }
                const last = this.series.invested.length - 1;
                dataset.data[dataset.data.length - 1] =
                    this.series.invested[last] + delta;
                this.chart.update("none");
            },
            () => [this.liveDelta]
        );
    }

    /** Crypto positions with their live price, when one has arrived. */
    get livePositions() {
        return this.series.live.map((pos) => ({
            ...pos,
            asset: pos.symbol.split("/")[0],
            live: this.live.prices[pos.symbol]?.price || null,
        }));
    }

    get isLive() {
        return (
            this.live.status === "live" && this.livePositions.some((pos) => pos.live)
        );
    }

    /** Change of today's invested capital when valued at live prices. */
    get liveDelta() {
        return this.livePositions.reduce(
            (total, pos) =>
                total + (pos.live ? pos.shares * (pos.live - pos.price) : 0),
            0
        );
    }

    get isEmpty() {
        return !this.series.days.length;
    }

    /** Series restricted to the selected period. */
    get visible() {
        const {days, contributed, invested} = this.series;
        const period = this.periods.find((p) => p.key === this.state.period);
        let start = 0;
        if (period.months && days.length) {
            const cutoff = deserializeDate(days[days.length - 1]).minus({
                months: period.months,
            });
            start = Math.max(
                0,
                days.findIndex((day) => deserializeDate(day) >= cutoff)
            );
        }
        const visibleInvested = invested.slice(start);
        if (visibleInvested.length) {
            visibleInvested[visibleInvested.length - 1] += this.liveDelta;
        }
        return {
            days: days.slice(start),
            contributed: contributed.slice(start),
            invested: visibleInvested,
        };
    }

    /** Figures of the last day: what the headline shows. */
    get summary() {
        const {contributed, invested} = this.series;
        const last = contributed.length - 1;
        const current = last >= 0 ? invested[last] + this.liveDelta : 0;
        const diff = last >= 0 ? current - contributed[last] : 0;
        return {
            contributed: last >= 0 ? contributed[last] : 0,
            invested: current,
            diff,
            percent:
                last >= 0 && contributed[last] ? (diff / contributed[last]) * 100 : 0,
        };
    }

    money(value) {
        return `${formatFloat(value, {digits: [16, 2]})} €`;
    }

    percent(value) {
        return `${formatFloat(value, {digits: [16, 2]})} %`;
    }

    signed(value) {
        return `${value >= 0 ? "+" : "-"}${this.money(Math.abs(value))}`;
    }

    selectPeriod(key) {
        this.state.period = key;
    }

    renderChart() {
        if (this.isEmpty || !this.canvasRef.el) {
            return;
        }
        this.chart?.destroy();
        const data = this.visible;
        const line = (label, values, color) => ({
            label,
            data: values,
            borderColor: color,
            backgroundColor: color,
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 4,
            tension: 0.2,
        });
        this.chart = new Chart(this.canvasRef.el, {
            type: "line",
            data: {
                labels: data.days.map((day) => formatDate(deserializeDate(day))),
                datasets: [
                    line(
                        _t("Contributed capital"),
                        data.contributed,
                        CONTRIBUTED_COLOR
                    ),
                    line(_t("Invested capital"), data.invested, INVESTED_COLOR),
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: false,
                interaction: {mode: "index", intersect: false},
                plugins: {
                    legend: {display: false},
                    tooltip: {
                        callbacks: {
                            label: (ctx) =>
                                `${ctx.dataset.label}: ${this.money(ctx.parsed.y)}`,
                            afterBody: (items) => {
                                const i = items[0].dataIndex;
                                return `${_t("Difference")}: ${this.signed(
                                    data.invested[i] - data.contributed[i]
                                )}`;
                            },
                        },
                    },
                },
                scales: {
                    x: {
                        grid: {display: false},
                        ticks: {maxTicksLimit: 8, maxRotation: 0},
                    },
                    y: {ticks: {callback: (value) => this.money(value)}},
                },
            },
        });
    }
}

registry.category("actions").add("investing.performance_chart", PerformanceChart);
