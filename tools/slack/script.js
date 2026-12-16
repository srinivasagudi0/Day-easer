const API = window.DAYEASER_API_BASE || "http://127.0.0.1:5000/api";
const state = { snapshot: null, polling: null, view: "home" };

const $ = (id) => document.getElementById(id);
const escapeHTML = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
}[char]));

async function api(path, options = {}) {
    const response = await fetch(`${API}${path}`, {
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
        ...options
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    return data;
}

function count(value) { return value === null || value === undefined ? "—" : value; }

function messageHTML(message, showRead = false) {
    const source = message.source_url || message.url;
    return `<article class="message">
        <div class="message-meta"><strong>${escapeHTML(message.channel)}</strong><span>${escapeHTML(message.sender)}</span></div>
        <p>${escapeHTML(message.text)}</p>
        <div class="message-actions">${source ? `<a href="${escapeHTML(source)}" target="_blank" rel="noopener">Open in Slack</a>` : ""}
        ${showRead ? `<button class="link-button mark-read" data-channel="${escapeHTML(message.channel_id)}" data-ts="${escapeHTML(message.ts)}">Mark conversation read</button>` : ""}</div>
    </article>`;
}

function renderSnapshot(data) {
    state.snapshot = data;
    $("unreadNo").textContent = count(data.unread_count);
    $("dmNo").textContent = count(data.dm_count);
    $("scanProgress").textContent = data.refreshing ? `${data.scanned}/${data.total || "…"}` : (data.count_status || "—");
    $("countNote").textContent = data.counts_known
        ? "Counts are synchronized with the last completed scan."
        : `Counts are ${data.count_status || "unavailable"}; cached messages remain visible.`;
    if (data.refreshing) setStatus(`Scanning Slack — DMs first, ${data.scanned}/${data.total || "…"} conversations`, "loading");
    else if (data.count_status === "rate_limited") setStatus("Slack rate limit reached; waiting for Retry-After before trying again.", "rate-limit");
    else if (data.error) setStatus(`Scan incomplete: ${data.error}`, "error");
    else if (data.count_status === "unavailable") setStatus("No Slack cache yet. Connect Slack to begin a scan.", "offline");
    else setStatus("Slack cache is up to date.", "ok");
    $("homeMessages").innerHTML = data.messages?.length
        ? data.messages.slice(-100).reverse().map((message) => messageHTML(message, true)).join("")
        : `<p class="muted">${data.refreshing ? "Waiting for the first messages…" : "No unread messages in the current cache."}</p>`;
    renderChannels(data);
    renderAnnouncements(data);
    bindReadButtons();
}

function renderChannels(data) {
    const messagesByChannel = {};
    (data.messages || []).forEach((message) => (messagesByChannel[message.channel_id] ||= []).push(message));
    $("channelList").innerHTML = (data.conversations || []).map((channel) => {
        const messages = messagesByChannel[channel.id] || [];
        const status = channel.count_status === "complete" ? `${messages.length} unread` : `${channel.count_status}`;
        return `<article class="channel"><div><h3>${escapeHTML(channel.display_name)}</h3><span>${escapeHTML(channel.kind)} · ${escapeHTML(status)}</span></div>
            ${messages.length ? `<div class="channel-messages">${messages.slice(-5).reverse().map((m) => messageHTML(m)).join("")}</div>` : ""}</article>`;
    }).join("") || `<p class="muted">No conversations have been cached.</p>`;
}

function renderAnnouncements(data) {
    const messages = (data.messages || []).filter((message) => message.channel.toLowerCase().includes("announce"));
    $("announcementList").innerHTML = messages.length
        ? messages.slice().reverse().map((message) => messageHTML(message)).join("")
        : `<p class="muted">No cached unread announcements.</p>`;
}

function setStatus(text, kind = "") {
    $("status").textContent = text;
    $("status").className = `status ${kind}`;
}

function bindReadButtons() {
    document.querySelectorAll(".mark-read").forEach((button) => {
        button.onclick = async () => {
            button.disabled = true;
            try {
                const result = await api("/slack/mark-read", { method: "POST", body: JSON.stringify({ channel_id: button.dataset.channel, ts: button.dataset.ts }) });
                if (!result.supported) throw new Error(result.error || result.message || "Slack could not synchronize read status");
                await loadInbox();
            } catch (error) { setStatus(error.message, "error"); button.disabled = false; }
        };
    });
}

async function loadInbox(force = false) {
    try {
        const data = await api(force ? "/slack/refresh" : "/inbox/review", force ? { method: "POST" } : {});
        renderSnapshot(data);
        if (data.refreshing) {
            clearTimeout(state.polling);
            state.polling = setTimeout(() => loadInbox(false), 1200);
        }
    } catch (error) {
        setStatus(`Offline: ${error.message}`, "offline");
        $("countNote").textContent = "The local Day-easer service is unavailable; cached page data cannot be refreshed.";
    }
}

function showView(view) {
    state.view = view;
    document.querySelectorAll(".view").forEach((section) => section.classList.toggle("active-view", section.id === view));
    document.querySelectorAll(".tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.view === view));
}

$("refreshButton").onclick = () => loadInbox(true);
document.querySelectorAll(".tab").forEach((tab) => (tab.onclick = () => showView(tab.dataset.view)));

$("summarizeButton").onclick = async () => {
    if (!window.confirm("Send the unread DMs to OpenAI for a summary?")) return;
    $("summarizeButton").disabled = true;
    $("dmSummary").textContent = "Summarizing…";
    try {
        const result = await api("/slack/summarize-dms", { method: "POST", body: JSON.stringify({ consent: true }) });
        $("dmSummary").textContent = `${result.summary}${result.cached ? " (cached)" : ""}`;
    } catch (error) { $("dmSummary").textContent = error.message; }
    finally { $("summarizeButton").disabled = false; }
};

$("askForm").onsubmit = async (event) => {
    event.preventDefault();
    const resultBox = $("askResult");
    resultBox.textContent = "Searching Slack…";
    try {
        const result = await api("/slack/ask", { method: "POST", body: JSON.stringify({ question: $("question").value, consent: $("askConsent").checked }) });
        if (result.error) throw new Error(result.message || result.error);
        resultBox.innerHTML = `<p>${escapeHTML(result.answer)}</p><p class="muted">Search: ${escapeHTML(result.query || "")}</p>${(result.sources || []).map((url) => `<a class="source" href="${escapeHTML(url)}" target="_blank" rel="noopener">Slack source</a>`).join(" ")}`;
    } catch (error) { resultBox.textContent = error.message; }
};

loadInbox();
