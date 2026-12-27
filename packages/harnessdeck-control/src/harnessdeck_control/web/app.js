const state = {
  tasks: [],
  selectedId: null,
  detail: null,
  approvals: [],
  refreshing: false,
};

const els = {
  connection: document.getElementById("connection"),
  taskCount: document.getElementById("task-count"),
  tasks: document.getElementById("tasks"),
  taskForm: document.getElementById("task-form"),
  prompt: document.getElementById("prompt"),
  harness: document.getElementById("harness"),
  instructions: document.getElementById("instructions"),
  runEmpty: document.getElementById("run-empty"),
  run: document.getElementById("run"),
  runTitle: document.getElementById("run-title"),
  runMeta: document.getElementById("run-meta"),
  runStatus: document.getElementById("run-status"),
  runResult: document.getElementById("run-result"),
  runError: document.getElementById("run-error"),
  events: document.getElementById("events"),
  resumeBox: document.getElementById("resume-box"),
  resumePrompt: document.getElementById("resume-prompt"),
  resumeBtn: document.getElementById("resume-btn"),
  approvals: document.getElementById("approvals"),
  approvalCount: document.getElementById("approval-count"),
};

const STATUS_LABELS = {
  queued: "queued",
  running: "running",
  waiting_approval: "waiting for you",
  completed: "completed",
  failed: "failed",
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  let body = {};
  try {
    body = await response.json();
  } catch (err) {
    body = {};
  }
  if (!response.ok) {
    throw new Error(body.error || `HTTP ${response.status}`);
  }
  return body;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function shortTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function taskById(id) {
  return state.tasks.find((task) => task.id === id);
}

async function loadHarnesses() {
  try {
    const data = await api("/api/harnesses");
    els.harness.replaceChildren();
    for (const name of data.harnesses) {
      const option = el("option", "", name);
      option.value = name;
      els.harness.appendChild(option);
    }
    if (data.harnesses.includes("mock")) els.harness.value = "mock";
  } catch (err) {
    // The health polling will surface connection issues.
  }
}

function selectTask(id) {
  state.selectedId = id;
  state.detail = null;
  renderTasks();
  refreshDetail();
}

function renderTasks() {
  els.tasks.replaceChildren();
  els.taskCount.textContent = state.tasks.length ? `${state.tasks.length} total` : "";
  if (!state.tasks.length) {
    els.tasks.appendChild(el("div", "empty", "No tasks yet. Queue one above."));
    return;
  }
  for (const task of state.tasks) {
    const card = el("div", `task-card ${task.status}${task.id === state.selectedId ? " selected" : ""}`);
    card.addEventListener("click", () => selectTask(task.id));
    card.appendChild(el("div", "task-title", task.title));
    const meta = el("div", "task-meta");
    meta.appendChild(el("span", "", task.harness));
    meta.appendChild(el("span", `status ${task.status}`, STATUS_LABELS[task.status] || task.status));
    if (task.checkpoint_saved) meta.appendChild(el("span", "", "checkpoint saved"));
    if (task.total_tokens) meta.appendChild(el("span", "", `${task.total_tokens} tokens`));
    card.appendChild(meta);
    els.tasks.appendChild(card);
  }
}

function renderRun() {
  const detail = state.detail;
  if (!detail) {
    els.run.classList.add("hidden");
    els.runEmpty.classList.remove("hidden");
    els.runMeta.textContent = "";
    return;
  }
  els.runEmpty.classList.add("hidden");
  els.run.classList.remove("hidden");
  els.runTitle.textContent = detail.title;
  els.runMeta.textContent = `${detail.harness} · ${detail.workspace}`;
  els.runStatus.textContent = STATUS_LABELS[detail.status] || detail.status;
  els.runStatus.className = `pill ${detail.status}`;

  if (detail.result_text && detail.status === "completed") {
    els.runResult.textContent = detail.result_text;
    els.runResult.classList.remove("hidden");
  } else {
    els.runResult.classList.add("hidden");
  }
  if (detail.error_message) {
    els.runError.textContent = `${detail.error_code || "error"}: ${detail.error_message}`;
    els.runError.classList.remove("hidden");
  } else {
    els.runError.classList.add("hidden");
  }

  els.events.replaceChildren();
  for (const event of detail.events || []) {
    const item = el("li");
    const kind = event.type.split(".")[0];
    item.className = `${kind} ${event.type.split(".").slice(1).join(" ")}`;
    item.appendChild(el("span", "", event.message));
    item.appendChild(el("span", "event-time", shortTime(event.created_at)));
    els.events.appendChild(item);
  }
  els.events.scrollTop = els.events.scrollHeight;

  const canResume = detail.checkpoint_saved && ["completed", "failed"].includes(detail.status);
  els.resumeBox.classList.toggle("hidden", !canResume);
}

function renderApprovals() {
  els.approvals.replaceChildren();
  els.approvalCount.textContent = state.approvals.length ? `${state.approvals.length} pending` : "";
  if (!state.approvals.length) {
    els.approvals.appendChild(el("div", "empty", "No pending approvals."));
    return;
  }
  for (const approval of state.approvals) {
    const card = el("div", "approval-card");
    card.appendChild(el("div", "tool", `Allow ${approval.tool_name}?`));
    const task = taskById(approval.task_id);
    if (task) card.appendChild(el("div", "task-meta", task.title));
    if (approval.reason) card.appendChild(el("div", "task-meta", approval.reason));
    card.appendChild(el("div", "args", JSON.stringify(approval.arguments, null, 2)));

    const actions = el("div", "actions");
    const allow = el("button", "allow", "Allow");
    const deny = el("button", "deny", "Deny");
    allow.type = "button";
    deny.type = "button";
    const resolve = async (approved) => {
      allow.disabled = true;
      deny.disabled = true;
      try {
        await api(`/api/approvals/${encodeURIComponent(approval.id)}/resolve`, {
          method: "POST",
          body: JSON.stringify({ approved, reason: approved ? "Approved in dashboard" : "Denied in dashboard" }),
        });
        await refreshAll();
      } catch (err) {
        allow.disabled = false;
        deny.disabled = false;
        setConnection(false, err.message);
      }
    };
    allow.addEventListener("click", () => resolve(true));
    deny.addEventListener("click", () => resolve(false));
    actions.appendChild(allow);
    actions.appendChild(deny);
    card.appendChild(actions);
    els.approvals.appendChild(card);
  }
}

async function refreshTasks() {
  const data = await api("/api/tasks");
  state.tasks = data.tasks;
  if (!state.selectedId && state.tasks.length) state.selectedId = state.tasks[0].id;
  if (state.selectedId && !taskById(state.selectedId) && state.tasks.length) {
    state.selectedId = state.tasks[0].id;
  }
  renderTasks();
}

async function refreshDetail() {
  if (!state.selectedId) {
    state.detail = null;
    renderRun();
    return;
  }
  try {
    state.detail = await api(`/api/tasks/${encodeURIComponent(state.selectedId)}`);
  } catch (err) {
    state.detail = null;
  }
  renderRun();
}

async function refreshApprovals() {
  const data = await api("/api/approvals?status=pending");
  state.approvals = data.approvals;
  renderApprovals();
}

function setConnection(ok, message) {
  els.connection.textContent = ok ? "local · connected" : `offline: ${message || "connection error"}`;
  els.connection.classList.toggle("offline", !ok);
}

async function refreshAll() {
  if (state.refreshing) return;
  state.refreshing = true;
  try {
    await Promise.all([refreshTasks(), refreshApprovals(), refreshDetail()]);
    setConnection(true);
  } catch (err) {
    setConnection(false, err.message);
  } finally {
    state.refreshing = false;
  }
}

els.taskForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = els.prompt.value.trim();
  if (!prompt) return;
  const button = els.taskForm.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const task = await api("/api/tasks", {
      method: "POST",
      body: JSON.stringify({
        prompt,
        harness: els.harness.value,
        instructions: els.instructions.value.trim(),
      }),
    });
    els.prompt.value = "";
    state.selectedId = task.id;
    await refreshAll();
  } catch (err) {
    setConnection(false, err.message);
  } finally {
    button.disabled = false;
  }
});

els.resumeBtn.addEventListener("click", async () => {
  if (!state.selectedId) return;
  const prompt = els.resumePrompt.value.trim();
  els.resumeBtn.disabled = true;
  try {
    const body = prompt ? { prompt } : {};
    await api(`/api/tasks/${encodeURIComponent(state.selectedId)}/resume`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    els.resumePrompt.value = "";
    await refreshAll();
  } catch (err) {
    setConnection(false, err.message);
  } finally {
    els.resumeBtn.disabled = false;
  }
});

async function init() {
  await loadHarnesses();
  await refreshAll();
  setInterval(refreshAll, 1500);
}

init();
