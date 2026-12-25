const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../static/stories/js/filters-popup.js"), "utf8");

function createElement(attributes = {}) {
    const listeners = {};
    return {
        attributes: { ...attributes },
        children: [],
        hidden: false,
        setAttribute(name, value) { this.attributes[name] = value; },
        getAttribute(name) { return this.attributes[name]; },
        addEventListener(name, listener) { listeners[name] = listener; },
        dispatch(name, event = {}) { listeners[name]?.(event); },
        closest(selector) {
            for (let node = this; node; node = node.parentNode) {
                if (selector === "[data-active-filter]" && node.hasActiveFilter) return node;
                if (selector === "[data-clear-active-filters]" && node.hasClearFilters) return node;
            }
            return null;
        },
        append(...children) {
            for (const child of children) child.parentNode = this;
            this.children.push(...children);
        },
        replaceChildren(...children) {
            for (const child of this.children) child.parentNode = null;
            this.children = [];
            this.append(...children);
        },
        querySelectorAll() { return []; },
        contains(target) {
            for (let node = target; node; node = node.parentNode) {
                if (node === this) return true;
            }
            return false;
        },
        focus() { this.focused = true; },
    };
}

function setup({ href = "https://example.test/?filter=saved", storedFilters = null } = {}) {
    const toggle = createElement();
    const activeCount = createElement();
    toggle.querySelector = () => activeCount;

    const topicsInput = createElement();
    topicsInput.value = "";
    let searchFocusCount = 0;
    topicsInput.focus = () => { searchFocusCount += 1; };
    const tagsInput = createElement();
    tagsInput.value = "";

    const choice = createElement();
    choice.dataset = { filterId: "7", filterName: "Technology" };
    const tagChoice = createElement();
    tagChoice.dataset = { filterId: "8", filterName: "Testing" };
    const options = {
        topics: createElement(),
        tags: createElement(),
    };
    options.topics.querySelectorAll = () => [choice];
    options.tags.querySelectorAll = () => [tagChoice];

    const selectedPills = { topics: createElement(), tags: createElement() };
    const selectedHeaders = { topics: createElement(), tags: createElement() };
    selectedHeaders.topics.hidden = true;
    selectedHeaders.tags.hidden = true;
    const clearButtons = { topics: createElement(), tags: createElement() };
    const summaries = { topics: createElement(), tags: createElement() };
    const resetButton = createElement();
    const doneCount = createElement();
    const contents = {};
    const sectionToggles = ["topics", "tags", "publication-date", "last-updated", "date-saved", "story-status"]
        .map(kind => {
            const id = `filter-${kind}-content`;
            contents[id] = createElement();
            contents[id].hidden = true;
            return createElement({ "aria-expanded": "false", "aria-controls": id });
        });
    const popup = createElement();
    popup.hidden = true;
    selectedPills.topics.parentNode = popup;
    selectedPills.tags.parentNode = popup;
    popup.querySelectorAll = () => sectionToggles;
    popup.querySelector = selector => {
        if (selector.startsWith("#")) return contents[selector.slice(1)];
        if (selector === "[data-filters-done-count]") return doneCount;
        if (selector === "[data-filters-reset]") return resetButton;
        if (selector === '[data-filter-options="topics"]') return options.topics;
        if (selector === '[data-filter-options="tags"]') return options.tags;
        if (selector === '[data-filter-selected-header="topics"]') return selectedHeaders.topics;
        if (selector === '[data-filter-selected-header="tags"]') return selectedHeaders.tags;
        if (selector === '[data-filter-clear="topics"]') return clearButtons.topics;
        if (selector === '[data-filter-clear="tags"]') return clearButtons.tags;
        if (selector === '[data-filter-selected="topics"]') return selectedPills.topics;
        if (selector === '[data-filter-selected="tags"]') return selectedPills.tags;
        if (selector === '[data-filter-search="topics"]') return topicsInput;
        if (selector === '[data-filter-search="tags"]') return tagsInput;
        if (selector === '[data-filter-section="topics"] [data-filter-summary]') return summaries.topics;
        if (selector === '[data-filter-section="tags"] [data-filter-summary]') return summaries.tags;
        return createElement();
    };

    const documentListeners = {};
    const savedPage = createElement();
    savedPage.dataset = { savedUser: "reader" };
    const storage = new Map();
    if (storedFilters) storage.set("reelNews.saved.filters.reader", JSON.stringify(storedFilters));
    const dispatchedEvents = [];
    const location = new URL(href);
    const document = {
        getElementById: id => id === "filters-toggle" ? toggle : popup,
        querySelector: () => savedPage,
        addEventListener: (name, listener) => { documentListeners[name] = listener; },
        dispatchEvent: event => { dispatchedEvents.push(event); },
        createElement: () => createElement(),
    };
    const history = {
        state: {},
        replaceState(state, _title, url) {
            this.state = state;
            if (url) {
                const normalized = new URL(url, location);
                location.href = normalized.href;
                location.search = normalized.search;
            }
        },
    };
    vm.runInNewContext(script, {
        document, Map, URL, URLSearchParams, location, history,
        localStorage: {
            getItem: key => storage.get(key) ?? null,
            setItem: (key, value) => storage.set(key, value),
        },
        CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
    });
    return {
        toggle, popup, activeCount, topicsInput, choice, contents, sectionToggles,
        summaries, selectedPills, selectedHeaders, clearButtons, tagChoice, doneCount, documentListeners,
        resetButton, storage, dispatchedEvents, location,
        getSearchFocusCount: () => searchFocusCount,
    };
}

test("filter accordion allows one expanded section or none without clearing section state", () => {
    const state = setup();
    const [topics, tags] = state.sectionToggles;

    state.toggle.dispatch("click");
    assert.equal(state.popup.hidden, false);
    assert.equal(state.getSearchFocusCount(), 0);

    state.topicsInput.value = "tech";
    state.choice.dispatch("click");
    topics.dispatch("click");
    assert.equal(topics.getAttribute("aria-expanded"), "true");
    assert.equal(state.contents["filter-topics-content"].hidden, false);

    tags.dispatch("click");
    assert.equal(topics.getAttribute("aria-expanded"), "false");
    assert.equal(state.contents["filter-topics-content"].hidden, true);
    assert.equal(tags.getAttribute("aria-expanded"), "true");
    assert.equal(state.contents["filter-tags-content"].hidden, false);

    tags.dispatch("click");
    assert.equal(state.sectionToggles.every(section => section.getAttribute("aria-expanded") === "false"), true);
    assert.equal(state.topicsInput.value, "tech");
    assert.equal(state.summaries.topics.textContent, "1 selected");
    assert.equal(state.activeCount.textContent, "1");
    assert.equal(state.getSearchFocusCount(), 0);

    state.toggle.dispatch("click");
    state.toggle.dispatch("click");
    assert.equal(state.popup.hidden, false);
    assert.equal(state.summaries.topics.textContent, "1 selected");
    assert.equal(state.topicsInput.value, "tech");
});

test("removing a selected pill updates its counts without triggering outside dismissal", () => {
    const state = setup();
    const topics = state.sectionToggles[0];
    state.toggle.dispatch("click");
    state.topicsInput.value = "tech";
    state.choice.dispatch("click");
    topics.dispatch("click");
    assert.equal(state.choice.getAttribute("aria-checked"), "true");

    const pill = state.selectedPills.topics.children[0];
    const removalIcon = pill.children[1];
    const event = {
        target: removalIcon,
        cancelBubble: false,
        stopPropagation() { this.cancelBubble = true; },
    };
    pill.dispatch("click", event);
    if (!event.cancelBubble) state.documentListeners.click(event);

    assert.equal(event.cancelBubble, true);
    assert.equal(state.popup.hidden, false);
    assert.equal(topics.getAttribute("aria-expanded"), "true");
    assert.equal(state.topicsInput.value, "tech");
    assert.equal(state.choice.getAttribute("aria-checked"), "false");
    assert.equal(state.summaries.topics.textContent, "All");
    assert.equal(state.activeCount.hidden, true);
    assert.equal(state.doneCount.textContent, "");
});

test("category clear only removes that category and preserves its search and open section", () => {
    const state = setup();
    const topics = state.sectionToggles[0];
    state.toggle.dispatch("click");
    state.topicsInput.value = "tech";
    state.choice.dispatch("click");
    state.topicsInput.value = "tech";
    state.tagChoice.dispatch("click");
    state.selectedHeaders.topics.hidden = false;
    state.selectedHeaders.tags.hidden = false;
    topics.dispatch("click");

    state.clearButtons.topics.dispatch("click");

    assert.equal(state.popup.hidden, false);
    assert.equal(topics.getAttribute("aria-expanded"), "true");
    assert.equal(state.topicsInput.value, "tech");
    assert.equal(state.choice.getAttribute("aria-checked"), "false");
    assert.equal(state.tagChoice.getAttribute("aria-checked"), "true");
    assert.equal(state.selectedPills.topics.children.length, 0);
    assert.equal(state.selectedPills.tags.children.length, 1);
    assert.equal(state.selectedHeaders.topics.hidden, true);
    assert.equal(state.selectedHeaders.tags.hidden, false);
    assert.equal(state.summaries.topics.textContent, "All");
    assert.equal(state.summaries.tags.textContent, "1 selected");
    assert.equal(state.activeCount.textContent, "1");
    assert.equal(state.doneCount.textContent, "· 1 active filter");
    assert.deepEqual(JSON.parse(state.storage.get("reelNews.saved.filters.reader")), {
        topicIds: [], tagIds: ["8"],
    });
});

test("saved filters restore per user when the URL has no filter parameters", () => {
    const state = setup({ storedFilters: { topicIds: ["7"], tagIds: ["8"] } });

    assert.equal(state.choice.getAttribute("aria-checked"), "true");
    assert.equal(state.tagChoice.getAttribute("aria-checked"), "true");
    assert.equal(state.activeCount.textContent, "2");
    assert.deepEqual(JSON.parse(JSON.stringify(state.dispatchedEvents[0].detail)), {
        topicIds: ["7"], tagIds: ["8"],
    });
});

test("URL filters take precedence over local state and invalid IDs are discarded", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&topic=7&tag=999",
        storedFilters: { topicIds: [], tagIds: ["8"] },
    });

    assert.equal(state.choice.getAttribute("aria-checked"), "true");
    assert.equal(state.tagChoice.getAttribute("aria-checked"), "false");
    assert.equal(state.location.search, "?filter=saved&topic=7");
    assert.deepEqual(JSON.parse(state.storage.get("reelNews.saved.filters.reader")), {
        topicIds: ["7"], tagIds: [],
    });
});

test("active filter removal only deselects its matching entry and keeps the popup state", () => {
    const state = setup({ storedFilters: { topicIds: ["7"], tagIds: ["8"] } });
    const topics = state.sectionToggles[0];
    state.toggle.dispatch("click");
    topics.dispatch("click");
    state.topicsInput.value = "tech";

    const pill = createElement();
    pill.hasActiveFilter = true;
    pill.dataset = { filterCategory: "topics", filterId: "7" };
    const icon = createElement();
    icon.parentNode = pill;
    const event = {
        target: icon,
        preventDefault() {},
        stopPropagation() {},
    };
    state.documentListeners.click(event);

    assert.equal(state.popup.hidden, false);
    assert.equal(topics.getAttribute("aria-expanded"), "true");
    assert.equal(state.topicsInput.value, "tech");
    assert.equal(state.choice.getAttribute("aria-checked"), "false");
    assert.equal(state.tagChoice.getAttribute("aria-checked"), "true");
    assert.equal(state.activeCount.textContent, "1");
    assert.deepEqual(JSON.parse(state.storage.get("reelNews.saved.filters.reader")), {
        topicIds: [], tagIds: ["8"],
    });
});

test("Reset all stores empty selections so cleared filters are not restored", () => {
    const state = setup({ storedFilters: { topicIds: ["7"], tagIds: ["8"] } });

    state.resetButton.dispatch("click");

    assert.equal(state.choice.getAttribute("aria-checked"), "false");
    assert.equal(state.tagChoice.getAttribute("aria-checked"), "false");
    assert.equal(state.activeCount.hidden, true);
    assert.deepEqual(JSON.parse(state.storage.get("reelNews.saved.filters.reader")), {
        topicIds: [], tagIds: [],
    });
    assert.deepEqual(JSON.parse(JSON.stringify(state.dispatchedEvents.at(-1).detail)), {
        topicIds: [], tagIds: [],
    });
});
