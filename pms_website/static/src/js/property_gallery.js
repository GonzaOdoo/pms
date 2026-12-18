/** @odoo-module **/

const initializePropertyGalleries = () => {
    document.querySelectorAll("[data-property-gallery]").forEach((gallery) => {
        const dialog = gallery.querySelector(".amu-gallery-lightbox");
        const image = gallery.querySelector(".amu-gallery-lightbox-image");
        const count = gallery.querySelector(".amu-gallery-lightbox-count");
        const items = Array.from(
            gallery.querySelectorAll("[data-gallery-src]")
        ).map((item) => ({
            src: item.dataset.gallerySrc,
            alt: item.dataset.galleryAlt || "",
        }));

        if (!dialog || !image || !count || !items.length) {
            return;
        }

        let currentIndex = 0;
        const previousButton = dialog.querySelector("[data-gallery-previous]");
        const nextButton = dialog.querySelector("[data-gallery-next]");

        const showImage = (index) => {
            currentIndex = (index + items.length) % items.length;
            image.src = items[currentIndex].src;
            image.alt = items[currentIndex].alt;
            count.textContent = `${currentIndex + 1} / ${items.length}`;
            previousButton.hidden = items.length < 2;
            nextButton.hidden = items.length < 2;
        };

        gallery.querySelectorAll("[data-gallery-open]").forEach((button) => {
            button.addEventListener("click", () => {
                showImage(Number(button.dataset.galleryIndex));
                dialog.showModal();
            });
        });

        dialog
            .querySelector("[data-gallery-close]")
            .addEventListener("click", () => dialog.close());
        previousButton.addEventListener("click", () =>
            showImage(currentIndex - 1)
        );
        nextButton.addEventListener("click", () =>
            showImage(currentIndex + 1)
        );
        dialog.addEventListener("click", (event) => {
            if (event.target === dialog) {
                dialog.close();
            }
        });
    });
};

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initializePropertyGalleries, {
        once: true,
    });
} else {
    initializePropertyGalleries();
}
