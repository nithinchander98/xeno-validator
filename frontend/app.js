const state = {
  file: null,
  jobId: null,
  stats: null,
  pollId: null,
  eventSource: null,
  streamDone: false,
  countries: {},
};

const $ = (id) => document.getElementById(id);
const views = ["upload-view", "processing-view", "results-view"];

async function requestJson(url, options = {}) {
  try {
    const response = await fetch(url, options);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || `Request failed (${response.status})`);
    return payload;
  } catch (error) {
    throw error instanceof Error ? error : new Error("Network request failed");
  }
}

function showView(viewId) {
  views.forEach((id) => $(id).classList.toggle("hidden", id !== viewId));
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function setInlineError(id, message = "") {
  const element = $(id);
  element.textContent = message;
  element.classList.toggle("hidden", !message);
}

function chooseFile(file) {
  if (!file || !file.name.toLowerCase().endsWith(".csv")) {
    state.file = null;
    $("file-name").textContent = "No file selected";
    $("upload-button").disabled = true;
    setInlineError("upload-error", "Choose a file with a .csv extension.");
    return;
  }
  state.file = file;
  $("file-name").textContent = `${file.name} · ${(file.size / 1024).toFixed(1)} KB`;
  $("upload-button").disabled = false;
  setInlineError("upload-error");
}

function renderCountries(countries, preferredCode) {
  state.countries = countries;
  const select = $("country-select");
  const codes = Object.keys(countries).sort();
  select.replaceChildren();
  codes.forEach((code) => {
    const option = document.createElement("option");
    option.value = code;
    option.textContent = `${code} · ${countries[code].length} digits`;
    select.append(option);
  });
  select.value = codes.includes(preferredCode) ? preferredCode : codes.includes("IN") ? "IN" : codes[0] || "";
  $("country-state").textContent = codes.length ? `${codes.length} country rules available.` : "No country rules configured yet.";
}

async function loadCountries(preferredCode = "IN") {
  $("country-state").textContent = "Loading country rules…";
  setInlineError("country-error");
  try {
    renderCountries(await requestJson("/api/config/countries"), preferredCode);
  } catch (error) {
    $("country-state").textContent = "Country rules unavailable.";
    setInlineError("country-error", error.message);
  }
}

async function addCountry() {
  const code = $("country-code").value.trim().toUpperCase();
  const length = Number($("country-length").value);
  if (!code || !Number.isInteger(length) || length < 1) {
    setInlineError("country-error", "Enter a country code and a positive phone length.");
    return;
  }
  const button = $("add-country");
  button.disabled = true;
  button.textContent = "Adding…";
  setInlineError("country-error");
  try {
    const countries = await requestJson("/api/config/countries", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, length }),
    });
    renderCountries(countries, code);
    $("country-code").value = "";
    $("country-length").value = "";
  } catch (error) {
    setInlineError("country-error", error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Add country";
  }
}

function csvList(value) {
  return value.split(",").map((item) => item.trim()).filter(Boolean);
}

function buildRulesConfig() {
  const columns = {};
  const addRule = (column, rule) => {
    if (!column) return;
    if (!columns[column]) columns[column] = { rules: [] };
    columns[column].rules.push(rule);
  };
  const phoneColumn = $("phone-column").value.trim();
  const dateColumn = $("date-column").value.trim();
  const timeColumn = $("time-column").value.trim();
  const duplicateColumn = $("duplicate-column").value.trim();
  const paymentColumn = $("payment-column").value.trim();
  addRule(phoneColumn, { type: "required" });
  addRule(phoneColumn, { type: "phone", country_code: $("country-select").value });
  addRule(dateColumn, { type: "required" });
  addRule(dateColumn, { type: "date", date_formats: ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"] });
  addRule(timeColumn, { type: "required" });
  addRule(timeColumn, { type: "time" });
  addRule(duplicateColumn, { type: "required" });
  addRule(duplicateColumn, { type: "duplicate" });
  addRule(paymentColumn, { type: "required" });
  csvList($("required-columns").value).forEach((column) => addRule(column, { type: "required" }));
  csvList($("dtype-columns").value).forEach((definition) => {
    const [column, expectedType] = definition.split(":").map((part) => part.trim());
    if (column && expectedType) {
      addRule(column, { type: "required" });
      addRule(column, { type: "dtype", expected_type: expectedType });
    }
  });
  return { columns };
}

async function submitUpload(event) {
  event.preventDefault();
  if (!state.file) return;
  const button = $("upload-button");
  button.disabled = true;
  button.textContent = "Uploading…";
  setInlineError("upload-error");
  const formData = new FormData();
  formData.append("file", state.file);
  formData.append("rules_config", JSON.stringify(buildRulesConfig()));
  try {
    const payload = await requestJson("/api/upload", { method: "POST", body: formData });
    startProcessing(payload.job_id);
  } catch (error) {
    setInlineError("upload-error", error.message);
  } finally {
    button.disabled = !state.file;
    button.textContent = "Validate CSV";
  }
}

function appendLog(message) {
  const feed = $("log-feed");
  const line = document.createElement("div");
  line.className = `log-line${message.toLowerCase().includes("error") ? " error" : ""}`;
  line.textContent = message;
  feed.append(line);
  feed.scrollTop = feed.scrollHeight;
}

function cleanupMonitoring() {
  if (state.pollId) clearInterval(state.pollId);
  if (state.eventSource) state.eventSource.close();
  state.pollId = null;
  state.eventSource = null;
}

function connectStream(jobId) {
  state.streamDone = false;
  const source = new EventSource(`/api/stream/${encodeURIComponent(jobId)}`);
  state.eventSource = source;
  source.onopen = () => { $("processing-state").textContent = "Live validation log connected."; };
  source.onmessage = (event) => {
    if (state.jobId !== jobId) return;
    appendLog(event.data);
    if (event.data === "__DONE__") {
      state.streamDone = true;
      source.close();
    }
  };
  source.onerror = () => {
    if (state.streamDone || state.jobId !== jobId) {
      source.close();
      return;
    }
    $("processing-state").textContent = "Log connection interrupted; reconnecting…";
  };
}

function updateProgress(progress) {
  const bounded = Math.max(0, Math.min(100, Number(progress) || 0));
  $("progress-bar").style.width = `${bounded}%`;
  $("progress-label").textContent = `${Math.round(bounded)}%`;
}

function showProcessingError(message) {
  cleanupMonitoring();
  $("processing-state").textContent = "Processing stopped.";
  $("processing-error-message").textContent = message || "An unknown validation error occurred.";
  $("processing-error").classList.remove("hidden");
}

async function pollStatus(jobId) {
  try {
    const payload = await requestJson(`/api/status/${encodeURIComponent(jobId)}`);
    if (state.jobId !== jobId) return;
    updateProgress(payload.progress);
    $("processing-copy").textContent = payload.status === "processing" ? "Checking every row against your configured rules." : "Finalizing validation output.";
    if (payload.status === "done") {
      cleanupMonitoring();
      renderResults(payload.stats);
      await loadHistory();
    } else if (payload.status === "error") {
      showProcessingError(payload.stats?.message);
      await loadHistory();
    }
  } catch (error) {
    if (state.jobId === jobId) $("processing-state").textContent = `Status unavailable: ${error.message}`;
  }
}

function startProcessing(jobId) {
  cleanupMonitoring();
  state.jobId = jobId;
  state.stats = null;
  $("processing-error").classList.add("hidden");
  $("processing-copy").textContent = "Connecting to the validator…";
  $("processing-state").textContent = "Waiting for processing updates…";
  $("log-feed").replaceChildren();
  appendLog("Connecting to event stream…");
  updateProgress(0);
  showView("processing-view");
  connectStream(jobId);
  pollStatus(jobId);
  state.pollId = setInterval(() => pollStatus(jobId), 1500);
}

function renderBreakdown(breakdown) {
  const container = $("error-breakdown");
  container.replaceChildren();
  const entries = Object.entries(breakdown || {}).sort((a, b) => b[1] - a[1]);
  if (!entries.length) {
    const empty = document.createElement("p");
    empty.className = "async-state";
    empty.textContent = "No validation errors were found.";
    container.append(empty);
    return;
  }
  const maximum = Math.max(1, ...entries.map(([, count]) => count));
  entries.forEach(([category, count]) => {
    const row = document.createElement("div");
    row.className = "bar-row";
    const label = document.createElement("span");
    label.textContent = category;
    const track = document.createElement("div");
    track.className = "bar-track";
    const fill = document.createElement("div");
    fill.className = "bar-fill";
    fill.style.width = `${count ? (count / maximum) * 100 : 0}%`;
    track.append(fill);
    const value = document.createElement("strong");
    value.textContent = count.toLocaleString();
    row.append(label, track, value);
    container.append(row);
  });
}

function renderResults(stats) {
  state.stats = stats;
  const total = Number(stats?.total_rows) || 0;
  const valid = Number(stats?.valid_rows) || 0;
  const invalid = Number(stats?.invalid_rows) || 0;
  $("total-rows").textContent = total.toLocaleString();
  $("valid-rows").textContent = valid.toLocaleString();
  $("invalid-rows").textContent = invalid.toLocaleString();
  $("valid-percent").textContent = total ? `${((valid / total) * 100).toFixed(1)}% of total` : "0% of total";
  $("invalid-percent").textContent = total ? `${((invalid / total) * 100).toFixed(1)}% of total` : "0% of total";
  $("chunks-generated").textContent = Number(stats?.chunks_generated || 0).toLocaleString();
  $("processing-time").textContent = `${Number(stats?.processing_time_seconds || 0).toFixed(2)}s`;
  renderBreakdown(stats?.error_breakdown);
  ["clean", "error", "chunks"].forEach((type) => { $(`download-${type}`).href = `/api/download/${encodeURIComponent(state.jobId)}/${type}`; });
  $("download-chunks").classList.toggle("hidden", Number(stats?.chunks_generated) === 0);
  $("results-loading").classList.add("hidden");
  $("results-content").classList.remove("hidden");
  setInlineError("results-error");
  showView("results-view");
}

function showResultsError(message) {
  $("results-loading").classList.add("hidden");
  $("results-content").classList.add("hidden");
  setInlineError("results-error", message || "This job ended with an error.");
  showView("results-view");
}

function statusCell(status) {
  const span = document.createElement("span");
  span.className = `status ${status}`;
  span.textContent = status;
  return span;
}

function renderHistory(jobs) {
  const body = $("history-body");
  body.replaceChildren();
  if (!jobs.length) {
    $("history-state").textContent = "No jobs yet. Your completed validations will appear here.";
    $("history-table-wrap").classList.add("hidden");
    return;
  }
  jobs.forEach((job) => {
    const row = document.createElement("tr");
    row.tabIndex = 0;
    const stats = job.stats || {};
    const counts = Number.isFinite(Number(stats.valid_rows)) ? `${Number(stats.valid_rows).toLocaleString()} / ${Number(stats.invalid_rows || 0).toLocaleString()}` : "—";
    const filename = document.createElement("td");
    filename.textContent = job.filename;
    const status = document.createElement("td");
    status.append(statusCell(job.status));
    const totals = document.createElement("td");
    totals.textContent = counts;
    const created = document.createElement("td");
    created.textContent = new Date(job.created_at).toLocaleString();
    row.append(filename, status, totals, created);
    row.addEventListener("click", () => openHistoryJob(job.job_id));
    row.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") openHistoryJob(job.job_id); });
    body.append(row);
  });
  $("history-state").textContent = `${jobs.length} recent job${jobs.length === 1 ? "" : "s"}.`;
  $("history-table-wrap").classList.remove("hidden");
}

async function loadHistory() {
  $("history-state").textContent = "Loading recent jobs…";
  $("history-table-wrap").classList.add("hidden");
  try {
    const payload = await requestJson("/api/history");
    renderHistory(payload.jobs || []);
  } catch (error) {
    $("history-state").textContent = `Could not load history: ${error.message}`;
  }
}

async function openHistoryJob(jobId) {
  cleanupMonitoring();
  state.jobId = jobId;
  $("results-loading").classList.remove("hidden");
  $("results-content").classList.add("hidden");
  setInlineError("results-error");
  showView("results-view");
  try {
    const payload = await requestJson(`/api/status/${encodeURIComponent(jobId)}`);
    if (payload.status === "done") renderResults(payload.stats);
    else if (payload.status === "processing") startProcessing(jobId);
    else showResultsError(payload.stats?.message);
  } catch (error) {
    $("results-loading").classList.add("hidden");
    setInlineError("results-error", error.message);
  }
}

function resetApp() {
  cleanupMonitoring();
  state.file = null;
  state.jobId = null;
  state.stats = null;
  state.streamDone = false;
  $("file-input").value = "";
  $("file-name").textContent = "No file selected";
  $("upload-button").disabled = true;
  $("processing-error").classList.add("hidden");
  $("results-loading").classList.remove("hidden");
  $("results-content").classList.add("hidden");
  setInlineError("upload-error");
  setInlineError("results-error");
  showView("upload-view");
}

function bindEvents() {
  const dropZone = $("drop-zone");
  $("file-input").addEventListener("change", (event) => chooseFile(event.target.files[0]));
  dropZone.addEventListener("click", (event) => { if (event.target.tagName !== "LABEL") $("file-input").click(); });
  dropZone.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") $("file-input").click(); });
  ["dragenter", "dragover"].forEach((name) => dropZone.addEventListener(name, (event) => { event.preventDefault(); dropZone.classList.add("dragging"); }));
  ["dragleave", "drop"].forEach((name) => dropZone.addEventListener(name, (event) => { event.preventDefault(); dropZone.classList.remove("dragging"); }));
  dropZone.addEventListener("drop", (event) => chooseFile(event.dataTransfer.files[0]));
  $("upload-form").addEventListener("submit", submitUpload);
  $("add-country").addEventListener("click", addCountry);
  $("try-again").addEventListener("click", resetApp);
  $("process-another").addEventListener("click", resetApp);
  $("refresh-history").addEventListener("click", loadHistory);
  $("brand-link").addEventListener("click", (event) => { event.preventDefault(); resetApp(); });
}

bindEvents();
loadCountries();
loadHistory();
