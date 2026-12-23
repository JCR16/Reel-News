const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../static/stories/js/article-classification.js"), "utf8");

function setup(savedCategory = "Left", savedPolitical = "true", savedJustification = "", posted = {}) {
    const form = new EventTarget();
    const political = Object.assign(new EventTarget(), {value: posted.political ?? savedPolitical});
    const justification = Object.assign(new EventTarget(), {value: posted.text ?? savedJustification});
    const title = {value: "Edited title"};
    let revert, status;
    const category = Object.assign(new EventTarget(), {
        form, value: posted.category ?? savedCategory, options: [{value: ""}],
        after(button, indicator) { revert = button; status = indicator; },
        dataset: {
            savedCategory, savedPolitical, savedJustification,
            categories: JSON.stringify({true: ["Left", "Center", "Unclear"], false: ["Neutral", "Unclear"]}),
        },
        replaceChildren(...options) { this.options = options; },
    });
    const prompts = [];
    const document = new EventTarget();
    document.getElementById = id => ({
        id_ispolitical: political, id_biascategory: category,
        id_biasjustification: justification, id_title: title,
    })[id];
    document.createElement = () => Object.assign(new EventTarget(), {setAttribute() {}});
    const window = {confirm(message) { prompts.push(message); return window.accept; }};
    vm.runInNewContext(script, {
        document, window,
        Option: class { constructor(text, value) { this.value = value; } },
    });
    document.dispatchEvent(new Event("DOMContentLoaded"));
    function change(field, value) {
        field.value = value;
        field.dispatchEvent(new Event("change"));
    }
    return {
        category, prompts, political, justification, revert, status, title,
        reset: () => revert.dispatchEvent(new Event("click")),
        editText(value) {
            justification.value = value;
            justification.dispatchEvent(new Event("input"));
        },
        context: value => change(political, value),
        select: value => change(category, value),
        save(accept = false) {
            window.accept = accept;
            return form.dispatchEvent(new Event("submit", {cancelable: true}));
        },
    };
}

test("justification alone toggles the button and indicator", () => {
    const ui = setup("Left", "true", "Saved");
    assert.equal(ui.revert.type, "button");
    assert.equal(ui.revert.disabled, true);
    assert.equal(ui.status.textContent, "");
    ui.editText("Changed");
    assert.equal(ui.revert.disabled, false);
    assert.equal(ui.status.textContent, "Unsaved classification changes");
    ui.editText("Saved");
    assert.equal(ui.revert.disabled, true);
    ui.select("Center");
    assert.equal(ui.revert.disabled, false);
    ui.reset();
    assert.equal(ui.category.value, "Left");
    assert.equal(ui.revert.disabled, true);
});

test("revert after failed validation uses saved values and clears cached choices", () => {
    const ui = setup("Historical", "true", "Saved\r\nreason", {
        political: "false", category: "Neutral", text: "Proposed reason",
    });
    assert.equal(ui.revert.disabled, false);
    ui.select("Neutral");
    ui.reset();
    assert.equal(ui.political.value, "true");
    assert.equal(ui.category.value, "Historical");
    assert.equal(ui.justification.value, "Saved\nreason");
    assert.equal(ui.title.value, "Edited title");
    assert.equal(ui.status.textContent, "");
    assert.ok(ui.save());
    assert.equal(ui.prompts.length, 0);
    ui.context("false");
    assert.equal(ui.category.value, "");
});

test("revert restores unknown context and blank fields", () => {
    const ui = setup("", "unknown");
    ui.context("true");
    assert.equal(ui.revert.disabled, false);
    ui.select("Left");
    ui.editText("Reason");
    ui.reset();
    assert.equal(ui.political.value, "unknown");
    assert.equal(ui.category.value, "");
    assert.equal(ui.justification.value, "");
    assert.equal(ui.revert.disabled, true);
});

test("returning to the saved context restores its category without prompting", () => {
    const ui = setup();
    ui.context("false");
    assert.equal(ui.category.value, "");
    ui.context("true");
    assert.equal(ui.category.value, "Left");
    assert.ok(ui.save());
    assert.equal(ui.prompts.length, 0);
});

test("a deliberate edit survives a round trip and Unclear remains valid across contexts", () => {
    const ui = setup();
    ui.select("Center");
    ui.context("unknown");
    ui.context("true");
    assert.equal(ui.category.value, "Center");
    ui.context("false");
    ui.select("Unclear");
    ui.context("true");
    assert.equal(ui.category.value, "Unclear");
});

test("legacy values survive initial load but cannot be restored if incompatible", () => {
    const ui = setup("Historical");
    assert.equal(ui.category.value, "Historical");
    assert.ok(ui.save());
    ui.context("false");
    ui.context("true");
    assert.equal(ui.category.value, "");
});

test("cancel blocks submission, retains edits and allows a confirmed retry", () => {
    const ui = setup();
    assert.ok(ui.save());
    ui.select("Center");
    assert.equal(ui.save(), false);
    assert.equal(ui.category.value, "Center");
    assert.match(ui.prompts[0], /AI bias score, confidence/);
    assert.ok(ui.save(true));
    ui.select("Left");
    assert.ok(ui.save());
    assert.equal(ui.prompts.length, 2);
});

test("context-only changes and removal prompt, first classification does not", () => {
    const ui = setup("Unclear");
    ui.context("false");
    assert.equal(ui.save(), false);
    ui.context("true");
    ui.select("");
    assert.equal(ui.save(), false);
    assert.match(ui.prompts[1], /removes/);
    const blank = setup("");
    blank.select("Left");
    assert.ok(blank.save());
    assert.equal(blank.prompts.length, 0);
});
