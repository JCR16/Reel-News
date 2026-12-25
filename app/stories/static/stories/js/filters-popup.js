(() => {
    const toggle = document.getElementById("filters-toggle");
    const popup = document.getElementById("filters-popup");
    if (!toggle || !popup) return;

    // Keep selections local to this popup until actual story filtering is introduced.
    const selected = { topics: new Map(), tags: new Map() };
    const selectedCount = () => selected.topics.size + selected.tags.size;
    const activeCount = toggle.querySelector("[data-filters-active-count]");
    const doneCount = popup.querySelector("[data-filters-done-count]");

    function renderSelection(kind) {
        const chosen = selected[kind];
        const options = popup.querySelector(`[data-filter-options="${kind}"]`);
        const selectedHeader = popup.querySelector(`[data-filter-selected-header="${kind}"]`);
        const pills = popup.querySelector(`[data-filter-selected="${kind}"]`);
        const summary = popup.querySelector(`[data-filter-section="${kind}"] [data-filter-summary]`);

        selectedHeader.hidden = chosen.size === 0;
        for (const option of options.querySelectorAll("[data-filter-id]")) {
            option.setAttribute("aria-checked", String(chosen.has(option.dataset.filterId)));
        }
        pills.replaceChildren();
        for (const [id, name] of chosen) {
            const pill = document.createElement("button");
            pill.type = "button";
            pill.className = "filter-selected-pill";
            pill.setAttribute("aria-label", `Remove ${name} from ${kind}`);
            const label = document.createElement("span");
            label.textContent = name;
            const remove = document.createElement("span");
            remove.setAttribute("aria-hidden", "true");
            remove.textContent = "×";
            pill.append(label, remove);
            pill.addEventListener("click", event => {
                event.stopPropagation();
                chosen.delete(id);
                renderSelection(kind);
                renderCounts();
            });
            pills.append(pill);
        }
        summary.textContent = chosen.size ? `${chosen.size} selected` : "All";
    }

    function renderCounts() {
        const count = selectedCount();
        activeCount.textContent = String(count);
        activeCount.hidden = count === 0;
        doneCount.textContent = count ? `· ${count} active ${count === 1 ? "filter" : "filters"}` : "";
    }

    function setOpen(open, restoreFocus = false) {
        popup.hidden = !open;
        toggle.setAttribute("aria-expanded", String(open));
        if (!open && restoreFocus) {
            toggle.focus();
        }
    }

    toggle.addEventListener("click", () => setOpen(popup.hidden));
    popup.querySelector("[data-filters-close]").addEventListener("click", () => setOpen(false, true));
    popup.querySelector("[data-filters-done]").addEventListener("click", () => setOpen(false, true));
    popup.querySelector("[data-filters-reset]").addEventListener("click", () => {
        selected.topics.clear();
        selected.tags.clear();
        renderSelection("topics");
        renderSelection("tags");
        renderCounts();
    });

    for (const kind of ["topics", "tags"]) {
        const options = popup.querySelector(`[data-filter-options="${kind}"]`);
        popup.querySelector(`[data-filter-clear="${kind}"]`).addEventListener("click", () => {
            selected[kind].clear();
            renderSelection(kind);
            renderCounts();
        });

        const noMatches = document.createElement("p");
        noMatches.className = "filter-empty";
        noMatches.textContent = `No ${kind} match your search.`;
        noMatches.hidden = true;
        options.append(noMatches);

        popup.querySelector(`[data-filter-search="${kind}"]`).addEventListener("input", event => {
            const query = event.target.value.trim().toLocaleLowerCase();
            let visible = 0;
            for (const option of options.querySelectorAll("[data-filter-id]")) {
                const matches = option.dataset.filterName.toLocaleLowerCase().includes(query);
                option.hidden = !matches;
                if (matches) visible += 1;
            }
            noMatches.hidden = !query || visible > 0;
        });

        for (const option of options.querySelectorAll("[data-filter-id]")) {
            option.addEventListener("click", () => {
                const id = option.dataset.filterId;
                if (selected[kind].has(id)) selected[kind].delete(id);
                else selected[kind].set(id, option.dataset.filterName);
                renderSelection(kind);
                renderCounts();
            });
        }
    }

    const sectionToggles = [...popup.querySelectorAll(".filter-section-toggle")];
    for (const sectionToggle of sectionToggles) {
        sectionToggle.addEventListener("click", () => {
            const expanded = sectionToggle.getAttribute("aria-expanded") !== "true";
            for (const otherToggle of sectionToggles) {
                const otherExpanded = otherToggle === sectionToggle && expanded;
                otherToggle.setAttribute("aria-expanded", String(otherExpanded));
                popup.querySelector(`#${otherToggle.getAttribute("aria-controls")}`).hidden = !otherExpanded;
            }
        });
    }

    document.addEventListener("click", event => {
        if (!popup.hidden && !popup.contains(event.target) && !toggle.contains(event.target)) {
            setOpen(false);
        }
    });
    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !popup.hidden) {
            event.preventDefault();
            setOpen(false, true);
        }
    });
})();
