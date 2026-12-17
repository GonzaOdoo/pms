// Copyright (c) 2021 Gray Matter Logic
// License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
(function () {
    "use strict";

    function initPropertyFilter() {
        const dateInputs = document.querySelectorAll(".field_date_range_filtter");
        if (
            window.jQuery &&
            window.jQuery.fn &&
            window.jQuery.fn.daterangepicker &&
            window.moment
        ) {
            dateInputs.forEach((dateInput) => {
                window.jQuery(dateInput).daterangepicker({
                    autoApply: true,
                    autoUpdateInput: true,
                    minDate: window.moment().startOf("day"),
                    locale: {
                        format: "DD/MM/YYYY",
                        separator: " - ",
                        applyLabel: "Aplicar",
                        cancelLabel: "Cancelar",
                        daysOfWeek: [
                            "Do",
                            "Lu",
                            "Ma",
                            "Mi",
                            "Ju",
                            "Vi",
                            "Sá",
                        ],
                        monthNames: [
                            "Enero",
                            "Febrero",
                            "Marzo",
                            "Abril",
                            "Mayo",
                            "Junio",
                            "Julio",
                            "Agosto",
                            "Septiembre",
                            "Octubre",
                            "Noviembre",
                            "Diciembre",
                        ],
                        firstDay: 1,
                    },
                });
            });
        }

        document.querySelectorAll(".amu-date-range").forEach((dateRange) => {
            const startInput = dateRange.querySelector('[name="date_start"]');
            const endInput = dateRange.querySelector('[name="date_end"]');
            const dateField = dateRange.closest(".amu-search-dates");
            const picker = dateField.querySelector("[data-date-picker]");
            if (!startInput || !endInput) {
                return;
            }
            if (!picker) {
                return;
            }

            const monthLabel = picker.querySelector("[data-date-month]");
            const dateStatus = picker.querySelector("[data-date-status]");
            const daysGrid = picker.querySelector("[data-date-days]");
            const previousButton = picker.querySelector("[data-date-previous]");
            const nextButton = picker.querySelector("[data-date-next]");
            const clearButton = picker.querySelector("[data-date-clear]");
            const monthNames = [
                "enero",
                "febrero",
                "marzo",
                "abril",
                "mayo",
                "junio",
                "julio",
                "agosto",
                "septiembre",
                "octubre",
                "noviembre",
                "diciembre",
            ];
            let activeInput = startInput;
            let visibleMonth = new Date();
            visibleMonth.setDate(1);
            visibleMonth.setHours(0, 0, 0, 0);
            let skipFocusOpen = false;

            const parseDate = (value) => {
                const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(value.trim());
                if (!match) {
                    return null;
                }
                const date = new Date(
                    Number(match[3]),
                    Number(match[2]) - 1,
                    Number(match[1])
                );
                if (
                    date.getFullYear() !== Number(match[3]) ||
                    date.getMonth() !== Number(match[2]) - 1 ||
                    date.getDate() !== Number(match[1])
                ) {
                    return null;
                }
                return date;
            };

            const formatDate = (date) =>
                [
                    String(date.getDate()).padStart(2, "0"),
                    String(date.getMonth() + 1).padStart(2, "0"),
                    date.getFullYear(),
                ].join("/");

            const addDays = (date, days) => {
                const result = new Date(date);
                result.setDate(result.getDate() + days);
                return result;
            };

            function updateDateLimits() {
                startInput.setCustomValidity("");
                endInput.setCustomValidity("");
                const startValue = startInput.value.trim();
                const endValue = endInput.value.trim();
                const startDate = startValue ? parseDate(startValue) : null;
                const endDate = endValue ? parseDate(endValue) : null;
                const today = new Date();
                today.setHours(0, 0, 0, 0);

                if (startValue && !startDate) {
                    startInput.setCustomValidity(
                        "Ingresá la fecha como dd/mm/aaaa."
                    );
                } else if (startDate && startDate < today) {
                    startInput.setCustomValidity(
                        "La fecha de entrada no puede ser anterior a hoy."
                    );
                }
                if (endValue && !endDate) {
                    endInput.setCustomValidity(
                        "Ingresá la fecha como dd/mm/aaaa."
                    );
                } else if (endDate) {
                    const earliestEnd = new Date(startDate || today);
                    earliestEnd.setDate(earliestEnd.getDate() + 1);
                    if (endDate < earliestEnd) {
                        endInput.setCustomValidity(
                            "La fecha de salida debe ser posterior a la entrada."
                        );
                    }
                }
            }

            const setExpandedInput = () => {
                startInput.setAttribute(
                    "aria-expanded",
                    String(!picker.hidden && activeInput === startInput)
                );
                endInput.setAttribute(
                    "aria-expanded",
                    String(!picker.hidden && activeInput === endInput)
                );
            };

            const closePicker = (returnFocus) => {
                picker.hidden = true;
                setExpandedInput();
                if (returnFocus && document.activeElement !== activeInput) {
                    skipFocusOpen = true;
                    activeInput.focus();
                }
            };

            function renderCalendar() {
                const year = visibleMonth.getFullYear();
                const month = visibleMonth.getMonth();
                const firstDay = new Date(year, month, 1);
                const dayCount = new Date(year, month + 1, 0).getDate();
                const leadingDays = (firstDay.getDay() + 6) % 7;
                const startDate = parseDate(startInput.value);
                const endDate = parseDate(endInput.value);
                const today = new Date();
                today.setHours(0, 0, 0, 0);
                const minimumDate =
                    activeInput === startInput
                        ? today
                        : addDays(startDate || today, 1);
                const maximumDate =
                    activeInput === startInput && endDate
                        ? addDays(endDate, -1)
                        : null;

                monthLabel.textContent = `${
                    monthNames[month][0].toLocaleUpperCase() +
                    monthNames[month].slice(1)
                } ${year}`;
                dateStatus.textContent =
                    activeInput === startInput
                        ? "Elegí la fecha de entrada"
                        : "Elegí la fecha de salida";
                daysGrid.replaceChildren();

                for (let index = 0; index < leadingDays; index += 1) {
                    const blankDay = document.createElement("span");
                    blankDay.setAttribute("aria-hidden", "true");
                    daysGrid.append(blankDay);
                }

                for (let day = 1; day <= dayCount; day += 1) {
                    const date = new Date(year, month, day);
                    const button = document.createElement("button");
                    const timestamp = date.getTime();
                    const isStart = startDate && timestamp === startDate.getTime();
                    const isEnd = endDate && timestamp === endDate.getTime();
                    const inRange =
                        startDate &&
                        endDate &&
                        timestamp > startDate.getTime() &&
                        timestamp < endDate.getTime();
                    const isToday = timestamp === today.getTime();

                    button.type = "button";
                    button.className = "amu-date-picker-day";
                    button.textContent = String(day);
                    button.dataset.dateTimestamp = String(timestamp);
                    button.setAttribute("aria-pressed", String(isStart || isEnd));
                    button.setAttribute(
                        "aria-label",
                        `${day} de ${monthNames[month]} de ${year}`
                    );
                    button.disabled =
                        date < minimumDate ||
                        (maximumDate && date > maximumDate);
                    if (isStart) {
                        button.classList.add("is-range-start");
                    }
                    if (isEnd) {
                        button.classList.add("is-range-end");
                    }
                    if (inRange) {
                        button.classList.add("is-in-range");
                    }
                    if (isToday) {
                        button.classList.add("is-today");
                    }
                    daysGrid.append(button);
                }

                const trailingDays = (7 - ((leadingDays + dayCount) % 7)) % 7;
                for (let index = 0; index < trailingDays; index += 1) {
                    const blankDay = document.createElement("span");
                    blankDay.setAttribute("aria-hidden", "true");
                    daysGrid.append(blankDay);
                }

                const currentMonth = new Date(today.getFullYear(), today.getMonth());
                previousButton.disabled = visibleMonth <= currentMonth;
            }

            function openPicker(input) {
                activeInput = input;
                const selectedDate =
                    parseDate(input.value) || parseDate(startInput.value) || new Date();
                visibleMonth = new Date(
                    selectedDate.getFullYear(),
                    selectedDate.getMonth(),
                    1
                );
                picker.hidden = false;
                setExpandedInput();
                renderCalendar();
            }

            function selectDate(date) {
                if (activeInput === startInput) {
                    startInput.value = formatDate(date);
                    const currentEnd = parseDate(endInput.value);
                    if (!currentEnd || currentEnd <= date) {
                        endInput.value = "";
                        activeInput = endInput;
                        visibleMonth = new Date(
                            date.getFullYear(),
                            date.getMonth(),
                            1
                        );
                        updateDateLimits();
                        setExpandedInput();
                        renderCalendar();
                        endInput.focus();
                        return;
                    }
                } else {
                    const currentStart = parseDate(startInput.value);
                    if (!currentStart) {
                        startInput.value = formatDate(date);
                        endInput.value = "";
                        visibleMonth = new Date(
                            date.getFullYear(),
                            date.getMonth(),
                            1
                        );
                        updateDateLimits();
                        renderCalendar();
                        return;
                    }
                    endInput.value = formatDate(date);
                }

                updateDateLimits();
                closePicker(true);
            }

            daysGrid.addEventListener("click", (event) => {
                const dayButton = event.target.closest("[data-date-timestamp]");
                if (dayButton && !dayButton.disabled) {
                    selectDate(new Date(Number(dayButton.dataset.dateTimestamp)));
                }
            });

            [startInput, endInput].forEach((input) => {
                input.addEventListener("focus", () => {
                    if (skipFocusOpen) {
                        skipFocusOpen = false;
                        return;
                    }
                    openPicker(input);
                });
                input.addEventListener("click", () => {
                    if (picker.hidden) {
                        openPicker(input);
                    }
                });
                input.addEventListener("input", () => {
                    updateDateLimits();
                    if (!picker.hidden) {
                        renderCalendar();
                    }
                });
                input.addEventListener("keydown", (event) => {
                    if (event.key === "Escape") {
                        closePicker(true);
                    }
                });
            });

            previousButton.addEventListener("click", () => {
                visibleMonth = new Date(
                    visibleMonth.getFullYear(),
                    visibleMonth.getMonth() - 1,
                    1
                );
                renderCalendar();
            });
            nextButton.addEventListener("click", () => {
                visibleMonth = new Date(
                    visibleMonth.getFullYear(),
                    visibleMonth.getMonth() + 1,
                    1
                );
                renderCalendar();
            });
            clearButton.addEventListener("click", () => {
                startInput.value = "";
                endInput.value = "";
                activeInput = startInput;
                updateDateLimits();
                closePicker(true);
            });
            picker.addEventListener("keydown", (event) => {
                if (event.key === "Escape") {
                    closePicker(true);
                }
            });
            document.addEventListener("click", (event) => {
                if (!dateField.contains(event.target)) {
                    closePicker();
                }
            });

            updateDateLimits();
        });

        const resultsGrid = document.querySelector("[data-results-grid]");
        if (resultsGrid) {
            document.querySelectorAll("[data-results-view]").forEach((button) => {
                button.addEventListener("click", () => {
                    const isGrid = button.dataset.resultsView === "grid";
                    resultsGrid.classList.toggle("amu-property-grid--tiles", isGrid);
                    document
                        .querySelectorAll("[data-results-view]")
                        .forEach((viewButton) => {
                            viewButton.setAttribute(
                                "aria-pressed",
                                String(viewButton === button)
                            );
                        });
                });
            });
        }

        document.querySelectorAll("[data-remove-filter]").forEach((button) => {
            button.addEventListener("click", () => {
                const url = new URL(window.location.href);
                const filter = button.dataset.removeFilter;
                if (filter === "amenity") {
                    const remainingAmenities = url.searchParams
                        .getAll("amenity_ids")
                        .filter((id) => id !== button.dataset.filterValue);
                    url.searchParams.delete("amenity_ids");
                    remainingAmenities.forEach((id) => {
                        url.searchParams.append("amenity_ids", id);
                    });
                } else if (filter === "category") {
                    url.searchParams.delete("category");
                    if (url.pathname.includes("/property/category/")) {
                        url.pathname = "/property";
                    }
                } else if (filter === "property_type") {
                    url.searchParams.delete("property_type");
                }
                url.searchParams.delete("page");
                window.location.assign(url.toString());
            });
        });

        document.querySelectorAll(".amu-search-guests").forEach((occupancy) => {
            const trigger = occupancy.querySelector("[data-occupancy-trigger]");
            const popover = occupancy.querySelector(".amu-occupancy-popover");
            const summary = occupancy.querySelector("[data-occupancy-summary]");
            if (!trigger || !popover || !summary) {
                return;
            }

            const inputFor = (name) =>
                occupancy.querySelector(`[data-occupancy-value="${name}"]`);
            const countFor = (name) =>
                occupancy.querySelector(`[data-occupancy-count="${name}"]`);

            function updateOccupancy() {
                const adults = parseInt(inputFor("adults").value, 10) || 1;
                const children = parseInt(inputFor("children").value, 10) || 0;
                const rooms = parseInt(inputFor("rooms").value, 10) || 1;
                occupancy.querySelector("[data-occupancy-total]").value =
                    String(adults + children);
                countFor("adults").textContent = String(adults);
                countFor("children").textContent = String(children);
                countFor("rooms").textContent = String(rooms);
                summary.textContent =
                    `${adults} ${adults === 1 ? "adulto" : "adultos"} · ` +
                    `${children} ${children === 1 ? "niño" : "niños"} · ` +
                    `${rooms} ${rooms === 1 ? "habitación" : "habitaciones"}`;

                occupancy
                    .querySelectorAll("[data-occupancy-stepper]")
                    .forEach((button) => {
                        const value = parseInt(
                            inputFor(button.dataset.occupancyStepper).value,
                            10
                        );
                        const minimum =
                            button.dataset.occupancyStepper === "children" ? 0 : 1;
                        const maximum =
                            button.dataset.occupancyStepper === "adults" ? 20 : 10;
                        const next = value + parseInt(button.dataset.step, 10);
                        button.disabled = next < minimum || next > maximum;
                    });
            }

            function closePopover() {
                popover.hidden = true;
                trigger.setAttribute("aria-expanded", "false");
            }

            trigger.addEventListener("click", () => {
                const isOpen = trigger.getAttribute("aria-expanded") === "true";
                popover.hidden = isOpen;
                trigger.setAttribute("aria-expanded", String(!isOpen));
            });

            occupancy
                .querySelectorAll("[data-occupancy-stepper]")
                .forEach((button) => {
                    button.addEventListener("click", () => {
                        const input = inputFor(button.dataset.occupancyStepper);
                        const current = parseInt(input.value, 10) || 0;
                        const minimum =
                            button.dataset.occupancyStepper === "children" ? 0 : 1;
                        const maximum =
                            button.dataset.occupancyStepper === "adults" ? 20 : 10;
                        const next =
                            current + parseInt(button.dataset.step, 10);
                        input.value = String(
                            Math.max(minimum, Math.min(maximum, next))
                        );
                        updateOccupancy();
                    });
                });

            occupancy
                .querySelectorAll("[data-occupancy-toggle]")
                .forEach((checkbox) => {
                    checkbox.addEventListener("change", () => {
                        const valueInput = occupancy.querySelector(
                            `[data-occupancy-toggle-value="${checkbox.dataset.occupancyToggle}"]`
                        );
                        valueInput.value = checkbox.checked ? "1" : "0";
                    });
                });

            occupancy
                .querySelector("[data-occupancy-done]")
                .addEventListener("click", closePopover);
            document.addEventListener("click", (event) => {
                if (!occupancy.contains(event.target)) {
                    closePopover();
                }
            });
            document.addEventListener("keydown", (event) => {
                if (event.key === "Escape" && !popover.hidden) {
                    closePopover();
                    trigger.focus();
                }
            });

            updateOccupancy();
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initPropertyFilter);
    } else {
        initPropertyFilter();
    }
})();
