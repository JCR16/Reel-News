(() => {
    const toggle = document.getElementById("filters-toggle");
    const popup = document.getElementById("filters-popup");
    if (!toggle || !popup) return;

    const savedPage = document.querySelector(".saved-stories[data-saved-user]");
    const savedUser = savedPage?.dataset.savedUser;
    const storageKey = savedUser ? `reelNews.saved.filters.${savedUser}` : null;
    const selected = { topics: new Map(), tags: new Map() };
    const dateCategoryKeys = ["publication_date", "last_updated", "date_saved"];
    if (savedPage?.dataset.collectionId) dateCategoryKeys.push("date_added");
    const datePeriods = new Set(["any", "24h", "week", "month", "year", "custom"]);
    const datePeriodLabels = {
        any: "Any time",
        "24h": "Past 24 hours",
        week: "Past week",
        month: "Past month",
        year: "Past year",
        custom: "Custom range",
    };
    const storyStatusLabels = {
        all: "All stories",
        active: "Active",
        archived: "Archived",
    };
    const storyStatusValues = new Set(Object.keys(storyStatusLabels));
    let selectedStoryStatus = "all";
    let selectedFilterSetId = null;
    const selectedDates = Object.fromEntries(
        dateCategoryKeys.map(key => [key, { period: "any", from: "", to: "" }]),
    );
    const activeCount = toggle.querySelector("[data-filters-active-count]");
    const doneCount = popup.querySelector("[data-filters-done-count]");

    function validIsoDate(value) {
        const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
        if (!match) return false;
        const year = Number(match[1]);
        const month = Number(match[2]);
        const day = Number(match[3]);
        if (year < 1 || month < 1 || month > 12 || day < 1) return false;
        const date = new Date(0);
        date.setUTCHours(0, 0, 0, 0);
        date.setUTCFullYear(year, month - 1, day);
        return date.getUTCFullYear() === year &&
            date.getUTCMonth() === month - 1 &&
            date.getUTCDate() === day;
    }

    function dateRangeError(state) {
        if (state.period !== "custom") return "";
        if (!state.from || !state.to) return "Choose both a start and end date.";
        if (!validIsoDate(state.from) || !validIsoDate(state.to)) return "Choose valid dates.";
        if (state.from > state.to) return "The end date must be on or after the start date.";
        return "";
    }

    function dateFilterIsActive(state) {
        return state.period !== "any" && (!dateRangeError(state) || state.period !== "custom");
    }

    function dateFilterCount() {
        return Object.values(selectedDates).filter(dateFilterIsActive).length;
    }

    function dateRangeSummary(state) {
        return state.period === "custom" && !dateRangeError(state)
            ? `${state.from} – ${state.to}`
            : datePeriodLabels[state.period];
    }

    function copyDateFilters() {
        return Object.fromEntries(Object.entries(selectedDates).map(([key, value]) => [
            key, { period: value.period, from: value.from, to: value.to },
        ]));
    }

    const selectedCount = () =>
        selected.topics.size + selected.tags.size + dateFilterCount() +
        Number(selectedStoryStatus !== "all");

    function readStoredFilters() {
        if (!storageKey) return null;
        try {
            const value = JSON.parse(localStorage.getItem(storageKey));
            return value && typeof value === "object" ? value : null;
        } catch {
            return null;
        }
    }

    function persistFilters() {
        if (!storageKey) return;
        try {
            const state = {
                topicIds: [...selected.topics.keys()],
                tagIds: [...selected.tags.keys()],
                dateFilters: copyDateFilters(),
                storyStatus: selectedStoryStatus,
            };
            if (selectedFilterSetId) state.filterSetId = selectedFilterSetId;
            localStorage.setItem(storageKey, JSON.stringify(state));
        } catch {
            // Browser storage is optional; the URL remains the source of truth.
        }
    }

    function applyFilters() {
        persistFilters();
        document.dispatchEvent(new CustomEvent("saved-filters-change", {
            detail: {
                topicIds: [...selected.topics.keys()],
                tagIds: [...selected.tags.keys()],
                dateFilters: copyDateFilters(),
                storyStatus: selectedStoryStatus,
                filterSetId: selectedFilterSetId,
            },
        }));
    }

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
                applyFilters();
            });
            pills.append(pill);
        }
        summary.textContent = chosen.size ? `${chosen.size} selected` : "All";
    }

    function renderSelections() {
        renderSelection("topics");
        renderSelection("tags");
        for (const key of dateCategoryKeys) renderDateFilter(key);
        renderStoryStatus();
        renderCounts();
    }

    function renderCounts() {
        const count = selectedCount();
        activeCount.textContent = String(count);
        activeCount.hidden = count === 0;
        doneCount.textContent = count ? `· ${count} active ${count === 1 ? "filter" : "filters"}` : "";
    }

    function renderDateFilter(key) {
        const state = selectedDates[key];
        const optionGroup = popup.querySelector(`[data-date-filter-options="${key}"]`);
        const customRange = popup.querySelector(`[data-date-custom="${key}"]`);
        const fromInput = popup.querySelector(`[data-date-from="${key}"]`);
        const toInput = popup.querySelector(`[data-date-to="${key}"]`);
        const errorMessage = popup.querySelector(`[data-date-error="${key}"]`);
        const summary = popup.querySelector(`[data-date-summary="${key}"]`);
        const error = dateRangeError(state);

        for (const radio of optionGroup.querySelectorAll('input[type="radio"]')) {
            radio.checked = radio.value === state.period;
            radio.parentElement.dataset.selected = String(radio.checked);
        }
        customRange.hidden = state.period !== "custom";
        fromInput.value = state.from;
        toInput.value = state.to;
        fromInput.setAttribute("aria-invalid", String(Boolean(error)));
        toInput.setAttribute("aria-invalid", String(Boolean(error)));
        errorMessage.textContent = error;
        errorMessage.hidden = !error;
        summary.textContent = dateRangeSummary(state);
    }

    function renderStoryStatus() {
        const optionGroup = popup.querySelector("[data-story-status-options]");
        const summary = popup.querySelector("[data-story-status-summary]");
        for (const radio of optionGroup.querySelectorAll('input[type="radio"]')) {
            radio.checked = radio.value === selectedStoryStatus;
            radio.parentElement.dataset.selected = String(radio.checked);
        }
        summary.textContent = storyStatusLabels[selectedStoryStatus];
    }

    function clearAllSelections() {
        selected.topics.clear();
        selected.tags.clear();
        for (const state of Object.values(selectedDates)) {
            state.period = "any";
            state.from = "";
            state.to = "";
        }
        selectedStoryStatus = "all";
        selectedFilterSetId = null;
        renderSelections();
        applyFilters();
    }

    function validFilterSetId(value) {
        const id = String(value ?? "");
        return /^[1-9]\d*$/.test(id) && Number(id) <= 2147483647 ? id : null;
    }

    function applySavedFilterSet(detail) {
        const configuration = detail?.configuration;
        const filters = configuration?.filters;
        if (configuration?.version !== 1 || !filters || typeof filters !== "object") return;

        for (const kind of ["topics", "tags"]) {
            selected[kind].clear();
            const ids = Array.isArray(filters[kind]) ? new Set(filters[kind].map(String)) : new Set();
            const options = popup.querySelector(`[data-filter-options="${kind}"]`);
            for (const option of options.querySelectorAll("[data-filter-id]")) {
                if (ids.has(option.dataset.filterId)) {
                    selected[kind].set(option.dataset.filterId, option.dataset.filterName);
                }
            }
        }
        for (const key of dateCategoryKeys) {
            const state = filters[key];
            selectedDates[key] = {
                period: state && datePeriods.has(state.period) ? state.period : "any",
                from: state?.period === "custom" && typeof state.from === "string" ? state.from : "",
                to: state?.period === "custom" && typeof state.to === "string" ? state.to : "",
            };
        }
        selectedStoryStatus = storyStatusValues.has(filters.story_status)
            ? filters.story_status : "all";
        selectedFilterSetId = validFilterSetId(detail.filterSetId);
        renderSelections();
        applyFilters();
    }

    function removeActiveFilter(activeFilter) {
        const section = activeFilter.closest(".saved-active-filters");
        activeFilter.remove();
        if (section && !selectedFilterSetId && !section.querySelector("[data-active-filter], [data-active-date-filter], [data-active-status-filter]")) {
            section.remove();
        }
    }

    const params = new URLSearchParams(location.search);
    const dateParamNames = dateCategoryKeys.flatMap(key => [
        key, `${key}_from`, `${key}_to`,
    ]);
    const hasUrlFilterParameters = ["topic", "tag", "story_status", ...dateParamNames]
        .some(name => params.has(name));
    const storedFilters = readStoredFilters();
    selectedFilterSetId = params.has("filter_set")
        ? validFilterSetId(params.get("filter_set"))
        : hasUrlFilterParameters ? null : validFilterSetId(storedFilters?.filterSetId);
    const hasUrlFilters = hasUrlFilterParameters || params.has("filter_set");
    for (const [kind, parameter, storedKey] of [
        ["topics", "topic", "topicIds"],
        ["tags", "tag", "tagIds"],
    ]) {
        const options = popup.querySelector(`[data-filter-options="${kind}"]`);
        const storedIds = Array.isArray(storedFilters?.[storedKey])
            ? storedFilters[storedKey].map(String) : (storedFilters ? [] : null);
        const requestedIds = hasUrlFilters ? params.getAll(parameter)
            : storedIds ?? null;
        for (const option of options.querySelectorAll("[data-filter-id]")) {
            const id = option.dataset.filterId;
            const checked = requestedIds === null
                ? option.getAttribute("aria-checked") === "true"
                : requestedIds.includes(id);
            if (checked) selected[kind].set(id, option.dataset.filterName);
        }
    }
    for (const key of dateCategoryKeys) {
        const urlHasDateState = [key, `${key}_from`, `${key}_to`].some(name => params.has(name));
        let requested;
        if (hasUrlFilters) {
            const period = params.get(key) ||
                (params.has(`${key}_from`) || params.has(`${key}_to`) ? "custom" : "any");
            requested = {
                period: datePeriods.has(period) ? period : "any",
                from: params.get(`${key}_from`) || "",
                to: params.get(`${key}_to`) || "",
            };
            if (!urlHasDateState) requested = { period: "any", from: "", to: "" };
        } else {
            const stored = storedFilters?.dateFilters?.[key];
            requested = stored && typeof stored === "object"
                ? {
                    period: datePeriods.has(stored.period) ? stored.period : "any",
                    from: typeof stored.from === "string" ? stored.from : "",
                    to: typeof stored.to === "string" ? stored.to : "",
                }
                : { period: "any", from: "", to: "" };
        }
        Object.assign(selectedDates[key], requested);
    }
    const requestedStoryStatus = hasUrlFilters
        ? params.get("story_status") || "all"
        : storedFilters?.storyStatus ?? "all";
    selectedStoryStatus = storyStatusValues.has(requestedStoryStatus)
        ? requestedStoryStatus : "all";
    renderSelections();

    if (hasUrlFilters) {
        const normalizedUrl = new URL(location.href);
        for (const [parameter, kind] of [["topic", "topics"], ["tag", "tags"]]) {
            normalizedUrl.searchParams.delete(parameter);
            for (const id of selected[kind].keys()) normalizedUrl.searchParams.append(parameter, id);
        }
        for (const key of dateCategoryKeys) {
            normalizedUrl.searchParams.delete(key);
            normalizedUrl.searchParams.delete(`${key}_from`);
            normalizedUrl.searchParams.delete(`${key}_to`);
            const state = selectedDates[key];
            if (state.period !== "any") {
                normalizedUrl.searchParams.append(key, state.period);
                if (state.period === "custom") {
                    if (state.from) normalizedUrl.searchParams.append(`${key}_from`, state.from);
                    if (state.to) normalizedUrl.searchParams.append(`${key}_to`, state.to);
                }
            }
        }
        normalizedUrl.searchParams.delete("story_status");
        if (selectedStoryStatus !== "all") {
            normalizedUrl.searchParams.append("story_status", selectedStoryStatus);
        }
        normalizedUrl.searchParams.delete("filter_set");
        if (selectedFilterSetId) {
            normalizedUrl.searchParams.append("filter_set", selectedFilterSetId);
        }
        if (normalizedUrl.search !== location.search) {
            history.replaceState(history.state, "", normalizedUrl);
        }
    }
    persistFilters();
    const pendingCustomRange = Object.values(selectedDates).some(state => state.period === "custom");
    if (!hasUrlFilters && (selectedCount() || pendingCustomRange || selectedFilterSetId)) {
        applyFilters();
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
    popup.querySelector("[data-filters-reset]").addEventListener("click", clearAllSelections);
    document.addEventListener("saved-filter-set-apply", event => {
        applySavedFilterSet(event.detail);
    });
    document.addEventListener("saved-filter-set-association-change", event => {
        selectedFilterSetId = validFilterSetId(event.detail?.filterSetId);
        applyFilters();
    });

    for (const kind of ["topics", "tags"]) {
        const options = popup.querySelector(`[data-filter-options="${kind}"]`);
        popup.querySelector(`[data-filter-clear="${kind}"]`).addEventListener("click", () => {
            selected[kind].clear();
            renderSelection(kind);
            renderCounts();
            applyFilters();
        });

        const noMatches = document.createElement("p");
        noMatches.className = "filter-empty";
        noMatches.textContent = `No ${kind} match your search.`;
        noMatches.hidden = true;
        options.append(noMatches);

        const search = popup.querySelector(`[data-filter-search="${kind}"]`);
        function filterOptions() {
            const query = search.value.trim().toLocaleLowerCase();
            let visible = 0;
            for (const option of options.querySelectorAll("[data-filter-id]")) {
                const matches = option.dataset.filterName.toLocaleLowerCase().includes(query);
                option.hidden = !matches;
                if (matches) visible += 1;
            }
            noMatches.hidden = !query || visible > 0;
        }
        search.addEventListener("input", filterOptions);
        popup.querySelector(`[data-clear-search="${kind}"]`).addEventListener("click", () => {
            search.value = "";
            filterOptions();
            search.focus();
        });

        for (const option of options.querySelectorAll("[data-filter-id]")) {
            option.addEventListener("click", () => {
                const id = option.dataset.filterId;
                if (selected[kind].has(id)) selected[kind].delete(id);
                else selected[kind].set(id, option.dataset.filterName);
                renderSelection(kind);
                renderCounts();
                applyFilters();
            });
        }
    }

    for (const key of dateCategoryKeys) {
        const optionGroup = popup.querySelector(`[data-date-filter-options="${key}"]`);
        for (const radio of optionGroup.querySelectorAll('input[type="radio"]')) {
            radio.addEventListener("change", () => {
                selectedDates[key].period = radio.value;
                renderDateFilter(key);
                renderCounts();
                applyFilters();
            });
        }
        for (const [selector, property] of [
            [`[data-date-from="${key}"]`, "from"],
            [`[data-date-to="${key}"]`, "to"],
        ]) {
            popup.querySelector(selector).addEventListener("change", event => {
                selectedDates[key][property] = event.target.value;
                renderDateFilter(key);
                renderCounts();
                applyFilters();
            });
        }
    }

    const storyStatusOptions = popup.querySelector("[data-story-status-options]");
    for (const radio of storyStatusOptions.querySelectorAll('input[type="radio"]')) {
        radio.addEventListener("change", () => {
            selectedStoryStatus = storyStatusValues.has(radio.value) ? radio.value : "all";
            renderStoryStatus();
            renderCounts();
            applyFilters();
        });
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

    const clickedOutside = window.trackBackdrop(target => !popup.hidden && !popup.contains(target) && !toggle.contains(target));
    document.addEventListener("click", event => {
        if (event.target.closest(".saved-filter-set-link")) {
            setOpen(true);
            const setsTab = popup.querySelector('[data-filters-tab="sets"]');
            setsTab.click();
            setsTab.focus();
            return;
        }
        const activeStatusFilter = event.target.closest("[data-active-status-filter]");
        if (activeStatusFilter) {
            event.preventDefault();
            event.stopPropagation();
            selectedStoryStatus = "all";
            renderStoryStatus();
            renderCounts();
            applyFilters();
            removeActiveFilter(activeStatusFilter);
            return;
        }
        const activeDateFilter = event.target.closest("[data-active-date-filter]");
        if (activeDateFilter) {
            event.preventDefault();
            event.stopPropagation();
            const key = activeDateFilter.dataset.activeDateFilter;
            if (key in selectedDates) {
                selectedDates[key].period = "any";
                selectedDates[key].from = "";
                selectedDates[key].to = "";
                renderDateFilter(key);
                renderCounts();
                applyFilters();
                removeActiveFilter(activeDateFilter);
            }
            return;
        }
        const activeFilter = event.target.closest("[data-active-filter]");
        if (activeFilter) {
            event.preventDefault();
            event.stopPropagation();
            const kind = activeFilter.dataset.filterCategory;
            if (kind in selected) {
                selected[kind].delete(activeFilter.dataset.filterId);
                renderSelection(kind);
                renderCounts();
                applyFilters();
                removeActiveFilter(activeFilter);
            }
            return;
        }
        const clearActiveFilters = event.target.closest("[data-clear-active-filters]");
        if (clearActiveFilters) {
            event.preventDefault();
            event.stopPropagation();
            clearActiveFilters.closest(".saved-active-filters")?.remove();
            clearAllSelections();
            return;
        }
        if (!popup.hidden && !popup.contains(event.target) && !toggle.contains(event.target) &&
            (!event.detail || clickedOutside())) {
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
