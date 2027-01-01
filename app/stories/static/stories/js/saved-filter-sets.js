(() => {
    const section = document.querySelector("[data-saved-filter-sets]");
    if (!section) return;

    const user = section.dataset.savedFilterUser;
    if (!user) return;
    const endpoint = section.dataset.apiUrl;
    const storageKey = `reelNews.saved.filters.${user}`;
    const limit = Number(section.dataset.limit);
    const popup = section.closest(".filters-popup");
    const dateKeys = [...popup.querySelectorAll("[data-date-filter-options]")]
        .map(group => group.dataset.dateFilterOptions);
    const list = section.querySelector("[data-saved-filter-set-list]");
    const savedCount = section.querySelector("[data-saved-filter-set-count]");
    const setsTabCount = popup.querySelector("[data-sets-tab-count]");
    const filterTabCount = popup.querySelector("[data-filters-tab-count]");
    const tabs = [...popup.querySelectorAll("[data-filters-tab]")];
    const panels = [...popup.querySelectorAll("[data-filters-panel]")];
    const saveButton = section.querySelector("[data-save-current-filters]");
    const emptyHint = section.querySelector("[data-save-filter-set-empty-hint]");
    const context = popup.querySelector("[data-filter-set-context]");
    const contextSavePanel = popup.querySelector("[data-filter-context-save-panel]");
    const contextSaveButton = popup.querySelector("[data-context-save]");
    const contextEmptyHint = popup.querySelector("[data-filter-context-empty-hint]");
    const contextLimitHint = popup.querySelector("[data-filter-context-limit-hint]");
    const contextApplied = popup.querySelector("[data-filter-context-applied]");
    const contextAppliedName = popup.querySelector("[data-filter-context-name]");
    const contextModified = popup.querySelector("[data-filter-context-modified]");
    const contextModifiedName = popup.querySelector("[data-filter-context-modified-name]");
    const contextActions = popup.querySelector("[data-filter-context-actions]");
    const contextError = popup.querySelector("[data-filter-context-error]");
    const form = section.querySelector("[data-save-filter-set-form]");
    const nameInput = section.querySelector("[data-save-filter-set-name]");
    const descriptionInput = section.querySelector("[data-save-filter-set-description]");
    const errorMessage = section.querySelector("[data-save-filter-set-error]");
    const generalMessage = section.querySelector("[data-saved-filter-set-message]");
    const formTitle = section.querySelector("[data-save-filter-set-title]");
    const submitButton = section.querySelector("[data-save-filter-set-submit]");
    const csrfInput = form.querySelector('input[name="csrfmiddlewaretoken"]');
    let filterSets = [];
    let loaded = false;
    let loading = false;
    let saving = false;
    let deleting = false;
    let editingSetId = null;
    let openMenu = null;
    let loadError = "";
    let activeTab = "filters";
    let actionMessage = "";

    function validId(value) {
        const id = String(value ?? "");
        return /^[1-9]\d*$/.test(id) && Number(id) <= 2147483647 ? id : null;
    }

    function readStoredState() {
        try {
            const value = JSON.parse(localStorage.getItem(storageKey));
            return value && typeof value === "object" ? value : null;
        } catch {
            return null;
        }
    }

    const params = new URLSearchParams(location.search);
    const storedState = readStoredState();
    let selectedId = params.has("filter_set")
        ? validId(params.get("filter_set"))
        : validId(storedState?.filterSetId);

    function createMessage(text, className = "filter-placeholder") {
        const message = document.createElement("p");
        message.className = className;
        message.textContent = text;
        return message;
    }

    function categoryNames(category) {
        const options = section.closest(".filters-popup").querySelectorAll(
            `[data-filter-options="${category}"] [data-filter-id]`,
        );
        return new Map([...options].map(option => [option.dataset.filterId, option.dataset.filterName]));
    }

    const topicNames = categoryNames("topics");
    const tagNames = categoryNames("tags");
    const dateLabels = {
        "24h": "Past 24 hours",
        week: "Past week",
        month: "Past month",
        year: "Past year",
    };

    function summarize(configuration) {
        const filters = configuration?.filters ?? {};
        const summary = [];
        for (const [key, label, names] of [
            ["topics", "topics", topicNames],
            ["tags", "tags", tagNames],
        ]) {
            const ids = Array.isArray(filters[key]) ? filters[key] : [];
            if (ids.length === 1) {
                summary.push(names.get(String(ids[0])) || `${label.slice(0, -1)} ${ids[0]}`);
            } else if (ids.length > 1) summary.push(`${ids.length} ${label}`);
        }
        for (const [key, label] of [
            ["publication_date", "Published"],
            ["last_updated", "Updated"],
            ["date_saved", "Saved"],
            ["date_added", "Date added"],
        ]) {
            const state = filters[key];
            if (!state || state.period === "any") continue;
            if (!dateKeys.includes(key)) {
                summary.push("Date added (collections only)");
                continue;
            }
            const range = state.period === "custom"
                ? (state.from && state.to ? `${state.from}–${state.to}` : "Custom range")
                : dateLabels[state.period];
            if (range) summary.push(`${label}: ${range}`);
        }
        if (filters.story_status === "active") summary.push("Active");
        if (filters.story_status === "archived") summary.push("Archived");
        return summary.join(" · ");
    }

    function validIsoDate(value) {
        const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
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

    function hasActiveFilters(configuration) {
        const filters = configuration.filters;
        return Boolean(
            filters.topics.length ||
            filters.tags.length ||
            filters.story_status !== "all" ||
            dateKeys.some(key => {
                const state = filters[key];
                return state.period !== "any" && (
                    state.period !== "custom" ||
                    (validIsoDate(state.from) && validIsoDate(state.to) && state.from <= state.to)
                );
            })
        );
    }

    function activeFilterCount(configuration) {
        const filters = configuration.filters;
        return filters.topics.length + filters.tags.length +
            Number(filters.story_status !== "all") +
            dateKeys.filter(key => {
                const state = filters[key];
                return state.period !== "any" && (
                    state.period !== "custom" ||
                    (validIsoDate(state.from) && validIsoDate(state.to) && state.from <= state.to)
                );
            }).length;
    }

    function filtersForView(configuration) {
        const filters = configuration?.filters ?? {};
        const normalized = {
            topics: [...new Set(Array.isArray(filters.topics) ? filters.topics.map(Number) : [])]
                .filter(id => Number.isSafeInteger(id) && id > 0)
                .sort((left, right) => left - right),
            tags: [...new Set(Array.isArray(filters.tags) ? filters.tags.map(Number) : [])]
                .filter(id => Number.isSafeInteger(id) && id > 0)
                .sort((left, right) => left - right),
        };
        for (const key of dateKeys) {
            const state = filters[key];
            normalized[key] = {
                period: typeof state?.period === "string" ? state.period : "any",
            };
            if (normalized[key].period === "custom") {
                normalized[key].from = typeof state.from === "string" ? state.from : "";
                normalized[key].to = typeof state.to === "string" ? state.to : "";
            }
        }
        normalized.story_status = filters.story_status || "all";
        return { version: configuration?.version, filters: normalized };
    }

    function isModified(filterSet) {
        return JSON.stringify(filtersForView(currentConfiguration())) !==
            JSON.stringify(filtersForView(filterSet.configuration));
    }

    function setActiveTab(tab, focus = false) {
        closeMenu();
        activeTab = tab;
        for (const tabButton of tabs) {
            const selected = tabButton.dataset.filtersTab === tab;
            tabButton.setAttribute("aria-selected", String(selected));
            tabButton.tabIndex = selected ? 0 : -1;
        }
        for (const panel of panels) panel.hidden = panel.dataset.filtersPanel !== tab;
        generalMessage.hidden = !generalMessage.textContent || tab !== "sets";
        contextError.hidden = !actionMessage || tab !== "filters";
        if (focus) tabs.find(tabButton => tabButton.dataset.filtersTab === tab)?.focus();
    }

    function updateSaveControl() {
        const hasFilters = hasActiveFilters(currentConfiguration());
        const canSave = (
            !loaded || loading || saving || deleting
            || filterSets.length >= limit || !hasFilters
        );
        submitButton.disabled = (
            saving || deleting ||
            (editingSetId === null && (
                !loaded || loading || filterSets.length >= limit || !hasFilters
            ))
        );
        saveButton.disabled = canSave;
        contextSaveButton.disabled = canSave;
        emptyHint.hidden = (
            !loaded || loading || hasFilters
        );
        contextEmptyHint.hidden = (
            !loaded || loading || hasFilters
        );
        contextLimitHint.hidden = (
            !loaded || loading || filterSets.length < limit || !hasFilters
        );
    }

    function renderContext(selectedSet, modified) {
        context.hidden = !loaded;
        contextSavePanel.hidden = Boolean(selectedSet);
        contextApplied.hidden = !selectedSet || modified;
        contextModified.hidden = !selectedSet || !modified;
        if (!selectedSet) {
            contextActions.replaceChildren();
            return;
        }
        contextAppliedName.textContent = selectedSet.name;
        contextModifiedName.textContent = selectedSet.name;
        if (modified) renderSetActions(contextActions, selectedSet);
        else contextActions.replaceChildren();
    }

    function renderSetActions(container, filterSet) {
        container.replaceChildren();
        for (const [action, label] of [
            ["revert", "Revert filters"],
            ["update", "Update set"],
            ["save-new", "Save as new set"],
        ]) {
            const button = document.createElement("button");
            button.type = "button";
            button.className = `filter-set-action filter-set-action-${action}`;
            button.dataset.filterSetAction = action;
            if (action === "save-new") {
                const plus = document.createElement("span");
                plus.className = "filter-set-action-plus";
                plus.setAttribute("aria-hidden", "true");
                plus.textContent = "+";
                button.append(plus, document.createTextNode(label));
            } else {
                button.textContent = label;
            }
            button.disabled = saving || deleting;
            if (
                ["update", "save-new"].includes(action) &&
                !hasActiveFilters(currentConfiguration())
            ) {
                button.disabled = true;
                button.title = "Select at least one filter to save a set.";
            }
            if (action === "save-new" && filterSets.length >= limit) {
                button.disabled = true;
                button.title = "You have reached the saved filter set limit.";
            }
            button.addEventListener("click", event => {
                event.preventDefault();
                event.stopPropagation();
                if (action === "revert") revertFilters(filterSet);
                else if (action === "update") updateFilterSetConfiguration(filterSet);
                else openCreateForm();
            });
            container.append(button);
        }
    }

    function renderActiveSet() {
        const selectedSet = filterSets.find(filterSet => String(filterSet.id) === selectedId);
        const modified = selectedSet ? isModified(selectedSet) : false;
        const heading = document.querySelector(".saved-filter-heading");
        if (heading) {
            const link = heading.querySelector(".saved-filter-set-link");
            heading.querySelector(".saved-active-filter-label").hidden = Boolean(selectedSet);
            link.hidden = !selectedSet;
            link.querySelector("span").textContent = selectedSet?.name ?? "";
            heading.querySelector(".saved-filter-modified").hidden = !modified;
        }
        return { selectedSet, modified };
    }

    function render() {
        closeMenu();
        list.replaceChildren();
        savedCount.textContent = String(filterSets.length);
        setsTabCount.textContent = String(filterSets.length);
        filterTabCount.textContent = String(activeFilterCount(currentConfiguration()));
        updateSaveControl();
        const { selectedSet, modified } = renderActiveSet();
        renderContext(selectedSet, modified);

        if (loading) {
            list.append(createMessage("Loading saved filter sets…", "filter-placeholder"));
            return;
        }
        if (!loaded) {
            list.append(createMessage(
                loadError || "Saved filter sets could not be loaded.",
                "filter-placeholder",
            ));
            const retry = document.createElement("button");
            retry.type = "button";
            retry.className = "saved-filter-set-retry";
            retry.textContent = "Try again";
            retry.addEventListener("click", load);
            list.append(retry);
            return;
        }
        if (!filterSets.length) {
            list.append(createMessage("No saved filter sets yet.", "filter-placeholder"));
            return;
        }

        for (const filterSet of filterSets) {
            const card = document.createElement("div");
            card.className = "saved-filter-set-card";
            const isSelected = String(filterSet.id) === selectedId;
            const isSetModified = isSelected && modified;
            card.dataset.selected = String(isSelected);
            card.dataset.modified = String(isSetModified);
            const selectButton = document.createElement("button");
            selectButton.type = "button";
            selectButton.className = "saved-filter-set-select";
            // A collection-only set must not clear the user's All stories filters.
            const filters = filterSet.configuration.filters;
            if (!dateKeys.includes("date_added") && filters.date_added && filters.date_added.period !== "any") {
                selectButton.disabled = !hasActiveFilters(filtersForView(filterSet.configuration));
            }
            selectButton.setAttribute("aria-pressed", String(isSelected));
            selectButton.setAttribute(
                "aria-label",
                isSetModified
                    ? `${filterSet.name}, applied and modified`
                    : `${filterSet.name}${isSelected ? ", applied" : ""}`,
            );
            const copy = document.createElement("span");
            copy.className = "saved-filter-set-copy";
            const name = document.createElement("strong");
            name.className = "saved-filter-set-name";
            name.textContent = filterSet.name;
            const summary = document.createElement("span");
            summary.className = "saved-filter-set-summary";
            const fullSummary = summarize(filterSet.configuration) || "No filters selected";
            summary.textContent = fullSummary;
            summary.setAttribute("aria-label", fullSummary);
            summary.title = fullSummary;
            const check = document.createElement("span");
            check.className = isSetModified
                ? "saved-filter-set-modified"
                : "saved-filter-set-check";
            check.setAttribute("aria-hidden", isSetModified ? "false" : "true");
            check.textContent = isSetModified ? "Modified" : isSelected ? "✓" : "";
            copy.append(name, summary);
            selectButton.append(copy, check);
            selectButton.addEventListener("click", () => select(filterSet));

            const actions = document.createElement("div");
            actions.className = "saved-filter-set-actions";
            const menuButton = document.createElement("button");
            menuButton.type = "button";
            menuButton.className = "saved-filter-set-menu-toggle";
            const menuIcon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
            menuIcon.setAttribute("viewBox", "0 0 24 24");
            menuIcon.setAttribute("aria-hidden", "true");
            for (const x of [4, 12, 20]) {
                const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
                dot.setAttribute("cx", String(x));
                dot.setAttribute("cy", "12");
                dot.setAttribute("r", "1.75");
                menuIcon.append(dot);
            }
            menuButton.append(menuIcon);
            menuButton.setAttribute("aria-label", `Actions for ${filterSet.name}`);
            menuButton.setAttribute("aria-haspopup", "menu");
            menuButton.setAttribute("aria-expanded", "false");
            const menu = document.createElement("div");
            menu.className = "saved-filter-set-menu";
            menu.id = `saved-filter-set-menu-${filterSet.id}`;
            menuButton.setAttribute("aria-controls", menu.id);
            menu.setAttribute("role", "menu");
            menu.hidden = true;
            menu.addEventListener("click", event => event.stopPropagation());
            const editButton = document.createElement("button");
            editButton.type = "button";
            editButton.setAttribute("role", "menuitem");
            editButton.textContent = "Rename / edit details";
            const deleteButton = document.createElement("button");
            deleteButton.type = "button";
            deleteButton.setAttribute("role", "menuitem");
            deleteButton.dataset.deleteFilterSet = "";
            deleteButton.textContent = "Delete set";
            menu.append(editButton, deleteButton);
            actions.append(menuButton, menu);
            card.append(selectButton, actions);
            if (isSetModified) {
                const setActions = document.createElement("div");
                setActions.className = "saved-filter-set-inline-actions";
                renderSetActions(setActions, filterSet);
                card.append(setActions);
            }

            menuButton.addEventListener("click", event => {
                event.preventDefault();
                event.stopPropagation();
                if (openMenu?.menu === menu) closeMenu(true);
                else showMenu(menu, menuButton, editButton);
            });
            editButton.addEventListener("click", event => {
                event.preventDefault();
                event.stopPropagation();
                closeMenu();
                openEditForm(filterSet);
            });
            deleteButton.addEventListener("click", event => {
                event.preventDefault();
                event.stopPropagation();
                closeMenu();
                deleteFilterSet(filterSet);
            });
            list.append(card);
        }
    }

    function closeMenu(returnFocus = false) {
        if (!openMenu) return;
        const { button, menu, home } = openMenu;
        button.setAttribute("aria-expanded", "false");
        menu.hidden = true;
        home.append(menu);
        openMenu = null;
        if (returnFocus) button.focus();
    }

    function showMenu(menu, button, initialItem) {
        closeMenu();
        const home = menu.parentElement;
        // The transformed popup and scroll panel clip fixed descendants.
        document.body.append(menu);
        menu.hidden = false;
        button.setAttribute("aria-expanded", "true");
        openMenu = { button, menu, home };
        const buttonRect = button.getBoundingClientRect();
        const menuRect = menu.getBoundingClientRect();
        menu.style.top = `${Math.max(
            8,
            Math.min(buttonRect.bottom + 4, window.innerHeight - menuRect.height - 8),
        )}px`;
        menu.style.right = `${Math.max(8, window.innerWidth - buttonRect.right)}px`;
        initialItem.focus();
    }

    function setGeneralMessage(message) {
        generalMessage.textContent = message;
        generalMessage.hidden = !message;
    }

    function setActionMessage(message) {
        actionMessage = message;
        generalMessage.textContent = message;
        generalMessage.hidden = !message || activeTab !== "sets";
        contextError.textContent = message;
        contextError.hidden = !message || activeTab !== "filters";
    }

    function setFormMessage(message) {
        errorMessage.textContent = message;
        errorMessage.hidden = !message;
    }

    function setFieldError(field, message) {
        const input = field === "name" ? nameInput : descriptionInput;
        const error = section.querySelector(`[data-field-error="${field}"]`);
        error.textContent = message;
        error.hidden = !message;
        if (message) {
            input.setAttribute("aria-invalid", "true");
            input.setAttribute("aria-describedby", error.id);
        } else {
            input.removeAttribute("aria-invalid");
            input.removeAttribute("aria-describedby");
        }
    }

    function clearFormErrors() {
        setFieldError("name", "");
        setFieldError("description", "");
        setFormMessage("");
        setGeneralMessage("");
    }

    function showApiErrors(data, fallback) {
        const errors = data?.errors ?? {};
        const fieldMessages = {};
        for (const field of ["name", "description"]) {
            fieldMessages[field] = Array.isArray(errors[field]) ? errors[field].join(" ") : "";
            setFieldError(field, fieldMessages[field]);
        }
        const generalErrors = Object.entries(errors)
            .filter(([field]) => !["name", "description"].includes(field))
            .flatMap(([field, messages]) => Array.isArray(messages)
                ? messages.map(message => field.startsWith("configuration")
                    ? message : `${field}: ${message}`)
                : []);
        const hasFieldErrors = Boolean(fieldMessages.name || fieldMessages.description);
        setFormMessage(
            generalErrors.join(" ") || (
                hasFieldErrors ? "" : (data?.error || fallback)
            ),
        );
    }

    function responseMessage(data, fallback) {
        const messages = Object.values(data?.errors ?? {}).flatMap(entries =>
            Array.isArray(entries) ? entries : [],
        );
        return [...new Set(messages)].join(" ") || data?.error || fallback;
    }

    async function readResponse(response) {
        try {
            return await response.json();
        } catch {
            return null;
        }
    }

    function currentConfiguration() {
        const filters = {};
        for (const category of ["topics", "tags"]) {
            const options = section.closest(".filters-popup").querySelectorAll(
                `[data-filter-options="${category}"] [aria-checked="true"]`,
            );
            filters[category] = [...options]
                .map(option => Number(option.dataset.filterId))
                .filter(id => Number.isSafeInteger(id) && id > 0);
        }
        for (const key of dateKeys) {
            const checked = section.closest(".filters-popup").querySelector(
                `[data-date-filter-options="${key}"] input:checked`,
            );
            const state = {
                period: checked?.value || "any",
            };
            if (state.period === "custom") {
                state.from = section.closest(".filters-popup")
                    .querySelector(`[data-date-from="${key}"]`).value;
                state.to = section.closest(".filters-popup")
                    .querySelector(`[data-date-to="${key}"]`).value;
            }
            filters[key] = state;
        }
        filters.story_status = section.closest(".filters-popup")
            .querySelector("[data-story-status-options] input:checked")?.value || "all";
        return { version: 1, filters };
    }

    function openCreateForm() {
        setActiveTab("sets");
        editingSetId = null;
        form.reset();
        formTitle.textContent = "Save current filters";
        submitButton.textContent = "Save set";
        clearFormErrors();
        setActionMessage("");
        form.hidden = false;
        updateSaveControl();
        nameInput.focus();
    }

    function openEditForm(filterSet) {
        editingSetId = validId(filterSet.id);
        form.reset();
        nameInput.value = filterSet.name;
        descriptionInput.value = filterSet.description || "";
        formTitle.textContent = "Rename / edit details";
        submitButton.textContent = "Save changes";
        clearFormErrors();
        setActionMessage("");
        form.hidden = false;
        updateSaveControl();
        nameInput.focus();
    }

    function select(filterSet) {
        setActionMessage("");
        selectedId = validId(filterSet.id);
        render();
        document.dispatchEvent(new CustomEvent("saved-filter-set-apply", {
            detail: {
                filterSetId: selectedId,
                configuration: filterSet.configuration,
            },
        }));
    }

    function revertFilters(filterSet) {
        setActionMessage("");
        document.dispatchEvent(new CustomEvent("saved-filter-set-apply", {
            detail: {
                filterSetId: validId(filterSet.id),
                configuration: filterSet.configuration,
            },
        }));
    }

    async function updateFilterSetConfiguration(filterSet) {
        if (saving || deleting || !window.confirm(
            `Update "${filterSet.name}" with the current filters?`,
        )) return;
        if (!csrfInput?.value) {
            setActionMessage("Unable to update right now. Refresh the page and try again.");
            return;
        }

        const configuration = currentConfiguration();
        // Updating a shared set from All stories must retain its collection rule.
        const added = filterSet.configuration.filters.date_added;
        if (!dateKeys.includes("date_added") && added) configuration.filters.date_added = added;
        saving = true;
        setActionMessage("");
        render();
        try {
            const response = await fetch(`${endpoint}${filterSet.id}/`, {
                method: "PATCH",
                headers: {
                    Accept: "application/json",
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfInput.value,
                },
                credentials: "same-origin",
                body: JSON.stringify({ configuration }),
            });
            const data = await readResponse(response);
            if (!response.ok || !data?.filter_set) {
                setActionMessage(responseMessage(data, "Unable to update this filter set."));
                return;
            }
            filterSets = filterSets.map(item =>
                String(item.id) === String(filterSet.id) ? data.filter_set : item,
            );
            setActionMessage("");
        } catch (error) {
            setActionMessage(error.message || "Unable to update this filter set.");
        } finally {
            saving = false;
            render();
        }
    }

    async function load() {
        if (loading) return;
        loading = true;
        loaded = false;
        render();
        try {
            const response = await fetch(endpoint, {
                headers: { Accept: "application/json" },
                credentials: "same-origin",
                cache: "no-store",
            });
            const data = await readResponse(response);
            if (!response.ok || !Array.isArray(data?.filter_sets)) {
                throw new Error(responseMessage(data, "Try again in a moment."));
            }
            filterSets = data.filter_sets;
            loaded = true;
            loadError = "";
            if (selectedId && !filterSets.some(filterSet => String(filterSet.id) === selectedId)) {
                selectedId = null;
                document.dispatchEvent(new CustomEvent("saved-filter-set-association-change", {
                    detail: { filterSetId: null },
                }));
            }
            setGeneralMessage("");
        } catch (error) {
            filterSets = [];
            loadError = error.message || "Saved filter sets could not be loaded.";
        } finally {
            loading = false;
            render();
        }
    }

    saveButton.addEventListener("click", () => {
        if (!saveButton.disabled) openCreateForm();
    });
    contextSaveButton.addEventListener("click", () => {
        if (!contextSaveButton.disabled) openCreateForm();
    });
    setActiveTab("filters");
    for (const [index, tab] of tabs.entries()) {
        tab.addEventListener("click", () => setActiveTab(tab.dataset.filtersTab));
        tab.addEventListener("keydown", event => {
            if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
            event.preventDefault();
            const nextIndex = event.key === "Home" ? 0
                : event.key === "End" ? tabs.length - 1
                    : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
            setActiveTab(tabs[nextIndex].dataset.filtersTab, true);
        });
    }
    section.querySelector("[data-save-filter-set-cancel]").addEventListener("click", () => {
        form.hidden = true;
        editingSetId = null;
        form.reset();
        clearFormErrors();
    });
    nameInput.addEventListener("input", () => setFieldError("name", ""));
    descriptionInput.addEventListener("input", () => setFieldError("description", ""));
    form.addEventListener("submit", async event => {
        event.preventDefault();
        const isEditing = editingSetId !== null;
        if (saving || deleting) return;
        if (!isEditing && filterSets.length >= limit) {
            setFormMessage(`You can save at most ${limit} filter sets.`);
            return;
        }
        if (!isEditing && !hasActiveFilters(currentConfiguration())) {
            setFormMessage("Select at least one filter to save a set.");
            return;
        }
        if (!nameInput.value.trim()) {
            setFieldError("name", "Enter a name for this filter set.");
            nameInput.focus();
            return;
        }
        if (!csrfInput?.value) {
            setFormMessage("Unable to save right now. Refresh the page and try again.");
            return;
        }

        saving = true;
        submitButton.disabled = true;
        clearFormErrors();
        render();
        try {
            const response = await fetch(
                isEditing ? `${endpoint}${editingSetId}/` : endpoint,
                {
                    method: isEditing ? "PATCH" : "POST",
                    headers: {
                        Accept: "application/json",
                        "Content-Type": "application/json",
                        "X-CSRFToken": csrfInput.value,
                    },
                    credentials: "same-origin",
                    body: JSON.stringify({
                        name: nameInput.value,
                        description: descriptionInput.value.trim() || null,
                        ...(isEditing ? {} : { configuration: currentConfiguration() }),
                    }),
                },
            );
            const data = await readResponse(response);
            if (!response.ok || !data?.filter_set) {
                showApiErrors(data, "Unable to save this filter set.");
                return;
            }
            if (isEditing) {
                filterSets = filterSets.map(filterSet =>
                    String(filterSet.id) === editingSetId ? data.filter_set : filterSet,
                );
                editingSetId = null;
                form.hidden = true;
                form.reset();
                setGeneralMessage("");
                render();
            } else {
                filterSets.push(data.filter_set);
                form.reset();
                form.hidden = true;
                select(data.filter_set);
            }
        } catch (error) {
            setFormMessage(error.message || "Unable to save this filter set.");
        } finally {
            saving = false;
            submitButton.disabled = false;
            render();
        }
    });
    async function deleteFilterSet(filterSet) {
        if (saving || deleting || !window.confirm(`Delete "${filterSet.name}"?`)) return;
        if (!csrfInput?.value) {
            setGeneralMessage("Unable to delete right now. Refresh the page and try again.");
            return;
        }

        deleting = true;
        setActionMessage("");
        updateSaveControl();
        try {
            const response = await fetch(`${endpoint}${filterSet.id}/`, {
                method: "DELETE",
                headers: {
                    Accept: "application/json",
                    "X-CSRFToken": csrfInput.value,
                },
                credentials: "same-origin",
            });
            const data = response.status === 204 ? null : await readResponse(response);
            if (!response.ok) {
                throw new Error(responseMessage(data, "Unable to delete this filter set."));
            }
            filterSets = filterSets.filter(item => String(item.id) !== String(filterSet.id));
            if (String(editingSetId) === String(filterSet.id)) {
                editingSetId = null;
                form.hidden = true;
                form.reset();
            }
            const wasSelected = selectedId === String(filterSet.id);
            if (wasSelected) {
                selectedId = null;
                document.dispatchEvent(new CustomEvent("saved-filter-set-association-change", {
                    detail: { filterSetId: null },
                }));
            }
            setActionMessage("");
            render();
            const focusTarget = list.querySelector(".saved-filter-set-select")
                || section.querySelector(".filter-section-toggle");
            focusTarget?.focus();
        } catch (error) {
            setGeneralMessage(error.message || "Unable to delete this filter set.");
        } finally {
            deleting = false;
            updateSaveControl();
        }
    }

    document.addEventListener("click", event => {
        if (openMenu && !openMenu.menu.contains(event.target) && event.target !== openMenu.button) {
            closeMenu();
        }
    });
    document.addEventListener("keydown", event => {
        if (!openMenu) return;
        if (!openMenu.menu.contains(event.target) && event.target !== openMenu.button) return;
        if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            closeMenu(true);
            return;
        }
        if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
        const items = [...openMenu.menu.querySelectorAll('[role="menuitem"]')];
        if (!items.length) return;
        event.preventDefault();
        event.stopPropagation();
        const index = items.indexOf(event.target);
        const next = event.key === "Home" ? 0
            : event.key === "End" ? items.length - 1
                : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        items[next].focus();
    }, true);
    document.addEventListener("focusin", event => {
        if (openMenu && !openMenu.menu.contains(event.target) && event.target !== openMenu.button) {
            closeMenu();
        }
    });
    for (const panel of panels) {
        panel.addEventListener("scroll", () => closeMenu(), { passive: true });
    }
    window.addEventListener("resize", () => closeMenu());

    document.addEventListener("saved-results", renderActiveSet);
    document.addEventListener("saved-filters-change", event => {
        selectedId = validId(event.detail?.filterSetId);
        render();
    });

    load();
})();
