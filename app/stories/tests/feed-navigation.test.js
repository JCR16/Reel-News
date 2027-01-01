const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../static/stories/js/feed-navigation.js"), "utf8");

function setup() {
    const handlers = {}, actionHandlers = {}, timers = new Map(), saved = [];
    const status = { textContent: "" };
    const feed = {
        scrollTop: 0, clientTop: 0,
        querySelectorAll: () => cards,
        getBoundingClientRect: () => ({ top: 0, bottom: 100 }),
        scrollTo({ top }) { this.scrollTop = top; },
        addEventListener(event, handler) { handlers[event] = handler; },
    };
    const cards = [0, 1].map(index => ({
        dataset: { storyId: String(index + 1) },
        getBoundingClientRect: () => ({ top: index * 100 - feed.scrollTop, bottom: (index + 1) * 100 - feed.scrollTop, height: 100 }),
        querySelector(selector) {
            return selector.includes("bookmark") ? { getAttribute: () => "false" } : { storyId: String(index + 1) };
        },
        append() {},
    }));
    const storyActions = {
        disabled: true,
        style: { setProperty() {}, removeProperty() {} },
        append(controls) { this.firstElementChild = controls; },
        addEventListener(event, handler) { actionHandlers[event] = handler; },
    };
    const pill = { getBoundingClientRect: () => ({ top: 80, bottom: 100, height: 20 }) };
    const selectors = { ".feed": feed, ".feed-story-actions": storyActions, ".feed-action-status": status, ".navigation-pill": pill };
    const location = { pathname: "/", search: "", hash: "" };
    vm.runInNewContext(script, {
        document: { querySelector: selector => selectors[selector], getElementById: () => null },
        window: {
            location,
            cancelAnimationFrame() {}, requestAnimationFrame: () => 1,
            setTimeout(fn, ms) { timers.set(fn, ms); return fn; },
            clearTimeout(fn) { timers.delete(fn); }, addEventListener() {},
        },
        location, history: {}, performance: { getEntriesByType: () => [{ type: "navigate" }] },
        feedSession: { save: id => saved.push(id), read: () => null, returnHash: "#return" },
        IntersectionObserver: class { observe() {} },
    });
    function click() {
        const event = { preventDefault() { this.prevented = true; }, stopPropagation() { this.stopped = true; } };
        actionHandlers.click(event);
        return event;
    }
    return { feed, handlers, storyActions, status, timers, saved, click };
}

test("scrolling locks story actions without scheduling passive feedback", () => {
    const { feed, handlers, storyActions, status, timers, saved } = setup();
    assert.equal(storyActions.disabled, false);
    feed.scrollTop = 40;
    handlers.scroll();
    assert.equal(storyActions.disabled, true);
    assert.equal(status.textContent, "");
    assert.equal(timers.size, 0);
    feed.scrollTop = 100;
    handlers.scrollend({ type: "scrollend" });
    assert.equal(storyActions.disabled, false);
    assert.equal(storyActions.firstElementChild.storyId, "2");
    assert.deepEqual(saved, ["1", "2"]);
});

test("a caught unsettled activation is blocked, briefly announces feedback, and clears on settling", () => {
    const { feed, handlers, storyActions, status, timers, click } = setup();
    // A click can arrive before the queued scroll handler has disabled the fieldset.
    feed.scrollTop = 40;
    const event = click();
    assert.equal(event.prevented, true);
    assert.equal(event.stopped, true);
    assert.equal(status.textContent, "Wait for the story to settle.");
    assert.deepEqual([...timers.values()], [1500]);
    [...timers.keys()][0]();
    assert.equal(status.textContent, "");
    handlers.scroll();
    click();
    feed.scrollTop = 100;
    handlers.scrollend({ type: "scrollend" });
    assert.equal(storyActions.disabled, false);
    assert.equal(status.textContent, "");
    assert.equal(timers.size, 0);
    assert.equal(click().prevented, undefined);
});