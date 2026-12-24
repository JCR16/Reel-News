const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../static/stories/js/article-input.js"), "utf8");

function row(content = "", selection = "unknown") {
    const text = Object.assign(new EventTarget(), { value: content });
    const paywall = Object.assign(new EventTarget(), { value: selection });
    const edited = { value: content ? "1" : "" };
    const revert = new EventTarget();
    const toggle = {}, feedbackRow = {};
    const reclassify = { closest: () => toggle, checked: false, matches: () => true };
    const feedback = { closest: () => feedbackRow, value: "" };
    const fields = {
        'textarea[name$="-text"]': text,
        'select[name$="-ispaywalled"]': paywall,
        'input[name$="-paywall_edited"]': edited,
        ".revert-paywall": revert,
        'input[name$="-reclassify"]': reclassify,
        'textarea[name$="-bias_feedback"]': feedback,
    };
    const item = {
        paywall, edited, revert, reclassify, feedback, toggle, feedbackRow,
        querySelector: selector => fields[selector] ??= {},
        type(value) {
            text.value = value;
            text.dispatchEvent(new Event("input"));
        },
        choose(value) {
            paywall.value = value;
            paywall.dispatchEvent(new Event("change"));
        },
    };
    reclassify.closest = selector => selector === "fieldset" ? item : toggle;
    return item;
}

function setup(...rows) {
    const timers = new Set();
    const requests = [];
    const container = Object.assign(new EventTarget(), {
        dataset: { checkUrl: "/check/" }, querySelectorAll: () => rows,
    });
    container.addEventListener = (name, listener) => { container[name] = listener; };
    vm.runInNewContext(script, {
        document: {
            getElementById: id => id === "article-forms" ? container : new EventTarget(),
            querySelector: () => ({ value: "token" }),
        },
        URLSearchParams,
        console: { error() {} },
        setTimeout(fn, delay) {
            assert.equal(delay, 600);
            timers.add(fn);
            return fn;
        },
        clearTimeout: fn => timers.delete(fn),
        fetch: (_, options) => new Promise(resolve => {
            requests.push({
                text: options.body.get("text"),
                respond: result => resolve({ ok: Boolean(result), json: () => result }),
            });
        }),
    });
    return {
        requests,
        toggle(item, checked) {
            item.reclassify.checked = checked;
            container.change({ target: item.reclassify });
        },
        flush() {
            const pending = [...timers].map(fn => fn());
            timers.clear();
            return Promise.all(pending);
        },
    };
}

test("classification panel groups details and reveals feedback only on request", async () => {
    const item = row();
    const page = setup(item);
    const panel = item.querySelector(".article-classification");
    const status = item.querySelector(".classification-status");
    const details = item.querySelector(".classification-details");
    assert.equal(panel.hidden, true);
    item.type("classified");
    assert.equal(panel.hidden, false);
    assert.match(status.textContent, /Checking/);
    assert.equal(item.toggle.hidden, true);
    const done = page.flush();
    page.requests[0].respond({ status: "existing", label: "Center", confidence: 0.71 });
    await done;
    assert.equal(status.textContent, "Existing article found ✓");
    assert.equal(details.hidden, false);
    assert.equal(item.querySelector(".classification-label").textContent, "Center");
    assert.equal(item.querySelector(".classification-confidence").textContent, "71%");
    assert.equal(item.toggle.hidden, false);
    assert.equal(item.feedbackRow.hidden, true);
    page.toggle(item, true);
    assert.equal(item.feedbackRow.hidden, false);
    page.toggle(item, false);
    assert.equal(item.feedbackRow.hidden, true);
    for (const state of ["new", "unrated", "error"]) {
        item.type(state);
        const pending = page.flush();
        page.requests.at(-1).respond(state === "error" ? null : { status: state });
        await pending;
        assert.match(status.textContent, state === "error" ? /Unable/ : /classified automatically/);
        assert.equal(details.hidden, true);
        assert.equal(item.toggle.hidden, true);
        assert.equal(item.feedbackRow.hidden, true);
    }
    item.type("");
    assert.equal(panel.hidden, true);
});

test("new, classified and unrated source defaults are independent across rows", async () => {
    for (const status of ["existing", "unrated"]) {
        const rows = [row(), row(), row(), row()];
        const page = setup(...rows);
        rows.forEach((item, index) => item.type("Source " + index));
        const done = page.flush();
        page.requests[0].respond({ status: "new" });
        [true, false, null].forEach((ispaywalled, i) => page.requests[i + 1].respond({ status, ispaywalled }));
        await done;
        assert.deepEqual(rows.map(r => r.paywall.value), ["false", "true", "false", "unknown"]);
    }
});

test("manual selections win during debounce and fetch, including repeated unchanged input", async () => {
    const a = row(), b = row();
    const page = setup(a, b);
    a.type("first");
    a.choose("true");
    b.type("second");
    const done = page.flush();
    b.choose("unknown");
    a.type(" first ");
    page.requests.forEach(request => request.respond({ status: "new" }));
    await done;
    assert.equal(a.paywall.value, "true");
    assert.equal(b.paywall.value, "unknown");
    assert.equal(a.edited.value, "1");
    assert.equal(b.edited.value, "1");
});

test("changed content resets the selection and ignores a late response even after reverting text", async () => {
    const item = row();
    const page = setup(item);
    item.type("A");
    const stale = page.flush();
    item.choose("false");
    item.type("B");
    assert.equal(item.paywall.value, "unknown");
    assert.equal(item.edited.value, "");
    assert.equal(item.revert.hidden, true);
    item.type("A");
    const latest = page.flush();
    assert.deepEqual(page.requests.map(r => r.text), ["A", "A"]);
    page.requests[1].respond({ status: "existing", ispaywalled: true });
    await latest;
    page.requests[0].respond({ status: "new" });
    await stale;
    assert.equal(item.paywall.value, "true");
    assert.equal(item.querySelector(".paywall-saved span").textContent, "Yes");
    assert.equal(item.revert.disabled, true);
});

test("pending, failed and empty lookups never default to No", async () => {
    const item = row();
    const page = setup(item);
    item.type("source");
    const done = page.flush();
    assert.equal(item.paywall.value, "unknown");
    page.requests[0].respond(null);
    await done;
    assert.equal(item.paywall.value, "unknown");
    item.type("");
    await page.flush();
    assert.equal(page.requests.length, 1);
    assert.equal(item.edited.value, "");
});

test("bound manual choices and classification feedback survive the initial lookup", async () => {
    const item = row("same article", "false");
    item.reclassify.checked = true;
    item.feedback.value = "Keep this";
    const page = setup(item);
    const done = page.flush();
    page.requests[0].respond({ status: "existing", ispaywalled: true });
    await done;
    assert.equal(item.paywall.value, "false");
    assert.equal(item.feedback.value, "Keep this");
    assert.equal(item.reclassify.checked, true);
    assert.equal(item.revert.disabled, false);
    item.revert.dispatchEvent(new Event("click"));
    assert.equal(item.paywall.value, "true");
    assert.equal(item.feedback.value, "Keep this");
    assert.equal(item.reclassify.checked, true);
});

test("explicit Unknown survives validation and a pending lookup without losing the saved baseline", async () => {
    const bound = row("posted source", "unknown");
    const pending = row();
    const page = setup(bound, pending);
    pending.type("another source");
    const done = page.flush();
    pending.choose("true");
    pending.choose("unknown");
    page.requests[0].respond({ status: "existing", ispaywalled: true });
    page.requests[1].respond({ status: "unrated", ispaywalled: false });
    await done;
    for (const item of [bound, pending]) {
        assert.equal(item.paywall.value, "unknown");
        assert.equal(item.edited.value, "1");
        assert.equal(item.revert.disabled, false);
        item.revert.dispatchEvent(new Event("click"));
    }
    assert.equal(bound.paywall.value, "true");
    assert.equal(pending.paywall.value, "false");
});

test("each existing row reverts independently to Yes, No or Unknown", async () => {
    for (const status of ["existing", "unrated"]) {
        const rows = [row(), row(), row()];
        const page = setup(...rows);
        rows.forEach((item, i) => item.type("Article " + i));
        const done = page.flush();
        [true, false, null].forEach((ispaywalled, i) => page.requests[i].respond({ status, ispaywalled }));
        await done;
        rows.forEach((item, i) => {
            assert.equal(item.revert.hidden, false);
            assert.equal(item.revert.disabled, true);
            assert.equal(item.querySelector(".paywall-saved span").textContent, ["Yes", "No", "Unknown"][i]);
            item.choose(i === 2 ? "true" : "unknown");
            assert.equal(item.edited.value, "1");
            assert.equal(item.revert.disabled, false);
            assert.match(item.querySelector(".paywall-change").textContent, /Unsaved/);
        });
        rows.forEach((item, i) => {
            assert.equal(item.revert.disabled, false);
            item.revert.dispatchEvent(new Event("click"));
            assert.equal(item.paywall.value, ["true", "false", "unknown"][i]);
            assert.equal(item.edited.value, "");
            assert.equal(item.revert.disabled, true);
            assert.equal(item.querySelector(".paywall-change").textContent, "");
        });
        rows[0].choose("unknown");
        rows[0].type("another article");
        assert.equal(rows[0].revert.hidden, true);
        assert.equal(rows[0].edited.value, "");
        const lookup = page.flush();
        page.requests.at(-1).respond({ status: "new" });
        await lookup;
        assert.equal(rows[0].paywall.value, "false");
        assert.equal(rows[0].revert.hidden, true);
    }
});
