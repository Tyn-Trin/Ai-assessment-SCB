const tbody = document.getElementById("email-tbody");
const statusEl = document.getElementById("status");
const syncBtn = document.getElementById("sync-btn");
const categoryFilter = document.getElementById("category-filter");
const authStatusEl = document.getElementById("auth-status");
const loginLink = document.getElementById("login-link");
const statUrgentEl = document.getElementById("stat-urgent");
const statNormalEl = document.getElementById("stat-normal");
const statLowEl = document.getElementById("stat-low");
const selectAllEl = document.getElementById("select-all");
const bulkBarEl = document.getElementById("bulk-bar");
const bulkCountEl = document.getElementById("bulk-count");
const bulkRepliedBtn = document.getElementById("bulk-replied");
const bulkDismissBtn = document.getElementById("bulk-dismiss");
const bulkClearBtn = document.getElementById("bulk-clear");

let currentEmails = [];
const selectedIds = new Set();

async function loadStats() {
  const response = await fetch("/stats");
  const data = await response.json();
  statUrgentEl.textContent = data.urgent;
  statNormalEl.textContent = data.normal;
  statLowEl.textContent = data.low;
}

async function checkAuthStatus() {
  const response = await fetch("/auth/status");
  const data = await response.json();

  if (data.logged_in) {
    authStatusEl.textContent = "เชื่อมต่อ Gmail แล้ว";
    loginLink.style.display = "none";
    syncBtn.disabled = false;
  } else {
    authStatusEl.textContent = "ยังไม่ได้ login";
    loginLink.style.display = "inline-flex";
    syncBtn.disabled = true;
  }
}

function gmailUrl(messageId) {
  return `https://mail.google.com/mail/u/0/#all/${encodeURIComponent(messageId)}`;
}

function createSelectCell(messageId) {
  const td = document.createElement("td");
  td.className = "col-select";
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.dataset.messageId = messageId;
  checkbox.setAttribute("aria-label", "เลือกอีเมลนี้");
  checkbox.checked = selectedIds.has(messageId);
  checkbox.addEventListener("change", () => {
    if (checkbox.checked) {
      selectedIds.add(messageId);
    } else {
      selectedIds.delete(messageId);
    }
    syncSelectAllState();
    updateBulkBar();
  });
  td.appendChild(checkbox);
  return td;
}

function createPriorityCell(priority) {
  const td = document.createElement("td");
  const label = document.createElement("span");
  label.className = `priority-label priority-${priority.toLowerCase()}`;
  label.textContent = priority;
  td.appendChild(label);
  return td;
}

function createCategoryCell(category) {
  const td = document.createElement("td");
  const label = document.createElement("span");
  label.className = "category-label";
  label.textContent = category;
  td.appendChild(label);
  return td;
}

function createSubjectCell(email) {
  const td = document.createElement("td");

  // real <a> so the primary action (open in Gmail) is keyboard/AT reachable, not mouse-only
  const title = document.createElement("a");
  title.className = "subject-title";
  title.href = gmailUrl(email.message_id);
  title.target = "_blank";
  title.rel = "noopener noreferrer";
  title.textContent = email.subject;
  title.title = email.reason;

  const sender = document.createElement("span");
  sender.className = "subject-sender";
  sender.textContent = email.sender;

  td.appendChild(title);
  td.appendChild(sender);

  if (email.snippet) {
    const snippet = document.createElement("span");
    snippet.className = "subject-snippet";
    snippet.textContent = email.snippet;
    td.appendChild(snippet);
  }

  return td;
}

function createStatusCell(status) {
  const labels = { pending: "รอตอบ", replied: "ตอบแล้ว", no_reply_needed: "ไม่ต้องตอบ" };
  const classes = { pending: "tag-pending", replied: "tag-replied", no_reply_needed: "tag-dismissed" };

  const td = document.createElement("td");
  const tag = document.createElement("span");
  tag.className = `tag ${classes[status] || "tag-pending"}`;
  const dot = document.createElement("span");
  dot.className = "tag-dot";
  tag.appendChild(dot);
  tag.appendChild(document.createTextNode(labels[status] || status));
  td.appendChild(tag);
  return td;
}

function createActionsCell(email) {
  const td = document.createElement("td");
  const wrap = document.createElement("div");
  wrap.className = "row-actions";

  const repliedBtn = document.createElement("button");
  repliedBtn.type = "button";
  repliedBtn.className = "icon-button icon-button-replied";
  repliedBtn.title = "ทำเครื่องหมายว่าตอบแล้ว";
  repliedBtn.setAttribute("aria-label", "ทำเครื่องหมายว่าตอบแล้ว");
  repliedBtn.textContent = "✓";
  repliedBtn.addEventListener("click", () => updateStatus(email.message_id, "replied"));

  const dismissBtn = document.createElement("button");
  dismissBtn.type = "button";
  dismissBtn.className = "icon-button icon-button-dismiss";
  dismissBtn.title = "ทำเครื่องหมายว่าไม่ต้องตอบ";
  dismissBtn.setAttribute("aria-label", "ทำเครื่องหมายว่าไม่ต้องตอบ");
  dismissBtn.textContent = "✕";
  dismissBtn.addEventListener("click", () => updateStatus(email.message_id, "no_reply_needed"));

  wrap.appendChild(repliedBtn);
  wrap.appendChild(dismissBtn);
  td.appendChild(wrap);
  return td;
}

async function updateStatus(messageId, status) {
  await fetch(`/emails/${encodeURIComponent(messageId)}/status`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  selectedIds.delete(messageId);
  await loadEmails();
  await loadStats();
}

async function bulkUpdateStatus(status) {
  if (selectedIds.size === 0) return;
  await fetch("/emails/bulk-status", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message_ids: Array.from(selectedIds), status }),
  });
  selectedIds.clear();
  await loadEmails();
  await loadStats();
}

function updateBulkBar() {
  const count = selectedIds.size;
  bulkBarEl.hidden = count === 0;
  bulkCountEl.textContent = `เลือกแล้ว ${count} ฉบับ`;
}

function syncSelectAllState() {
  const ids = currentEmails.map((email) => email.message_id);
  const selectedCount = ids.filter((id) => selectedIds.has(id)).length;
  selectAllEl.checked = ids.length > 0 && selectedCount === ids.length;
  selectAllEl.indeterminate = selectedCount > 0 && selectedCount < ids.length;
}

function createStateRow(message, stateClass) {
  const row = document.createElement("tr");
  row.className = stateClass;
  const td = document.createElement("td");
  td.className = "state-cell";
  td.colSpan = 7;
  td.textContent = message;
  row.appendChild(td);
  return row;
}

async function loadEmails() {
  const category = categoryFilter.value;
  const url = category ? `/emails?category=${encodeURIComponent(category)}` : "/emails";

  selectedIds.clear();
  updateBulkBar();

  tbody.innerHTML = "";
  tbody.appendChild(createStateRow("กำลังโหลด...", "is-loading"));

  let data;
  try {
    const response = await fetch(url);
    data = await response.json();
  } catch (error) {
    tbody.innerHTML = "";
    tbody.appendChild(createStateRow("โหลดอีเมลไม่สำเร็จ: " + error.message, "is-empty"));
    currentEmails = [];
    return;
  }

  tbody.innerHTML = "";
  currentEmails = data.emails;

  if (data.emails.length === 0) {
    tbody.appendChild(createStateRow("ไม่มีอีเมลที่ตรงกับเงื่อนไข", "is-empty"));
    syncSelectAllState();
    return;
  }

  for (const email of data.emails) {
    const row = document.createElement("tr");
    row.dataset.priority = email.priority.toLowerCase();
    // mouse convenience only — clicking the subject link (below) is the real, keyboard-reachable action
    row.addEventListener("click", (event) => {
      if (event.target.closest("a, button, input")) return;
      window.open(gmailUrl(email.message_id), "_blank", "noopener,noreferrer");
    });

    row.appendChild(createSelectCell(email.message_id));
    row.appendChild(createPriorityCell(email.priority));
    row.appendChild(createCategoryCell(email.category));
    row.appendChild(createSubjectCell(email));
    row.appendChild(createDateCell(email.date));
    row.appendChild(createStatusCell(email.status));
    row.appendChild(createActionsCell(email));

    tbody.appendChild(row);
  }

  syncSelectAllState();
}

function createDateCell(date) {
  const td = document.createElement("td");
  const value = document.createElement("span");
  value.className = "date-value";
  value.textContent = date;
  td.appendChild(value);
  return td;
}

async function syncNow() {
  syncBtn.disabled = true;
  statusEl.textContent = "กำลัง sync...";

  try {
    const response = await fetch("/sync", { method: "POST" });
    const result = await response.json();
    statusEl.textContent = `ดึงมาใหม่ ${result.fetched} ฉบับ, จัดหมวดหมู่แล้ว ${result.classified} ฉบับ, อัปเดตสถานะตอบกลับ ${result.replied_updated} ฉบับ`;
    await loadEmails();
    await loadStats();
  } catch (error) {
    statusEl.textContent = "Sync ไม่สำเร็จ: " + error.message;
  } finally {
    syncBtn.disabled = false;
  }
}

syncBtn.addEventListener("click", syncNow);
categoryFilter.addEventListener("change", loadEmails);

selectAllEl.addEventListener("change", () => {
  if (selectAllEl.checked) {
    currentEmails.forEach((email) => selectedIds.add(email.message_id));
  } else {
    selectedIds.clear();
  }
  for (const checkbox of tbody.querySelectorAll("input[type=checkbox]")) {
    checkbox.checked = selectedIds.has(checkbox.dataset.messageId);
  }
  updateBulkBar();
});

bulkRepliedBtn.addEventListener("click", () => bulkUpdateStatus("replied"));
bulkDismissBtn.addEventListener("click", () => bulkUpdateStatus("no_reply_needed"));
bulkClearBtn.addEventListener("click", () => {
  selectedIds.clear();
  for (const checkbox of tbody.querySelectorAll("input[type=checkbox]")) {
    checkbox.checked = false;
  }
  syncSelectAllState();
  updateBulkBar();
});

checkAuthStatus();
loadEmails();
loadStats();
