const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../static/stories/js/filters-popup.js"), "utf8");
const anyDateFilters = () => Object.fromEntries(
    ["publication_date", "last_updated", "date_saved"].map(key => [
        key, { period: "any", from: "", to: "" },
    ]),
);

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
        remove() { this.removed = true; },
        closest(selector) {
            for (let node = this; node; node = node.parentNode) {
                if (selector === "[data-active-filter]" && node.hasActiveFilter) return node;
                if (selector === "[data-active-date-filter]" && node.hasActiveDateFilter) return node;
                if (selector === "[data-active-status-filter]" && node.hasActiveStatusFilter) return node;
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
    const clearSearch = { topics: createElement(), tags: createElement() };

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
    const dateKeys = ["publication_date", "last_updated", "date_saved"];
    const dateOptionGroups = {};
    const dateInputs = {};
    const dateCustomRanges = {};
    const dateErrors = {};
    const dateSummaries = {};
    for (const key of dateKeys) {
        const group = createElement();
        const radios = ["any", "24h", "week", "month", "year", "custom"].map(value => {
            const radio = createElement();
            radio.value = value;
            radio.parentElement = createElement();
            radio.parentElement.dataset = {};
            return radio;
        });
        group.querySelectorAll = () => radios;
        dateOptionGroups[key] = { group, radios };
        const custom = createElement();
        custom.hidden = true;
        dateCustomRanges[key] = custom;
        dateInputs[key] = {
            from: createElement(),
            to: createElement(),
        };
        dateInputs[key].from.value = "";
        dateInputs[key].to.value = "";
        dateErrors[key] = createElement();
        dateErrors[key].hidden = true;
        dateSummaries[key] = createElement();
    }
    const storyStatusSummary = createElement();
    const storyStatusOptions = createElement();
    const storyStatusRadios = ["all", "active", "archived"].map(value => {
        const radio = createElement();
        radio.value = value;
        radio.parentElement = createElement();
        radio.parentElement.dataset = {};
        return radio;
    });
    storyStatusOptions.querySelectorAll = () => storyStatusRadios;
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
        if (selector === "[data-story-status-options]") return storyStatusOptions;
        if (selector === "[data-story-status-summary]") return storyStatusSummary;
        for (const key of dateKeys) {
            if (selector === `[data-date-filter-options="${key}"]`) return dateOptionGroups[key].group;
            if (selector === `[data-date-custom="${key}"]`) return dateCustomRanges[key];
            if (selector === `[data-date-from="${key}"]`) return dateInputs[key].from;
            if (selector === `[data-date-to="${key}"]`) return dateInputs[key].to;
            if (selector === `[data-date-error="${key}"]`) return dateErrors[key];
            if (selector === `[data-date-summary="${key}"]`) return dateSummaries[key];
        }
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
        if (selector === '[data-clear-search="topics"]') return clearSearch.topics;
        if (selector === '[data-clear-search="tags"]') return clearSearch.tags;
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
        window: { trackBackdrop: () => () => true },
        document, Map, URL, URLSearchParams, location, history,
        localStorage: {
            getItem: key => storage.get(key) ?? null,
            setItem: (key, value) => storage.set(key, value),
        },
        CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
    });
    return {
        toggle, popup, activeCount, topicsInput, choice, contents, sectionToggles,
        tagsInput, clearSearch, options,
        summaries, selectedPills, selectedHeaders, clearButtons, tagChoice, doneCount, documentListeners,
        resetButton, dateOptionGroups, dateInputs, dateCustomRanges, dateErrors, dateSummaries,
        storage, dispatchedEvents, location,
        storyStatusRadios, storyStatusSummary,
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

test("clearing topic and tag searches restores options without changing filters", () => {
    const state = setup();
    state.choice.dispatch("click");
    state.tagChoice.dispatch("click");
    const eventCount = state.dispatchedEvents.length;
    for (const kind of ["topics", "tags"]) {
        const input = state[kind + "Input"];
        const option = kind === "topics" ? state.choice : state.tagChoice;
        const noMatches = state.options[kind].children.at(-1);
        input.value = "missing";
        input.dispatch("input");
        assert.equal(option.hidden, true);
        assert.equal(noMatches.hidden, false);
        state.clearSearch[kind].dispatch("click");
        assert.equal(input.value, "");
        assert.equal(option.hidden, false);
        assert.equal(noMatches.hidden, true);
        assert.equal(state.choice.getAttribute("aria-checked"), "true");
        assert.equal(state.tagChoice.getAttribute("aria-checked"), "true");
        assert.equal(state.dispatchedEvents.length, eventCount);
    }
    assert.equal(state.getSearchFocusCount(), 1);
    assert.equal(state.tagsInput.focused, true);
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
        topicIds: [], tagIds: ["8"], dateFilters: anyDateFilters(), storyStatus: "all",
    });
});

test("saved filters restore per user when the URL has no filter parameters", () => {
    const state = setup({ storedFilters: { topicIds: ["7"], tagIds: ["8"] } });

    assert.equal(state.choice.getAttribute("aria-checked"), "true");
    assert.equal(state.tagChoice.getAttribute("aria-checked"), "true");
    assert.equal(state.activeCount.textContent, "2");
    assert.deepEqual(JSON.parse(JSON.stringify(state.dispatchedEvents[0].detail)), {
        topicIds: ["7"], tagIds: ["8"],
        dateFilters: {
            publication_date: { period: "any", from: "", to: "" },
            last_updated: { period: "any", from: "", to: "" },
            date_saved: { period: "any", from: "", to: "" },
        },
        storyStatus: "all",
        filterSetId: null,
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
        topicIds: ["7"], tagIds: [], dateFilters: anyDateFilters(), storyStatus: "all",
    });
});

test("date range state restores from URL and takes precedence over local storage", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&publication_date=custom&publication_date_from=2026-04-01&publication_date_to=2026-04-08",
        storedFilters: {
            topicIds: [],
            tagIds: [],
            dateFilters: {
                publication_date: { period: "week", from: "", to: "" },
            },
        },
    });

    const options = state.dateOptionGroups.publication_date;
    assert.equal(options.radios.find(radio => radio.value === "custom").checked, true);
    assert.equal(state.dateInputs.publication_date.from.value, "2026-04-01");
    assert.equal(state.dateInputs.publication_date.to.value, "2026-04-08");
    assert.equal(state.dateSummaries.publication_date.textContent, "2026-04-01 – 2026-04-08");
    assert.equal(state.activeCount.textContent, "1");
    assert.equal(JSON.parse(state.storage.get("reelNews.saved.filters.reader"))
        .dateFilters.publication_date.period, "custom");
});

test("each selected date category contributes one active filter", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&publication_date=week&last_updated=month&date_saved=year",
    });

    assert.equal(state.activeCount.textContent, "3");
    assert.equal(state.doneCount.textContent, "· 3 active filters");
});

test("status selection updates the summary, counts, URL event, and stored state", () => {
    const state = setup();
    const active = state.storyStatusRadios.find(radio => radio.value === "active");

    active.dispatch("change");

    assert.equal(active.checked, true);
    assert.equal(state.storyStatusSummary.textContent, "Active");
    assert.equal(state.activeCount.textContent, "1");
    assert.equal(state.doneCount.textContent, "· 1 active filter");
    assert.equal(state.dispatchedEvents.at(-1).detail.storyStatus, "active");
    assert.equal(JSON.parse(state.storage.get("reelNews.saved.filters.reader")).storyStatus, "active");
});

test("status URL state takes precedence over local storage and invalid values normalize to all", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&story_status=archived",
        storedFilters: { storyStatus: "active" },
    });

    assert.equal(state.storyStatusRadios.find(radio => radio.value === "archived").checked, true);
    assert.equal(state.storyStatusSummary.textContent, "Archived");
    assert.equal(state.activeCount.textContent, "1");
    assert.equal(JSON.parse(state.storage.get("reelNews.saved.filters.reader")).storyStatus, "archived");

    const invalid = setup({
        href: "https://example.test/?filter=saved&story_status=unknown",
        storedFilters: { storyStatus: "active" },
    });
    assert.equal(invalid.location.search, "?filter=saved");
    assert.equal(invalid.storyStatusSummary.textContent, "All stories");
    assert.equal(invalid.activeCount.hidden, true);
});

test("removing the status pill clears only status and updates the active filter count", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&topic=7&story_status=archived",
    });
    const pill = createElement();
    pill.hasActiveStatusFilter = true;
    pill.parentNode = createElement();
    const icon = createElement();
    icon.parentNode = pill;

    state.documentListeners.click({
        target: icon,
        preventDefault() {},
        stopPropagation() {},
    });

    assert.equal(pill.removed, true);
    assert.equal(state.choice.getAttribute("aria-checked"), "true");
    assert.equal(state.storyStatusSummary.textContent, "All stories");
    assert.equal(state.activeCount.textContent, "1");
    assert.equal(JSON.parse(state.storage.get("reelNews.saved.filters.reader")).storyStatus, "all");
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
        topicIds: [], tagIds: ["8"], dateFilters: anyDateFilters(), storyStatus: "all",
    });
});

test("active date-pill removal clears only its date category", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&topic=7&date_saved=week",
    });
    const pill = createElement();
    pill.hasActiveDateFilter = true;
    pill.dataset = { activeDateFilter: "date_saved" };
    const icon = createElement();
    icon.parentNode = pill;

    state.documentListeners.click({
        target: icon,
        preventDefault() {},
        stopPropagation() {},
    });

    assert.equal(state.choice.getAttribute("aria-checked"), "true");
    assert.equal(state.activeCount.textContent, "1");
    assert.equal(state.dateSummaries.date_saved.textContent, "Any time");
    assert.equal(pill.removed, true);
    assert.equal(JSON.parse(state.storage.get("reelNews.saved.filters.reader"))
        .dateFilters.date_saved.period, "any");
});

test("Reset all stores empty date and tag selections so they are not restored", () => {
    const state = setup({
        storedFilters: {
            topicIds: ["7"],
            tagIds: ["8"],
            storyStatus: "archived",
            dateFilters: {
                publication_date: { period: "any", from: "", to: "" },
                last_updated: { period: "any", from: "", to: "" },
                date_saved: { period: "week", from: "", to: "" },
            },
        },
    });

    state.resetButton.dispatch("click");

    assert.equal(state.choice.getAttribute("aria-checked"), "false");
    assert.equal(state.tagChoice.getAttribute("aria-checked"), "false");
    assert.equal(state.activeCount.hidden, true);
    assert.equal(state.storyStatusSummary.textContent, "All stories");
    assert.deepEqual(JSON.parse(state.storage.get("reelNews.saved.filters.reader")), {
        topicIds: [], tagIds: [], dateFilters: anyDateFilters(), storyStatus: "all",
    });
    assert.deepEqual(JSON.parse(JSON.stringify(state.dispatchedEvents.at(-1).detail)), {
        topicIds: [], tagIds: [],
        dateFilters: anyDateFilters(),
        storyStatus: "all",
        filterSetId: null,
    });
});

test("Clear all removes date and topic filters and persists the empty state", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&topic=7&date_saved=week&story_status=active",
    });
    const clearAll = createElement();
    clearAll.hasClearFilters = true;

    state.documentListeners.click({
        target: clearAll,
        preventDefault() {},
        stopPropagation() {},
    });

    assert.equal(state.choice.getAttribute("aria-checked"), "false");
    assert.equal(state.activeCount.hidden, true);
    assert.equal(state.dateSummaries.date_saved.textContent, "Any time");
    assert.equal(state.storyStatusSummary.textContent, "All stories");
    assert.deepEqual(JSON.parse(state.storage.get("reelNews.saved.filters.reader")), {
        topicIds: [], tagIds: [], dateFilters: anyDateFilters(), storyStatus: "all",
    });
});

test("date preset selections update summaries, counts, and persistent filter state", () => {
    const state = setup();
    const week = state.dateOptionGroups.publication_date.radios.find(radio => radio.value === "week");

    week.dispatch("change", { target: week });

    assert.equal(week.checked, true);
    assert.equal(state.dateSummaries.publication_date.textContent, "Past week");
    assert.equal(state.activeCount.textContent, "1");
    assert.equal(state.doneCount.textContent, "· 1 active filter");
    assert.deepEqual(JSON.parse(state.storage.get("reelNews.saved.filters.reader")).dateFilters, {
        publication_date: { period: "week", from: "", to: "" },
        last_updated: { period: "any", from: "", to: "" },
        date_saved: { period: "any", from: "", to: "" },
    });
});

test("custom date ranges remain inactive until complete and valid", () => {
    const state = setup();
    const custom = state.dateOptionGroups.publication_date.radios.find(radio => radio.value === "custom");
    custom.dispatch("change", { target: custom });
    state.dateInputs.publication_date.from.value = "2026-04-04";
    state.dateInputs.publication_date.from.dispatch("change", {
        target: state.dateInputs.publication_date.from,
    });

    assert.equal(state.dateCustomRanges.publication_date.hidden, false);
    assert.equal(state.dateErrors.publication_date.hidden, false);
    assert.equal(state.activeCount.hidden, true);

    state.dateInputs.publication_date.to.value = "2026-04-04";
    state.dateInputs.publication_date.to.dispatch("change", {
        target: state.dateInputs.publication_date.to,
    });
    assert.equal(state.dateErrors.publication_date.hidden, true);
    assert.equal(state.dateSummaries.publication_date.textContent, "2026-04-04 – 2026-04-04");
    assert.equal(state.activeCount.textContent, "1");
});

test("applying a saved set replaces every selected category and persists its association", () => {
    const state = setup({
        storedFilters: {
            topicIds: ["7"],
            tagIds: ["8"],
            storyStatus: "active",
            dateFilters: {
                publication_date: { period: "24h", from: "", to: "" },
            },
        },
    });

    state.documentListeners["saved-filter-set-apply"]({
        detail: {
            filterSetId: 12,
            configuration: {
                version: 1,
                filters: {
                    topics: [],
                    tags: [8],
                    publication_date: { period: "week" },
                    last_updated: { period: "any" },
                    date_saved: { period: "custom", from: "2026-04-01", to: "2026-04-08" },
                    story_status: "archived",
                },
            },
        },
    });

    assert.equal(state.choice.getAttribute("aria-checked"), "false");
    assert.equal(state.tagChoice.getAttribute("aria-checked"), "true");
    assert.equal(state.dateSummaries.publication_date.textContent, "Past week");
    assert.equal(state.dateSummaries.date_saved.textContent, "2026-04-01 – 2026-04-08");
    assert.equal(state.storyStatusSummary.textContent, "Archived");
    const stored = JSON.parse(state.storage.get("reelNews.saved.filters.reader"));
    assert.equal(stored.filterSetId, "12");
    assert.deepEqual(stored.topicIds, []);
    assert.equal(stored.storyStatus, "archived");
    assert.equal(state.dispatchedEvents.at(-1).detail.filterSetId, "12");
});

test("Reset all clears the saved set association", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&topic=7&filter_set=12",
        storedFilters: { filterSetId: "99" },
    });

    state.resetButton.dispatch("click");

    assert.equal(state.choice.getAttribute("aria-checked"), "false");
    assert.equal(JSON.parse(state.storage.get("reelNews.saved.filters.reader")).filterSetId, undefined);
    assert.equal(state.dispatchedEvents.at(-1).detail.filterSetId, null);
});

test("deleting an applied set clears only its association", () => {
    const state = setup({
        href: "https://example.test/?filter=saved&topic=7&story_status=archived&filter_set=12",
    });

    state.documentListeners["saved-filter-set-association-change"]({
        detail: { filterSetId: null },
    });

    assert.equal(state.choice.getAttribute("aria-checked"), "true");
    assert.equal(state.storyStatusSummary.textContent, "Archived");
    const stored = JSON.parse(state.storage.get("reelNews.saved.filters.reader"));
    assert.deepEqual(stored.topicIds, ["7"]);
    assert.equal(stored.storyStatus, "archived");
    assert.equal(stored.filterSetId, undefined);
    assert.equal(state.dispatchedEvents.at(-1).detail.filterSetId, null);
});
