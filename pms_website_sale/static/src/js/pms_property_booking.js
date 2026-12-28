// License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
/** @odoo-module **/
const MONTHS = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
];
const WEEKDAYS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];

// Dates travel as local "YYYY-MM-DD" strings, which also sort chronologically.
const toIso = (date) =>
    [
        date.getFullYear(),
        String(date.getMonth() + 1).padStart(2, "0"),
        String(date.getDate()).padStart(2, "0"),
    ].join("-");
const fromIso = (iso) => {
    const [year, month, day] = iso.split("-").map(Number);
    return new Date(year, month - 1, day);
};
const formatDay = (iso) => {
    const date = fromIso(iso);
    const month = MONTHS[date.getMonth()].slice(0, 3).toLowerCase();
    return `${WEEKDAYS[date.getDay()]} ${date.getDate()} ${month}`;
};
const nightsBetween = (start, end) =>
    Math.round((fromIso(end) - fromIso(start)) / 86400000);

function createElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) {
        element.className = className;
    }
    if (text !== undefined) {
        element.textContent = text;
    }
    return element;
}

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
    const calendar = createElement("div", "amu-calendar");
    calendar.setAttribute("role", "dialog");
    calendar.setAttribute("aria-label", "Elegí las fechas");
    calendar.hidden = true;
    document.body.append(calendar);
    const picker = {field: "start", year: 0, month: 0, trigger: null};

    function buildMonth(year, month) {
        const first = new Date(year, month, 1);
        const box = createElement("div", "amu-calendar-month");
        box.append(
            createElement(
                "strong",
                "",
                `${MONTHS[first.getMonth()]} ${first.getFullYear()}`
            )
        );
        const grid = createElement("div", "amu-calendar-days");
        for (const day of ["L", "M", "M", "J", "V", "S", "D"]) {
            grid.append(createElement("span", "", day));
        }
        const count = new Date(year, month + 1, 0).getDate();
        for (let day = 1; day <= count; day++) {
            const iso = toIso(new Date(year, month, day));
            const button = createElement("button", "", day);
            button.type = "button";
            button.dataset.day = iso;
            button.setAttribute("aria-label", `${formatDay(iso)} ${first.getFullYear()}`);
            button.disabled = iso < today;
            if (day === 1) {
                button.style.gridColumnStart = ((first.getDay() + 6) % 7) + 1;
            }
            if (iso === state.start || iso === state.end) {
                button.classList.add("is-edge");
                button.setAttribute("aria-pressed", "true");
            } else if (state.end && iso > state.start && iso < state.end) {
                button.classList.add("is-between");
            }
            grid.append(button);
        }
        box.append(grid);
        return box;
    }

    function drawCalendar() {
        const head = createElement("div", "amu-calendar-head");
        const previous = createElement("button", "", "‹");
        const next = createElement("button", "", "›");
        previous.type = next.type = "button";
        previous.dataset.move = "-1";
        next.dataset.move = "1";
        previous.setAttribute("aria-label", "Mes anterior");
        next.setAttribute("aria-label", "Mes siguiente");
        previous.disabled = toIso(new Date(picker.year, picker.month, 1)) <= today;
        head.append(
            previous,
            createElement(
                "span",
                "",
                picker.field === "end"
                    ? "Elegí la fecha de salida"
                    : "Elegí la fecha de llegada"
            ),
            next
        );
        const months = createElement("div", "amu-calendar-months");
        months.append(
            buildMonth(picker.year, picker.month),
            buildMonth(picker.year, picker.month + 1)
        );
        const foot = createElement("div", "amu-calendar-foot");
        const nights = state.end ? nightsBetween(state.start, state.end) : 0;
        const clear = createElement("button", "amu-btn amu-btn-outline", "Borrar");
        const done = createElement("button", "amu-btn", "Listo");
        clear.type = done.type = "button";
        clear.dataset.clear = "";
        done.dataset.done = "";
        const actions = createElement("div");
        actions.append(clear, done);
        foot.append(
            createElement(
                "span",
                "",
                nights ? `${nights} ${nights === 1 ? "noche" : "noches"}` : ""
            ),
            actions
        );
        calendar.replaceChildren(head, months, foot);
    }

    function openCalendar(trigger) {
        picker.trigger = trigger;
        picker.field = state.start ? trigger.dataset.calendar : "start";
        const shown = fromIso(state[picker.field] || state.start || today);
        picker.year = shown.getFullYear();
        picker.month = shown.getMonth();
        drawCalendar();
        calendar.hidden = false;
        calendar.style.cssText = "";
        // Small screens use the bottom sheet defined in the stylesheet.
        if (window.innerWidth > 720) {
            const anchor = trigger.getBoundingClientRect();
            const width = Math.min(660, window.innerWidth - 32);
            const left = Math.min(anchor.right - width, window.innerWidth - width - 16);
            const top = Math.min(
                anchor.bottom + 8,
                window.innerHeight - calendar.offsetHeight - 16
            );
            calendar.style.width = `${width}px`;
            calendar.style.left = `${Math.max(16, left)}px`;
            calendar.style.top = `${Math.max(16, top)}px`;
        }
        const focused =
            calendar.querySelector(".is-edge") ||
            calendar.querySelector("[data-day]:not(:disabled)");
        focused.focus();
    }

    function closeCalendar() {
        if (!calendar.hidden) {
            calendar.hidden = true;
            picker.trigger.focus();
        }
    }

    function pickDay(iso) {
        if (picker.field === "end" && iso > state.start) {
            state.end = iso;
            closeCalendar();
        } else {
            state.start = iso;
            state.end = "";
            picker.field = "end";
            drawCalendar();
            calendar.querySelector(`[data-day="${iso}"]`).focus();
        }
        refresh();
    }

    calendar.addEventListener("click", (event) => {
        // Redrawing detaches the clicked node, so the outside-click handler
        // on the document must not see this event.
        event.stopPropagation();
        const button = event.target.closest("button");
        if (!button) {
            return;
        }
        if (button.dataset.day) {
            pickDay(button.dataset.day);
        } else if (button.dataset.move) {
            const {move} = button.dataset;
            const shown = new Date(picker.year, picker.month + Number(move), 1);
            picker.year = shown.getFullYear();
            picker.month = shown.getMonth();
            drawCalendar();
            const again = calendar.querySelector(`[data-move="${move}"]`);
            (again.disabled ? calendar.querySelector('[data-move="1"]') : again).focus();
        } else if ("clear" in button.dataset) {
            state.start = state.end = "";
            picker.field = "start";
            drawCalendar();
            refresh();
        } else {
            closeCalendar();
        }
    });
    document.addEventListener("click", (event) => {
        // The reserve button opens the calendar too when dates are missing.
        if (
            !calendar.hidden &&
            !event.target.closest("[data-calendar], #pmsReserve")
        ) {
            calendar.hidden = true;
        }
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            closeCalendar();
        }
    });
    const triggers = [...panel.querySelectorAll("[data-calendar]")];
    for (const trigger of triggers) {
        trigger.addEventListener("click", () => openCalendar(trigger));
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
            openCalendar(triggers[0]);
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
