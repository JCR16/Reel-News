const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const script = fs.readFileSync(require.resolve("../static/stories/js/popup-backdrop.js"), "utf8");

function createElement() {
    const listeners = {};
    const classes = new Set();
    return {
        attributes: {},
        children: [],
        classList: {
            add: value => classes.add(value),
            remove: value => classes.delete(value),
            contains: value => classes.has(value),
        },
        style: {
            properties: {},
            setProperty(name, value) { this.properties[name] = value; },
        },
        setAttribute(name, value) { this.attributes[name] = value; },
        getAttribute(name) { return this.attributes[name]; },
        addEventListener(name, listener) { listeners[name] = listener; },
        dispatch(name, event = {}) { listeners[name]?.(event); },
        append(child) {
            if (child.parentNode) {
                child.parentNode.children = child.parentNode.children.filter(item => item !== child);
            }
            this.children.push(child);
            child.parentNode = this;
        },
    };
}

function setup() {
    const body = createElement();
    const backdrop = createElement();
    body.append(backdrop);
    const pendingFrames = new Map();
    let nextFrameId = 0;
    const document = {
        body,
        elementFromPoint: () => backdrop,
        querySelector: selector => selector === "[data-popup-backdrop]" ? backdrop : null,
    };
    const window = {
        requestAnimationFrame(callback) {
            const id = ++nextFrameId;
            pendingFrames.set(id, callback);
            return id;
        },
        cancelAnimationFrame: id => pendingFrames.delete(id),
    };
    vm.runInNewContext(script, { document, window });
    return {
        body,
        backdrop,
        controller: window.PopupBackdrop,
        pendingFrames,
        flushFrame() {
            const callbacks = [...pendingFrames.values()];
            pendingFrames.clear();
            callbacks.forEach(callback => callback());
        },
    };
}

test("backdrop applies configurable effects and dismisses its active popup", () => {
    const { body, backdrop, controller, flushFrame } = setup();
    const popup = createElement();
    const layer = createElement();
    let dismissCount = 0;

    controller.show({
        popup, layer, blur: 2, dim: 0.15,
        onDismiss: () => {
            dismissCount += 1;
            controller.hide(popup);
        },
    });

    assert.equal(backdrop.parentNode, body);
    assert.equal(backdrop.classList.contains("is-visible"), true);
    assert.equal(backdrop.getAttribute("aria-hidden"), "false");
    assert.equal(backdrop.style.properties["--popup-backdrop-blur"], "2px");
    assert.equal(backdrop.style.properties["--popup-backdrop-dim"], "0.15");
    assert.equal(layer.classList.contains("popup-backdrop-layer"), true);
    assert.equal(backdrop.classList.contains("has-blur"), false);

    flushFrame();
    assert.equal(backdrop.classList.contains("has-blur"), false);
    flushFrame();
    assert.equal(backdrop.classList.contains("has-blur"), true);

    const event = { stopPropagation() { this.stopped = true; } };
    const pointer = { target: backdrop, button: 0, pointerId: 1 };
    backdrop.dispatch("pointerup", pointer);
    backdrop.dispatch("click", event);
    assert.equal(dismissCount, 0);
    backdrop.dispatch("pointerdown", pointer);
    backdrop.dispatch("pointercancel", pointer);
    backdrop.dispatch("pointerup", pointer);
    backdrop.dispatch("click", event);
    assert.equal(dismissCount, 0);
    backdrop.dispatch("pointerdown", pointer);
    backdrop.dispatch("pointerup", pointer);
    backdrop.dispatch("click", event);

    assert.equal(event.stopped, true);
    assert.equal(dismissCount, 1);
    assert.equal(backdrop.classList.contains("is-visible"), false);
    assert.equal(backdrop.classList.contains("has-blur"), false);
    assert.equal(backdrop.getAttribute("aria-hidden"), "true");
    assert.equal(backdrop.parentNode, body);
    assert.equal(layer.classList.contains("popup-backdrop-layer"), false);
    assert.equal(backdrop.style.properties["--popup-backdrop-blur"], "0px");
    assert.equal(backdrop.style.properties["--popup-backdrop-dim"], "0");
});

test("switching popups reuses one backdrop and ignores stale closes", () => {
    const { backdrop, controller, pendingFrames, flushFrame } = setup();
    const first = createElement();
    const firstLayer = createElement();
    const second = createElement();
    const secondLayer = createElement();
    let switching = false;

    controller.show({
        popup: first,
        layer: firstLayer,
        onDismiss: options => { switching = options.switching; },
    });
    flushFrame();
    controller.show({
        popup: second,
        layer: secondLayer,
        blur: 4,
        dim: 0.25,
        onDismiss() {},
    });

    controller.hide(first);
    assert.equal(switching, true);
    assert.equal(firstLayer.classList.contains("popup-backdrop-layer"), false);
    assert.equal(secondLayer.classList.contains("popup-backdrop-layer"), true);
    assert.equal(backdrop.classList.contains("is-visible"), true);
    assert.equal(backdrop.classList.contains("has-blur"), false);
    assert.equal(backdrop.style.properties["--popup-backdrop-blur"], "4px");
    assert.equal(backdrop.style.properties["--popup-backdrop-dim"], "0.25");
    assert.equal(pendingFrames.size, 1);
    flushFrame();
    assert.equal(backdrop.classList.contains("has-blur"), false);
    flushFrame();
    assert.equal(backdrop.classList.contains("has-blur"), true);
});

test("repeated activation of one popup does not restart deferred blur", () => {
    const { backdrop, controller, pendingFrames, flushFrame } = setup();
    const popup = createElement();
    const layer = createElement();

    controller.show({ popup, layer, onDismiss() {} });
    flushFrame();
    controller.show({ popup, layer, onDismiss() {} });

    assert.equal(pendingFrames.size, 1);
    flushFrame();
    assert.equal(backdrop.classList.contains("has-blur"), true);
});

test("closing immediately clears the backdrop effect and popup layer", () => {
    const { backdrop, controller, pendingFrames, flushFrame } = setup();
    const popup = createElement();
    const layer = createElement();

    controller.show({ popup, layer, onDismiss() {} });
    flushFrame();
    assert.equal(pendingFrames.size, 1);
    controller.hide(popup);

    assert.equal(layer.classList.contains("popup-backdrop-layer"), false);
    assert.equal(backdrop.classList.contains("is-visible"), false);
    assert.equal(backdrop.classList.contains("has-blur"), false);
    assert.equal(pendingFrames.size, 0);
    assert.equal(backdrop.style.properties["--popup-backdrop-blur"], "0px");
    assert.equal(backdrop.style.properties["--popup-backdrop-dim"], "0");
});
