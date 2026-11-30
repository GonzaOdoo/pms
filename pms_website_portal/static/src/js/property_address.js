document.querySelectorAll(".ts-country-select").forEach((countrySelect) => {
    const form = countrySelect.closest("form");
    const stateSelect = form.querySelector(".ts-state-select");
    const errorMessage = form.querySelector(".ts-location-error");

    countrySelect.addEventListener("change", async () => {
        stateSelect.replaceChildren(new Option("Seleccionar estado/provincia", ""));
        stateSelect.disabled = true;
        errorMessage.hidden = true;

        if (!countrySelect.value) {
            return;
        }

        try {
            const response = await fetch(
                `${countrySelect.dataset.statesUrl}?country_id=${encodeURIComponent(countrySelect.value)}`,
                { credentials: "same-origin", headers: { Accept: "application/json" } }
            );
            if (!response.ok) {
                throw new Error("No se pudieron cargar los estados/provincias.");
            }
            const states = await response.json();
            if (!Array.isArray(states)) {
                throw new Error("Respuesta inválida al cargar los estados/provincias.");
            }

            states.forEach((state) => {
                stateSelect.add(new Option(state.name, state.id));
            });
            stateSelect.disabled = states.length === 0;
        } catch {
            errorMessage.hidden = false;
        }
    });
});
