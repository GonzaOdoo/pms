// License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
/** @odoo-module **/
const MONTHS = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
];
const WEEKDAYS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];

// Dates travel as local "YYYY-MM-DD" strings, which also sort chronologically.
export const toIso = (date) =>
    [
        date.getFullYear(),
        String(date.getMonth() + 1).padStart(2, "0"),
        String(date.getDate()).padStart(2, "0"),
    ].join("-");
export const fromIso = (iso) => {
    const [year, month, day] = iso.split("-").map(Number);
    return new Date(year, month - 1, day);
};
export const formatDay = (iso) => {
    const date = fromIso(iso);
    const month = MONTHS[date.getMonth()].slice(0, 3).toLowerCase();
    return `${WEEKDAYS[date.getDay()]} ${date.getDate()} ${month}`;
};
const nightsBetween = (start, end) =>
    Math.round((fromIso(end) - fromIso(start)) / 86400000);

export function createElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) {
        element.className = className;
    }
    if (text !== undefined) {
        element.textContent = text;
    }
    return element;
}

/**
 * Date range calendar shared by the property page and the search forms.
 *
 * @param {{start: string, end: string}} state ISO dates, updated in place
 * @param {Function} onChange called after every change of the state
 * @param {HTMLElement} [anchorElement] aligns the calendar with the left edge of
 *  this element, instead of the right edge of the clicked field
 * @returns {{open: Function}} `open(trigger)`, where the trigger has
 *  `data-calendar="start"` or `data-calendar="end"`
 */
export function createCalendar(state, onChange, anchorElement) {
    const calendar = createElement("div", "amu-calendar");
    calendar.setAttribute("role", "dialog");
    calendar.setAttribute("aria-label", "Elegí las fechas");
    calendar.hidden = true;
    document.body.append(calendar);
    const today = toIso(new Date());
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

    function placeCalendar() {
        calendar.style.cssText = "";
        // Small screens use the bottom sheet defined in the stylesheet.
        if (window.innerWidth <= 720) {
            return;
        }
        const anchor = (anchorElement || picker.trigger).getBoundingClientRect();
        const width = Math.min(660, window.innerWidth - 32);
        const left = Math.min(
            anchorElement ? anchor.left : anchor.right - width,
            window.innerWidth - width - 16
        );
        const top = Math.min(
            anchor.bottom + 8,
            window.innerHeight - calendar.offsetHeight - 16
        );
        calendar.style.width = `${width}px`;
        calendar.style.left = `${Math.max(16, left)}px`;
        calendar.style.top = `${Math.max(16, top)}px`;
    }

    function openCalendar(trigger) {
        picker.trigger = trigger;
        picker.field = state.start ? trigger.dataset.calendar : "start";
        const wanted = state[picker.field] || state.start;
        const shown = fromIso(wanted > today ? wanted : today);
        picker.year = shown.getFullYear();
        picker.month = shown.getMonth();
        drawCalendar();
        calendar.hidden = false;
        placeCalendar();
        const focused =
            calendar.querySelector(".is-edge:not(:disabled)") ||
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
        onChange();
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
            onChange();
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
    // Fixed position: follow the field while the page moves under it.
    const follow = () => {
        if (!calendar.hidden) {
            placeCalendar();
        }
    };
    window.addEventListener("resize", follow);
    document.addEventListener("scroll", follow, {capture: true, passive: true});

    return {open: openCalendar};
}
