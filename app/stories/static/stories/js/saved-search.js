(() => {
    const storageKey = (kind, user) => `reelNews.saved.${kind}.${user}`;
    function read(kind, user) {
        try {
            const storage = kind === "recent" ? localStorage : sessionStorage;
            return JSON.parse(storage.getItem(storageKey(kind, user)));
        } catch {
            return null;
        }
    }
    function write(kind, user, value) {
        try {
            const storage = kind === "recent" ? localStorage : sessionStorage;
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
            let url = fallback;
            if (typeof state?.query === "string" &&
                new URLSearchParams(state.query).get("filter") === "saved") {
                url = new URL(fallback);
                url.search = state.query;
            }
            link.href = url.href;
        }
    }
    window.addEventListener("pageshow", updateLinks);
    updateLinks();

    const page = document.querySelector(".saved-stories[data-saved-user]");
    const user = page?.dataset.savedUser;
    if (!user) return;

    function restore() {
        const current = history.state?.savedStories;
        const previous = read("position", user);
        const state = current?.user === user ? current : previous;
        if (state?.query === location.search && Number.isFinite(state.top)) {
            page.scrollTop = state.top;
        }
    }
    function save() {
        const state = { user, query: location.search, top: page.scrollTop };
        history.replaceState({ ...history.state, savedStories: state }, "");
        write("position", user, state);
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
    function applyScope(key) {
        const choice = choices.find(button => button.dataset.scope === key);
        scope.value = key;
        input.placeholder = choice.dataset.placeholder;
        picker.open = false;
        form.requestSubmit();
    }
    choices.forEach(button => button.addEventListener("click", () => applyScope(button.dataset.scope)));
    picker.addEventListener("keydown", event => {
        if (event.key === "Escape") {
            picker.open = false;
            picker.querySelector("summary").focus();
        } else if (["ArrowDown", "ArrowUp"].includes(event.key)) {
            event.preventDefault();
            picker.open = true;
            const index = choices.indexOf(event.target);
            const next = event.key === "ArrowDown" ? index + 1 : (index <= 0 ? choices.length - 1 : index - 1);
            choices[next % choices.length].focus();
        }
    });
    function dismissPicker(event) {
        if (!picker.contains(event.target)) picker.open = false;
    }
    document.addEventListener("click", dismissPicker);
    document.addEventListener("focusin", dismissPicker);
    window.addEventListener("pageshow", () => {
        const selected = picker.querySelector('[aria-pressed="true"]');
        scope.value = selected.dataset.scope;
        input.placeholder = selected.dataset.placeholder;
        input.value = input.defaultValue;
    });
    const panel = page.querySelector(".saved-recent");
    const list = panel.querySelector("ul");
    const clear = panel.querySelector("[data-clear-recent]");
    const recent = read("recent", user);
    let items = Array.isArray(recent) ? recent
        .map(item => typeof item === "string" ? { query: item, scope: "all" } : item)
        .filter(item => typeof item?.query === "string" && item.query.trim() && labels.has(item.scope))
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
                label.textContent = labels.get(item.scope);
                select.append(label);
            }
            select.addEventListener("click", () => {
                input.value = item.query;
                applyScope(item.scope);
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
    form.addEventListener("submit", () => {
        const query = input.value.trim();
        if (query) {
            const others = items.filter(item => item.scope !== scope.value || item.query.toLowerCase() !== query.toLowerCase());
            items = [{ query, scope: scope.value }, ...others].slice(0, 5);
            write("recent", user, items);
        }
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
