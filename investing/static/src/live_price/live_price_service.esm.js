/** @odoo-module **/
// Copyright 2026 Daniel Cejudo Echeverry
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
/**
 * Real-time crypto prices from Kraken's public market data (no account, no key).
 *
 * Security model:
 * - Fixed endpoint written here; nothing from the server or the user changes it.
 * - Browser-native WebSocket: no third-party library is loaded.
 * - Every message is parsed as JSON data and validated (channel, symbol we asked
 *   for, finite positive number). Nothing is ever inserted as HTML.
 * - Prices that jump implausibly are discarded.
 * - Display only: nothing is written to the database. Taxes (FIFO) always use
 *   your own execution prices, so a bad feed can never change them.
 */
import {reactive} from "@odoo/owl";
import {registry} from "@web/core/registry";

export const KRAKEN_WS_URL = "wss://ws.kraken.com/v2";
export const LIVE_SYMBOL_RE = /^[A-Z0-9]{2,10}\/EUR$/;
/** First live price: max. relative gap with the last stored price (refreshed every 15 min). */
export const FIRST_TOLERANCE = 0.25;
/** Next prices: max. relative gap with the previous live price. */
export const NEXT_TOLERANCE = 0.1;
const MAX_MESSAGE_LENGTH = 20000;
const FLUSH_MS = 1000; // Repaint at most once per second, however busy the market
const MIN_RETRY_MS = 2000;
const MAX_RETRY_MS = 60000;

/** Test seam only: lets the tests replace the socket with a fake one. */
export const liveConfig = {WebSocket: window.WebSocket};

/**
 * Extract the valid ticker prices of a raw Kraken message.
 *
 * @param {unknown} raw message text as received
 * @param {Set<string>} symbols pairs we subscribed to
 * @returns {{symbol: string, price: number}[]}
 */
export function parseTickerMessage(raw, symbols) {
    if (typeof raw !== "string" || raw.length > MAX_MESSAGE_LENGTH) {
        return [];
    }
    let message = null;
    try {
        message = JSON.parse(raw);
    } catch {
        return [];
    }
    if (!message || message.channel !== "ticker" || !Array.isArray(message.data)) {
        return []; // Heartbeats, subscription acks, status messages...
    }
    const prices = [];
    for (const item of message.data) {
        if (
            item &&
            typeof item.symbol === "string" &&
            symbols.has(item.symbol) &&
            typeof item.last === "number" &&
            Number.isFinite(item.last) &&
            item.last > 0
        ) {
            prices.push({symbol: item.symbol, price: item.last});
        }
    }
    return prices;
}

/** True when ``price`` is within ``tolerance`` (relative) of ``reference``. */
export function isPlausible(price, reference, tolerance) {
    if (!reference || reference <= 0) {
        return true; // Nothing to compare with
    }
    return Math.abs(price - reference) / reference <= tolerance;
}

export const liveTickerService = {
    start() {
        /** Status: off (nothing subscribed) | connecting | live | offline */
        const state = reactive({status: "off", prices: {}});
        const subscriptions = new Map(); // Symbol -> { count, reference }
        const lastAccepted = {};
        const pending = {};
        const warned = new Set();
        let socket = null;
        let retries = 0;
        let retryTimer = null;
        let flushTimer = null;

        function send(method, symbols) {
            if (socket?.readyState === 1 && symbols.length) {
                socket.send(
                    JSON.stringify({
                        method,
                        params: {channel: "ticker", symbol: symbols},
                    })
                );
            }
        }

        function flush() {
            flushTimer = null;
            for (const [symbol, price] of Object.entries(pending)) {
                state.prices[symbol] = {price, at: Date.now()};
                delete pending[symbol];
            }
            state.status = "live";
        }

        function onMessage(raw) {
            for (const {symbol, price} of parseTickerMessage(
                raw,
                new Set(subscriptions.keys())
            )) {
                const previous = lastAccepted[symbol];
                const ok = previous
                    ? isPlausible(price, previous, NEXT_TOLERANCE)
                    : isPlausible(
                          price,
                          subscriptions.get(symbol).reference,
                          FIRST_TOLERANCE
                      );
                if (!ok) {
                    if (!warned.has(symbol)) {
                        warned.add(symbol);
                        console.warn(
                            `Live price for ${symbol} discarded as implausible: ${price}`
                        );
                    }
                    continue;
                }
                lastAccepted[symbol] = price;
                pending[symbol] = price;
                flushTimer ??= setTimeout(flush, FLUSH_MS);
            }
        }

        function scheduleRetry() {
            if (retryTimer || !subscriptions.size) {
                return;
            }
            const delay = Math.min(MIN_RETRY_MS * 2 ** retries, MAX_RETRY_MS);
            retries++;
            retryTimer = setTimeout(() => {
                retryTimer = null;
                // Mutual recursion with connect(), declared below (hoisted).
                // eslint-disable-next-line no-use-before-define
                connect();
            }, delay);
        }

        function connect() {
            if (socket || !subscriptions.size) {
                return;
            }
            state.status = "connecting";
            let ws = null;
            try {
                ws = new liveConfig.WebSocket(KRAKEN_WS_URL);
            } catch {
                state.status = "offline";
                scheduleRetry();
                return;
            }
            socket = ws;
            ws.onopen = () => {
                retries = 0;
                send("subscribe", [...subscriptions.keys()]);
            };
            ws.onmessage = (event) => onMessage(event.data);
            ws.onerror = () => {
                // Always followed by onclose
            };
            ws.onclose = () => {
                if (socket !== ws) {
                    return; // Closed on purpose
                }
                socket = null;
                state.status = subscriptions.size ? "offline" : "off";
                scheduleRetry();
            };
        }

        function disconnect() {
            clearTimeout(retryTimer);
            clearTimeout(flushTimer);
            retryTimer = flushTimer = null;
            const ws = socket;
            socket = null;
            ws?.close();
            state.status = "off";
        }

        /**
         * Start receiving ``symbol`` (e.g. "BTC/EUR").
         *
         * @param {String} symbol
         * @param {Number} reference last stored price, to reject absurd first values
         * @returns {() => void} call it to stop receiving
         */
        function subscribe(symbol, reference) {
            if (!LIVE_SYMBOL_RE.test(symbol)) {
                return () => {
                    // Nothing to stop: the symbol was rejected
                };
            }
            const entry = subscriptions.get(symbol);
            if (entry) {
                entry.count++;
            } else {
                subscriptions.set(symbol, {count: 1, reference});
                send("subscribe", [symbol]);
                connect();
            }
            let active = true;
            return () => {
                if (!active) {
                    return;
                }
                active = false;
                const current = subscriptions.get(symbol);
                if (--current.count > 0) {
                    return;
                }
                subscriptions.delete(symbol);
                delete state.prices[symbol];
                delete lastAccepted[symbol];
                if (subscriptions.size) {
                    send("unsubscribe", [symbol]);
                } else {
                    disconnect();
                }
            };
        }

        return {state, subscribe};
    },
};

registry.category("services").add("investing_live_prices", liveTickerService);
