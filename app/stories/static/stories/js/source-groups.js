/*
 * Source Attribution
 * Reel News team: Expands or collapses lists of story sources.
 */

// Leave the full list readable when JavaScript is unavailable.
const tagToggle = document.querySelector(".tag-toggle-item button");
if (tagToggle) {
    const overflow = document.querySelectorAll(".story-tags > li:nth-child(n+4):not(.tag-toggle-item)");
    const count = tagToggle.textContent;
    const label = tagToggle.getAttribute("aria-label");
    function showTags(expanded) {
        overflow.forEach(tag => { tag.hidden = !expanded; });
        tagToggle.setAttribute("aria-expanded", String(expanded));
        tagToggle.setAttribute("aria-label", expanded ? "Show fewer tags" : label);
        tagToggle.textContent = expanded ? "Show less" : count;
    }
    showTags(false);
    tagToggle.parentElement.hidden = false;
    tagToggle.addEventListener("click", () => showTags(tagToggle.getAttribute("aria-expanded") !== "true"));
}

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
