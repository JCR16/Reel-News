(() => {
    const panel = document.getElementById("collections-panel");
    if (!panel) return;

    const page = panel.closest(".saved-stories");
    const tabs = [...page.querySelectorAll(".saved-tabs [role=tab]")];
    const storageKey = `reelNews.saved.tab.${page.dataset.savedUser}`;
    function selectTab(selected, remember = true) {
        for (const tab of tabs) {
            const active = tab === selected;
            tab.setAttribute("aria-selected", String(active));
            tab.tabIndex = active ? 0 : -1;
            document.getElementById(tab.getAttribute("aria-controls")).hidden = !active;
        }
        if (remember) {
            try {
                localStorage.setItem(storageKey, selected.id);
            } catch {
                // Tabs still work when browser storage is unavailable.
            }
        }
    }
    tabs.forEach((tab, index) => {
        tab.addEventListener("click", () => selectTab(tab));
        tab.addEventListener("keydown", event => {
            if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
            event.preventDefault();
            const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
                : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
            selectTab(tabs[next]);
            tabs[next].focus();
        });
    });
    function restoreTab() {
        try {
            const id = localStorage.getItem(storageKey);
            const selected = tabs.find(tab => tab.id === id);
            if (selected) selectTab(selected, false);
        } catch {
            // The server renders All stories as the default.
        }
    }
    restoreTab();
    window.addEventListener("pageshow", event => {
        if (event.persisted) restoreTab();
    });

    const total = page.querySelector("#collections-tab .filters-popup-tab-count");
    const search = panel.querySelector("input[type=search]");
    const count = panel.querySelector(".collection-count");
    const empty = panel.querySelector(".collection-empty");
    const newCollection = panel.querySelector(".collection-new");
    const grid = panel.querySelector(".collection-grid");
    const template = panel.querySelector("#collection-card");
    const state = panel.querySelector(".collection-state");
    const retry = state.querySelector("button");
    const picker = panel.querySelector(".collection-sort");
    const summary = picker.querySelector("summary");
    const options = picker.querySelector(".saved-sort-options");
    const collator = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });
    let items;
    let field = "updated_at";
    let direction = -1;

    function compare(a, b) {
        let result;
        if (field === "name") result = collator.compare(a.name, b.name);
        else if (field === "story_count") result = a.story_count - b.story_count;
        else result = Date.parse(a[field]) - Date.parse(b[field]);
        return direction * result || a.id - b.id;
    }

    function message(text, canRetry = false) {
        state.hidden = !text;
        state.querySelector("p").textContent = text;
        retry.hidden = !canRetry;
    }

    function card(item) {
        const node = template.content.firstElementChild.cloneNode(true);
        const name = node.querySelector("h2");
        name.textContent = name.title = item.name;
        const description = node.querySelector("p");
        if (item.description) description.textContent = description.title = item.description;
        else description.remove();
        node.querySelector("span").textContent = `${item.story_count} ${item.story_count === 1 ? "story" : "stories"}`;
        node.querySelector("button").setAttribute("aria-label", `Options for ${item.name}`);
        return node;
    }

    function render() {
        if (!items) return;
        const query = search.value.trim().toLocaleLowerCase();
        const matches = items.filter(item => item.name.toLocaleLowerCase().includes(query)
            || item.description?.toLocaleLowerCase().includes(query));
        count.textContent = `${matches.length} ${matches.length === 1 ? "collection" : "collections"}`;
        grid.replaceChildren(...matches.sort(compare).map(card));
        empty.hidden = items.length > 0;
        newCollection.hidden = !items.length;
        message(items.length && !matches.length ? "No collections match your search." : "");
    }

    const sorts = [
        ["updated_at", "Last updated", "Oldest", "Newest"],
        ["created_at", "Date created", "Oldest", "Newest"],
        ["name", "Name", "A–Z", "Z–A"],
        ["story_count", "Story count", "Fewest", "Most"],
    ];
    for (const [key, label, ascending, descending] of sorts) {
        const row = document.createElement("div");
        const heading = document.createElement("strong");
        heading.textContent = label;
        row.append(heading);
        for (const order of [1, -1]) {
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = order === 1 ? ascending : descending;
            const title = `Sort collections by ${label}, ${button.textContent}`;
            button.setAttribute("aria-label", title);
            button.setAttribute("aria-pressed", String(key === field && order === direction));
            if (key === field && order === direction) summary.setAttribute("aria-label", title);
            button.addEventListener("click", () => {
                field = key;
                direction = order;
                options.querySelector('[aria-pressed="true"]').setAttribute("aria-pressed", "false");
                button.setAttribute("aria-pressed", "true");
                summary.querySelector("strong").textContent = label;
                summary.querySelector("span").textContent = `· ${button.textContent}`;
                summary.setAttribute("aria-label", title);
                picker.open = false;
                summary.focus();
                render();
            });
            row.append(button);
        }
        options.append(row);
    }

    async function load() {
        message("Loading collections…");
        grid.setAttribute("aria-busy", "true");
        try {
            const response = await fetch(panel.dataset.url, { headers: { Accept: "application/json" } });
            if (!response.ok) throw new Error();
            const data = await response.json();
            if (!Array.isArray(data.collections)) throw new Error();
            items = data.collections;
            total.textContent = items.length;
            render();
        } catch {
            total.textContent = "—";
            message("Couldn’t load your collections.", true);
        } finally {
            grid.removeAttribute("aria-busy");
        }
    }
    search.addEventListener("input", render);
    search.previousElementSibling.addEventListener("click", () => search.focus());
    search.nextElementSibling.addEventListener("click", () => {
        search.value = "";
        search.focus();
        render();
    });
    retry.addEventListener("click", load);
    load();
})();
