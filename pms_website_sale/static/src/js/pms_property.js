// Copyright (c) 2021 Gray Matter Logic
// License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import {createCalendar, fromIso, toIso} from "@pms_website_sale/js/booking_calendar";

(function () {
    "use strict";

    // The search forms send dd/mm/yyyy; the calendar works with ISO dates.
    function inputToIso(input) {
        const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(input.value.trim());
        const iso = match ? `${match[3]}-${match[2]}-${match[1]}` : "";
        return iso && toIso(fromIso(iso)) === iso ? iso : "";
    }

    function setupSearchDates(dateRange) {
        const inputs = [...dateRange.querySelectorAll("[data-calendar]")];
        const [startInput, endInput] = inputs;
        const state = {start: inputToIso(startInput), end: inputToIso(endInput)};
        if (!state.start || state.end <= state.start) {
            state.end = "";
        }
        const calendar = createCalendar(
            state,
            () => {
                for (const input of inputs) {
                    const iso = state[input.dataset.calendar];
                    input.value = iso.split("-").reverse().join("/");
                }
            },
            dateRange
        );
        for (const input of inputs) {
            input.addEventListener("click", () => calendar.open(input));
            input.addEventListener("keydown", (event) => {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    calendar.open(input);
                }
            });
        }
    }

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

        document.querySelectorAll(".amu-date-range").forEach(setupSearchDates);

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

        const sortSelect = document.querySelector("[data-results-sort]");
        if (sortSelect) {
            sortSelect.addEventListener("change", () => {
                sortSelect.form.requestSubmit();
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

            // Only the results page has the "¿Con quién vas?" shortcuts.
            const travelButtons = occupancy.closest("#amu-results-search")
                ? [...document.querySelectorAll("[data-travel-type]")]
                : [];

            function travelType(adults, children) {
                if (children > 0) {
                    return "fam";
                }
                const work = occupancy.querySelector(
                    '[data-occupancy-toggle-value="work"]'
                );
                if (work.value === "1") {
                    return "tra";
                }
                if (adults >= 10) {
                    return "gru";
                }
                return adults > 2 ? "ami" : adults === 2 ? "par" : "";
            }

            function setToggle(name, checked) {
                occupancy.querySelector(
                    `[data-occupancy-toggle="${name}"]`
                ).checked = checked;
                occupancy.querySelector(
                    `[data-occupancy-toggle-value="${name}"]`
                ).value = checked ? "1" : "0";
            }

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
                const selectedType = travelType(adults, children);
                for (const button of travelButtons) {
                    button.setAttribute(
                        "aria-pressed",
                        String(button.dataset.travelType === selectedType)
                    );
                }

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
                        setToggle(checkbox.dataset.occupancyToggle, checkbox.checked);
                        updateOccupancy();
                    });
                });

            for (const button of travelButtons) {
                button.addEventListener("click", () => {
                    inputFor("adults").value = button.dataset.adults;
                    inputFor("children").value = button.dataset.children;
                    inputFor("rooms").value = "1";
                    setToggle("work", button.dataset.work === "1");
                    updateOccupancy();
                });
            }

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
