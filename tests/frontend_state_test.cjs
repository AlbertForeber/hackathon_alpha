// State and request tests with small DOM doubles; no browser or network required.
const assert = require("node:assert/strict");
const { webcrypto } = require("node:crypto");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

const source = readFileSync(join(__dirname, "../frontend/app.js"), "utf8")
    .replace(/\ninitialize\(\);\s*$/, "\n");
const OTHER_ID = "22222222-2222-4222-8222-222222222222";
const TOPIC_ID = "33333333-3333-4333-8333-333333333333";

function element() {
    return {
        value: "", hidden: false, textContent: "", attributes: {}, children: [], style: {},
        classList: { add() {}, remove() {}, toggle() {} },
        setAttribute(name, value) { this.attributes[name] = value; },
        replaceChildren(...children) { this.children = children; },
        focus() { this.focused = true; },
        showModal() { this.open = true; },
        close() { this.open = false; },
    };
}

function response(data, status = 200) {
    return { ok: status < 400, status, json: async () => data };
}

function setup(storage = new Map()) {
    const elements = new Map();
    const get = (selector) => {
        if (!elements.has(selector)) elements.set(selector, element());
        return elements.get(selector);
    };
    const requests = [];
    const context = vm.createContext({
        URL, AbortController, Uint8Array, structuredClone,
        window: { crypto: webcrypto, location: { href: "http://test/" } },
        localStorage: { getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value) },
        document: { querySelector: get, createElement: element },
        console: { error() {} },
        setTimeout: () => 0, clearTimeout() {},
        fetch: async (url, options) => {
            requests.push({ url: String(url), options });
            return response({ items: [] });
        },
    });
    vm.runInContext(source, context);
    // Card rendering and mapping are unrelated to identity/request state.
    vm.runInContext("render = () => {}; parseSearchResponse = (data) => data.items; cleanLabelTitle = (value) => value;", context);
    context.renderDemoUsers(true);
    get("#query").value = "Продажи";
    return { context, get, requests, storage, value: (expression) => vm.runInContext(expression, context) };
}

async function runTests() {
    const passed = [];
    async function test(name, run) {
        await run();
        passed.push(name);
    }

    await test("selected UUID survives a reload", async () => {
        const first = setup();
        assert.match(first.value("userId"), /^[0-9a-f-]{36}$/);
        assert.equal(first.context.chooseUser(OTHER_ID, false), true);
        const reloaded = setup(first.storage);
        assert.equal(reloaded.value("userId"), OTHER_ID);
        await reloaded.context.performSearch();
        assert.equal(new URL(reloaded.requests[0].url).searchParams.get("user_id"), OTHER_ID);
    });

    await test("invalid UUID and whitespace query prevent a request", async () => {
        const app = setup();
        app.get("#demoUserId").value = "invalid";
        await app.context.performSearch();
        assert.equal(app.requests.length, 0);
        assert.equal(app.get("#demoUserError").hidden, false);
        app.context.renderDemoUsers(true);
        app.get("#query").value = "  \t ";
        await app.context.performSearch();
        assert.equal(app.requests.length, 0);
        assert.equal(app.get("#queryError").hidden, false);
    });

    await test("switching user repeats the current search with the new UUID", async () => {
        const app = setup();
        app.context.chooseUser(OTHER_ID);
        await new Promise(setImmediate);
        assert.equal(app.requests.length, 1);
        assert.equal(new URL(app.requests[0].url).searchParams.get("user_id"), OTHER_ID);
    });

    await test("an old response cannot overwrite the new user's results", async () => {
        const app = setup();
        const pending = [];
        app.context.fetch = (_url, options) => new Promise((resolve) => pending.push({ resolve, options }));
        const first = app.context.performSearch();
        app.context.chooseUser(OTHER_ID, false);
        const second = app.context.performSearch();
        assert.equal(pending[0].options.signal.aborted, true);
        pending[1].resolve(response({ items: [{ id: "new" }] }));
        await second;
        pending[0].resolve(response({ items: [{ id: "old" }] }));
        await first;
        assert.equal(app.value("catalog[0].id"), "new");
    });

    await test("loading users preserves an unfinished manual UUID", async () => {
        const app = setup();
        let finish;
        app.context.fetch = () => new Promise((resolve) => { finish = resolve; });
        const loading = app.context.loadDemoUsers();
        app.get("#demoUserId").value = "unfinished";
        finish(response({ items: [{ user_id: OTHER_ID, profile_count: 3 }] }));
        await loading;
        assert.equal(app.get("#demoUserId").value, "unfinished");
    });

    await test("API validation and service errors are shown to the user", async () => {
        const app = setup();
        app.context.fetch = async () => response({ error: {
            message: "Проверьте параметры.", fields: [{ field: "query", message: "Введите запрос." }],
        } }, 422);
        await app.context.performSearch();
        assert.equal(app.value("searchError"), "Введите запрос.");
        assert.equal(app.get("#queryError").textContent, "Введите запрос.");
        app.context.fetch = async () => response({ error: { message: "Эмбеддер временно недоступен." } }, 503);
        await app.context.performSearch();
        assert.equal(app.value("searchError"), "Эмбеддер временно недоступен.");
    });

    const prepareAnswers = (app) => {
        app.value(`draft = { role: 'Работаю в команде', topics: ['${TOPIC_ID}'], level: 'Продвинутый', format: 'Любой', time: 'В своём темпе' }; step = 2;`);
        app.get("#query").value = "";
        app.get("#onboarding").open = true;
    };

    await test("onboarding loads real topic IDs", async () => {
        const app = setup();
        app.context.fetch = async () => response({ items: [{ id: TOPIC_ID, title: "Продажи" }] });
        await app.context.loadOnboardingTopics();
        assert.equal(app.value("topics[0].id"), TOPIC_ID);
    });

    await test("onboarding saves selected user's expertise and restores separate local profiles", async () => {
        const app = setup();
        prepareAnswers(app);
        const selectedId = app.value("userId");
        await app.context.saveOnboardingProfile();
        const request = app.requests.find((item) => item.options?.method === "PUT");
        assert.equal(request.url, "/api/users/" + selectedId + "/expertise");
        assert.deepEqual(JSON.parse(request.options.body), { topic_ids: [TOPIC_ID], level: "advanced" });
        assert.equal(app.get("#onboarding").open, false);
        assert.equal(JSON.parse(app.storage.get("alpha-profile:" + selectedId)).level, "Продвинутый");
        app.context.chooseUser(OTHER_ID, false);
        assert.equal(app.value("profile"), null);
        app.context.chooseUser(selectedId, false);
        assert.equal(app.value("profile.level"), "Продвинутый");
    });

    await test("failed onboarding save keeps dialog open and does not claim success", async () => {
        const app = setup();
        prepareAnswers(app);
        app.context.fetch = async () => response({ error: { message: "Не удалось сохранить анкету." } }, 500);
        await app.context.saveOnboardingProfile();
        assert.equal(app.get("#onboarding").open, true);
        assert.equal(app.value("profile"), null);
        assert.equal(app.storage.has("alpha-profile:" + app.value("userId")), false);
        assert.equal(app.get("#stepHint").textContent, "Не удалось сохранить анкету.");
        assert.equal(app.get("#nextStep").disabled, false);
    });

    await test("a pending save blocks duplicate submissions and switching the target user", async () => {
        const app = setup();
        prepareAnswers(app);
        const selectedId = app.value("userId");
        let finish;
        let count = 0;
        app.context.fetch = () => {
            count += 1;
            return new Promise((resolve) => { finish = resolve; });
        };
        const first = app.context.saveOnboardingProfile();
        await app.context.saveOnboardingProfile();
        assert.equal(count, 1);
        assert.equal(app.context.chooseUser(OTHER_ID, false), false);
        assert.equal(app.value("userId"), selectedId);
        finish(response({ error: { message: "Повторите попытку." } }, 503));
        await first;
        assert.equal(app.value("profileSaving"), false);
    });

    return passed;
}

module.exports = runTests;
if (require.main === module) {
    runTests().then((passed) => console.log(passed.length + " tests passed\n" + passed.join("\n")))
        .catch((error) => { console.error(error); process.exitCode = 1; });
}
