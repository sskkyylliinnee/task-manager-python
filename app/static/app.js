"use strict";

const $ = (id) => document.getElementById(id);
const icons = {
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
const state = { view: "all", mode: "board", projects: [], today: "", editing: null };
let revision = 0,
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
  for (const key of ["total", "done", "due_today", "overdue"]) $(key).textContent = stats[key];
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
  $("projects").replaceChildren();
  $("project-select").replaceChildren(new Option("Без проекта", ""));
  for (const project of rows) {
    const btn = button("", "", () => navigate(String(project.id), project.name));
    btn.dataset.view = project.id;
    btn.append(el("i", "dot " + project.color), el("span", "", project.name));
    $("projects").append(btn);
    $("project-select").add(new Option(project.name, project.id));
  }
}
function navigate(view, title) {
  state.view = view;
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
  status.onchange = () => move(task.id, status.value);
  const quick = button(
    "",
    "quick",
    () => move(task.id, task.status === "done" ? "todo" : "done"),
    "check",
  );
  quick.title = task.status === "done" ? "Вернуть к выполнению" : "Завершить";
  quick.setAttribute("aria-label", quick.title);
  item.append(badge, edit, title, desc, foot, status, quick);
  item.onclick = (e) => {
    if (!e.target.closest("button,select")) openTask(task);
  };
  if (state.mode === "board") {
    item.draggable = true;
    item.ondragstart = (e) => {
      e.dataTransfer.setData("application/x-task", String(task.id));
      e.dataTransfer.effectAllowed = "move";
    };
    item.ondragend = () =>
      document.querySelectorAll(".target").forEach((n) => n.classList.remove("target"));
  }
  return item;
}
async function move(id, status) {
  try {
    await request("tasks/" + id, "PATCH", { status });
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
      if (!e.dataTransfer.types.includes("application/x-task")) return;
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
      if (id) move(id, status);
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
  if (!page.total) section.append(el("p", "empty", "Нет задач"));
  if (status && state.view !== "overdue") {
    section.append(button("Добавить задачу", "add", () => openTask(null, status), "plus"));
  }
  return section;
}
async function refresh() {
  const version = ++revision;
  $("notice").hidden = true;
  const statuses =
    state.mode === "list"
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
    $("tasks").className = state.mode;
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
  $("editor").showModal();
}
function handleForm(id, save) {
  const form = $(id);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const btn = form.querySelector(".primary");
    btn.disabled = true;
    try {
      await save(Object.fromEntries(new FormData(form)));
      form.closest("dialog").close();
      await refresh();
    } catch (error) {
      form.querySelector(".error").textContent = error.message;
    } finally {
      btn.disabled = false;
    }
  };
}
handleForm("task-form", async (fields) => {
  fields.project_id = Number(fields.project_id) || null;
  fields.due_date = fields.due_date || null;
  const previous = state.editing;
  if (previous) {
    const changes = Object.fromEntries(
      Object.entries(fields).filter(([key, value]) => previous[key] !== value),
    );
    if (!Object.keys(changes).length) return;
    await request("tasks/" + previous.id, "PATCH", changes);
  } else {
    await request("tasks", "POST", fields);
  }
  toast(previous ? "Изменения сохранены" : "Задача создана");
});
handleForm("project-form", async (fields) => {
  const project = await request("projects", "POST", fields);
  await loadProjects();
  navigate(String(project.id), project.name);
  toast("Проект создан");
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
$("new-project").onclick = () => {
  $("project-form").reset();
  $("project-form").querySelector(".error").textContent = "";
  $("project-editor").showModal();
};
document
  .querySelectorAll(".cancel")
  .forEach((btn) => (btn.onclick = () => btn.closest("dialog").close()));
document.querySelectorAll("[data-view]").forEach((btn) => {
  const title = btn.textContent;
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
async function init() {
  try {
    await loadProjects();
    await refresh();
  } catch (error) {
    report(error);
  }
}
init();
