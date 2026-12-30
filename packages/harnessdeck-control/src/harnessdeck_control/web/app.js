const TOKEN_KEY = "harnessdeck_control_token";
let authToken = window.localStorage.getItem(TOKEN_KEY) || "";
let eventController = null;
let refreshTimer = null;

const state = {
  tasks: [],
  selectedId: null,
  detail: null,
  approvals: [],
  schedules: [],
  webhooks: [],
  refreshing: false,
  view: "board",
};

const els = {
  connection: document.getElementById("connection"),
  authBox: document.getElementById("auth-box"),
  tokenInput: document.getElementById("token-input"),
  tokenSave: document.getElementById("token-save"),
  taskCount: document.getElementById("task-count"),
  tasks: document.getElementById("tasks"),
  taskForm: document.getElementById("task-form"),
  prompt: document.getElementById("prompt"),
  harness: document.getElementById("harness"),
  instructions: document.getElementById("instructions"),
  priority: document.getElementById("priority"),
  attempts: document.getElementById("attempts"),
  taskSkills: document.getElementById("task-skills"),
  taskMcp: document.getElementById("task-mcp"),
  runEmpty: document.getElementById("run-empty"),
  run: document.getElementById("run"),
  runTitle: document.getElementById("run-title"),
  runMeta: document.getElementById("run-meta"),
  runStatus: document.getElementById("run-status"),
  cancelBtn: document.getElementById("cancel-btn"),
  runResult: document.getElementById("run-result"),
  runError: document.getElementById("run-error"),
  events: document.getElementById("events"),
  resumeBox: document.getElementById("resume-box"),
  resumePrompt: document.getElementById("resume-prompt"),
  resumeBtn: document.getElementById("resume-btn"),
  approvals: document.getElementById("approvals"),
  approvalCount: document.getElementById("approval-count"),
  scheduleForm: document.getElementById("schedule-form"),
  scheduleName: document.getElementById("schedule-name"),
  schedulePrompt: document.getElementById("schedule-prompt"),
  scheduleInterval: document.getElementById("schedule-interval"),
  scheduleHarness: document.getElementById("schedule-harness"),
  schedules: document.getElementById("schedules"),
  webhookForm: document.getElementById("webhook-form"),
  webhookName: document.getElementById("webhook-name"),
  webhookPrompt: document.getElementById("webhook-prompt"),
  webhookHarness: document.getElementById("webhook-harness"),
  webhooks: document.getElementById("webhooks"),
  tabBoard: document.getElementById("tab-board"),
  tabAutomations: document.getElementById("tab-automations"),
  viewBoard: document.getElementById("view-board"),
  viewAutomations: document.getElementById("view-automations"),
  automationCount: document.getElementById("automation-count"),
};

const STATUS_LABELS = {
  queued: "queued",
  running: "running",
  waiting_approval: "waiting for you",
  completed: "completed",
  failed: "failed",
  cancelled: "cancelled",
};

function showAuth() {
  els.authBox.classList.remove("hidden");
  els.tokenInput.focus();
}

function applyView(view) {
  const target = view === "automations" ? "automations" : "board";
  state.view = target;
  els.viewBoard.classList.toggle("hidden", target !== "board");
  els.viewAutomations.classList.toggle("hidden", target !== "automations");
  els.tabBoard.classList.toggle("active", target === "board");
  els.tabAutomations.classList.toggle("active", target === "automations");
}

function viewFromHash() {
  return window.location.hash === "#automations" ? "automations" : "board";
}

function updateAutomationCount() {
  const count = state.schedules.length + state.webhooks.length;
  els.automationCount.textContent = count ? String(count) : "";
}

els.tabBoard.addEventListener("click", () => {
  if (window.location.hash !== "#board") window.location.hash = "board";
  applyView("board");
});

els.tabAutomations.addEventListener("click", () => {
  if (window.location.hash !== "#automations") window.location.hash = "automations";
  applyView("automations");
});

window.addEventListener("hashchange", () => applyView(viewFromHash()));

async function api(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
    ...(options.headers || {}),
  };
  const response = await fetch(path, { ...options, headers });
  let body = {};
  try {
    body = await response.json();
  } catch (err) {
    body = {};
  }
  if (response.status === 401) {
    showAuth();
    throw new Error("API token required");
  }
  if (!response.ok) {
    throw new Error(body.error || `HTTP ${response.status}`);
  }
  return body;
}

function formatCost(task) {
  if (!task.cost_micros) return "";
  const amount = (task.cost_micros / 1_000_000).toFixed(2);
  return `${amount} ${task.currency || ""}`.trim();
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

function fillHarnessSelect(select, names) {
  select.replaceChildren();
  for (const name of names) {
    const option = el("option", "", name);
    option.value = name;
    select.appendChild(option);
  }
  if (names.length) select.value = names[0];
}

async function loadHarnesses() {
  try {
    const data = await api("/api/harnesses");
    for (const select of [els.harness, els.scheduleHarness, els.webhookHarness]) {
      fillHarnessSelect(select, data.harnesses);
    }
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
    if (task.priority) meta.appendChild(el("span", "", task.priority > 0 ? "high priority" : "low priority"));
    if (task.max_attempts > 1 || task.attempt > 1) meta.appendChild(el("span", "", `attempt ${task.attempt}/${task.max_attempts}`));
    if (task.skills && task.skills.length) meta.appendChild(el("span", "", `${task.skills.length} skill${task.skills.length === 1 ? "" : "s"}`));
    if (task.mcp_servers && task.mcp_servers.length) meta.appendChild(el("span", "", `${task.mcp_servers.length} MCP`));
    if (task.checkpoint_saved) meta.appendChild(el("span", "", "checkpoint saved"));
    if (task.total_tokens) meta.appendChild(el("span", "", `${task.total_tokens} tokens`));
    const cost = formatCost(task);
    if (cost) meta.appendChild(el("span", "", cost));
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

  const canResume = detail.checkpoint_saved && ["completed", "failed", "cancelled"].includes(detail.status);
  els.resumeBox.classList.toggle("hidden", !canResume);
  const isActive = ["queued", "running", "waiting_approval"].includes(detail.status);
  els.cancelBtn.classList.toggle("hidden", !isActive);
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
  if (!state.selectedId && state.tasks.length) {
    const waiting = state.tasks.find((task) => task.status === "waiting_approval");
    state.selectedId = (waiting || state.tasks[0]).id;
  }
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

function renderSchedules() {
  els.schedules.replaceChildren();
  updateAutomationCount();
  if (!state.schedules.length) {
    els.schedules.appendChild(el("div", "empty", "No schedules yet."));
    return;
  }
  for (const schedule of state.schedules) {
    const card = el("div", `auto-card${schedule.enabled ? "" : " disabled"}`);
    card.appendChild(el("div", "task-title", schedule.name));
    const meta = el("div", "task-meta");
    meta.appendChild(el("span", "", `every ${schedule.interval_seconds}s`));
    meta.appendChild(el("span", "", schedule.harness));
    meta.appendChild(el("span", `status ${schedule.enabled ? "running" : "cancelled"}`, schedule.enabled ? "active" : "paused"));
    if (schedule.next_run_at && schedule.enabled) meta.appendChild(el("span", "", `next ${shortTime(schedule.next_run_at)}`));
    card.appendChild(meta);
    const actions = el("div", "actions");
    const runNow = el("button", "", "Run now");
    runNow.type = "button";
    runNow.addEventListener("click", async () => {
      try {
        const task = await api(`/api/schedules/${encodeURIComponent(schedule.id)}/run`, { method: "POST", body: "{}" });
        state.selectedId = task.id;
        await refreshAll();
      } catch (err) { setConnection(false, err.message); }
    });
    const toggle = el("button", "", schedule.enabled ? "Pause" : "Resume");
    toggle.type = "button";
    toggle.addEventListener("click", async () => {
      try {
        await api(`/api/schedules/${encodeURIComponent(schedule.id)}/${schedule.enabled ? "pause" : "resume"}`, { method: "POST", body: "{}" });
        await refreshAll();
      } catch (err) { setConnection(false, err.message); }
    });
    const del = el("button", "danger", "Delete");
    del.type = "button";
    del.addEventListener("click", async () => {
      if (!window.confirm(`Delete schedule "${schedule.name}"?`)) return;
      try {
        await api(`/api/schedules/${encodeURIComponent(schedule.id)}`, { method: "DELETE" });
        await refreshAll();
      } catch (err) { setConnection(false, err.message); }
    });
    actions.append(runNow, toggle, del);
    card.appendChild(actions);
    els.schedules.appendChild(card);
  }
}

function renderWebhooks() {
  els.webhooks.replaceChildren();
  updateAutomationCount();
  if (!state.webhooks.length) {
    els.webhooks.appendChild(el("div", "empty", "No webhooks yet."));
    return;
  }
  for (const webhook of state.webhooks) {
    const card = el("div", `auto-card${webhook.enabled ? "" : " disabled"}`);
    card.appendChild(el("div", "task-title", webhook.name));
    const meta = el("div", "task-meta");
    meta.appendChild(el("span", "", webhook.harness));
    meta.appendChild(el("span", `status ${webhook.enabled ? "running" : "cancelled"}`, webhook.enabled ? "active" : "paused"));
    card.appendChild(meta);
    card.appendChild(el("div", "hook-url", `${window.location.origin}${webhook.hook_path}`));
    const actions = el("div", "actions");
    const trigger = el("button", "", "Trigger test");
    trigger.type = "button";
    trigger.addEventListener("click", async () => {
      try {
        const task = await api(webhook.hook_path, { method: "POST", body: JSON.stringify({ test: true }) });
        state.selectedId = task.id;
        await refreshAll();
      } catch (err) { setConnection(false, err.message); }
    });
    const toggle = el("button", "", webhook.enabled ? "Pause" : "Resume");
    toggle.type = "button";
    toggle.addEventListener("click", async () => {
      try {
        await api(`/api/webhooks/${encodeURIComponent(webhook.id)}/${webhook.enabled ? "pause" : "resume"}`, { method: "POST", body: "{}" });
        await refreshAll();
      } catch (err) { setConnection(false, err.message); }
    });
    const del = el("button", "danger", "Delete");
    del.type = "button";
    del.addEventListener("click", async () => {
      if (!window.confirm(`Delete webhook "${webhook.name}"?`)) return;
      try {
        await api(`/api/webhooks/${encodeURIComponent(webhook.id)}`, { method: "DELETE" });
        await refreshAll();
      } catch (err) { setConnection(false, err.message); }
    });
    actions.append(trigger, toggle, del);
    card.appendChild(actions);
    els.webhooks.appendChild(card);
  }
}

async function refreshSchedules() {
  const data = await api("/api/schedules");
  state.schedules = data.schedules;
  renderSchedules();
}

async function refreshWebhooks() {
  const data = await api("/api/webhooks");
  state.webhooks = data.webhooks;
  renderWebhooks();
}

function setConnection(ok, message) {
  els.connection.textContent = ok ? "local · connected" : `offline: ${message || "connection error"}`;
  els.connection.classList.toggle("offline", !ok);
}

function scheduleRefresh() {
  if (refreshTimer) return;
  refreshTimer = window.setTimeout(() => {
    refreshTimer = null;
    refreshAll();
  }, 80);
}

async function connectEvents() {
  if (eventController) eventController.abort();
  const controller = new AbortController();
  eventController = controller;
  try {
    const headers = authToken ? { Authorization: `Bearer ${authToken}` } : {};
    const response = await fetch("/api/events/stream", { headers, signal: controller.signal });
    if (response.status === 401) {
      controller.abort();
      showAuth();
      setConnection(false, "API token required");
      return;
    }
    if (!response.ok || !response.body) {
      throw new Error(`events stream HTTP ${response.status}`);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index = buffer.indexOf("\n\n");
      while (index >= 0) {
        const block = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        for (const line of block.split("\n")) {
          if (!line.startsWith("data:")) continue;
          try {
            JSON.parse(line.slice(5).trim());
            scheduleRefresh();
          } catch (err) {
            // Ignore malformed keepalive or partial frames.
          }
        }
        index = buffer.indexOf("\n\n");
      }
    }
  } catch (err) {
    if (controller.signal.aborted) return;
  } finally {
    if (eventController === controller) {
      eventController = null;
      if (!controller.signal.aborted) window.setTimeout(connectEvents, 2000);
    }
  }
}

async function refreshAll() {
  if (state.refreshing) return;
  state.refreshing = true;
  try {
    await refreshTasks();
    await Promise.all([
      refreshApprovals(),
      refreshDetail(),
      refreshSchedules(),
      refreshWebhooks(),
    ]);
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
  const skills = els.taskSkills.value.split("\n").map((line) => line.trim()).filter(Boolean);
  let mcpServers = [];
  const mcpText = els.taskMcp.value.trim();
  if (mcpText) {
    try {
      mcpServers = JSON.parse(mcpText);
      if (!Array.isArray(mcpServers)) throw new Error("MCP servers must be a JSON array");
    } catch (err) {
      setConnection(false, err.message);
      return;
    }
  }
  const payload = {
    prompt,
    harness: els.harness.value,
    instructions: els.instructions.value.trim(),
    priority: Number(els.priority.value),
    max_attempts: Number(els.attempts.value) || 1,
  };
  if (skills.length) payload.skills = skills;
  if (mcpServers.length) payload.mcp_servers = mcpServers;
  const button = els.taskForm.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const task = await api("/api/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    els.prompt.value = "";
    els.attempts.value = "1";
    els.taskSkills.value = "";
    els.taskMcp.value = "";
    state.selectedId = task.id;
    await refreshAll();
  } catch (err) {
    setConnection(false, err.message);
  } finally {
    button.disabled = false;
  }
});

els.tokenSave.addEventListener("click", async () => {
  authToken = els.tokenInput.value.trim();
  if (authToken) {
    window.localStorage.setItem(TOKEN_KEY, authToken);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
  els.authBox.classList.add("hidden");
  await refreshAll();
  connectEvents();
});

els.tokenInput.addEventListener("keydown", async (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    els.tokenSave.click();
  }
});

els.cancelBtn.addEventListener("click", async () => {
  if (!state.selectedId) return;
  els.cancelBtn.disabled = true;
  const detail = state.detail;
  const payload = detail ? { expected_attempt: detail.attempt } : {};
  try {
    await api(`/api/tasks/${encodeURIComponent(state.selectedId)}/cancel`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    await refreshAll();
  } catch (err) {
    setConnection(false, err.message);
  } finally {
    els.cancelBtn.disabled = false;
  }
});

els.scheduleForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = els.schedulePrompt.value.trim();
  const interval = Number(els.scheduleInterval.value);
  if (!prompt || !Number.isFinite(interval) || interval <= 0) return;
  const button = els.scheduleForm.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await api("/api/schedules", {
      method: "POST",
      body: JSON.stringify({
        name: els.scheduleName.value.trim(),
        prompt,
        interval_seconds: interval,
        harness: els.scheduleHarness.value,
      }),
    });
    els.scheduleName.value = "";
    els.schedulePrompt.value = "";
    await refreshAll();
  } catch (err) {
    setConnection(false, err.message);
  } finally {
    button.disabled = false;
  }
});

els.webhookForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = els.webhookPrompt.value.trim();
  if (!prompt) return;
  const button = els.webhookForm.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await api("/api/webhooks", {
      method: "POST",
      body: JSON.stringify({
        name: els.webhookName.value.trim(),
        prompt,
        harness: els.webhookHarness.value,
      }),
    });
    els.webhookName.value = "";
    els.webhookPrompt.value = "";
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
  applyView(viewFromHash());
  await loadHarnesses();
  await refreshAll();
  connectEvents();
  setInterval(refreshAll, 15000);
}

init();
