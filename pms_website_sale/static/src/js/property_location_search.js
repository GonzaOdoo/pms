(function () {
    "use strict";

    let locationsPromise;

    function loadLocations(url) {
        if (!locationsPromise) {
            locationsPromise = fetch(url, {
                credentials: "same-origin",
                headers: { Accept: "application/json" },
            })
                .then((response) => {
                    if (!response.ok) {
                        throw new Error("No se pudieron cargar los destinos.");
                    }
                    return response.json();
                })
                .catch((error) => {
                    locationsPromise = undefined;
                    throw error;
                });
        }
        return locationsPromise;
    }

    document.querySelectorAll("[data-location-search]").forEach((input) => {
        const form = input.closest("form");
        const field = input.closest(".amu-search-destination");
        const suggestions = field.querySelector("[data-location-suggestions]");
        const countryInput = form.querySelector('[name="location_country_id"]');
        const stateInput = form.querySelector('[name="location_state_id"]');
        const cityInput = form.querySelector('[name="location_city"]');
        let locations;

        function closeSuggestions() {
            suggestions.hidden = true;
            input.setAttribute("aria-expanded", "false");
        }

        function renderSuggestions(query) {
            const normalizedQuery = query.trim().toLocaleLowerCase();
            const matches = locations.filter((location) =>
                location.label.toLocaleLowerCase().includes(normalizedQuery)
            );
            suggestions.replaceChildren();

            if (!matches.length) {
                closeSuggestions();
                return;
            }

            matches.forEach((location) => {
                const option = document.createElement("button");
                option.type = "button";
                option.className = "amu-location-suggestion";
                option.textContent = location.label;
                option.addEventListener("click", () => {
                    input.value = location.label;
                    countryInput.value = String(location.country_id);
                    stateInput.value = String(location.state_id || "");
                    cityInput.value = location.city;
                    closeSuggestions();
                });
                suggestions.append(option);
            });

            suggestions.hidden = false;
            input.setAttribute("aria-expanded", "true");
        }

        input.addEventListener("focus", async () => {
            try {
                locations = await loadLocations(input.dataset.locationsUrl);
                if (document.activeElement === input) {
                    renderSuggestions(input.value);
                }
            } catch {
                suggestions.textContent =
                    "No se pudieron cargar los destinos. Podés escribir una ciudad.";
                suggestions.hidden = false;
                input.setAttribute("aria-expanded", "true");
            }
        });

        input.addEventListener("input", () => {
            countryInput.value = "";
            stateInput.value = "";
            cityInput.value = "";
            if (locations) {
                renderSuggestions(input.value);
            }
        });

        input.addEventListener("keydown", (event) => {
            if (event.key === "ArrowDown" && !suggestions.hidden) {
                const firstOption = suggestions.querySelector("button");
                if (firstOption) {
                    event.preventDefault();
                    firstOption.focus();
                }
            } else if (event.key === "Escape") {
                closeSuggestions();
            }
        });
    });

    document.addEventListener("click", (event) => {
        document.querySelectorAll("[data-location-search]").forEach((input) => {
            const field = input.closest(".amu-search-destination");
            if (!field.contains(event.target)) {
                field
                    .querySelector("[data-location-suggestions]")
                    .setAttribute("hidden", "hidden");
                input.setAttribute("aria-expanded", "false");
            }
        });
    });
})();
