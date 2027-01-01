const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const source = fs.readFileSync(require.resolve("../static/stories/js/collection-picker.js"), "utf8");
const Selection = vm.runInNewContext(source + "\nCollectionSelection");

function setup() {
    return new Selection(42, [
        { id: 1, story_ids: [42, 55], story_count: 2 },
        { id: 2, story_ids: [55], story_count: 1 },
        { id: 3, story_ids: [], story_count: 0 },
    ]);
}

test("preselects existing memberships and stages reversible changes locally", async () => {
    const state = setup();
    assert.deepEqual([...state.selected], [1]);
    state.selected.delete(1);
    state.selected.add(2);
    assert.deepEqual(state.collections[0].story_ids, [42, 55]);
    assert.deepEqual(state.collections[1].story_ids, [55]);
    assert.deepEqual([...new Selection(42, state.collections).selected], [1]);
    state.selected.add(1);
    state.selected.delete(2);
    assert.equal(state.changes().length, 0);
    await state.save(() => assert.fail("Unchanged memberships must not be submitted"));
});

test("saves additions and removals without disturbing other stories", async () => {
    const state = setup();
    state.selected.delete(1);
    state.selected.add(2);
    const requests = [];
    const errors = await state.save((...args) => requests.push(args));
    assert.equal(errors.length, 0);
    assert.deepEqual(requests, [[1, 42, false], [2, 42, true]]);
    assert.deepEqual(state.collections.map(item => item.story_ids), [[55], [55, 42], []]);
    assert.deepEqual(state.collections.map(item => item.story_count), [1, 2, 0]);
    assert.equal(state.changes().length, 0);
});

test("partial failure retains selections and retries only failed writes", async () => {
    const state = setup();
    state.selected.add(2);
    state.selected.add(3);
    const errors = await state.save(async id => {
        if (id === 2) throw new Error("Collection full");
    });
    assert.equal(errors.length, 1);
    assert.equal(errors[0].message, "Collection full");
    assert.deepEqual([...state.selected], [1, 2, 3]);
    assert.deepEqual(state.collections.map(item => item.story_count), [2, 1, 1]);
    const retry = [];
    await state.save(id => retry.push(id));
    assert.deepEqual(retry, [2]);
    assert.equal(state.changes().length, 0);
});

test("creating a collection preserves staged edits and selects the new collection", () => {
    const state = setup();
    state.selected.delete(1);
    state.selected.add(2);
    state.addCreated({ id: 4, story_ids: [], story_count: 0 }, 500);
    assert.deepEqual([...state.selected], [2, 4]);
    assert.equal(state.collections[0].story_count, 0);
    assert.equal(state.changes().length, 3);
});

test("capacity blocks new additions but never traps an existing membership", () => {
    const state = setup();
    assert.equal(state.isFull(state.collections[0], 1), false);
    assert.equal(state.isFull(state.collections[1], 1), true);
    state.addCreated({ id: 4, story_ids: [], story_count: 0 }, 0);
    assert.equal(state.selected.has(4), false);
});
