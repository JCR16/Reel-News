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
        node.querySelector("span").textContent = `${item.story_count} ${item.story_count === 1 ? "story" : "stories"}`;
        const trigger = node.querySelector("button");
        trigger.setAttribute("aria-label", `Options for ${item.name}`);
        trigger.dataset.collectionId = item.id;
        trigger.addEventListener("click", () => toggleMenu(trigger, item));
        return node;
    }

    function render() {
        if (!items) return;
        closeMenu();
        updateIndicators();
        total.textContent = items.length;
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

    const menu = document.getElementById("collection-menu");
    const menuButtons = [...menu.querySelectorAll("button")];
    let menuTrigger;
    let selected;

    function closeMenu(restoreFocus = false) {
        if (!menuTrigger) return;
        menu.hidden = true;
        menuTrigger.setAttribute("aria-expanded", "false");
        if (restoreFocus) menuTrigger.focus({ preventScroll: true });
        menuTrigger = null;
    }

    function toggleMenu(trigger, item) {
        if (menuTrigger === trigger) return closeMenu(true);
        closeMenu();
        menuTrigger = trigger;
        selected = item;
        trigger.setAttribute("aria-expanded", "true");
        menu.hidden = false;
        const rect = trigger.getBoundingClientRect();
        const bottom = document.querySelector(".navigation-pill")?.getBoundingClientRect().top ?? innerHeight;
        const top = rect.bottom + menu.offsetHeight + 8 <= bottom ? rect.bottom + 4 : rect.top - menu.offsetHeight - 4;
        menu.style.top = `${Math.max(8, top)}px`;
        menu.style.right = `${Math.max(8, innerWidth - rect.right)}px`;
        menuButtons[0].focus({ preventScroll: true });
    }
    function dismissMenu(event) {
        if (menuTrigger && !menu.contains(event.target) && !menuTrigger.contains(event.target)) closeMenu();
    }
    document.addEventListener("click", dismissMenu);
    document.addEventListener("focusin", dismissMenu);
    window.addEventListener("scroll", () => closeMenu(), { passive: true });
    window.addEventListener("resize", () => closeMenu());
    menu.addEventListener("keydown", event => {
        if (event.key === "Escape") return closeMenu(true);
        if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const index = menuButtons.indexOf(event.target);
        const next = event.key === "Home" ? 0 : event.key === "End" ? menuButtons.length - 1
            : (index + (event.key === "ArrowDown" ? 1 : -1) + menuButtons.length) % menuButtons.length;
        menuButtons[next].focus();
    });

    const dialog = document.getElementById("collection-dialog");
    const form = dialog.querySelector("form");
    const limit = Number(dialog.dataset.limit);
    const title = dialog.querySelector("h2");
    const fields = dialog.querySelector(".collection-fields");
    const nameInput = form.elements.namedItem("name");
    const description = form.elements.namedItem("description");
    const deletion = dialog.querySelector("#collection-delete-message");
    const error = dialog.querySelector('[role="alert"]');
    const submit = dialog.querySelector('[type="submit"]');
    const cancel = dialog.querySelector(".saved-filter-set-form-actions [data-dismiss]");
    let busy = false;

    function setError(element, text) {
        element.textContent = text;
        element.hidden = !text;
    }
    function fieldError(input, text) {
        input.setAttribute("aria-invalid", String(Boolean(text)));
        setError(document.getElementById(`${input.id}-error`), text);
    }
    function updateField(input) {
        document.getElementById(`${input.id}-count`).textContent = `${input.value.length}/${input.maxLength}`;
        fieldError(input, "");
    }
    for (const input of [nameInput, description]) {
        input.addEventListener("input", () => updateField(input));
    }

    const dialogCopy = {
        create: ["New collection", "Give your saved stories a place of their own.", "Create collection"],
        edit: ["Edit collection", "Personalize your collection.", "Save changes"],
        delete: ["Delete collection?", "Remove this collection from your library.", "Delete collection"],
    };
    const capacity = dialog.querySelector("#collection-capacity");
    const progress = capacity.querySelector("progress");
    progress.max = Math.max(1, limit);

    let afterCreate;
    function openDialog(action, item = null, created = null) {
        afterCreate = created;
        closeMenu(true);
        selected = item;
        const deleting = action === "delete";
        const atLimit = action === "create" && items.length >= limit;
        dialog.dataset.action = action;
        const [heading, subtitle, buttonLabel] = dialogCopy[action];
        title.textContent = heading;
        dialog.querySelector("#collection-subtitle").textContent = subtitle;
        submit.querySelector("span").textContent = buttonLabel;
        for (const icon of dialog.querySelectorAll("[data-for]")) {
            icon.toggleAttribute("hidden", icon.dataset.for !== action);
        }
        fields.hidden = deleting;
        deletion.hidden = !deleting;
        if (deleting) {
            const count = item.story_count;
            const singular = count === 1;
            deletion.querySelector("strong").textContent = item.name;
            deletion.querySelector(".collection-delete-count span").textContent =
                count === 0 ? "This collection is empty." :
                    `This collection contains ${count} ${singular ? "story" : "stories"}.`;
            const note = deletion.querySelector(".collection-bookmark-note");
            note.hidden = count === 0;
            note.querySelector("strong").textContent = singular ? "Your saved story is safe" : "Your saved stories are safe";
            note.querySelector("span").textContent = singular ? "This story" : `All ${count} stories`;
        }
        capacity.hidden = action !== "create";
        const describedBy = ["collection-subtitle"];
        if (deleting) describedBy.push(deletion.id);
        if (!capacity.hidden) {
            describedBy.push(capacity.id);
            capacity.querySelector(".collection-capacity").textContent = `${items.length} of ${limit} collections`;
            capacity.querySelector(".collection-remaining").textContent = `${Math.max(0, limit - items.length)} remaining`;
            progress.value = Math.min(items.length, limit);
        }
        dialog.setAttribute("aria-describedby", describedBy.join(" "));
        nameInput.value = item?.name ?? "";
        description.value = item?.description ?? "";
        for (const input of [nameInput, description]) {
            input.disabled = deleting || atLimit;
            updateField(input);
        }
        submit.disabled = atLimit;
        setError(error, atLimit ? "Collection limit reached. Delete a collection to make room for another." : "");
        dialog.showModal();
        (deleting || atLimit ? cancel : nameInput).focus();
    }
    panel.querySelectorAll("[data-create-collection]").forEach(button => {
        button.addEventListener("click", () => openDialog("create"));
    });
    for (const button of menuButtons) {
        button.addEventListener("click", () => openDialog(button.dataset.action, selected));
    }
    bindCollectionDismissal(dialog, () => busy);

    function setBusy(value) {
        busy = value;
        form.setAttribute("aria-busy", String(value));
        for (const button of form.querySelectorAll("button")) button.disabled = value;
        nameInput.readOnly = description.readOnly = value;
    }

    form.addEventListener("submit", async event => {
        event.preventDefault();
        if (busy || submit.disabled) return;
        const deleting = dialog.dataset.action === "delete";
        const name = nameInput.value.trim();
        if (!deleting && !name) {
            fieldError(nameInput, "Enter a collection name.");
            nameInput.focus();
            return;
        }
        // Programmatically populated legacy values can exceed the new input limits.
        if (!deleting) {
            for (const input of [nameInput, description]) {
                if (input.value !== selected?.[input.name] && Array.from(input.value.trim()).length > input.maxLength) {
                    fieldError(input, `Use at most ${input.maxLength} characters.`);
                    input.focus();
                    return;
                }
            }
        }
        const token = form.elements.namedItem("csrfmiddlewaretoken")?.value;
        if (!token) return setError(error, "Refresh this page before making changes.");
        setError(error, "");
        setBusy(true);
        try {
            const url = selected ? `${panel.dataset.url}${selected.id}/` : panel.dataset.url;
            const response = await fetch(url, {
                method: deleting ? "DELETE" : selected ? "PATCH" : "POST",
                credentials: "same-origin",
                headers: { Accept: "application/json", "Content-Type": "application/json", "X-CSRFToken": token },
                body: deleting ? undefined : JSON.stringify({ name, description: description.value.trim() || null }),
            });
            const data = response.status === 204 ? null : await response.json().catch(() => null);
            const validResult = deleting ? response.status === 204 : Number.isInteger(data?.collection?.id);
            if (!response.ok || !validResult) {
                const invalid = [nameInput, description].filter(input => data?.errors?.[input.name]?.length);
                if (invalid.length && !deleting) {
                    for (const input of invalid) fieldError(input, data.errors[input.name][0]);
                    invalid[0].focus();
                } else {
                    const fallback = [401, 403].includes(response.status)
                        ? "Refresh the page and sign in again to continue." : "Couldn’t complete the request. Try again.";
                    setError(error, data?.error || fallback);
                }
                return;
            }
            if (deleting) {
                items = items.filter(item => item.id !== selected.id);
            } else {
                data.collection.story_ids = selected?.story_ids ?? [];
                if (selected) items = items.map(item => item.id === selected.id ? data.collection : item);
                else items = [...items, data.collection];
            }
            dialog.close();
            render();
            if (afterCreate) {
                afterCreate(data.collection);
                return;
            }
            const trigger = deleting ? null : grid.querySelector(`[data-collection-id="${data.collection.id}"]`);
            const fallback = items.length ? newCollection : empty.querySelector("button");
            (trigger || fallback).focus({ preventScroll: true });
        } catch {
            setError(error, "Couldn’t save your changes. Check your connection and try again.");
        } finally {
            setBusy(false);
        }
    });

    function updateIndicators() {
        const stories = new Set(items?.flatMap(item => item.story_ids));
        page.querySelectorAll("[data-collection-story]").forEach(button => {
            const included = stories.has(Number(button.dataset.collectionStory));
            button.classList.toggle("has-collections", included);
            button.setAttribute("aria-label", included ? "Edit collections for this story" : "Add to collections");
            button.title = button.getAttribute("aria-label");
        });
    }

    const membershipPicker = createCollectionPicker(document.getElementById("story-collections"), {
        create: callback => openDialog("create", null, callback),
        onUpdate(collections) {
            items = collections;
            render();
        },
    });
    page.addEventListener("click", event => {
        const button = event.target.closest("[data-collection-story]");
        if (!button) return;
        const headline = button.closest(".saved-stories-card").querySelector("h2").textContent;
        membershipPicker.open(Number(button.dataset.collectionStory), headline);
    });
    document.addEventListener("saved-results", updateIndicators);

    async function load() {
        message("Loading collections…");
        grid.setAttribute("aria-busy", "true");
        const previous = items;
        try {
            const collections = await storyCollections(panel.dataset.url);
            if (items !== previous) return;
            items = collections;
            render();
        } catch {
            if (items !== previous) return;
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
