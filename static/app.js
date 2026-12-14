/* Kudos front end. Plain JavaScript, no build step.
 * Every user-supplied value goes into the page with textContent, never
 * innerHTML, so a message can never become markup. */

const state = { user: null, page: 1, perPage: 10, hasMore: false };

const $ = (id) => document.getElementById(id);

async function api(path, { method = "GET", body } = {}) {
  const options = { method, headers: {}, credentials: "same-origin" };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error((data.error && data.error.message) || "Something went wrong.");
    error.status = response.status;
    error.field = data.error && data.error.field;
    throw error;
  }
  return data;
}

function plural(count, unit) {
  return `${count} ${unit}${count === 1 ? "" : "s"} ago`;
}

function timeAgo(iso) {
  const seconds = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return plural(seconds, "second");
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return plural(minutes, "minute");
  const hours = Math.round(minutes / 60);
  if (hours < 24) return plural(hours, "hour");
  const days = Math.round(hours / 24);
  if (days < 7) return plural(days, "day");
  const weeks = Math.round(days / 7);
  if (weeks < 5) return plural(weeks, "week");
  const months = Math.round(days / 30);
  if (months < 12) return plural(months, "month");
  return plural(Math.round(days / 365), "year");
}

/* ------------------------------------------------------------------ screens */
function showLogin() {
  state.user = null;
  $("login-view").hidden = false;
  $("app-view").hidden = true;
  $("sign-out").hidden = true;
  $("who").textContent = "";
}

function showApp(user) {
  state.user = user;
  $("login-view").hidden = true;
  $("app-view").hidden = false;
  $("sign-out").hidden = false;
  $("who").textContent = `${user.name}${user.role === "admin" ? " · admin" : ""}`;
  $("admin-panel").hidden = user.role !== "admin";
  loadUsers();
  loadFeed(true);
  if (user.role === "admin") loadFlagged();
}

/* --------------------------------------------------------------- colleagues */
async function loadUsers() {
  const select = $("recipient");
  const { users } = await api("/api/users");
  select.innerHTML = "";
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "Choose a colleague…";
  select.append(placeholder);
  for (const user of users) {
    const option = document.createElement("option");
    option.value = String(user.id);
    option.textContent = user.name;
    select.append(option);
  }
}

/* --------------------------------------------------------------------- feed */
function fillCard(node, kudos) {
  node.dataset.id = String(kudos.id);
  node.querySelector(".sender").textContent = kudos.sender.name;
  node.querySelector(".recipient").textContent = kudos.recipient.name;
  node.querySelector(".message").textContent = kudos.message;
  const when = node.querySelector(".when");
  when.textContent = timeAgo(kudos.created_at);
  when.dateTime = kudos.created_at;
  when.title = new Date(kudos.created_at).toLocaleString();
  return node;
}

function renderFeed(items, append) {
  const list = $("feed-list");
  if (!append) list.innerHTML = "";
  for (const kudos of items) {
    const node = fillCard($("kudos-template").content.firstElementChild.cloneNode(true), kudos);
    node.querySelector(".report").addEventListener("click", () => reportKudos(kudos.id));
    list.append(node);
  }
  $("feed-empty").hidden = list.children.length > 0;
  $("more").hidden = !state.hasMore;
}

async function loadFeed(reset) {
  if (reset) { state.page = 1; }
  const query = new URLSearchParams({ page: state.page, per_page: state.perPage });
  const data = await api(`/api/kudos?${query}`);
  state.hasMore = data.has_more;
  $("feed-count").textContent = data.total === 1 ? "1 kudos" : `${data.total} kudos`;
  renderFeed(data.items, !reset);
}

async function reportKudos(id) {
  const reason = window.prompt("Why should an administrator look at this kudos?", "");
  if (reason === null) return;
  try {
    await api(`/api/kudos/${id}/report`, { method: "POST", body: { reason } });
    window.alert("Thank you. An administrator will review it.");
  } catch (error) {
    window.alert(error.message);
  }
}

/* --------------------------------------------------------------- moderation */
async function loadFlagged() {
  const { items } = await api("/api/admin/flagged");
  const list = $("flagged-list");
  list.innerHTML = "";
  for (const kudos of items) {
    const node = fillCard($("flagged-template").content.firstElementChild.cloneNode(true), kudos);
    const meta = node.querySelector(".meta");
    const bits = [];
    bits.push(kudos.is_visible ? "visible on the feed" : "hidden");
    if (kudos.reason_for_moderation) bits.push(`reason: ${kudos.reason_for_moderation}`);
    if (kudos.report_count) bits.push(`${kudos.report_count} report${kudos.report_count === 1 ? "" : "s"}`);
    meta.textContent = bits.join(" · ");

    node.querySelector(".hide").hidden = !kudos.is_visible;
    node.querySelector(".restore").hidden = kudos.is_visible;
    node.querySelector(".hide").addEventListener("click", () => moderate(kudos.id, "hide"));
    node.querySelector(".restore").addEventListener("click", () => moderate(kudos.id, "restore"));
    node.querySelector(".delete").addEventListener("click", () => moderate(kudos.id, "delete"));
    list.append(node);
  }
  $("flagged-empty").hidden = list.children.length > 0;
}

async function moderate(id, action) {
  let reason = "";
  if (action === "delete") {
    if (!window.confirm("Delete this kudos for good? The audit log keeps a copy.")) return;
    reason = window.prompt("Reason for the audit log (optional):", "") || "";
  } else if (action === "hide") {
    reason = window.prompt("Reason for hiding (optional, admins only):", "") || "";
  }
  try {
    if (action === "delete") {
      await api(`/api/kudos/${id}?reason=${encodeURIComponent(reason)}`, { method: "DELETE" });
    } else {
      await api(`/api/kudos/${id}/${action}`, { method: "POST", body: { reason } });
    }
    loadFeed(true);
    loadFlagged();
  } catch (error) {
    window.alert(error.message);
  }
}

/* ------------------------------------------------------------------- events */
$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("login-error").textContent = "";
  try {
    const { user } = await api("/api/login", {
      method: "POST",
      body: { email: $("email").value, password: $("password").value },
    });
    showApp(user);
  } catch (error) {
    $("login-error").textContent = error.message;
  }
});

$("sign-out").addEventListener("click", async () => {
  await api("/api/logout", { method: "POST", body: {} });
  showLogin();
});

$("message").addEventListener("input", () => {
  $("counter").textContent = `${$("message").value.length} / 500`;
});

$("kudos-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const errorBox = $("compose-error");
  const okBox = $("compose-ok");
  errorBox.textContent = "";
  okBox.textContent = "";
  const button = event.target.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await api("/api/kudos", {
      method: "POST",
      body: { recipient_id: $("recipient").value, message: $("message").value },
    });
    $("message").value = "";
    $("counter").textContent = "0 / 500";
    $("recipient").value = "";
    okBox.textContent = "Kudos sent. Thank you for making someone's day.";
    loadFeed(true);
  } catch (error) {
    errorBox.textContent = error.message;
    if (error.field === "recipient_id") $("recipient").focus();
    else $("message").focus();
  } finally {
    button.disabled = false;
  }
});

$("more").addEventListener("click", async () => {
  state.page += 1;
  await loadFeed(false);
});

/* ---------------------------------------------------------------------- boot */
(async function boot() {
  try {
    const { user } = await api("/api/me");
    showApp(user);
  } catch {
    showLogin();
  }
})();
