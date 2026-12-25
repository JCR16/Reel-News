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

function setup() {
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
    const document = {
        getElementById: id => id === "filters-toggle" ? toggle : popup,
        addEventListener: (name, listener) => { documentListeners[name] = listener; },
        createElement: () => createElement(),
    };
    vm.runInNewContext(script, { document, Map });
    return {
        toggle, popup, activeCount, topicsInput, choice, contents, sectionToggles,
        summaries, selectedPills, selectedHeaders, clearButtons, tagChoice, doneCount, documentListeners,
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
});
