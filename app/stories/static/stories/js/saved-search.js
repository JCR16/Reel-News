(() => {
    const storageKey = (kind, user) => `reelNews.saved.${kind}.${user}`;
    const storageFor = kind => kind === "position" ? sessionStorage : localStorage;
    function read(kind, user) {
        try {
            const storage = storageFor(kind);
            return JSON.parse(storage.getItem(storageKey(kind, user)));
        } catch {
            return null;
        }
    }
    function write(kind, user, value) {
        try {
            const storage = storageFor(kind);
            storage.setItem(storageKey(kind, user), JSON.stringify(value));
        } catch {
            // Browser storage is optional.
        }
    }

    const links = [...document.querySelectorAll("a[data-saved-return]")].map(link => ({
        link, fallback: new URL(link.href),
    }));
    function updateLinks() {
        for (const { link, fallback } of links) {
            const state = read("position", link.dataset.savedReturn);
            const url = new URL(fallback);
            if (typeof state?.query === "string" &&
                new URLSearchParams(state.query).get("filter") === "saved") {
                url.search = state.query;
            }
            if (fallback.searchParams.get("tab") === "collections") url.searchParams.set("tab", "collections");
            const group = read("group", link.dataset.savedReturn);
            if (typeof group === "string" && group) url.searchParams.set("group", group);
            link.href = url.href;
        }
    }
    window.addEventListener("pageshow", updateLinks);
    updateLinks();

    const page = document.querySelector(".saved-stories[data-saved-user]");
    const user = page?.dataset.savedUser;
    if (!user) return;
    const storyPanel = page.querySelector("#stories-panel");
    const inCollection = Boolean(page.dataset.collectionId);
    const browseFields = ["q", "scope", "sort", "direction"];

    function restore() {
        if (storyPanel.hidden) return;
        const current = history.state?.savedStories;
        const previous = read("position", user);
        const state = current?.user === user ? current : previous;
        if (state?.query === location.search && Number.isFinite(state.top)) {
            window.scrollTo(0, state.top);
        }
    }
    function save() {
        const top = storyPanel.hidden ? history.state?.savedStories?.top ?? 0 : window.scrollY;
        const state = { user, query: location.search, top };
        history.replaceState({ ...history.state, savedStories: state }, "");
        // Return links use the latest grouping choice independently of the search.
        const returnUrl = new URL(location.href);
        if (inCollection) {
            const preferences = Object.fromEntries(browseFields.map(key => [key, returnUrl.searchParams.get(key)]));
            write("browse", user, preferences);
        }
        returnUrl.searchParams.delete("group");
        write("position", user, { ...state, query: returnUrl.search });
    }
    window.addEventListener("pageshow", () => {
        restore();
        save();
        updateLinks();
    });
    window.addEventListener("pagehide", save);

    const form = page.querySelector(".saved-search");
    const input = form.elements.q;
    const scope = form.elements.scope;
    const picker = form.querySelector(".saved-scope");
    const choices = [...picker.querySelectorAll("[data-scope]")];
    const labels = new Map(choices.map(button => [button.dataset.scope, button.querySelector("strong").textContent]));
    const fields = [...labels.keys()].filter(key => key !== "all");
    const dateFilterKeys = ["publication_date", "last_updated", "date_saved"];
    if (inCollection) dateFilterKeys.push("date_added");
    function normalize(keys) {
        const selected = fields.filter(key => keys.includes(key));
        return keys.includes("all") || !selected.length || selected.length === fields.length
            ? ["all"] : selected;
    }
    function showScopes(keys) {
        const selected = normalize(keys);
        scope.value = selected.join(",");
        const summary = picker.querySelector("summary");
        const names = selected.map(key => labels.get(key));
        summary.setAttribute("aria-label", "Search within " + names.join(", "));
        summary.querySelector("span").textContent = selected.length > 1
            ? selected.length + " fields" : (scope.value === "all" ? "All" : names[0]);
        for (const button of choices) {
            button.setAttribute("aria-checked", String(selected.includes(button.dataset.scope)));
            if (button.dataset.scope === (selected.length > 1 ? "all" : scope.value)) {
                input.placeholder = button.dataset.placeholder;
            }
        }
    }

    function dateFiltersFromParams(params) {
        return Object.fromEntries(dateFilterKeys.map(key => {
            const period = params.get(key) ||
                (params.has(`${key}_from`) || params.has(`${key}_to`) ? "custom" : "any");
            return [key, {
                period,
                from: params.get(`${key}_from`) || "",
                to: params.get(`${key}_to`) || "",
            }];
        }));
    }

    function dateFiltersFromForm(formData) {
        return Object.fromEntries(dateFilterKeys.map(key => [key, {
            period: formData.get(key) || "any",
            from: formData.get(`${key}_from`) || "",
            to: formData.get(`${key}_to`) || "",
        }]));
    }

    function setFilterFields(topicIds, tagIds, dateFilters, storyStatus = "all", filterSetId = null) {
        const names = ["topic", "tag", "story_status", "filter_set", ...dateFilterKeys.flatMap(key => [
            key, `${key}_from`, `${key}_to`,
        ])];
        form.querySelectorAll(names.map(name => `input[name="${name}"]`).join(", "))
            .forEach(field => field.remove());
        for (const [name, ids] of [["topic", topicIds], ["tag", tagIds]]) {
            for (const id of ids) {
                const field = document.createElement("input");
                field.type = "hidden";
                field.name = name;
                field.value = id;
                form.append(field);
            }
        }
        if (storyStatus !== "all") {
            const field = document.createElement("input");
            field.type = "hidden";
            field.name = "story_status";
            field.value = storyStatus;
            form.append(field);
        }
        if (filterSetId) {
            const field = document.createElement("input");
            field.type = "hidden";
            field.name = "filter_set";
            field.value = filterSetId;
            form.append(field);
        }
        for (const key of dateFilterKeys) {
            const state = dateFilters?.[key] ?? { period: "any", from: "", to: "" };
            if (state.period === "any") continue;
            const values = [[key, state.period]];
            if (state.period === "custom") {
                if (state.from) values.push([`${key}_from`, state.from]);
                if (state.to) values.push([`${key}_to`, state.to]);
            }
            for (const [name, value] of values) {
                const field = document.createElement("input");
                field.type = "hidden";
                field.name = name;
                field.value = value;
                form.append(field);
            }
        }
    }

    const results = page.querySelector(".saved-results");
    const grouping = page.querySelector(".saved-group");
    const toggleGroups = page.querySelector(".saved-toggle-groups");
    const groupField = form.elements.group;
    const navigation = document.querySelector(".navigation-pill");
    // Keep anchored menus clear of the fixed pill while the backdrop locks page scrolling.
    function fitOpenMenu() {
        const menu = page.querySelector(".saved-picker[open] .saved-picker-options");
        if (!menu || !navigation) return;
        const available = navigation.getBoundingClientRect().top - menu.getBoundingClientRect().top - 8;
        if (available < 120) window.scrollBy(0, 120 - available);
        menu.style.setProperty("--saved-menu-space", `${Math.max(120, available)}px`);
    }
    for (const menu of page.querySelectorAll(".saved-picker")) {
        menu.addEventListener("toggle", fitOpenMenu);
    }
    window.addEventListener("resize", fitOpenMenu);

    const groupOptions = [...grouping.querySelectorAll("[data-group]")];
    const collapsed = new Set();

    function restoreSections() {
        for (const section of results.querySelectorAll(".saved-section")) {
            section.open = !collapsed.has(section.dataset.groupId);
        }
        updateToggle();
    }

    function rememberSections(sections) {
        let changed = false;
        for (const section of sections) {
            const id = section.dataset.groupId;
            const isCollapsed = !section.open;
            if (collapsed.has(id) === isCollapsed) continue;
            if (isCollapsed) collapsed.add(id);
            else collapsed.delete(id);
            changed = true;
        }
        if (changed) write("collapsed", user, [...collapsed]);
    }

    function updateToggle() {
        toggleGroups.hidden = groupField.disabled;
        toggleGroups.disabled = !results.querySelector(".saved-section");
        toggleGroups.textContent = results.querySelector(".saved-section[open]") ? "Collapse all" : "Expand all";
    }
    results.addEventListener("toggle", event => {
        if (!event.target.matches(".saved-section")) return;
        rememberSections([event.target]);
        updateToggle();
    }, true);
    toggleGroups.addEventListener("click", () => {
        const expand = !results.querySelector(".saved-section[open]");
        const sections = results.querySelectorAll(".saved-section");
        for (const section of sections) section.open = expand;
        rememberSections(sections);
        updateToggle();
    });
    function selectGroup(option) {
        if (groupField.value === option.dataset.group) return;
        groupField.value = option.dataset.group;
        groupField.disabled = !groupField.value;
        grouping.querySelector("strong").textContent = option.textContent;
        for (const button of groupOptions) {
            button.setAttribute("aria-pressed", String(button === option));
        }
        refreshResults(null, true);
    }
    grouping.addEventListener("click", event => {
        const option = event.target.closest("[data-group]");
        if (!option) return;
        grouping.open = false;
        grouping.querySelector("summary").focus();
        write("group", user, option.dataset.group);
        selectGroup(option);
    });

    function restoreGrouping() {
        const saved = read("collapsed", user);
        if (Array.isArray(saved)) {
            collapsed.clear();
            for (const id of saved) if (typeof id === "string") collapsed.add(id);
        }
        restoreSections();
        const key = read("group", user);
        const option = groupOptions.find(button => button.dataset.group === key);
        if (option) selectGroup(option);
    }

    // Keep the picker and keyboard focus in place while Django renders matching cards.
    let pending;
    async function refreshResults(filters = null, groupingOnly = false) {
        pending?.abort();
        const controller = new AbortController();
        pending = controller;
        const url = new URL(location.href);
        const formData = new FormData(form);
        url.searchParams.delete("group");
        if (groupingOnly) formData.set("q", input.defaultValue);
        for (const [name, value] of formData) {
            if (name !== "topic" && name !== "tag") url.searchParams.set(name, value);
        }
        for (const [name, values] of [
            ["topic", filters?.topicIds ?? formData.getAll("topic")],
            ["tag", filters?.tagIds ?? formData.getAll("tag")],
        ]) {
            url.searchParams.delete(name);
            for (const value of values) url.searchParams.append(name, value);
        }
        if (filters && Object.prototype.hasOwnProperty.call(filters, "filterSetId")) {
            url.searchParams.delete("filter_set");
            if (filters.filterSetId) {
                url.searchParams.set("filter_set", filters.filterSetId);
            }
        }
        const dateFilters = filters?.dateFilters ?? dateFiltersFromForm(formData);
        const storyStatus = filters?.storyStatus ?? formData.get("story_status") ?? "all";
        for (const key of dateFilterKeys) {
            url.searchParams.delete(key);
            url.searchParams.delete(`${key}_from`);
            url.searchParams.delete(`${key}_to`);
            const state = dateFilters[key] ?? { period: "any", from: "", to: "" };
            if (state.period !== "any") {
                url.searchParams.append(key, state.period);
                if (state.period === "custom") {
                    if (state.from) url.searchParams.append(`${key}_from`, state.from);
                    if (state.to) url.searchParams.append(`${key}_to`, state.to);
                }
            }
        }
        url.searchParams.delete("story_status");
        if (storyStatus !== "all") url.searchParams.append("story_status", storyStatus);
        results.setAttribute("aria-busy", "true");
        try {
            const response = await fetch(url, { signal: controller.signal });
            const html = new DOMParser().parseFromString(await response.text(), "text/html");
            if (controller.signal.aborted) return;
            const next = html.querySelector(".saved-stories");
            if (!response.ok || next?.dataset.savedUser !== user) {
                location.assign(url);
                return;
            }
            results.replaceChildren(...next.querySelector(".saved-results").children);
            restoreSections();
            page.querySelector(".saved-count").textContent = next.querySelector(".saved-count").textContent;
            const total = inCollection ? ".collection-story-count" : "#stories-tab .filters-popup-tab-count";
            page.querySelector(total).textContent = next.querySelector(total).textContent;
            const currentFilters = page.querySelector(".saved-active-filters");
            const nextFilters = next.querySelector(".saved-active-filters");
            if (currentFilters && nextFilters) currentFilters.replaceWith(nextFilters);
            else if (currentFilters) currentFilters.remove();
            else if (nextFilters) page.querySelector(".saved-results-bar").before(nextFilters);
            setFilterFields(
                url.searchParams.getAll("topic"),
                url.searchParams.getAll("tag"),
                dateFiltersFromParams(url.searchParams),
                url.searchParams.get("story_status") || "all",
                url.searchParams.get("filter_set"),
            );
            if (inCollection) {
                const sort = storyPanel.querySelector(".saved-sort");
                sort.replaceChildren(...next.querySelector(".saved-sort").children);
            }
            for (const selector of [".saved-search a", ".saved-sort-options a"]) {
                const links = next.querySelectorAll(selector);
                page.querySelectorAll(selector).forEach((link, i) => link.href = links[i].href);
            }
            results.dispatchEvent(new CustomEvent("saved-results", { bubbles: true }));
            history.replaceState(history.state, "", url);
            input.defaultValue = url.searchParams.get("q");
            save();
            updateLinks();
            if (!groupingOnly) remember(input.defaultValue.trim());
        } catch (error) {
            if (!controller.signal.aborted) location.assign(url);
        } finally {
            if (pending === controller) results.removeAttribute("aria-busy");
        }
    }
    document.addEventListener("saved-bookmarks-changed", () => refreshResults(null, true));
    if (inCollection) {
        document.addEventListener("collection-members-changed", () => refreshResults(null, true));
    }
    document.addEventListener("saved-filters-change", event => {
        const { topicIds, tagIds, dateFilters, storyStatus, filterSetId } = event.detail;
        setFilterFields(topicIds, tagIds, dateFilters, storyStatus, filterSetId);
        refreshResults(event.detail);
    });
    window.addEventListener("pagehide", () => pending?.abort());
    // A bare collection URL restores its own controls. Explicit URLs win,
    // including the clear-search link, which always carries the sort fields.
    if (inCollection && !location.search) {
        const previous = read("browse", user);
        const url = new URL(location.href);
        for (const key of browseFields) {
            if (typeof previous?.[key] === "string" && previous[key]) url.searchParams.set(key, previous[key]);
        }
        if (url.search) {
            history.replaceState(history.state, "", url);
            input.defaultValue = input.value = url.searchParams.get("q") || "";
            showScopes((url.searchParams.get("scope") || "all").split(","));
            for (const key of ["sort", "direction"]) {
                if (url.searchParams.has(key)) form.elements[key].value = url.searchParams.get(key);
            }
            refreshResults(null, true);
        }
    }
    restoreGrouping();
    window.addEventListener("pageshow", event => {
        if (event.persisted) restoreGrouping();
    });
    choices.forEach(button => button.addEventListener("click", () => {
        const key = button.dataset.scope;
        const selected = new Set(scope.value.split(","));
        selected.delete("all");
        if (selected.has(key)) selected.delete(key);
        else selected.add(key);
        showScopes([...selected]);
        refreshResults();
    }));
    function closePicker() {
        picker.open = false;
        picker.querySelector("summary").focus();
    }
    picker.querySelector(".scope-done").addEventListener("click", closePicker);
    picker.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            closePicker();
        } else if (["ArrowDown", "ArrowUp"].includes(event.key)) {
            event.preventDefault();
            picker.open = true;
            const index = choices.indexOf(event.target);
            const next = event.key === "ArrowDown" ? index + 1 : (index <= 0 ? choices.length - 1 : index - 1);
            choices[next % choices.length].focus();
        }
    });
    const clickedOutside = window.trackBackdrop(target => picker.open && !picker.contains(target));
    function dismissPicker(event) {
        if (event.type === "click" && event.detail && !clickedOutside()) return;
        if (!picker.contains(event.target)) picker.open = false;
    }
    document.addEventListener("click", dismissPicker);
    document.addEventListener("focusin", dismissPicker);
    window.addEventListener("pageshow", () => {
        const params = new URLSearchParams(location.search);
        showScopes(params.getAll("scope").flatMap(value => value.split(",")));
        input.value = input.defaultValue;
    });
    const panel = page.querySelector(".saved-recent");
    const list = panel.querySelector("ul");
    const clear = panel.querySelector("[data-clear-recent]");
    const recent = read("recent", user);
    let items = Array.isArray(recent) ? recent
        .map(item => typeof item === "string" ? { query: item, scope: "all" } : item)
        .filter(item => typeof item?.query === "string" && item.query.trim() && typeof item.scope === "string")
        .map(item => ({ query: item.query, scope: normalize(item.scope.split(",")).join(",") }))
        .slice(0, 5) : [];

    function close() {
        panel.hidden = true;
    }
    function render() {
        list.replaceChildren();
        for (const item of items) {
            const row = document.createElement("li");
            const select = document.createElement("button");
            select.type = "button";
            select.className = "saved-recent-query";
            select.append(panel.querySelector("template").content.cloneNode(true), item.query);
            if (item.scope !== "all") {
                const label = document.createElement("small");
                label.textContent = item.scope.split(",").map(key => labels.get(key)).join(", ");
                select.append(label);
            }
            select.addEventListener("click", () => {
                input.value = item.query;
                showScopes(item.scope.split(","));
                form.requestSubmit();
            });
            const remove = document.createElement("button");
            remove.type = "button";
            remove.textContent = "×";
            remove.setAttribute("aria-label", `Remove ${item.query} from recent searches`);
            remove.addEventListener("click", () => {
                items = items.filter(query => query !== item);
                write("recent", user, items);
                input.focus();
                render();
            });
            row.append(select, remove);
            list.append(row);
        }
        panel.hidden = Boolean(input.value.trim()) || !items.length;
    }
    function remember(query) {
        if (query) {
            const others = items.filter(item => item.scope !== scope.value || item.query.toLowerCase() !== query.toLowerCase());
            items = [{ query, scope: scope.value }, ...others].slice(0, 5);
            write("recent", user, items);
        }
    }
    form.addEventListener("submit", () => {
        pending?.abort();
        remember(input.value.trim());
    });
    clear.addEventListener("click", () => {
        items = [];
        write("recent", user, items);
        input.focus();
        render();
    });
    input.addEventListener("focus", render);
    input.addEventListener("input", render);
    const inside = target => target === input || panel.contains(target);
    document.addEventListener("click", event => {
        if (event.target === input) render();
        else if (!panel.contains(event.target)) close();
    });
    document.addEventListener("focusin", event => {
        if (!inside(event.target)) close();
    });
    page.addEventListener("keydown", event => {
        if (panel.hidden || !inside(event.target)) return;
        if (event.key === "Escape") {
            input.focus();
            close();
        } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            const targets = [input, ...panel.querySelectorAll("button")];
            const step = event.key === "ArrowDown" ? 1 : -1;
            targets[(targets.indexOf(event.target) + step + targets.length) % targets.length].focus();
        }
    });
})();
