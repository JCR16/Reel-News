const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../static/stories/js/publisher-logo.js"), "utf8");
const found = "https://cdn.example/logo.png";

function setup(landing = "https://news.example/", original = "") {
    const page = Object.assign(new EventTarget(), {value: landing});
    const name = {value: "Edited publisher"};
    const elements = {landingpage: page, name, csrfmiddlewaretoken: {value: "token"}};
    const logo = Object.assign(new EventTarget(), {
        form: {elements},
        value: original,
        dataset: {logoLookup: "/admin/stories/publisher/7/find-logo/"},
        after(controls) { this.controls = controls.children; },
    });
    const document = new EventTarget();
    document.querySelector = () => logo;
    document.createElement = () => Object.assign(new EventTarget(), {
        append(...children) { this.children = children; },
        setAttribute() {},
        removeAttribute(name) { delete this[name]; },
    });
    const requests = [];
    function fetch(url, options) {
        return new Promise((resolve, reject) => requests.push({url, options, resolve, reject}));
    }
    vm.runInNewContext(script, {document, fetch, URL, URLSearchParams, setTimeout, clearTimeout});
    document.dispatchEvent(new Event("DOMContentLoaded"));
    const [preview, button, status] = logo.controls;
    return {
        page, logo, preview, button, status, requests, name,
        click() { button.dispatchEvent(new Event("click")); },
        edit(field, value) {
            field.value = value;
            field.dispatchEvent(new Event("input"));
        },
        async respond(data) {
            requests.at(-1).resolve({ok: !!data.url, json: async () => data});
            await new Promise(setImmediate);
        },
    };
}

test("preview handles saved, edited, failed and cleared logos", async () => {
    const ui = setup(undefined, found);
    assert.equal(ui.preview.src, found);
    ui.preview.naturalWidth = 32;
    ui.preview.dispatchEvent(new Event("load"));
    assert.equal(ui.preview.hidden, false);
    ui.edit(ui.logo, "https://manual.example/new.png");
    assert.equal(ui.preview.hidden, true);
    await new Promise(resolve => setTimeout(resolve, 400));
    assert.equal(ui.preview.src, ui.logo.value);
    ui.preview.dispatchEvent(new Event("error"));
    assert.equal(ui.preview.hidden, true);
    ui.edit(ui.logo, "");
    assert.equal(ui.preview.src, undefined);
    assert.equal(ui.requests.length, 0);
});

test("blank landing page and existing logos prevent lookups until deliberately cleared", () => {
    const ui = setup("  ", "manual");
    assert.equal(ui.button.type, "button");
    assert.equal(ui.button.disabled, true);
    ui.edit(ui.page, "https://new.example/");
    assert.equal(ui.button.disabled, true);
    ui.click();
    assert.equal(ui.requests.length, 0);
    ui.edit(ui.logo, "");
    assert.equal(ui.button.disabled, false);
    ui.edit(ui.page, "");
    assert.equal(ui.button.disabled, true);
});

test("one CSRF-protected POST uses the unsaved URL and only fills the logo", async () => {
    const ui = setup();
    ui.edit(ui.page, "https://changed.example/");
    ui.click();
    assert.equal(ui.button.disabled, true);
    assert.match(ui.button.textContent, /Finding/);
    ui.click();
    assert.equal(ui.requests.length, 1);
    const {url, options} = ui.requests[0];
    assert.equal(url, ui.logo.dataset.logoLookup);
    assert.equal(options.method, "POST");
    assert.equal(options.headers["X-CSRFToken"], "token");
    assert.deepEqual([...options.body], [["landingpage", "https://changed.example/"]]);
    await ui.respond({url: found});
    assert.equal(ui.logo.value, found);
    assert.equal(ui.preview.src, found);
    assert.equal(ui.page.value, "https://changed.example/");
    assert.equal(ui.name.value, "Edited publisher");
    assert.equal(ui.button.disabled, true);
    assert.match(ui.status.textContent, /Save/);
});

test("manual edits and edit-then-clear invalidate an in-flight result", async () => {
    for (const field of ["logo", "page"]) {
        for (const restore of [false, true]) {
            const ui = setup();
            const original = ui[field].value;
            ui.click();
            ui.edit(ui[field], "https://manual.example/");
            if (restore) ui.edit(ui[field], original);
            assert.equal(ui.button.disabled, true);
            const expected = ui.logo.value;
            await ui.respond({url: found});
            assert.equal(ui.logo.value, expected);
            assert.equal(ui.button.disabled, !!expected);
            assert.match(ui.status.textContent, /discarded/);
        }
    }
});

test("safe failure feedback allows a retry without clearing other edits", async () => {
    const ui = setup();
    ui.click();
    await ui.respond({error: "No usable icon"});
    assert.equal(ui.status.textContent, "No usable icon");
    assert.equal(ui.button.disabled, false);
    ui.click();
    ui.requests[1].reject(new Error("sensitive details"));
    await new Promise(setImmediate);
    assert.doesNotMatch(ui.status.textContent, /sensitive/);
    assert.equal(ui.button.disabled, false);
    assert.equal(ui.logo.value, "");
    assert.equal(ui.name.value, "Edited publisher");
});
