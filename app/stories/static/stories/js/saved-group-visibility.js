// Each expanded section reveals two responsive rows at a time.
(() => {
    const results = document.querySelector(".saved-results");
    if (!results) return;

    const user = results.closest(".saved-stories").dataset.savedUser;
    const storageKey = `reelNews.saved.visibility.${user}`;
    const visibility = new Map();

    function loadVisibility(reset = false) {
        try {
            if (reset) sessionStorage.removeItem(storageKey);
            const saved = JSON.parse(sessionStorage.getItem(storageKey)) || {};
            visibility.clear();
            for (const [id, count] of Object.entries(saved)) {
                if (count === "all" || (Number.isSafeInteger(count) && count > 1)) {
                    visibility.set(id, count);
                }
            }
        } catch {
            // Keep the in-page state when browser storage is unavailable.
        }
    }

    function rememberVisibility(id, batches) {
        if (batches === 1) visibility.delete(id);
        else visibility.set(id, batches);
        try {
            sessionStorage.setItem(storageKey, JSON.stringify(Object.fromEntries(visibility)));
        } catch {
            // The current page can still switch groups without storage.
        }
    }

    function bindGroup(controls) {
        const section = controls.closest(".saved-section");
        const id = section.dataset.groupId;
        const grid = section.querySelector(".saved-stories-grid");
        const cards = [...grid.children];
        const status = controls.querySelector('[role="status"]');
        const more = controls.querySelector('[data-reveal="more"]');
        const all = controls.querySelector('[data-reveal="all"]');
        const less = controls.querySelector('[data-reveal="less"]');
        let visible = cards.length;

        function render() {
            const batches = visibility.get(id) ?? 1;
            visible = batches === "all" ? cards.length : Math.min(cards.length, batches * batchSize);
            cards.forEach((card, index) => { card.hidden = index >= visible; });
            controls.hidden = cards.length <= batchSize;
            more.disabled = all.disabled = visible === cards.length;
            less.disabled = visible <= batchSize;
            status.textContent = `${visible} of ${cards.length} stories`;
        }

        controls.addEventListener("click", event => {
            const action = event.target.closest("[data-reveal]:enabled")?.dataset.reveal;
            if (!action) return;
            const firstNewCard = cards[visible];
            const batches = visibility.get(id) ?? 1;
            rememberVisibility(id, action === "less" ? 1 : action === "all" ? "all" : batches + 1);
            render();
            if (action === "less") {
                const heading = section.querySelector("summary");
                heading.focus({ preventScroll: true });
                heading.scrollIntoView({ block: "nearest" });
            } else {
                firstNewCard.querySelector("h2 a").focus({ preventScroll: true });
            }
        });
        return render;
    }

    let batchSize;
    let groups;
    function resize() {
        if (!groups.length) return;
        const grid = results.querySelector(".saved-stories-grid");
        const nextSize = 2 * Number(getComputedStyle(grid).getPropertyValue("--saved-columns") || 2);
        if (nextSize === batchSize) return;
        batchSize = nextSize;
        groups.forEach(render => render());
    }
    function initialize() {
        groups = [...results.querySelectorAll(".saved-visibility")].map(bindGroup);
        batchSize = null;
        resize();
    }
    loadVisibility(performance.getEntriesByType("navigation")[0]?.type === "reload");
    initialize();
    window.addEventListener("pageshow", event => {
        if (!event.persisted) return;
        loadVisibility();
        groups.forEach(render => render());
    });
    results.addEventListener("saved-results", initialize);
    window.addEventListener("resize", resize);
})();
