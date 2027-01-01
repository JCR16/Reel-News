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
    const url = new URL(location.href);
    const returning = url.searchParams.get("tab") === "collections";
    if (returning) {
        selectTab(document.getElementById("collections-tab"));
        url.searchParams.delete("tab");
        history.replaceState(history.state, "", url);
    } else {
        restoreTab();
    }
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

    const cards = new Map();

    function updatePreview(strip, urls) {
        // Keep existing image nodes, including in-flight requests, when a
        // membership change shifts a thumbnail to another slot.
        const previous = Array.from(strip.querySelectorAll("img"));
        const images = urls.map(url => {
            const index = previous.findIndex(image => image.getAttribute("src") === url);
            if (index >= 0) return previous.splice(index, 1)[0];
            const image = new Image();
            image.alt = "";
            image.loading = "lazy";
            image.decoding = "async";
            image.addEventListener("load", () => image.classList.add("loaded"));
            image.addEventListener("error", () => { image.hidden = true; });
            image.src = url;
            return image;
        });
        previous.forEach(image => image.remove());
        images.forEach((image, index) => {
            // The first child is the permanent folder placeholder.
            const slot = strip.children[index + 1];
            if (slot !== image) strip.insertBefore(image, slot ?? null);
        });
    }

    function updateCard(item) {
        let node = cards.get(item.id);
        if (!node) {
            node = template.content.firstElementChild.cloneNode(true);
            cards.set(item.id, node);
            node.querySelector("button").dataset.collectionId = item.id;
        }
        const name = node.querySelector(".collection-link");
        name.href = item.detail_url;
        name.textContent = name.title = item.name;
        node.querySelector("button").setAttribute("aria-label", `Options for ${item.name}`);
        node.querySelector("span").textContent = `${item.story_count} ${item.story_count === 1 ? "story" : "stories"}`;
        updatePreview(node.querySelector(".collection-preview"), item.preview_images ?? []);
    }

    function filterCards() {
        if (!items) return;
        closeMenu();
        const query = search.value.trim().toLocaleLowerCase();
        let matches = 0;
        for (const item of items) {
            const visible = item.name.toLocaleLowerCase().includes(query)
                || item.description?.toLocaleLowerCase().includes(query);
            cards.get(item.id).hidden = !visible;
            if (visible) matches++;
        }
        count.textContent = `${matches} ${matches === 1 ? "collection" : "collections"}`;
        message(items.length && !matches ? "No collections match your search." : "");
    }

    function sortCards() {
        if (!items) return;
        closeMenu();
        [...items].sort(compare).forEach((item, index) => {
            const node = cards.get(item.id);
            const slot = grid.children[index];
            if (slot !== node) grid.insertBefore(node, slot ?? null);
        });
    }

    function render() {
        total.textContent = items.length;
        empty.hidden = items.length > 0;
        newCollection.hidden = !items.length;
        const ids = new Set(items.map(item => item.id));
        for (const [id, node] of cards) {
            if (!ids.has(id)) {
                node.remove();
                cards.delete(id);
            }
        }
        items.forEach(updateCard);
        filterCards();
        sortCards();
    }

    const sorts = [
        ["updated_at", "Last updated", "Oldest", "Newest"],
        ["created_at", "Date created", "Oldest", "Newest"],
        ["name", "Name", "A–Z", "Z–A"],
        ["story_count", "Story count", "Fewest", "Most"],
    ];
    const listKey = `reelNews.saved.collections.${page.dataset.savedUser}`;
    if (returning) {
        try {
            const previous = JSON.parse(sessionStorage.getItem(listKey));
            if (previous && sorts.some(([key]) => key === previous.field)) {
                search.value = previous.query;
                field = previous.field;
                direction = previous.direction === 1 ? 1 : -1;
            }
        } catch {
            // Storage is optional.
        }
    }
    window.addEventListener("pagehide", () => {
        try {
            sessionStorage.setItem(listKey, JSON.stringify({ query: search.value, field, direction }));
        } catch {
            // Storage is optional.
        }
    });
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
            function showSort() {
                summary.setAttribute("aria-label", title);
                summary.querySelector("strong").textContent = label;
                summary.querySelector("span").textContent = `· ${button.textContent}`;
            }
            if (key === field && order === direction) showSort();
            button.addEventListener("click", () => {
                field = key;
                direction = order;
                options.querySelector('[aria-pressed="true"]').setAttribute("aria-pressed", "false");
                button.setAttribute("aria-pressed", "true");
                showSort();
                picker.open = false;
                summary.focus();
                sortCards();
            });
            row.append(button);
        }
        options.append(row);
    }

    search.addEventListener("input", filterCards);
    search.previousElementSibling.addEventListener("click", () => search.focus());
    search.nextElementSibling.addEventListener("click", () => {
        search.value = "";
        search.focus();
        filterCards();
    });
    const { closeMenu, message } = setupCollectionActions(panel, {
        renderCollections(collections) {
            items = collections;
            render();
        },
        focusAfterSave(id) {
            const trigger = grid.querySelector(`[data-collection-id="${id}"]`);
            const fallback = items.length ? newCollection : empty.querySelector("button");
            (trigger && !trigger.closest("[hidden]") ? trigger : fallback).focus({ preventScroll: true });
        },
    });
})();
