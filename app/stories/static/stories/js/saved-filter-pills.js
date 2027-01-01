// Measure the rendered labels so the collapsed row also fits its overflow button.
(() => {
    const panel = document.getElementById("stories-panel");
    if (!panel) return;

    let list;
    let expanded = false;
    let lastWidth;

    function layout() {
        if (!list) return;
        const width = list.getBoundingClientRect().width;
        if (!width) return; // The Collections tab is active.
        lastWidth = width;
        const pills = [...list.querySelectorAll(".saved-active-filter")];
        const toggle = list.querySelector(".saved-filter-overflow");
        const label = toggle.querySelector("span");
        toggle.setAttribute("aria-expanded", String(expanded));
        const gap = parseFloat(getComputedStyle(list).columnGap);
        for (const pill of pills) {
            pill.hidden = false;
            pill.style.removeProperty("max-width");
        }

        const widths = pills.map(pill => pill.getBoundingClientRect().width);
        let used = widths.reduce((sum, size) => sum + size + gap, 0);
        if (used - gap <= width) {
            expanded = false;
            toggle.hidden = true;
            toggle.setAttribute("aria-expanded", "false");
            return;
        }

        toggle.hidden = false;
        if (expanded) {
            label.textContent = "Show less";
            return;
        }

        // Only remeasure the button when the digit count changes.
        let visible = pills.length;
        let digits = 0;
        let reserved;
        do {
            used -= widths[--visible] + gap;
            const hidden = pills.length - visible;
            if (String(hidden).length !== digits) {
                digits = String(hidden).length;
                label.textContent = `+${hidden} more`;
                reserved = toggle.getBoundingClientRect().width;
            }
        } while (visible > 1 && used + reserved > width);

        // A very long first label still leaves room for the overflow button.
        if (used + reserved > width) pills[0].style.maxWidth = `${width - reserved - gap}px`;
        for (const pill of pills.slice(visible)) pill.hidden = true;
        label.textContent = `+${pills.length - visible} more`;
    }

    const resize = new ResizeObserver(() => {
        if (list && list.getBoundingClientRect().width !== lastWidth) layout();
    });
    const removals = new MutationObserver(layout);
    function bindList() {
        resize.disconnect();
        removals.disconnect();
        list = panel.querySelector(".saved-active-filter-list");
        if (!list) {
            expanded = false;
            return;
        }
        lastWidth = null;
        resize.observe(list);
        removals.observe(list, { childList: true });
        layout();
    }

    panel.addEventListener("click", event => {
        if (!event.target.closest(".saved-filter-overflow")) return;
        expanded = !expanded;
        layout();
    });
    panel.addEventListener("saved-results", bindList);
    bindList();
    document.fonts.ready.then(layout);
})();
