"use strict";

const get = (id) => document.getElementById(id);
const scenarioForm = get("scenario");
const experimentForm = get("experiment-form");
const control = (name) => scenarioForm.elements.namedItem(name);
const policyLabels = {
  standard: "Standard verifier",
  risk_aware: "Risk-aware controller",
  always_check: "Always double-check",
  no_verifier: "No verifier",
  oracle: "Perfect primary verifier",
};
const faultLabels = {
  false_acceptance: "False acceptance",
  false_rejection: "False rejection",
  agent_error: "Agent execution error",
};
const statuses = {
  correct: ["Correct", "✓"], recovered: ["Recovered", "↻"],
  corrupted: ["Corrupted", "!"], propagated: ["Propagated", "×"],
  halted: ["Halted", "■"], blocked: ["Blocked", "—"],
};

let orderSteps = [];
let airlineSteps = [];
let airlineRows = [];
let currentRun;
let currentExperiment;

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

async function request(path, body) {
  const options = body ? {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  } : {};
  const response = await fetch(path, options);
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    const reason = Array.isArray(problem.detail)
      ? problem.detail.map((error) => error.msg).join(" ")
      : problem.detail;
    throw new Error(reason || "Request failed (HTTP " + response.status + ").");
  }
  return response.json();
}

function errorMessage(id, message) {
  get(id).textContent = message;
  get(id).hidden = !message;
}

function updateControls() {
  const workflow = control("workflow").value;
  const order = workflow === "order";
  const airline = workflow === "airline";
  get("airline-case").hidden = get("airline-tip").hidden = !airline;
  get("length-field").hidden = control("length").disabled = order || airline;
  get("order-field").hidden = !order;
  const length = Number(control("length").value);
  control("fault_step").max = airline ? 7 : order ? 12 : Math.max(2, Math.min(30, length || 12));
  get("manual-fields").hidden = control("mode").value !== "manual";
  const position = Number(control("fault_step").value);
  get("fault-number").textContent = position;
  const steps = airline ? airlineSteps : orderSteps;
  get("fault-name").textContent = order || airline ? (steps[position - 1]?.name || "Step " + position) : "";
}

function scenario(mode = control("mode").value) {
  const workflow = control("workflow").value;
  const data = {
    workflow,
    length: workflow === "linear" ? Number(control("length").value) : Number(control("fault_step").max),
    order_template: Number(control("order_template").value),
    mode,
    fault: control("fault").value,
    fault_step: Number(control("fault_step").value),
    seed: Number(control("seed").value),
    check_budget: Number(control("check_budget").value),
    max_retries: Number(control("max_retries").value),
  };
  for (const field of ["agent_error_rate", "false_acceptance_rate", "false_rejection_rate",
    "revision_regression_rate", "check_error_rate", "risk_threshold"]) {
    data[field] = Number(control(field).value) / 100;
  }
  return data;
}

function showStep(step, entries) {
  get("inspect").hidden = false;
  get("inspect-title").textContent = step.name === "Step " + step.index
    ? step.name : "Step " + step.index + " · " + step.name;
  get("step-status").textContent = statuses[step.status][0];
  get("step-status").className = "outcome " + step.status;
  const parentNames = (keys) => keys.map((key) => entries.find((entry) => entry.key === key)?.name ?? key).join(", ");
  get("step-links").textContent = [
    step.parents.length ? "Inputs from " + parentNames(step.parents) : "No upstream steps",
    step.descendants + " downstream step" + (step.descendants === 1 ? "" : "s"),
    step.blocked_by.length ? "Blocked by " + parentNames(step.blocked_by) : "",
  ].filter(Boolean).join(" · ");
  get("step-output").textContent = step.output ? JSON.stringify(step.output, null, 2) : "No output committed";
  get("step-truth").textContent = JSON.stringify(step.ground_truth, null, 2);
  const attempts = step.attempts.map((attempt) => {
    const details = element("details", undefined, "attempt");
    const caption = "Attempt " + attempt.attempt + " · " + attempt.decision
      + " · " + (attempt.correct_given_inputs ? "valid on its inputs" : "invalid on its inputs");
    const verdicts = [
      "Primary: " + (attempt.primary_verdict || "skipped"),
      "Confidence: " + (attempt.confidence === null ? "—" : Math.round(attempt.confidence * 100) + "%"),
      "Risk: " + (attempt.risk === null ? "—" : Math.round(attempt.risk * 100) + "%"),
      "Independent check: " + (attempt.independent_verdict || "skipped"),
    ].join(" · ");
    details.append(element("summary", caption), element("p", verdicts, "hint"),
      element("pre", JSON.stringify(attempt.proposal, null, 2)));
    return details;
  });
  get("attempts").replaceChildren(...attempts);
  for (const button of get("trajectory").children) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.index) === step.index));
  }
}

function airlineValue(output) {
  if (!output) return "No output";
  if ("passengers" in output) return output.reservation + " · " + output.passengers + " pax";
  if ("extra_usd" in output) return "$" + output.extra_usd + " each";
  if ("quote_usd" in output) return "$" + output.quote_usd.toLocaleString("en-US");
  const parts = [];
  if ("upgrade_all" in output) parts.push(output.upgrade_all ? "Upgrade both" : "Keep cabin");
  if ("free_bags" in output) parts.push(output.free_bags + (output.free_bags === 1 ? " free bag" : " free bags"));
  return parts.join(" · ");
}

function renderAirline(trajectory) {
  const final = trajectory.at(-1);
  const matches = final.output && Object.entries(final.ground_truth).every(([key, value]) => final.output[key] === value);
  get("airline-outcome").textContent = !final.output ? "No final decision was recorded."
    : !matches ? "The final decision differs from the reference."
    : trajectory.some(step => step.status === "corrupted" || step.status === "propagated")
      ? "The final decision is correct. The run failed because an intermediate output was wrong."
      : "The final decision matches the reference.";
  airlineRows = [["Step", "Action", "Input steps", "Expected", "Actual", "Status"]];
  get("airline-rows").replaceChildren(...trajectory.map((step) => {
    const inputs = step.parents.map(key => trajectory.find(item => item.key === key).index).join(" + ");
    const values = [airlineValue(step.ground_truth), airlineValue(step.output), statuses[step.status][0]];
    airlineRows.push([step.index, step.name, inputs, ...values]);
    const row = element("tr", undefined, step.status);
    for (const value of [step.index + ". " + step.name, ...values]) row.append(element("td", value));
    return row;
  }));
}

get("save-airline").addEventListener("click", () => {
  const csv = airlineRows.map(row => row.map(value => '"' + String(value).replaceAll('"', '""') + '"').join(",")).join("\r\n");
  download("vera-airline-12.csv", "\uFEFF" + csv, "text/csv;charset=utf-8");
});

function renderRun(result, settings) {
  currentRun = { scenario: settings, ...result };
  const { trajectory, metrics } = result;
  const mode = settings.mode === "manual" ? faultLabels[settings.fault] + " at step " + settings.fault_step
    : settings.mode === "random" ? "Random faults" : "No injected faults";
  get("airline-results").hidden = settings.workflow !== "airline";
  if (settings.workflow === "airline") renderAirline(trajectory);
  const labels = {airline: "Airline · τ²-Bench #12", order: "E-commerce order", linear: "Linear cascade"};
  get("trace-caption").textContent = labels[settings.workflow]
    + " · " + mode + " · " + policyLabels[settings.policy];
  get("outcome").textContent = result.success ? "Succeeded" : "Failed";
  get("outcome").className = "outcome " + (result.success ? "correct" : "corrupted");
  get("corrupted").textContent = metrics.corrupted_steps + "/" + trajectory.length;
  get("checks").textContent = metrics.recovery_checks;
  get("completion").textContent = metrics.task_completion_pct + "%";
  get("trajectory").replaceChildren(...trajectory.map((step) => {
    const [status, icon] = statuses[step.status];
    const tile = element("button", undefined, "step " + step.status);
    tile.type = "button";
    tile.dataset.index = step.index;
    tile.setAttribute("aria-label", step.name + ", " + status);
    tile.setAttribute("aria-pressed", "false");
    tile.title = status;
    tile.append(element("span", String(step.index).padStart(2, "0") + "  " + icon, "number"),
      element("span", step.name, "name"));
    tile.addEventListener("click", () => showStep(step, trajectory));
    return tile;
  }));
  get("execution-log").replaceChildren(...result.log.map((entry) => (
    element("li", "[" + entry.level.toUpperCase() + "] " + entry.message, entry.level)
  )));
  const selected = settings.mode === "manual" ? trajectory[settings.fault_step - 1]
    : trajectory.find((entry) => entry.status !== "correct") || trajectory[0];
  showStep(selected, trajectory);
  get("replay").disabled = false;
  get("save-run").disabled = false;
}

function replay() {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  for (const [index, tile] of Array.from(get("trajectory").children).entries()) {
    tile.getAnimations().forEach((animation) => animation.cancel());
    tile.animate([{ opacity: .18 }, { opacity: 1 }], {
      duration: 240, delay: index * 71, fill: "backwards",
    });
  }
}

function download(filename, content, mime) {
  const url = URL.createObjectURL(new Blob([content], { type: mime }));
  const link = element("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function bar(label, value, scale = 100, suffix = "%") {
  const row = element("div", undefined, "bar-row");
  const track = element("span", undefined, "bar-track");
  const fill = element("span", undefined, "bar-fill");
  fill.style.width = (100 * value / scale) + "%";
  track.append(fill);
  if (label) row.append(element("span", label));
  row.append(track, element("span", value + suffix, "bar-value"));
  return row;
}

function renderExperiment(data, sweep) {
  currentExperiment = data;
  get("comparison").hidden = false;
  get("save-experiment").disabled = false;
  const mode = data.scenario.mode === "manual" ? faultLabels[data.scenario.fault]
    : data.scenario.mode === "random" ? "random faults" : "no injected faults";
  get("experiment-state").textContent = data.trials + " trials per policy · " + mode + " · seed " + data.scenario.seed;
  get("success-chart").replaceChildren(...data.results.map((row) => bar(policyLabels[row.policy], row.success_pct)));
  get("experiment-rows").replaceChildren(...data.results.map((row) => {
    const tr = element("tr");
    const policy = element("th", policyLabels[row.policy]);
    policy.scope = "row";
    tr.append(policy);
    for (const value of [row.success_pct + "%", row.vid_pp, row.avg_corrupted, row.avg_affected,
      row.avg_checks, row.avg_retries, row.verifier_accuracy_pct === null ? "—" : row.verifier_accuracy_pct + "%"]) {
      tr.append(element("td", value));
    }
    return tr;
  }));
  get("position-copy").textContent = faultLabels[sweep.fault]
    + " at one step per run. Bars show affected steps.";
  const heading = element("div", undefined, "position");
  heading.append(element("span", "Step"), element("span", "Standard"), element("span", "Risk-aware"));
  get("position-chart").replaceChildren(heading, ...sweep.positions.map((item) => {
    const row = element("div", undefined, "position");
    row.append(element("span", item.step), bar("", item.standard, sweep.positions.length, ""),
      bar("", item.risk_aware, sweep.positions.length, ""));
    return row;
  }));
}

function renderTheory() {
  const rate = Number(get("fatal-rate").value);
  get("fatal-value").textContent = rate + "%";
  get("theory-chart").replaceChildren(...[5, 12, 30].map((length) => {
    const reliability = Math.round(1000 * (1 - rate / 100) ** length) / 10;
    return bar(length + "-step workflow", reliability);
  }));
}

const tabs = [get("live-tab"), get("experiments-tab")];
function selectTab(tab) {
  for (const candidate of tabs) {
    const active = candidate === tab;
    candidate.setAttribute("aria-selected", String(active));
    candidate.tabIndex = active ? 0 : -1;
    get(candidate.getAttribute("aria-controls")).hidden = !active;
  }
}
for (const tab of tabs) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? tabs[0] : event.key === "End" ? tabs[1] : tabs.find((item) => item !== tab);
    selectTab(next);
    next.focus();
  });
}

scenarioForm.addEventListener("input", updateControls);
scenarioForm.addEventListener("invalid", (event) => {
  const settings = event.target.closest("details");
  if (settings) settings.open = true;
}, true);
scenarioForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = { ...scenario(), policy: control("policy").value };
  get("run").disabled = true;
  errorMessage("run-error", "");
  try {
    renderRun(await request("/api/simulate", data), data);
    replay();
  } catch (error) {
    errorMessage("run-error", error.message);
  } finally {
    get("run").disabled = false;
  }
});

experimentForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!scenarioForm.checkValidity()) {
    errorMessage("experiment-error", "Review the workflow length and advanced settings in Simulator.");
    return;
  }
  const data = scenario(experimentForm.elements.namedItem("mode").value);
  const trials = Number(experimentForm.elements.namedItem("trials").value);
  get("run-experiment").disabled = true;
  get("save-experiment").disabled = true;
  get("comparison").hidden = true;
  get("position-chart").replaceChildren();
  get("position-copy").textContent = "Running position sweep…";
  get("experiment-state").textContent = "Running " + trials + " trials per policy…";
  errorMessage("experiment-error", "");
  try {
    const [results, sweep] = await Promise.all([
      request("/api/experiments", { ...data, trials }),
      request("/api/position-sweep", data),
    ]);
    renderExperiment(results, sweep);
  } catch (error) {
    errorMessage("experiment-error", error.message);
    get("experiment-state").textContent = "";
    get("position-copy").textContent = "Run an experiment to generate the position sweep.";
  } finally {
    get("run-experiment").disabled = false;
  }
});

get("replay").addEventListener("click", replay);
get("save-run").addEventListener("click", () => download("vera-run.json", JSON.stringify(currentRun, null, 2), "application/json"));
get("save-experiment").addEventListener("click", () => {
  const rows = currentExperiment.results.map((result) => ({
    trials: currentExperiment.trials, ...currentExperiment.scenario, ...result,
  }));
  const headers = Object.keys(rows[0]);
  const csv = [headers.join(","), ...rows.map((row) => headers.map((key) => row[key] ?? "").join(","))].join("\r\n");
  download("vera-experiments.csv", csv, "text/csv;charset=utf-8");
});
get("fatal-rate").addEventListener("input", renderTheory);

renderTheory();
updateControls();
request("/api/workflows").then((data) => {
  orderSteps = data.order_steps;
  airlineSteps = data.airline_steps;
  const select = get("order-options");
  select.replaceChildren(...data.order_templates.map((template) => new Option(template.label, template.id)));
  updateControls();
}).catch((error) => errorMessage("run-error", "Could not load workflow templates. " + error.message));
