const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../static/stories/js/feed-share.js"), "utf8");
const original = "https://News.example:443/a%2Fb?q=1&next=%20#section";

function setup(writeText, story = false) {
    const timers = new Map();
    const status = {
        textContent: "",
        classList: { toggle(name, active) { status.error = active; } },
    };
    const button = {
        dataset: { shareUrl: "/stories/83/" },
        addEventListener(event, listener) {
            assert.equal(event, "click");
            this.click = listener;
        },
    };
    const card = {
        closest: () => null,
        querySelector(selector) {
            if (selector === ".share-button") return button;
            if (selector === ".source-card") return { getAttribute: key => key === "href" && original };
            return status;
        },
    };
    button.parentElement = card;
    vm.runInNewContext(script, {
        URL,
        navigator: { clipboard: { writeText } },
        window: {
            location: { origin: "https://reel.example" },
            setTimeout(fn, ms) { timers.set(fn, ms); return fn; },
            clearTimeout(fn) { timers.delete(fn); },
        },
        document: { addEventListener() {}, querySelectorAll(selector) {
            if (story) return selector === ".article-share" ? [card] : [];
            return selector === ".source-copy" ? [button] : [];
        } },
    });
    return { button, status, timers };
}

test("source copies the unmodified href and restores the icon after two seconds", async () => {
    const writes = [];
    const { button, status, timers } = setup(url => writes.push(url));
    await button.click();
    assert.deepEqual(writes, [original]);
    assert.equal(status.textContent, "Copied! ✓");
    assert.deepEqual([...timers.values()], [2000]);
    [...timers.keys()][0]();
    assert.equal(status.textContent, "");
});

test("clipboard denial is announced and a retry clears the error", async () => {
    let denied = true;
    const { button, status, timers } = setup(async () => {
        if (denied) throw new Error("denied");
    });
    await button.click();
    assert.equal(status.textContent, "Copy failed");
    assert.equal(status.error, true);
    denied = false;
    await button.click();
    assert.equal(status.error, false);
    assert.equal(status.textContent, "Copied! ✓");
    assert.equal(timers.size, 1);
});

test("story sharing still resolves the path against the site origin", async () => {
    const writes = [];
    const { button, status, timers } = setup(url => writes.push(url), true);
    await button.click();
    assert.deepEqual(writes, ["https://reel.example/stories/83/"]);
    assert.equal(status.textContent, "Link copied");
    assert.deepEqual([...timers.values()], [2500]);
});
