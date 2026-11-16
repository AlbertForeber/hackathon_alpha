"use strict";

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

// Интерфейс должен открываться через тот же сервер, что и API.
const SEARCH_PATH = "/api/search";
const USERS_PATH = "/api/users";
const TOPICS_PATH = "/api/onboarding/topics";
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MATERIAL_ORIGIN = "https://kurs.alfabank.ru";
const MAX_QUERY_LENGTH = 300;
const MAX_DESCRIPTION_LENGTH = 300;
const EXPERTISE_LEVELS = { "Начальный": "beginner", "Средний": "intermediate", "Продвинутый": "advanced" };
let topics = [];
let topicsLoading = false;
let topicsError = "";
let profileSaving = false;
let profileSaveError = "";
const materialTypes = {
    courses: { title: "Курс", path: "courses", art: "start", action: "Смотреть курс" },
    articles: { title: "Статья", path: "articles", art: "chart", action: "Читать статью" },
    webinars: { title: "Вебинар", path: "webinars", art: "target", action: "Смотреть вебинар" },
    podcasts: { title: "Подкаст", path: "podcasts", art: "growth", action: "Открыть подкаст" },
    documents: { title: "Документ", path: "documents", art: "finance", action: "Открыть шаблон" },
    glossary: { title: "Глоссарий", path: "vocabulary", art: "chart", action: "Читать определение" },
    calculators: { title: "Калькулятор", path: "calculators", art: "finance", action: "Открыть калькулятор" },
};
const accessTypes = {
    open: "Бесплатные",
    subscription: "По подписке",
    paid: "Платные",
};
const titleAliases = {
    "Маркeтплейсы": "Маркетплейсы",
    "Постановка целeй": "Постановка целей",
    "Прoдажи": "Продажи",
};
const arrow = '<svg class="arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M5 19 19 5M5 5h14v14"/></svg>';

let catalog = [];
let view = "all";
let type = "all";
let query = "";
let step = 0;
let draft = {};
let toastTimer;
let activeSearch = null;
let loading = false;
let searchError = "";
const browserUserId = normalizeUserId(read("alpha-browser-user-id", "")) || createUserId();
let userId = normalizeUserId(read("alpha-user-id", "")) || browserUserId;
let profile = readUserProfile(userId);
let demoUsers = [];
let usersLoading = false;
let usersError = "";
write("alpha-browser-user-id", browserUserId);
write("alpha-user-id", userId);

// Храним карточки избранного отдельно от последнего ответа поиска.
const storedIds = read("alpha-saved", []);
const saved = new Set(
    Array.isArray(storedIds) ? storedIds.filter((id) => typeof id === "string") : []
);
const knownMaterials = new Map();

function read(key, fallback) {
    try {
        return JSON.parse(localStorage.getItem(key)) ?? fallback;
    } catch {
        return fallback;
    }
}

function write(key, value) {
    try {
        localStorage.setItem(key, JSON.stringify(value));
    } catch {
        // При недоступном localStorage интерфейс продолжает работать в памяти.
    }
}

function readUserProfile(id) {
    const value = read("alpha-profile:" + id, null);
    if (!value || typeof value !== "object" || Array.isArray(value)) return null;
    return {
        role: typeof value.role === "string" ? value.role : "",
        topics: Array.isArray(value.topics) ? value.topics.map(normalizeUserId).filter(Boolean) : [],
        level: Object.hasOwn(EXPERTISE_LEVELS, value.level) ? value.level : "Начальный",
        format: ["Любой", "Курс", "Статья"].includes(value.format) ? value.format : "Любой",
        time: value.time === "Коротко, до 30 минут" ? value.time : "В своём темпе",
    };
}

function normalizeUserId(value) {
    return typeof value === "string" && UUID_PATTERN.test(value.trim())
        ? value.trim().toLowerCase() : "";
}

function createUserId() {
    if (window.crypto.randomUUID) return window.crypto.randomUUID();
    // getRandomValues доступен и при открытии демо по обычному HTTP в локальной сети.
    const bytes = window.crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
    return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

function shortUserId(value) {
    return value.slice(0, 8) + "…" + value.slice(-4);
}

function fieldError(field, message = "") {
    const input = $(field === "query" ? "#query" : "#demoUserId");
    const error = $(field === "query" ? "#queryError" : "#demoUserError");
    input.setAttribute("aria-invalid", String(Boolean(message)));
    error.textContent = message;
    error.hidden = !message;
}

function renderDemoUsers(updateInput = false) {
    const select = $("#demoUserSelect");
    const option = (value, label) => {
        const element = document.createElement("option");
        element.value = value;
        element.textContent = label;
        return element;
    };
    const options = [option(browserUserId, "Профиль этого браузера")];
    for (const user of demoUsers) {
        if (user.user_id === browserUserId) continue;
        options.push(option(user.user_id, shortUserId(user.user_id)
            + " · курсов: " + user.completed_course_count + " · тем/тегов: " + user.profile_count));
    }
    if (userId !== browserUserId && !demoUsers.some((user) => user.user_id === userId)) {
        options.push(option(userId, "Указан вручную · " + shortUserId(userId)));
    }
    select.replaceChildren(...options);
    select.value = userId;
    if (updateInput) $("#demoUserId").value = userId;
    $("#reloadUsers").disabled = usersLoading;

    const user = demoUsers.find((item) => item.user_id === userId);
    const summary = user?.profile_count
        ? "Учитываем экспертизу по темам и тегам: " + user.profile_count
            + ". Начальный уровень: " + user.beginner_count + ", продвинутый: " + user.expert_count + "."
        : user ? "История курсов есть, экспертиза ещё не рассчитана — поиск без персональной поправки."
            : userId === browserUserId ? "Новый профиль браузера: пока без истории и экспертизы."
                : "Выбран ID " + userId + ". Учитываем его экспертизу, если она рассчитана.";
    $("#demoUserStatus").textContent = summary + (usersLoading ? " Загружаем список пользователей…"
        : usersError ? " " + usersError
            : " В списке до 1000 пользователей с историей или экспертизой. Выбор сохраняется в этом браузере.");
}

async function apiResponse(response) {
    const data = await response.json().catch(() => null);
    if (response.ok && data !== null) return data;

    const fields = Array.isArray(data?.error?.fields) ? data.error.fields : [];
    const fallback = response.status === 422 ? "Проверьте запрос и выбранного пользователя."
        : response.status === 504 ? "Сервис не успел ответить. Попробуйте ещё раз позже."
            : "Не удалось получить данные. Попробуйте ещё раз позже.";
    const message = fields.map((field) => field.message).filter(Boolean).join(" ")
        || data?.error?.message || (typeof data?.detail === "string" ? data.detail : "") || fallback;
    const error = new Error(message);
    error.fields = fields;
    throw error;
}

async function loadDemoUsers() {
    if (usersLoading) return;
    usersLoading = true;
    usersError = "";
    renderDemoUsers();
    try {
        const data = await apiResponse(await fetch(USERS_PATH, { headers: { Accept: "application/json" } }));
        demoUsers = (Array.isArray(data.items) ? data.items : [])
            .filter((item) => normalizeUserId(item?.user_id))
            .map((item) => ({ ...item, user_id: normalizeUserId(item.user_id) }));
    } catch (error) {
        console.error("Не удалось загрузить пользователей:", error);
        usersError = "Не удалось загрузить список. Можно указать UUID вручную или повторить загрузку.";
    } finally {
        usersLoading = false;
        renderDemoUsers();
    }
}

function chooseUser(value, repeatSearch = true) {
    if (profileSaving) {
        toast("Дождитесь сохранения анкеты");
        return false;
    }
    const nextId = normalizeUserId(value);
    if (!nextId) {
        fieldError("user_id", "Укажите UUID в формате 123e4567-e89b-12d3-a456-426614174000.");
        $("#demoUserId").focus();
        return false;
    }
    fieldError("user_id");
    if (nextId === userId) return true;

    activeSearch?.abort();
    activeSearch = null;
    setSearchLoading(false);
    userId = nextId;
    profile = readUserProfile(userId);
    applyProfileFilters();
    write("alpha-user-id", userId);
    catalog = [];
    searchError = "";
    view = "all";
    renderDemoUsers(true);
    render();
    if (repeatSearch && $("#query").value.trim()) performSearch();
    return true;
}

async function loadOnboardingTopics() {
    if (topicsLoading) return;
    topicsLoading = true;
    topicsError = "";
    if (step === 1 && $("#onboarding").open) showStep();
    try {
        const data = await apiResponse(await fetch(TOPICS_PATH, { headers: { Accept: "application/json" } }));
        topics = (Array.isArray(data.items) ? data.items : [])
            .filter((topic) => normalizeUserId(topic?.id) && typeof topic.title === "string")
            .map((topic) => ({ id: normalizeUserId(topic.id), title: cleanLabelTitle(topic.title) }));
        if (!topics.length) topicsError = "В каталоге пока нет доступных тем. Попробуйте позже.";
    } catch (error) {
        console.error("Не удалось загрузить темы анкеты:", error);
        topicsError = "Не удалось загрузить темы. Повторите загрузку.";
    } finally {
        topicsLoading = false;
        if (step === 1 && $("#onboarding").open) showStep();
    }
}

function plainText(value) {
    if (value == null) return "";
    const template = document.createElement("template");
    template.innerHTML = String(value);
    template.content.querySelectorAll("script, style, noscript, svg").forEach((tag) => tag.remove());
    return (template.content.textContent || "")
        .normalize("NFKC")
        .replace(/[\u200b\ufeff]/g, "")
        .replace(/\s+/g, " ")
        .trim();
}

function cleanLabelTitle(value) {
    const text = plainText(value);
    return titleAliases[text] || text;
}

function labelTitles(labels) {
    if (!Array.isArray(labels)) return [];
    return [...new Set(labels.map((label) => cleanLabelTitle(label?.title)).filter(Boolean))];
}

function materialUrl(value, sourceType) {
    const raw = typeof value === "string" ? value.trim() : "";
    if (!raw) return "";

    try {
        let url;
        if (/^[a-z][a-z0-9+.-]*:/i.test(raw) || raw.startsWith("//")) {
            url = new URL(raw, MATERIAL_ORIGIN);
        } else if (raw.startsWith("/") || raw.includes("/")) {
            url = new URL("/" + raw.replace(/^\/+/, ""), MATERIAL_ORIGIN);
        } else {
            const section = materialTypes[sourceType]?.path;
            if (!section) return "";
            url = new URL("/" + section + "/" + raw, MATERIAL_ORIGIN);
            if (!url.pathname.endsWith("/")) url.pathname += "/";
        }
        return ["http:", "https:"].includes(url.protocol) ? url.href : "";
    } catch {
        return "";
    }
}

function mapMaterial(material, score = material?.score, progressUserId = "") {
    if (!material || typeof material !== "object" || !material.material_id) {
        throw new Error("У материала отсутствует material_id");
    }

    const id = String(material.material_id);
    const sourceType = material.source_type || id.split(":")[0];
    const info = materialTypes[sourceType];
    const topicTitles = labelTitles(material.topics);
    const minutes = Number.isFinite(material.duration_minutes) && material.duration_minutes > 0
        ? material.duration_minutes : null;
    const complexity = Number.isFinite(material.complexity_score)
        && material.complexity_score >= 0 && material.complexity_score <= 1
        ? material.complexity_score : null;

    return {
        id,
        sourceType,
        // Не определяем условия доступа по цене или описанию.
        accessType: Object.hasOwn(accessTypes, material.access_type)
            ? material.access_type : null,
        // Это состояние выбранного пользователя, а не общее свойство курса.
        isInProgress: sourceType === "courses" && material.is_in_progress === true,
        progressUserId: normalizeUserId(progressUserId),
        title: plainText(material.title) || "Материал без названия",
        desc: plainText(material.description),
        type: info?.title || "Материал",
        topic: topicTitles[0] || "Для бизнеса",
        topicTitles,
        minutes,
        time: minutes === null ? "Время не указано" : Math.ceil(minutes) + " мин.",
        complexity,
        level: complexity === null ? "Сложность не оценена" : "Сложность: " + complexity.toFixed(2),
        url: materialUrl(material.url, sourceType),
        art: info?.art || "growth",
        action: info?.action || "Открыть материал",
        explanation: plainText(material.explanation),
        score: Number.isFinite(score) ? score : null,
    };
}

function parseSearchResponse(data) {
    // Поддерживаем текущие пары и компактный ответ {items: [...]}.
    const items = Array.isArray(data) ? data : data?.items;
    if (!Array.isArray(items)) throw new Error("Неизвестный формат ответа поиска");
    const seen = new Set();
    const progressUserId = normalizeUserId(data?.user_id) || userId;
    return items.map((item) => Array.isArray(item)
        ? mapMaterial(item[0], item[1], progressUserId)
        : mapMaterial(item, item?.score, progressUserId)
    ).filter((material) => {
        if (seen.has(material.id)) return false;
        seen.add(material.id);
        return true;
    });
}

function restoreFavorites() {
    const records = read("alpha-saved-materials", []);
    if (!Array.isArray(records)) return;
    for (const item of records) {
        if (!item || typeof item.id !== "string" || !saved.has(item.id)) continue;
        const material = mapMaterial({
            material_id: item.id,
            source_type: item.sourceType,
            access_type: item.accessType,
            title: item.title,
            description: item.desc,
            topics: Array.isArray(item.topicTitles)
                ? item.topicTitles.map((title) => ({ title })) : [],
            duration_minutes: item.minutes,
            complexity_score: item.complexity,
            url: item.url,
            explanation: item.explanation,
            score: item.score,
        });
        knownMaterials.set(material.id, material);
    }
}

function saveFavorites() {
    write("alpha-saved", [...saved]);
    // Прогресс не сохраняем в общие закладки: он меняется и зависит от user_id.
    write("alpha-saved-materials", [...saved]
        .map((id) => knownMaterials.get(id)).filter(Boolean)
        .map(({ isInProgress, progressUserId, ...material }) => material));
}

function reason(material) {
    if (material.explanation) return material.explanation;
    if (material.topicTitles.length) {
        return "Темы материала: " + material.topicTitles.join(", ") + ".";
    }
    return "Материал найден системой рекомендаций по вашему запросу.";
}

function bookmarkIcon(filled) {
    return '<svg viewBox="0 0 18 21" fill="' + (filled ? "currentColor" : "none")
        + '" stroke="currentColor" stroke-width="1.4" aria-hidden="true">'
        + '<path d="M4 2h10a1 1 0 0 1 1 1v15l-6-4-6 4V3a1 1 0 0 1 1-1Z"/></svg>';
}

function createCard(material) {
    const card = document.createElement("article");
    card.className = "card";
    const isInProgress = material.sourceType === "courses"
        && material.isInProgress && material.progressUserId === userId;
    // В шаблоне только статическая разметка. Данные API вставляем через textContent.
    card.innerHTML = [
        '<div class="cover"><img width="400" height="220" alt="">',
        '<span class="cover-label"></span><button class="bookmark"></button></div>',
        '<div class="card-body"><span class="course-progress" hidden>Вы проходите</span>',
        '<div class="card-meta"></div><h3><a></a></h3>',
        '<p class="card-desc"></p><div class="reason">',
        '<div class="reason-title"><span>✱</span><span class="reason-heading"></span></div><p></p></div>',
        '<div class="card-bottom"><span>На Альфа-Курсе</span>',
        '<a class="material-link"><span class="action-text"></span><span>',
        arrow, '</span></a></div></div>',
    ].join("");

    card.querySelector(".cover img").src = "assets/" + material.art + ".svg";
    card.querySelector(".cover-label").textContent = material.topic;
    card.querySelector(".course-progress").hidden = !isInProgress;
    card.querySelector(".card-meta").textContent = [
        material.type, material.time, material.level,
    ].join(" · ");
    card.querySelector("h3 a").textContent = material.title;
    const description = card.querySelector(".card-desc");
    const showDescription = material.desc.length > 0
        && material.desc.length <= MAX_DESCRIPTION_LENGTH;
    description.hidden = !showDescription;
    if (showDescription) description.textContent = material.desc;
    card.querySelector(".reason-heading").textContent = material.explanation
        ? "Почему рекомендуем" : "О материале";
    card.querySelector(".reason p").textContent = reason(material);
    card.querySelector(".action-text").textContent = isInProgress
        ? "Продолжить" : material.action;

    const titleLink = card.querySelector("h3 a");
    const actionLink = card.querySelector(".material-link");
    for (const link of [titleLink, actionLink]) {
        if (!material.url) continue;
        link.href = material.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
    }
    actionLink.hidden = !material.url;

    const bookmark = card.querySelector(".bookmark");
    const isSaved = saved.has(material.id);
    bookmark.classList.toggle("saved", isSaved);
    bookmark.setAttribute("aria-pressed", String(isSaved));
    bookmark.setAttribute("aria-label", (isSaved ? "Убрать из избранного: " : "Сохранить: ") + material.title);
    bookmark.innerHTML = bookmarkIcon(isSaved);
    bookmark.onclick = () => {
        if (saved.has(material.id)) {
            saved.delete(material.id);
            toast("Материал удалён из избранного");
        } else {
            saved.add(material.id);
            knownMaterials.set(material.id, material);
            toast("Материал сохранён в избранное");
        }
        saveFavorites();
        render();
    };
    return card;
}

function render() {
    const source = view === "saved"
        ? [...saved].map((id) => knownMaterials.get(id)).filter(Boolean)
        : catalog;
    const accessFilter = $("#accessType");
    const accessApplicable = ["Курс", "Статья"].includes(type);
    const hasAccessData = source.some((material) =>
        material.type === type && material.accessType !== null
    );
    $("#accessFilter").hidden = !accessApplicable;
    accessFilter.disabled = !accessApplicable || !hasAccessData;
    $("#accessFilterHint").hidden = !accessApplicable || hasAccessData
        || !source.some((material) => material.type === type);
    if (accessFilter.disabled) accessFilter.value = "all";

    const results = source.filter((material) =>
        (type === "all" || material.type === type)
        && (!$("#shortOnly").checked || (material.minutes !== null && material.minutes <= 30))
        && (!accessApplicable || accessFilter.value === "all"
            || material.accessType === accessFilter.value)
    );
    // Не пересортировываем ответ API: его порядок — результат нашей рекомендательной системы.
    $("#cards").replaceChildren(...results.map(createCard));
    $("#savedCount").textContent = saved.size;
    $("#resultCount").textContent = results.length;
    $("#clearSearch").hidden = !$("#query").value;
    $("#cards").classList.toggle("loading", loading && view === "all");
    $("#cards").setAttribute("aria-busy", String(loading && view === "all"));

    const isSaved = view === "saved";
    $("#resultsTitle").childNodes[0].textContent = isSaved ? "Ваше избранное "
        : query ? "Вот что поможет " : "С чего начнём? ";
    $("#resultKicker").textContent = isSaved ? "СОХРАНЁННЫЕ МАТЕРИАЛЫ" : "ОТ ЗАДАЧИ К РЕШЕНИЮ";
    $("#resultsSubtitle").textContent = isSaved ? "Материалы, которые вы сохранили"
        : query ? "По запросу «" + query + "»" : "Опишите задачу — найдём подходящие материалы";
    $("#profileSummaryText").textContent = profile
        ? "Формат: " + profile.format + " · " + profile.time
            + ". Уровень «" + profile.level + "» по выбранным темам учитывается в рекомендациях."
        : "Введите запрос или выберите пример. Анкету можно заполнить позже.";
    $("#status").textContent = loading && !isSaved ? "Подбираем материалы"
        : searchError && !isSaved ? searchError : "Найдено материалов: " + results.length;

    $("#empty").hidden = results.length > 0 || (loading && !isSaved);
    $("#empty h3").textContent = searchError && !isSaved ? "Не удалось выполнить поиск"
        : isSaved ? "Здесь пока нет материалов" : query ? "Материалы не найдены" : "С чего начнём?";
    $("#emptyText").textContent = isSaved
        ? "Сохраняйте материалы из выдачи кнопкой закладки на карточке."
        : searchError || (!query ? "Введите запрос или нажмите на один из примеров выше."
            : source.length ? "Попробуйте другой формат, выберите все условия доступа или отключите фильтр «До 30 минут»."
                : "Попробуйте уточнить запрос или сформулировать его иначе.");
    $("#resetFilters").textContent = searchError && !isSaved ? "Попробовать снова"
        : isSaved ? "К рекомендациям" : !query ? "Попробовать пример" : "Сбросить фильтры";

    $$(".nav").forEach((button) => button.classList.toggle("active",
        button.id === (isSaved ? "savedNav" : "recommendNav")));
    $$("[data-type]").forEach((button) => button.classList.toggle("active",
        button.dataset.type === type));
}

function toast(message) {
    $("#toast").textContent = message;
    $("#toast").classList.add("visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => $("#toast").classList.remove("visible"), 2500);
}

function setSearchLoading(value) {
    loading = value;
    $(".search-button").disabled = value;
    $(".search-button span").textContent = value ? "Подбираем…" : "Подобрать материалы";
}

async function performSearch() {
    const text = $("#query").value.trim();
    if (!text || [...text].length > MAX_QUERY_LENGTH) {
        fieldError("query", !text ? "Введите непустой поисковый запрос."
            : "Запрос должен быть не длиннее 300 символов.");
        $("#query").focus();
        return;
    }
    fieldError("query");
    if (!chooseUser($("#demoUserId").value, false)) return;

    activeSearch?.abort();
    const controller = new AbortController();
    activeSearch = controller;
    query = text;
    view = "all";
    catalog = [];
    searchError = "";
    setSearchLoading(true);
    render();

    try {
        const url = new URL(SEARCH_PATH, window.location.href);
        url.searchParams.set("query", text);
        url.searchParams.set("user_id", userId);
        const response = await fetch(url, {
            signal: controller.signal,
            headers: { Accept: "application/json" },
        });
        const data = await apiResponse(response);
        if (activeSearch !== controller) return;
        catalog = parseSearchResponse(data);
        for (const material of catalog) knownMaterials.set(material.id, material);
        saveFavorites();
    } catch (error) {
        if (activeSearch !== controller || controller.signal.aborted) return;
        console.error("Не удалось получить рекомендации:", error);
        searchError = Array.isArray(error.fields)
            ? error.message : "Не удалось связаться с сервером. Проверьте подключение и повторите поиск.";
        for (const field of error.fields || []) {
            if (["query", "user_id", "uuid"].includes(field.field)) fieldError(field.field, field.message);
        }
        toast(searchError);
    } finally {
        if (activeSearch === controller) {
            activeSearch = null;
            setSearchLoading(false);
            render();
        }
    }
}

function clearSearch() {
    activeSearch?.abort();
    activeSearch = null;
    setSearchLoading(false);
    $("#query").value = "";
    query = "";
    catalog = [];
    searchError = "";
    fieldError("query");
    view = "all";
    render();
    $("#query").focus();
}

function applyProfileFilters() {
    type = ["Курс", "Статья"].includes(profile?.format) ? profile.format : "all";
    $("#shortOnly").checked = profile?.time === "Коротко, до 30 минут";
}

function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (character) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[character]);
}

function radio(name, value, title, subtitle = "") {
    return '<label class="choice"><input type="radio" name="' + escapeHtml(name)
        + '" value="' + escapeHtml(value) + '" ' + (draft[name] === value ? "checked" : "")
        + ' required><span>' + escapeHtml(title)
        + (subtitle ? "<small>" + escapeHtml(subtitle) + "</small>" : "") + "</span></label>";
}

function openProfile() {
    if (profileSaving) return;
    step = 0;
    profileSaveError = "";
    draft = profile ? structuredClone(profile) : {
        role: "", topics: [], level: "Начальный", format: "Любой", time: "В своём темпе",
    };
    $("#closeOnboarding").hidden = false;
    showStep();
    if (!$("#onboarding").open) $("#onboarding").showModal();
    if (!topics.length) loadOnboardingTopics();
}

function setProfileSaving(value) {
    profileSaving = value;
    $("#nextStep").disabled = value || (step === 1 && (topicsLoading || !topics.length));
    $("#backStep").disabled = value;
    $("#closeOnboarding").disabled = value;
    if (value) $("#nextStep").textContent = "Сохраняем…";
}

async function saveOnboardingProfile() {
    if (profileSaving) return;
    const answers = structuredClone(draft);
    const selectedUserId = userId;
    profileSaveError = "";
    setProfileSaving(true);
    let saved = false;
    try {
        await apiResponse(await fetch("/api/users/" + encodeURIComponent(selectedUserId) + "/expertise", {
            method: "PUT",
            headers: { Accept: "application/json", "Content-Type": "application/json" },
            body: JSON.stringify({ topic_ids: answers.topics, level: EXPERTISE_LEVELS[answers.level] }),
        }));
        profile = answers;
        write("alpha-profile:" + selectedUserId, profile);
        saved = true;
    } catch (error) {
        console.error("Не удалось сохранить анкету:", error);
        profileSaveError = Array.isArray(error.fields) ? error.message
            : "Не удалось связаться с сервером. Ответы пока не сохранены — попробуйте ещё раз.";
        if (error.fields?.some((field) => field.field === "topic_ids")) step = 1;
    } finally {
        setProfileSaving(false);
        showStep();
    }
    if (saved) {
        applyProfileFilters();
        $("#onboarding").close();
        render();
        toast("Анкета сохранена. Экспертиза обновлена.");
        loadDemoUsers();
        if ($("#query").value.trim()) performSearch();
    }
}

function showStep() {
    $("#stepLabel").textContent = "ШАГ " + (step + 1) + " ИЗ 3";
    $("#progressBar").style.width = ((step + 1) / 3 * 100) + "%";
    $("#backStep").hidden = step === 0;
    $("#nextStep").innerHTML = step === 2
        ? 'Сохранить настройки <span>' + arrow + "</span>" : "Продолжить <span>→</span>";

    if (step === 0) {
        $("#stepContent").innerHTML = [
            '<h2 id="onboardingTitle">На каком вы этапе?</h2>',
            "<p>Настраиваем рекомендации для пользователя " + shortUserId(userId) + ".</p><div class=\"choices\">",
            radio("role", "Только планирую бизнес", "Хочу начать своё дело", "Ищу идею и готовлюсь к запуску"),
            radio("role", "Развиваю свой бизнес", "Уже развиваю бизнес", "Хочу найти новые точки роста"),
            radio("role", "Работаю в команде", "Работаю в команде", "Развиваю навыки для работы"),
            "</div>",
        ].join("");
    } else if (step === 1) {
        $("#stepContent").innerHTML = [
            '<h2 id="onboardingTitle">Что хотите прокачать?</h2>',
            "<p>Выберите темы и свой уровень — учтём их при подборе материалов.</p>",
            '<div class="topic-choices">',
            ...topics.map((topic) => '<label class="topic-choice"><input name="topics" type="checkbox" value="'
                + escapeHtml(topic.id) + '" ' + (draft.topics.includes(topic.id) ? "checked" : "")
                + "><span>" + escapeHtml(topic.title) + "</span></label>"),
            '</div>',
            topicsError ? '<button type="button" class="back" id="retryTopics">Загрузить темы ещё раз</button>' : "",
            '<label class="form-label" for="level">Ваш уровень знаний в этих темах</label>',
            '<select class="select-control" id="level" name="level">',
            ...["Начальный", "Средний", "Продвинутый"].map((level) => "<option "
                + (draft.level === level ? "selected" : "") + ">" + level + "</option>"),
            "</select>",
        ].join("");
    } else {
        $("#stepContent").innerHTML = [
            '<h2 id="onboardingTitle">Как вам удобнее учиться?</h2>',
            "<p>Применим формат и время как фильтры найденных материалов.</p><div class=\"choices\">",
            radio("format", "Любой", "Любой формат"),
            radio("format", "Курс", "Проходить курсы"),
            radio("format", "Статья", "Читать статьи"),
            '</div><label class="form-label" for="studyTime">Сколько времени готовы выделять?</label>',
            '<select id="studyTime" class="select-control" name="time">',
            ...["В своём темпе", "Коротко, до 30 минут"].map((time) => "<option "
                + (draft.time === time ? "selected" : "") + ">" + time + "</option>"),
            "</select>",
        ].join("");
    }
    $("#stepHint").textContent = profileSaveError || (step === 1
        ? topicsLoading ? "Загружаем темы…" : topicsError : "")
        || "Можно изменить ответы позже или закрыть анкету и перейти к поиску.";
    if ($("#retryTopics")) $("#retryTopics").onclick = loadOnboardingTopics;
    setProfileSaving(profileSaving);
}

function capture() {
    const form = new FormData($("#onboardingForm"));
    if (step === 0) draft.role = form.get("role");
    if (step === 1) {
        draft.topics = form.getAll("topics").filter((id) => topics.some((topic) => topic.id === id));
        draft.level = form.get("level");
    }
    if (step === 2) {
        draft.format = form.get("format");
        draft.time = form.get("time");
    }
}

function initialize() {
    restoreFavorites();
    applyProfileFilters();
    $("#query").maxLength = MAX_QUERY_LENGTH;
    renderDemoUsers(true);
    loadDemoUsers();
    loadOnboardingTopics();
    $("#demoUserSelect").onchange = (event) => chooseUser(event.target.value);
    $("#demoUserForm").onsubmit = (event) => {
        event.preventDefault();
        if (chooseUser($("#demoUserId").value)) toast("Пользователь выбран");
    };
    $("#demoUserId").oninput = () => fieldError("user_id");
    $("#reloadUsers").onclick = loadDemoUsers;

    $("#searchForm").onsubmit = (event) => { event.preventDefault(); performSearch(); };
    $("#query").oninput = () => {
        $("#clearSearch").hidden = !$("#query").value;
        fieldError("query");
    };
    $("#clearSearch").onclick = clearSearch;
    $$("[data-query]").forEach((button) => {
        button.onclick = () => { $("#query").value = button.dataset.query; performSearch(); };
    });
    $$("[data-type]").forEach((button) => {
        button.onclick = () => { type = button.dataset.type; render(); };
    });
    $("#shortOnly").onchange = render;
    $("#accessType").onchange = render;
    $("#resetFilters").onclick = () => {
        if (view === "saved") {
            view = "all";
        } else if (searchError) {
            performSearch();
            return;
        } else if (!query) {
            $("#query").value = $("[data-query]").dataset.query;
            performSearch();
            return;
        } else {
            type = "all";
            $("#accessType").value = "all";
            $("#shortOnly").checked = false;
        }
        render();
    };
    $("#savedNav").onclick = () => {
        view = "saved";
        render();
        $(".results").scrollIntoView({ behavior: "smooth", block: "start" });
    };
    $("#recommendNav").onclick = () => { view = "all"; render(); };

    $("#onboardingForm").onsubmit = async (event) => {
        event.preventDefault();
        if (profileSaving) return;
        profileSaveError = "";
        capture();
        if (step === 0 && !draft.role) {
            $("#stepHint").textContent = "Выберите ваш этап.";
            return;
        }
        if (step === 1 && !draft.topics.length) {
            $("#stepHint").textContent = "Выберите хотя бы одну тему.";
            return;
        }
        if (step < 2) {
            step += 1;
            showStep();
            $("#stepContent h2").setAttribute("tabindex", "-1");
            $("#stepContent h2").focus();
        } else {
            await saveOnboardingProfile();
        }
    };
    $("#backStep").onclick = () => { capture(); step -= 1; showStep(); };
    $("#closeOnboarding").onclick = () => $("#onboarding").close();
    $("#onboarding").oncancel = (event) => { if (profileSaving) event.preventDefault(); };
    $("#profileBtn").onclick = openProfile;
    $("#editProfile").onclick = openProfile;

    // Подписи соответствуют реальному поиску, а не встроенному демо-каталогу.
    $("footer > span").textContent = "Прототип для хакатона · Материалы Альфа-Курса";
    $(".catalog-note p span").textContent = "Показываем тематику материала и пояснение, если его передала система.";
    render();
    if (!profile) openProfile();
}

initialize();
