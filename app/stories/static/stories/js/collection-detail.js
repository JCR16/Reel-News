(() => {
    const page = document.querySelector(".collection-detail");
    const id = Number(page.dataset.collectionId);
    const back = page.querySelector(".back-link");
    const menu = page.querySelector('[aria-controls="collection-menu"]');
    const title = page.querySelector("h1");
    const description = page.querySelector(".collection-description");
    const updated = page.querySelector("time");
    const count = page.querySelector(".collection-story-count");
    let members;
    const date = new Intl.DateTimeFormat("en-US", {
        month: "short", day: "numeric", year: "numeric", timeZone: "UTC",
    });

    function syncMembers(ids) {
        const next = new Set(ids);
        const changed = members && (members.size !== next.size || ids.some(id => !members.has(id)));
        members = next;
        if (!changed) return;
        count.textContent = `${next.size} ${next.size === 1 ? "story" : "stories"}`;
        // One story can occur in several groups. Rebuild the scoped results
        // through the same path as filtering, including counts and empty states.
        document.dispatchEvent(new Event("collection-members-changed"));
    }

    document.addEventListener("saved-bookmarks-changed", event => {
        // The shared bookmark handler already requests a results refresh.
        if (event.detail) members?.delete(event.detail.storyId);
    });

    menu.disabled = true;
    setupCollectionActions(page, {
        renderCollections(items) {
            const current = items.find(item => item.id === id);
            if (!current) {
                location.replace(back.href);
                return;
            }
            menu.disabled = false;
            title.textContent = current.name;
            document.title = `${current.name} | Reel News`;
            description.textContent = current.description || "";
            description.hidden = !current.description;
            updated.dateTime = current.updated_at;
            updated.textContent = date.format(new Date(current.updated_at));
            syncMembers(current.story_ids);
        },
        focusAfterSave() {
            menu.focus({ preventScroll: true });
        },
    });
})();
