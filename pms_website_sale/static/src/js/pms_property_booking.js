// License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
/** @odoo-module **/
import {
    createCalendar,
    createElement,
    formatDay,
    toIso,
} from "@pms_website_sale/js/booking_calendar";

function setupBookingPanel(panel) {
    const today = toIso(new Date());
    const isHotel = panel.dataset.bookingFlow === "hotel";
    const roomRows = [...document.querySelectorAll("[data-hotel-type-row]")];
    const offerSelect = document.getElementById("pmsBookingOffer");
    const status = document.getElementById("pmsBookingStatus");
    const lines = document.getElementById("pmsBookingLines");
    const totalRow = document.getElementById("pmsBookingTotal");
    const reserveButton = document.getElementById("pmsReserve");
    const state = {start: "", end: "", available: false};
    let quoteRequest = 0;
    let quoteTimer = null;

    // --- Steppers -------------------------------------------------------
    const outputOf = (stepper) => stepper.querySelector("output");
    const valueOf = (stepper) => parseInt(outputOf(stepper).textContent, 10) || 0;
    const guestStepper = (kind) =>
        panel.querySelector(`[data-guests="${kind}"]`).closest("[data-stepper]");

    function setStepper(stepper, value) {
        const min = parseInt(stepper.dataset.min, 10);
        const max = parseInt(stepper.dataset.max, 10);
        const bounded = Math.min(max, Math.max(min, value || 0));
        outputOf(stepper).textContent = bounded;
        stepper.querySelector('[data-step="-1"]').disabled = bounded <= min;
        stepper.querySelector('[data-step="1"]').disabled = bounded >= max;
        const card = stepper.closest(".amu-room-card");
        if (card) {
            card.classList.toggle("is-selected", bounded > 0);
        }
    }

    // --- Selection ------------------------------------------------------
    function selectionParams() {
        const params = {
            date_start: state.start,
            date_end: state.end,
            adults: String(valueOf(guestStepper("adults"))),
            children: String(valueOf(guestStepper("children"))),
        };
        if (isHotel) {
            params.rooms = roomRows
                .filter((row) => valueOf(row) > 0)
                .map((row) => `${row.dataset.typeId}:${valueOf(row)}`)
                .join(",");
        } else {
            params.offer = offerSelect.value;
        }
        return params;
    }

    function setStatus(message, kind) {
        status.textContent = message;
        status.className = `amu-booking-status ${kind ? `is-${kind}` : ""}`;
        status.hidden = !message;
    }

    function showQuote(quote) {
        state.available = Boolean(quote);
        lines.hidden = totalRow.hidden = !quote;
        lines.replaceChildren(
            ...(quote ? quote.lines : []).map((line) => {
                const row = createElement("div");
                row.append(
                    createElement("span", "", line.label),
                    createElement("span", "", line.amount)
                );
                return row;
            })
        );
        document.querySelectorAll("[data-booking-total]").forEach((element) => {
            element.textContent = quote ? quote.total : "";
        });
    }

    function drawDates() {
        for (const key of ["start", "end"]) {
            panel.querySelector(`[data-date-label="${key}"]`).textContent = state[key]
                ? formatDay(state[key])
                : "Elegí fecha";
        }
        document.querySelector("[data-booking-range]").textContent = state.end
            ? `${formatDay(state.start)} – ${formatDay(state.end)}`
            : "Elegí tus fechas";
    }

    async function requestQuote() {
        const current = ++quoteRequest;
        try {
            const response = await fetch(`/property/${panel.dataset.propertyId}/quote`, {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    jsonrpc: "2.0",
                    method: "call",
                    params: selectionParams(),
                }),
            });
            const {result} = await response.json();
            // A newer selection is already being priced.
            if (current !== quoteRequest) {
                return;
            }
            if (!result) {
                throw new Error("Empty quote");
            }
            showQuote(result.available ? result : null);
            setStatus(
                result.available ? "Disponible para tus fechas" : result.error,
                result.available ? "ok" : "error"
            );
        } catch {
            if (current === quoteRequest) {
                showQuote(null);
                setStatus("No pudimos consultar el precio. Probá de nuevo.", "error");
            }
        }
    }

    function refresh() {
        drawDates();
        clearTimeout(quoteTimer);
        quoteRequest++;
        showQuote(null);
        if (!state.start || !state.end) {
            setStatus("Elegí las fechas para ver el precio final.");
            return;
        }
        setStatus("Consultando disponibilidad…");
        quoteTimer = setTimeout(requestQuote, 250);
    }

    // --- Calendar -------------------------------------------------------
    const calendar = createCalendar(state, refresh);
    const triggers = [...panel.querySelectorAll("[data-calendar]")];
    for (const trigger of triggers) {
        trigger.addEventListener("click", () => calendar.open(trigger));
    }

    // --- Wiring ---------------------------------------------------------
    for (const stepper of document.querySelectorAll("[data-stepper]")) {
        stepper.addEventListener("click", (event) => {
            const button = event.target.closest("[data-step]");
            if (button) {
                setStepper(stepper, valueOf(stepper) + Number(button.dataset.step));
                refresh();
            }
        });
    }
    if (offerSelect) {
        offerSelect.addEventListener("change", refresh);
    }
    reserveButton.addEventListener("click", () => {
        if (state.available) {
            const query = new URLSearchParams(selectionParams());
            window.location.href = `/property/${panel.dataset.propertyId}/reserve?${query}`;
        } else if (!state.start || !state.end) {
            calendar.open(triggers[0]);
        } else {
            status.scrollIntoView({block: "center"});
        }
    });

    // --- Initial selection, restored when coming back from the next step ---
    const initial = new URLSearchParams(window.location.search);
    const isDate = (value) => /^\d{4}-\d{2}-\d{2}$/.test(value || "");
    const start = initial.get("date_start");
    const end = initial.get("date_end");
    if (isDate(start) && isDate(end) && start >= today && start < end) {
        state.start = start;
        state.end = end;
    }
    const capacity = parseInt(panel.dataset.maxGuests, 10);
    const defaultAdults = !isHotel && capacity === 1 ? 1 : 2;
    setStepper(
        guestStepper("adults"),
        parseInt(initial.get("adults"), 10) || defaultAdults
    );
    setStepper(guestStepper("children"), parseInt(initial.get("children"), 10));
    const quantities = Object.fromEntries(
        (initial.get("rooms") || "").split(",").map((room) => room.split(":"))
    );
    roomRows.forEach((row, index) => {
        const quantity = initial.has("rooms")
            ? parseInt(quantities[row.dataset.typeId], 10)
            : Number(index === 0);
        setStepper(row, quantity);
    });
    const offer = initial.get("offer");
    if (offerSelect && [...offerSelect.options].some((item) => item.value === offer)) {
        offerSelect.value = offer;
    }
    refresh();
}

function setupDetailsForm(form) {
    const button = form.querySelector("[type='submit']");
    form.addEventListener("submit", () => {
        button.disabled = true;
    });
    // The browser may restore the page as it was left, button included.
    window.addEventListener("pageshow", () => {
        button.disabled = false;
    });
    const invalid = form.querySelector("[aria-invalid]");
    if (invalid) {
        invalid.focus();
    }
}

function init() {
    const panel = document.getElementById("pmsBooking");
    if (panel) {
        setupBookingPanel(panel);
    }
    const form = document.getElementById("pmsBookingDetails");
    if (form) {
        setupDetailsForm(form);
    }
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
} else {
    init();
}
