// Memberships are confirmed by the API. Only the selection changes while editing.
class CollectionSelection {
    constructor(storyId, collections) {
        this.storyId = storyId;
        this.collections = collections;
        this.selected = new Set(collections.filter(item => this.contains(item)).map(item => item.id));
    }

    contains(item) {
        return item.story_ids.includes(this.storyId);
    }

    isFull(item, limit) {
        return item.story_count >= limit && !this.contains(item);
    }

    addCreated(item, limit) {
        this.collections = [item, ...this.collections];
        if (!this.isFull(item, limit)) this.selected.add(item.id);
    }

    changes() {
        return this.collections.filter(item => this.selected.has(item.id) !== this.contains(item));
    }

    async save(write) {
        const failures = [];
        for (const item of this.changes()) {
            const adding = this.selected.has(item.id);
            try {
                await write(item.id, this.storyId, adding);
                if (adding) item.story_ids.push(this.storyId);
                else item.story_ids = item.story_ids.filter(id => id !== this.storyId);
                item.story_count = item.story_ids.length;
                item.updated_at = new Date().toISOString();
            } catch (error) {
                failures.push({ item, message: error.message });
            }
        }
        return failures;
    }
}

function bindCollectionDismissal(dialog, busy) {
    // Native dialog backdrops target the dialog itself, just like its scrollbar.
    const clickedBackdrop = window.trackBackdrop((target, event) => {
        if (target !== dialog) return false;
        const rect = dialog.getBoundingClientRect();
        return event.clientX < rect.left || event.clientX >= rect.right ||
            event.clientY < rect.top || event.clientY >= rect.bottom;
    }, dialog);
    dialog.addEventListener("click", event => {
        if (!busy() && (event.target.closest("[data-dismiss]") || (event.target === dialog && clickedBackdrop()))) {
            dialog.close();
        }
    });
    dialog.addEventListener("cancel", event => {
        if (busy()) event.preventDefault();
    });
}

// The host supplies its creation flow and can mirror confirmed updates in other views.
function createCollectionPicker(dialog, { create, onUpdate }) {
    const form = dialog.querySelector("form");
    const search = form.querySelector('[type="search"]');
    const list = form.querySelector(".membership-list");
    const template = form.querySelector("template");
    const status = form.querySelector('[role="status"]');
    const error = form.querySelector('[role="alert"]');
    const retry = form.querySelector(".membership-retry");
    const add = form.querySelector(".membership-new");
    const count = form.querySelector("footer span");
    const submit = form.querySelector('[type="submit"]');
    const limit = Number(dialog.dataset.storyLimit);
    let selection;
    let saving = false;
    let storyId;
    let request;

    bindCollectionDismissal(dialog, () => saving);
    dialog.addEventListener("close", () => {
        if (!dialog.open) request?.abort();
    });

    async function write(id, storyId, adding) {
        const token = form.elements.namedItem("csrfmiddlewaretoken")?.value;
        if (!token) throw new Error("Refresh the page before making changes.");
        const url = `${dialog.dataset.url}${id}/stories/`;
        const response = await fetch(adding ? url : `${url}${storyId}/`, {
            method: adding ? "POST" : "DELETE",
            credentials: "same-origin",
            headers: { "X-CSRFToken": token, "Content-Type": "application/json", Accept: "application/json" },
            body: adding ? JSON.stringify({ storyID: storyId }) : undefined,
        });
        if (response.status !== (adding ? 201 : 204)) {
            const data = await response.json().catch(() => null);
            throw new Error(data?.error || "Could not update this collection. Try again.");
        }
    }

    function updateFooter() {
        const size = selection.selected.size;
        count.textContent = `${size} ${size === 1 ? "collection" : "collections"} selected`;
        submit.disabled = saving || !selection.changes().length;
    }

    function render() {
        const query = search.value.trim().toLocaleLowerCase();
        const rows = selection.collections.filter(item => item.name.toLocaleLowerCase().includes(query));
        list.replaceChildren(...rows.map(item => {
            const row = template.content.firstElementChild.cloneNode(true);
            const name = row.querySelector("strong");
            name.textContent = name.title = item.name;
            const box = row.querySelector("input");
            box.value = item.id;
            box.checked = selection.selected.has(item.id);
            const full = selection.isFull(item, limit);
            box.disabled = full && !box.checked;
            row.querySelector("small").textContent = `${item.story_count} ${item.story_count === 1 ? "story" : "stories"}${full ? " - Full" : ""}`;
            return row;
        }));
        status.hidden = rows.length > 0;
        status.textContent = selection.collections.length ? "No matching collections." :
            "No collections yet. Create one to organize this story.";
        updateFooter();
    }

    async function load() {
        request?.abort();
        request = new AbortController();
        const { signal } = request;
        error.hidden = retry.hidden = true;
        search.readOnly = true;
        add.disabled = submit.disabled = true;
        status.hidden = false;
        status.textContent = "Loading collections...";
        count.textContent = "";
        list.replaceChildren();
        try {
            const items = await storyCollections(dialog.dataset.url, signal);
            if (signal.aborted) return;
            selection = new CollectionSelection(storyId, items);
            onUpdate(items);
            search.readOnly = add.disabled = false;
            render();
        } catch {
            if (signal.aborted) return;
            status.hidden = true;
            error.textContent = "Could not load collections. Try again.";
            error.hidden = retry.hidden = false;
        }
    }

    retry.addEventListener("click", load);
    search.previousElementSibling.addEventListener("click", () => search.focus());
    search.nextElementSibling.addEventListener("click", () => {
        search.value = "";
        render();
        search.focus();
    });
    search.addEventListener("input", render);
    search.addEventListener("keydown", event => {
        if (event.key === "Enter") event.preventDefault();
    });
    list.addEventListener("change", event => {
        const box = event.target;
        const id = Number(box.value);
        if (box.checked) selection.selected.add(id);
        else {
            selection.selected.delete(id);
            const item = selection.collections.find(current => current.id === id);
            box.disabled = selection.isFull(item, limit);
        }
        updateFooter();
    });
    add.addEventListener("click", () => {
        create(item => {
            selection.addCreated(item, limit);
            search.value = "";
            render();
            list.scrollTop = 0;
            list.querySelector("input")?.focus();
        });
    });

    form.addEventListener("submit", async event => {
        event.preventDefault();
        if (saving || submit.disabled) return;
        saving = true;
        form.setAttribute("aria-busy", "true");
        list.inert = true;
        search.disabled = true;
        for (const button of form.querySelectorAll("button")) button.disabled = true;
        error.hidden = true;
        count.textContent = "Saving changes...";
        const changes = selection.changes();
        const failures = await selection.save(write);
        // A lost response or concurrent edit can leave the server ahead of the client.
        // Reconcile only pending changes, preserving unrelated memberships.
        let reconciled = false;
        if (failures.length) {
            try {
                const latest = new CollectionSelection(storyId, await storyCollections(dialog.dataset.url));
                for (const { item } of failures) {
                    if (!latest.collections.some(current => current.id === item.id)) continue;
                    if (selection.selected.has(item.id)) latest.selected.add(item.id);
                    else latest.selected.delete(item.id);
                }
                selection = latest;
                reconciled = true;
            } catch {
                // Confirmed writes are already applied. Retry only the outstanding ones.
            }
        }
        saving = false;
        form.removeAttribute("aria-busy");
        list.inert = false;
        search.disabled = false;
        for (const button of form.querySelectorAll("button")) button.disabled = false;
        onUpdate(selection.collections, !reconciled);
        if (selection.collections.some(item => selection.contains(item))) {
            document.querySelectorAll(`.bookmark-button[data-story-id="${storyId}"]`).forEach(button => {
                button.setAttribute("aria-pressed", "true");
            });
        }
        if (!failures.length) {
            dialog.close();
            return;
        }
        render();
        const pending = new Set(selection.changes().map(item => item.id));
        const unresolved = failures.filter(({ item }) => pending.has(item.id) ||
            !selection.collections.some(current => current.id === item.id));
        if (!unresolved.length) {
            dialog.close();
            return;
        }
        const prefix = unresolved.length < changes.length ? "Some changes were saved. " : "";
        error.textContent = prefix + unresolved.map(({ item, message }) => `${item.name}: ${message}`).join(" ");
        error.hidden = false;
    });

    return {
        open(id, headline) {
            if (dialog.open) return;
            storyId = id;
            form.querySelector("#membership-story").textContent = headline;
            search.value = "";
            dialog.showModal();
            load();
        },
    };
}

async function storyCollections(url, signal) {
    const response = await fetch(`${url}?include=memberships`, {
        credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" }, signal,
    });
    if (!response.ok) throw new Error("Unable to load collections.");
    const { collections } = await response.json();
    if (!Array.isArray(collections) || !collections.every(item => Array.isArray(item.story_ids))) {
        throw new Error("Invalid membership data.");
    }
    return collections;
}
