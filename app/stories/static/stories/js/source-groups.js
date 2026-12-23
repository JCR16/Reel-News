/*
 * Source Attribution
 * Reel News team: Expands or collapses lists of story sources.
 */

// Only reveal successfully decoded logos, including images already in cache.
document.querySelectorAll(".source-logo").forEach((logo) => {
    const showLogo = () => { logo.hidden = !logo.naturalWidth; };
    if (logo.complete) {
        showLogo();
    } else {
        logo.addEventListener("load", showLogo, { once: true });
    }
});

document.querySelectorAll(".source-group").forEach((group) => {
    const row = group.querySelector(".source-list");
    const toggle = group.querySelector(".source-view-all");

    function updateToggleVisibility() {
        const expanded = row.classList.contains("is-expanded");
        toggle.hidden = !expanded && row.scrollWidth <= row.clientWidth + 1;
    }

    toggle.addEventListener("click", () => {
        const expanded = row.classList.toggle("is-expanded");
        toggle.setAttribute("aria-expanded", String(expanded));
        toggle.textContent = expanded ? "Show less" : "View all ›";
        updateToggleVisibility();
    });

    updateToggleVisibility();
    new ResizeObserver(updateToggleVisibility).observe(row);
});
