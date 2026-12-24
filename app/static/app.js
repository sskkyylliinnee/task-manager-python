"use strict";

const $ = (id) => document.getElementById(id);
const icons = {
  history: "M3 5v6h6 M3.2 11A9 9 0 1 1 5 18 M12 7v5l3 2",
  download: "M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5",
  upload: "M12 15V3m-5 5 5-5 5 5 M4 15v5h16v-5",
  archive: "M3 4h18v5H3z M5 9v11h14V9 M10 13h4",
  settings:
    "M3 7h3m4 0h11 M3 17h11m4 0h3 M10 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M18 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0 M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1",
  moon: "M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z",
  restore: "M4 10a8.5 8.5 0 1 1 1 7 M4 4v6h6",
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  columns: "M3 4h18v16H3z M9 4v16 M15 4v16",
  calendar: "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2z M7 3v4 M17 3v4 M3 10h18",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2",
  check: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M8 12l3 3 5-6",
  plus: "M12 5v14 M5 12h14",
  close: "M6 6l12 12 M18 6L6 18",
  menu: "M3 5h18 M3 12h18 M3 19h18",
  list: "M8 5h13M8 12h13M8 19h13 M3 5h.5M3 12h.5M3 19h.5",
  filter:
    "M3 7h3m4 0h11 M3 17h11m4 0h3 M10 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M18 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  search: "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0 M16 16l5 5",
  book: "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
  trash: "M3 6h18 M9 6V3h6v3 M5 6l1 15h12l1-15 M10 10v7 M14 10v7",
  edit: "M4 16L17 3l4 4L8 20l-5 1z M14 6l4 4",
  flag: "M5 21V4c6-4 8 4 15 0v10c-7 4-9-4-15 0",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("icon");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", icons[name]);
  svg.append(path);
  return svg;
}
document.querySelectorAll("[data-icon]").forEach((el) => el.prepend(icon(el.dataset.icon)));

const labels = { todo: "К выполнению", doing: "В работе", done: "Выполнено" };
const priorities = { high: "Высокий", medium: "Средний", low: "Низкий" };
const state = {
  view: "all",
  mode: "board",
  draftProject: "",
  editingProject: null,
  projects: [],
  today: "",
  editing: null,
  preferences: null,
  dragging: null,
};
let revision = 0,
  archiveTimer,
  toastTimer,
  searchTimer;

function el(tag, cls, text = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}
function button(text, cls, action, symbol) {
  const btn = el("button", cls, text);
  if (symbol) btn.prepend(icon(symbol));
  btn.onclick = action;
  return btn;
}
async function request(path, method = "GET", body) {
  const options = { method };
  if (body) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch("/api/" + path, options);
  if (response.status === 204) return;
  const json = await response.json();
  if (!response.ok) throw new Error(json.detail || "Ошибка сервера");
  return json;
}
function toast(message) {
  clearTimeout(toastTimer);
  $("toast").textContent = message;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => {
    $("toast").hidden = true;
  }, 2700);
}
function report(error) {
  $("notice").hidden = false;
  $("notice").replaceChildren(error.message, button("Повторить", "", init));
}
function dateText(date) {
  if (!date) return "Без срока";
  const delta = (Date.parse(date) - Date.parse(state.today)) / 86400000;
  if (delta === 0) return "Сегодня";
  if (delta === 1) return "Завтра";
  if (delta === -1) return "Вчера";
  return new Date(date + "T12:00").toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "short",
    year: date.slice(0, 4) === state.today.slice(0, 4) ? undefined : "numeric",
  });
}
function displayStats(stats) {
  state.today = stats.today;
  clearTimeout(archiveTimer);
  if (stats.next_archive_in !== null) {
    // Браузер ограничивает длительность таймера. Для дальних сроков сверяемся раз в сутки.
    const ms = Math.min(86400000, stats.next_archive_in * 1000 + 100);
    archiveTimer = setTimeout(refresh, ms);
  }
  for (const key of ["total", "done", "due_today", "overdue", "archived"])
    $(key).textContent = stats[key];
  $("date").textContent = new Date(stats.today + "T12:00").toLocaleDateString("ru-RU", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
  const percent = stats.total ? Math.round((stats.done * 100) / stats.total) : 0;
  $("bar").value = percent;
  $("percent").textContent = percent + "%";
  $("summary").textContent = "Выполнено " + stats.done + " из " + stats.total;
}

async function loadProjects() {
  const rows = [];
  while (true) {
    const page = await request("projects?limit=100&offset=" + rows.length);
    rows.push(...page.items);
    if (!page.items.length || rows.length >= page.total) break;
  }
  state.projects = rows;
  renderProjects();
}
function renderProjects() {
  $("projects").replaceChildren();
  $("project-select").replaceChildren(
    new Option("Без проекта", ""),
    new Option("＋ Создать проект", "create"),
  );
  state.projects.forEach(addProject);
}
function addProject(project) {
  const btn = button("", "", () => navigate(String(project.id), project.name));
  btn.dataset.view = project.id;
  btn.append(el("i", "dot " + project.color), el("span", "", project.name));
  btn.classList.toggle("selected", state.view === String(project.id));
  const edit = button("", "project-edit", () => openProjectEditor(project), "edit");
  edit.title = "Изменить проект «" + project.name + "»";
  edit.setAttribute("aria-label", edit.title);
  const row = el("div", "project-row");
  row.append(btn, edit);
  $("projects").append(row);
  const select = $("project-select");
  select.add(new Option(project.name, project.id), select.lastElementChild);
}
function navigate(view, title) {
  state.view = view;
  const archive = view === "archive";
  $("new-task").hidden = $("board").hidden = $("list").hidden = archive;
  $("archive-note").hidden = !archive;
  $("heading").textContent = title;
  document
    .querySelectorAll("[data-view]")
    .forEach((btn) => btn.classList.toggle("selected", btn.dataset.view === view));
  $("side").classList.remove("open");
  $("q").value = "";
  $("priority").value = "";
  refresh();
}
function params(status, offset) {
  const p = new URLSearchParams({ limit: 12, offset });
  if (state.view === "archive") p.set("scope", "archive");
  if (status) p.set("status", status);
  if (state.view === "done") p.set("status", "done");
  if (["today", "overdue"].includes(state.view)) p.set("due", state.view);
  if (Number(state.view)) p.set("project_id", state.view);
  if ($("priority").value) p.set("priority", $("priority").value);
  if ($("q").value.trim()) p.set("q", $("q").value.trim());
  return "tasks?" + p;
}

function card(task) {
  const item = el("article", "card " + task.status);
  const badge = el(
    "span",
    "badge " + (task.project?.color || "gray"),
    task.project?.name || "Без проекта",
  );
  const title = button(task.title, "title", () => openTask(task));
  const edit = button("", "mini", () => openTask(task), "edit");
  edit.setAttribute("aria-label", "Изменить задачу");
  const desc = el("p", "desc", task.description);
  if (/^https:\/\/[^\s]+$/i.test(task.description)) {
    const link = el("a", "", task.description);
    link.href = task.description;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.draggable = false;
    if (link.hostname && link.protocol === "https:") desc.replaceChildren(link);
  }
  const timing = el("span", task.overdue ? "late" : "", dateText(task.due_date));
  timing.prepend(icon(task.overdue ? "clock" : "calendar"));
  const priority = el("span", task.priority, priorities[task.priority]);
  priority.prepend(icon("flag"));
  const foot = el("div", "meta");
  foot.append(timing, priority);
  const status = el("select", "status");
  status.setAttribute("aria-label", "Статус задачи «" + task.title + "»");
  for (const [key, label] of Object.entries(labels)) status.add(new Option(label, key));
  status.value = task.status;
  status.onchange = () => move(task, status.value);
  const quick = button(
    "",
    "quick",
    () => move(task, task.status === "done" ? "todo" : "done"),
    "check",
  );
  quick.title = task.status === "done" ? "Вернуть к выполнению" : "Завершить";
  quick.setAttribute("aria-label", quick.title);
  const actions = el("div", "card-actions");
  actions.append(edit);
  item.append(badge, actions, title, desc, foot);
  if (state.view === "archive") {
    const restore = button("Вернуть", "status restore", () => toggleArchive(task), "restore");
    restore.title = "Вернуть в «" + labels[task.status] + "»";
    const savedStatus = el("span", "saved-status", labels[task.status]);
    savedStatus.prepend(el("i", "indicator"));
    title.append(savedStatus);
    const mark = icon("archive");
    mark.classList.add("archive-mark");
    item.append(mark, restore);
    timing.textContent = new Date(task.archive_at).toLocaleDateString("ru-RU");
    timing.title = "Дата переноса в архив";
    timing.prepend(icon("calendar"));
  } else {
    const archive = button("", "mini archive-task", () => toggleArchive(task), "archive");
    archive.title = "В архив";
    archive.setAttribute("aria-label", "В архив");
    actions.prepend(archive);
    item.append(status, quick);
  }
  item.onclick = (e) => {
    if (!e.target.closest("button,select,a")) openTask(task);
  };
  if (state.mode === "board" && state.view !== "archive") {
    item.draggable = true;
    item.ondragstart = (e) => {
      state.dragging = task;
      e.dataTransfer.setData("application/x-task", String(task.id));
      e.dataTransfer.effectAllowed = "move";
    };
    item.ondragend = () => {
      state.dragging = null;
      document.querySelectorAll(".target").forEach((n) => n.classList.remove("target"));
    };
  }
  return item;
}
function archiveMessage(task) {
  return task.archived ? "Задача в архиве" : "Задача возвращена в «" + labels[task.status] + "»";
}
async function toggleArchive(task) {
  try {
    const saved = await request("tasks/" + task.id, "PATCH", { archived: !task.archived });
    toast(archiveMessage(saved));
    await refresh();
  } catch (error) {
    report(error);
  }
}
async function move(task, status) {
  if (task.status === status) return;
  try {
    await request("tasks/" + task.id, "PATCH", { status });
    toast("Новый статус — " + labels[status]);
    await refresh();
  } catch (error) {
    report(error);
  }
}
function column(status, page, version) {
  const section = el("section", "column " + status);
  if (status) {
    const heading = el("h3", "", labels[status]);
    heading.prepend(el("i", "indicator"));
    const add = button("", "mini", () => openTask(null, status), "plus");
    add.setAttribute("aria-label", "Добавить в «" + labels[status] + "»");
    heading.append(el("b", "", page.total), add);
    section.append(heading);
    section.ondragover = (e) => {
      if (!state.dragging || state.dragging.status === status) return;
      e.preventDefault();
      section.classList.add("target");
    };
    section.ondragleave = (e) => {
      if (!section.contains(e.relatedTarget)) section.classList.remove("target");
    };
    section.ondrop = (e) => {
      e.preventDefault();
      section.classList.remove("target");
      const id = Number(e.dataTransfer.getData("application/x-task"));
      const task = state.dragging;
      state.dragging = null;
      if (task && task.id === id) move(task, status);
    };
  }
  const cards = el("div", "cards");
  const more = button("Показать ещё", "more", async () => {
    more.disabled = true;
    try {
      const next = await request(params(status, cards.childElementCount));
      if (revision === version) append(next);
    } catch (error) {
      report(error);
    } finally {
      more.disabled = false;
    }
  });
  function append(batch) {
    cards.append(...batch.items.map(card));
    more.hidden = !batch.items.length || cards.childElementCount >= batch.total;
  }
  append(page);
  section.append(cards, more);
  if (!page.total) {
    const emptyArchive = state.view === "archive" && !$("q").value && !$("priority").value;
    section.append(el("p", "empty", emptyArchive ? "В архиве пока нет задач" : "Нет задач"));
  }
  if (status && state.view !== "overdue") {
    section.append(button("Добавить задачу", "add", () => openTask(null, status), "plus"));
  }
  return section;
}
async function refresh() {
  const version = ++revision;
  $("notice").hidden = true;
  const archive = state.view === "archive";
  const statuses =
    archive || state.mode === "list"
      ? [""]
      : state.view === "done"
        ? ["done"]
        : ["today", "overdue"].includes(state.view)
          ? ["todo", "doing"]
          : Object.keys(labels);
  try {
    const [stats, ...pages] = await Promise.all([
      request("stats"),
      ...statuses.map((s) => request(params(s, 0))),
    ]);
    if (version !== revision) return;
    displayStats(stats);
    $("tasks").className = archive ? "list archive" : state.mode;
    $("tasks").replaceChildren(...statuses.map((s, i) => column(s, pages[i], version)));
  } catch (error) {
    if (version === revision) report(error);
  }
}

function openTask(task = null, status = "todo") {
  state.editing = task;
  const form = $("task-form");
  form.reset();
  $("dialog-title").textContent = task ? "Изменить задачу" : "Новая задача";
  $("remove").hidden = !task;
  $("archive-action").hidden = !task;
  form.elements.status.disabled = Boolean(task?.archived);
  $("archive-action").replaceChildren(
    icon(task?.archived ? "restore" : "archive"),
    task?.archived ? "Вернуть на доску" : "В архив",
  );
  $("archive-details").hidden = !task?.archive_at;
  if (task?.archive_at) {
    const stamp = new Date(task.archive_at).toLocaleString("ru-RU", {
      dateStyle: "medium",
      timeStyle: "short",
    });
    $("archive-details").textContent =
      (task.archived ? "В архиве с " : "Перенос в архив — ") + stamp;
  }
  form.querySelector(".error").textContent = "";
  const initial = task || {
    status: state.view === "done" ? "done" : status,
    project_id: Number(state.view) || "",
    priority: $("priority").value || "medium",
    due_date: state.view === "today" ? state.today : "",
  };
  for (const field of form.elements) {
    if (field.name && field.name in initial) field.value = initial[field.name] ?? "";
  }
  state.draftProject = $("project-select").value;
  $("editor").showModal();
}
function handleForm(id, save) {
  const form = $(id);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const buttons = form.querySelectorAll('button:not([type="button"])');
    buttons.forEach((btn) => (btn.disabled = true));
    try {
      await save(Object.fromEntries(new FormData(form)), e.submitter);
      form.closest("dialog").close();
      await refresh();
    } catch (error) {
      form.querySelector(".error").textContent = error.message;
    } finally {
      buttons.forEach((btn) => (btn.disabled = false));
    }
  };
}
handleForm("task-form", async (fields, submitter) => {
  fields.project_id = Number(fields.project_id) || null;
  fields.due_date = fields.due_date || null;
  const previous = state.editing;
  if (previous) {
    const changes = Object.fromEntries(
      Object.entries(fields).filter(([key, value]) => previous[key] !== value),
    );
    const toggle = submitter === $("archive-action");
    if (toggle) changes.archived = !previous.archived;
    if (!Object.keys(changes).length) return;
    const saved = await request("tasks/" + previous.id, "PATCH", changes);
    if (toggle) return toast(archiveMessage(saved));
  } else {
    await request("tasks", "POST", fields);
  }
  toast(previous ? "Изменения сохранены" : "Задача создана");
});
handleForm("project-form", async (fields) => {
  const previous = state.editingProject;
  if (previous) {
    const saved = await request("projects/" + previous.id, "PATCH", fields);
    state.projects = state.projects.map((p) => (p.id === saved.id ? saved : p));
    renderProjects();
    if (state.view === String(saved.id)) $("heading").textContent = saved.name;
    toast("Проект обновлён");
    return;
  }
  const fromTask = $("editor").open;
  const project = await request("projects", "POST", fields);
  state.projects.push(project);
  addProject(project);
  if (fromTask) {
    state.draftProject = String(project.id);
    $("project-select").value = state.draftProject;
  } else {
    navigate(String(project.id), project.name);
    toast("Проект создан");
  }
});
handleForm("delete-form", async () => {
  await request("tasks/" + state.editing.id, "DELETE");
  $("editor").close();
  toast("Задача удалена");
});
$("remove").onclick = () => {
  $("delete-name").textContent = state.editing.title;
  $("delete-form").querySelector(".error").textContent = "";
  $("confirm").showModal();
};
$("new-task").onclick = () => openTask();
const projectColors = {
  purple: "Фиолетовый",
  indigo: "Индиго",
  blue: "Синий",
  sky: "Голубой",
  cyan: "Бирюзовый",
  teal: "Морская волна",
  green: "Зелёный",
  lime: "Салатовый",
  yellow: "Жёлтый",
  orange: "Оранжевый",
  coral: "Коралловый",
  red: "Красный",
  pink: "Розовый",
  magenta: "Малиновый",
  brown: "Коричневый",
  slate: "Серый",
};
for (const [value, name] of Object.entries(projectColors)) {
  const radio = el("input", value);
  radio.type = "radio";
  radio.name = "color";
  radio.value = value;
  radio.title = name;
  radio.setAttribute("aria-label", name);
  radio.onchange = () => ($("color-name").textContent = name);
  $("project-colors").append(radio);
}
function openProjectEditor(project = null) {
  state.editingProject = project;
  const form = $("project-form");
  form.reset();
  form.querySelector(".error").textContent = "";
  form.elements.namedItem("name").value = project?.name || "";
  const color = project?.color || "purple";
  form.elements.color.value = color;
  $("color-name").textContent = projectColors[color];
  $("p-title").textContent = project ? "Изменить проект" : "Новый проект";
  $("project-submit").textContent = project ? "Сохранить" : "Создать";
  $("remove-project").hidden = !project;
  $("project-editor").showModal();
}
$("new-project").onclick = () => openProjectEditor();
$("remove-project").onclick = () => {
  $("delete-project-name").textContent = "«" + state.editingProject.name + "»";
  $("delete-project-form").querySelector(".error").textContent = "";
  $("confirm-project").showModal();
};
handleForm("delete-project-form", async () => {
  const { id } = state.editingProject;
  await request("projects/" + id, "DELETE");
  state.projects = state.projects.filter((project) => project.id !== id);
  renderProjects();
  $("project-editor").close();
  if (state.view === String(id)) navigate("all", "Все задачи");
  toast("Проект удалён. Задачи сохранены");
});
$("project-select").onchange = (event) => {
  const select = event.target;
  if (select.value === "create") {
    // При отмене создания в форме остаётся выбранный ранее проект.
    select.value = state.draftProject;
    openProjectEditor();
  } else {
    state.draftProject = select.value;
  }
};
document
  .querySelectorAll(".cancel")
  .forEach((btn) => (btn.onclick = () => btn.closest("dialog").close()));
document.querySelectorAll("[data-view]").forEach((btn) => {
  const title = btn.textContent.trim();
  btn.onclick = () => navigate(btn.dataset.view, title);
});
$("show").onclick = () => $("side").classList.add("open");
$("shade").onclick = $("hide").onclick = () => $("side").classList.remove("open");
$("priority").onchange = refresh;
$("q").oninput = () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(refresh, 240);
};
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && !document.querySelector("dialog[open]") && event.target !== $("q")) {
    event.preventDefault();
    $("q").focus();
  }
});
for (const mode of ["board", "list"]) {
  $(mode).onclick = () => {
    $(state.mode).classList.remove("active");
    $(state.mode).setAttribute("aria-pressed", "false");
    state.mode = mode;
    $(mode).classList.add("active");
    $(mode).setAttribute("aria-pressed", "true");
    refresh();
  };
}
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
}
function setPreferences(prefs) {
  state.preferences = prefs;
  applyTheme(prefs.theme);
  try {
    localStorage.setItem("planner-theme", prefs.theme);
  } catch {}
}
const dayNames = new Intl.PluralRules("ru");
function updateUnit() {
  const form = dayNames.select($("archive-days").valueAsNumber);
  $("unit").textContent = { one: "день", few: "дня" }[form] || "дней";
}
$("archive-days").oninput = updateUnit;
function showArchiveOptions() {
  const enabled = $("auto-archive").checked;
  $("archive-days").disabled = !enabled;
  $("archive-period").hidden = !enabled;
  $("archive-explanation").textContent = !enabled
    ? "Задачи останутся на доске. Кнопка «В архив» доступна при любом статусе."
    : state.preferences.auto_archive
      ? "От 1 до 365 дней после выполнения или возврата на доску. Задачи в архиве останутся там."
      : "Для выполненных задач на доске отсчёт начнётся после сохранения настроек.";
}
$("auto-archive").onchange = showArchiveOptions;
$("settings").onclick = async () => {
  try {
    const prefs = await request("settings");
    setPreferences(prefs);
    const form = $("settings-form");
    form.elements.theme.value = prefs.theme;
    $("archive-days").value = prefs.archive_days;
    $("auto-archive").checked = prefs.auto_archive;
    $("auto-check").checked = prefs.check_updates;
    $("transfer-result").textContent = "";
    showArchiveOptions();
    updateUnit();
    form.querySelector(".error").textContent = "";
    $("side").classList.remove("open");
    if (desktopApi) await loadDesktopSettings();
    $("preferences").showModal();
    $("preferences").scrollTop = 0;
  } catch (error) {
    report(error);
  }
};
$("settings-form").onchange = (e) => {
  if (e.target.name === "theme") applyTheme(e.target.value);
};
$("preferences").onclose = () => applyTheme(state.preferences.theme);
handleForm("settings-form", async (fields) => {
  fields.auto_archive = $("auto-archive").checked;
  if (desktopApi) fields.check_updates = $("auto-check").checked;
  fields.archive_days = fields.auto_archive ? Number(fields.archive_days) : state.preferences.archive_days;
  await saveAutostart();
  setPreferences(await request("settings", "PUT", fields));
  toast("Настройки сохранены");
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && state.preferences && !document.querySelector("dialog[open]")) refresh();
});

let releases;
function showHistory(onlyNew) {
  $("side").classList.remove("open");
  $("history-heading").textContent = onlyNew ? "Что нового в Планере" : "История обновлений";
  $("all-versions").hidden = !onlyNew;
  const entries = onlyNew ? releases.entries.slice(0, releases.unseen) : releases.entries;
  $("versions").replaceChildren(...entries.map((entry) => {
    const section = el("section", "release");
    const title = el("h3", "");
    title.append(el("span", "version", entry.version), entry.title);
    const list = el("ul", "");
    for (const change of entry.changes) list.append(el("li", "", change));
    section.append(title, list);
    return section;
  }));
  if (!$("history-dialog").open) $("history-dialog").showModal();
  $("versions").scrollTop = 0;
  if (releases.unseen) {
    request("updates/seen", "POST").then(() => { releases.unseen = 0; })
      .catch(() => toast("Не удалось сохранить отметку о просмотре"));
  }
}
$("history").onclick = $("all-versions").onclick = async () => {
  try {
    releases ??= await request("updates");
    showHistory(false);
  } catch (error) { report(error); }
};

function transferResult(message, failed = false) {
  $("transfer-result").classList.toggle("error", failed);
  $("transfer-result").textContent = message;
}
$("export-tasks").onclick = async () => {
  $("export-tasks").disabled = true;
  transferResult("");
  try {
    if (desktopApi) {
      const count = await desktopApi.save_tasks();
      if (count !== null) transferResult("Файл сохранён. Задач в файле — " + count + ".");
    } else {
      const response = await fetch("/api/transfer");
      if (!response.ok) throw new Error();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await response.blob());
      link.download = "planner-" + state.today + ".json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      transferResult("Файл JSON подготовлен для скачивания.");
    }
  } catch {
    transferResult("Не удалось сохранить JSON. Проверьте папку и повторите попытку.", true);
  } finally { $("export-tasks").disabled = false; }
};
let importRows = null;
$("choose-json").onclick = () => $("import-file").click();
$("import-file").onchange = async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = "";
  transferResult("");
  try {
    const rows = JSON.parse(await file.text());
    if (!Array.isArray(rows) || rows.some(row => !row || typeof row.title !== "string"))
      throw new Error();
    if (!rows.length) return transferResult("В этом файле нет задач.");
    if (!$("preferences").open) return;
    importRows = rows;
    $("import-summary").textContent = "Файл «" + file.name + "». Задач — " + rows.length +
      ", из них в архиве — " + rows.filter(row => row.archived).length + ".";
    $("import-error").textContent = "";
    $("import-dialog").showModal();
  } catch {
    transferResult("Выберите файл JSON с задачами, экспортированный из Планера.", true);
  }
};
$("import-dialog").onclose = () => { importRows = null; };
$("import-dialog").oncancel = event => {
  if ($("confirm-import").disabled) event.preventDefault();
};
$("confirm-import").onclick = async () => {
  const actions = $("import-dialog").querySelectorAll("button");
  actions.forEach(btn => (btn.disabled = true));
  try {
    const result = await request("transfer", "POST", importRows);
    $("import-dialog").close();
    transferResult("Добавлено задач — " + result.added + ", пропущено — " +
      result.skipped + ". Новых проектов — " + result.projects + ".");
  } catch (error) {
    $("import-error").textContent = "Импорт не завершён. " + error.message;
    return;
  } finally { actions.forEach(btn => (btn.disabled = false)); }
  try {
    await loadProjects();
    await refresh();
  } catch (error) { report(error); }
};

async function init() {
  try {
    setPreferences(await request("settings"));
    await loadProjects();
    await refresh();
    releases = await request("updates");
    if (releases.unseen && !document.querySelector("dialog[open]")) showHistory(true);
    startupReady = true;
    checkOnStartup();
  } catch (error) {
    report(error);
  }
}
let startupReady = false;
let startupChecked = false;
let desktopApi = null;
let loginEnabled = null;
let checking = false;
let installing = false;
let offeredBuild = null;

function buildLabel(tag) {
  if (/^\d+\.\d+(?:\.\d+)?$/.test(tag)) return "Версия " + tag;
  return tag.startsWith("build-") ? "Сборка " + tag.slice(6).replace("-", ".") : tag;
}
async function loadDesktopSettings() {
  const config = await desktopApi.desktop_settings();
  loginEnabled = config.autostart;
  $("login-start").checked = loginEnabled === true;
  $("login-start").disabled = loginEnabled === null;
  $("login-warning").textContent =
    loginEnabled === null ? "Windows не разрешила прочитать параметры автозагрузки." : "";
  $("desktop-version").textContent = buildLabel(config.version);
  $("desktop-options").hidden = false;
}
async function saveAutostart() {
  const enabled = $("login-start").checked;
  if (!desktopApi || loginEnabled === null || enabled === loginEnabled) return;
  try {
    loginEnabled = await desktopApi.set_autostart(enabled);
  } catch {
    throw new Error("Windows не разрешила изменить автозагрузку. Проверьте права доступа.");
  }
}

function showUpdate() {
  if (!offeredBuild || installing || document.querySelector("dialog[open]:not(#preferences)")) return;
  $("update-progress").hidden = true;
  $("update-heading").textContent = "Доступно обновление";
  $("update-version").textContent = buildLabel(offeredBuild.version || offeredBuild.tag) + " готова к установке.";
  $("update-info").textContent = "Установить обновление и перезапустить Планер?";
  $("update-dialog").showModal();
}
async function checkUpdates(manual) {
  if (checking || installing) return;
  checking = true;
  $("check-updates").disabled = true;
  $("update-status").textContent = "Проверяем обновления…";
  try {
    offeredBuild = await desktopApi.check_updates();
    $("update-status").textContent = offeredBuild
      ? "Доступно обновление " + (offeredBuild.version || offeredBuild.tag)
      : "Установлена последняя версия.";
    if (manual && !$("preferences").open) offeredBuild = null;
    showUpdate();
  } catch {
    $("update-status").textContent = "Проверка не удалась. Проверьте соединение и повторите позже.";
  } finally {
    checking = false;
    $("check-updates").disabled = false;
  }
}
$("check-updates").onclick = () => checkUpdates(true);
$("postpone-update").onclick = () => $("update-dialog").close();
$("update-dialog").oncancel = (event) => {
  if (installing) event.preventDefault();
};
$("update-dialog").onclose = () => {
  offeredBuild = null;
};
document.addEventListener("close", (event) => {
  if (event.target !== $("update-dialog")) showUpdate();
}, true);
function updateProgress(percent) {
  if (!installing) return;
  $("update-bar").value = percent;
  $("update-percent").textContent = percent + "%";
  $("update-info").textContent = percent === 100
    ? "Файл проверен. Перезапускаем Планер…"
    : percent >= 90 ? "Проверяем файл обновления…"
    : percent > 0 ? "Скачиваем обновление…" : "Подключаемся к GitHub…";
}
$("install-update").onclick = async () => {
  if (!offeredBuild || installing) return;
  installing = true;
  $("postpone-update").disabled = $("install-update").disabled = true;
  $("update-heading").textContent = "Обновляем Планер";
  $("update-version").textContent = buildLabel(offeredBuild.version || offeredBuild.tag);
  $("update-progress").hidden = false;
  updateProgress(0);
  try {
    await desktopApi.install_update(offeredBuild.tag);
  } catch {
    installing = false;
    $("update-progress").hidden = true;
    $("update-heading").textContent = "Обновление прервано";
    $("postpone-update").disabled = $("install-update").disabled = false;
    $("update-info").textContent =
      "Не удалось установить обновление. Проверьте подключение и доступ к папке приложения.";
  }
};

function checkOnStartup() {
  if (!desktopApi || !startupReady || startupChecked) return;
  startupChecked = true;
  if (state.preferences.check_updates) checkUpdates(false);
}
function connectDesktop() {
  const api = window.pywebview?.api;
  if (desktopApi || !api?.check_updates) return;
  desktopApi = api;
  checkOnStartup();
}
window.addEventListener("pywebviewready", connectDesktop);
connectDesktop();
init();
