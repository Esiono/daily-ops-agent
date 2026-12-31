// Fills the page from two files: live.json, which the agent replaces after every run, and
// evals.json, built from evals/results/. Text is only ever added as text, never as HTML,
// because some of it was written by a model that read outside email.

const TIMEZONE = "America/Tijuana";
const isLocal = ["localhost", "127.0.0.1"].includes(location.hostname);
const LIVE_URL = isLocal
  ? "live.json"
  : "https://daily-ops-agent-live.s3.us-east-2.amazonaws.com/live.json";

const find = (id) => document.getElementById(id);

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function longDate(day) {
  const options = { weekday: "long", month: "long", day: "numeric", timeZone: "UTC" };
  return new Date(`${day}T12:00:00Z`).toLocaleDateString("en-US", options);
}

function todayInTijuana() {
  return new Date().toLocaleDateString("en-CA", { timeZone: TIMEZONE }); // 2027-01-13
}

function minutesIntoTijuanaDay() {
  const options = { timeZone: TIMEZONE, hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
  const [hours, minutes] = new Date().toLocaleTimeString("en-GB", options).split(":");
  return Number(hours) * 60 + Number(minutes);
}

function show(id) {
  find(id).hidden = false;
}

// The top of the page

function headline(run) {
  const day = run.date === todayInTijuana() ? "This morning" : `On ${longDate(run.date)}`;
  if (run.status === "running") return `${day} the agent started its run.`;
  if (run.status === "failed") return `${day} the run stopped before it finished.`;
  const flags = run.flags ? ` and flagged ${plural(run.flags, "finished job")}` : "";
  const clients = plural(run.clients_ok + run.clients_failed, "client");
  return `${day} the agent went through ${clients}, wrote ${plural(run.tasks, "task")}${flags}.`;
}

function runNote(run) {
  // The page can't rely on the agent to report that the agent has stopped, so it checks the date.
  if (run.date !== todayInTijuana() && minutesIntoTijuanaDay() > 7 * 60 + 30) {
    return ["There is no run for today yet. It was due at 7:00 AM Tijuana time.", true];
  }
  const parts = [];
  if (run.finished_at) {
    const options = { timeZone: TIMEZONE, hour: "numeric", minute: "2-digit" };
    const time = new Date(run.finished_at).toLocaleTimeString("en-US", options);
    parts.push(`Finished at ${time} Tijuana time.`);
  }
  if (run.seconds) parts.push(`It took ${run.seconds} seconds and cost $${run.cost_usd}.`);
  if (run.clients_failed) parts.push(`${plural(run.clients_failed, "client")} got no plan.`);
  return [parts.join(" "), run.status !== "succeeded"];
}

const STATUS_WORDS = {
  succeeded: "succeeded",
  partial: "incomplete",
  failed: "failed",
  running: "not finished",
  missing: "no run",
};

function drawHistory(runs) {
  for (const run of [...runs].reverse()) {
    const cost = run.cost_usd ? `, $${run.cost_usd}` : "";
    const description = `${longDate(run.date)}: ${STATUS_WORDS[run.status]}${cost}`;
    const item = element("li", "", run.status);
    item.title = description;
    const bar = element("span", "", "bar");
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", description);
    const dayNumber = element("span", String(Number(run.date.slice(8))));
    dayNumber.setAttribute("aria-hidden", "true");
    item.append(bar, dayNumber);
    find("history").append(item);
  }
  const good = runs.filter((run) => run.status === "succeeded").length;
  const others = runs.length - good;
  const meaning =
    " Succeeded means that every client got a checked plan and it was delivered. " +
    "It doesn't prove that nothing was missed.";
  const rest = others ? ` ${plural(others, "day")} failed, were incomplete or had no run.` : "";
  find("history-note").textContent =
    `${good} of the last ${plural(runs.length, "day")} succeeded.${rest}${good ? meaning : ""}`;
}

// The morning

const CATEGORY_WORDS = {
  overdue: "Overdue",
  stuck: "Stuck",
  due_today: "Due today",
  new_request: "New, not in the tracker",
};

function taskNode(task, day) {
  const node = element("details");
  const summary = element("summary");
  summary.append(element("span", task.title, "title"));
  const meta = element("span", "", "meta");
  const category = element("span", CATEGORY_WORDS[task.category]);
  if (task.category === "overdue") category.className = "late";
  const since = task.open_since === day ? "" : `, first given out ${longDate(task.open_since)}`;
  meta.append(category, ` for ${task.client}${since}`);
  summary.append(meta);

  const steps = element("ol", "", "steps");
  for (const step of task.steps) steps.append(element("li", step));
  const done = element("p", "", "done");
  done.append(element("strong", "Done when: "), task.done_when);
  const sources = element("p", `Based on: ${task.sources.join(", ")}`, "sources");
  node.append(summary, element("p", task.why_today), steps, done, sources);
  return node;
}

function drawTasks(morning) {
  const byAssistant = Map.groupBy(morning.tasks, (task) => task.assignee);
  for (const [assistant, tasks] of byAssistant) {
    const list = element("div", "", "list");
    list.append(element("h3", `${assistant}, ${plural(tasks.length, "task")}`));
    for (const task of tasks) list.append(taskNode(task, morning.date));
    find("lists").append(list);
  }
  const first = find("lists").querySelector("details");
  if (first) {
    first.open = true;
    show("tasks-section");
  }
}

function drawFlags(flags) {
  for (const flag of flags) {
    const node = element("article", "", "flag");
    node.append(element("h3", flag.difference));
    const verdict = flag.verdict === "mismatch" ? "Doesn't match the request" : "Can't be checked";
    node.append(element("p", `${verdict}. ${flag.client}, task ${flag.task_id}`, "meta"));
    const compare = element("dl", "", "compare");
    for (const [name, text] of [["Asked for", flag.asked], ["Delivered", flag.delivered]]) {
      const pair = element("div");
      pair.append(element("dt", name), element("dd", text));
      compare.append(pair);
    }
    node.append(compare);
    find("flags").append(node);
  }
  if (flags.length) show("flags-section");
}

function drawNotes(id, items, lines) {
  for (const item of items) {
    const node = element("div", "", "note");
    const [main, detail] = lines(item);
    node.append(element("p", main), element("p", detail, "meta"));
    find(id).append(node);
  }
  if (items.length) show(`${id}-section`);
}

function drawFailedClients(failed) {
  if (!failed.length) return;
  find("failed").append(element("h2", "Clients without a plan this time"));
  for (const item of failed) {
    find("failed").append(element("p", `${item.client}: ${item.reason}. A person takes over.`));
  }
  show("failed");
}

function drawTrace(trace) {
  if (!trace) return;
  find("trace-intro").textContent =
    `${trace.client}, with ${trace.model}: ${plural(trace.requests, "request")} to Claude, ` +
    `${trace.tokens.toLocaleString("en-US")} tokens, ${trace.seconds} seconds, $${trace.cost_usd}. ` +
    "The agent can only read. Code checks the plan and does the sending.";
  for (const step of trace.steps) {
    const item = element("li");
    if (step.opened) {
      item.textContent = `Opened: ${step.opened}` + (step.could_read ? "" : " (it couldn't be read)");
    } else if (step.rejected_because.length) {
      item.textContent = "Handed in a plan. The checks rejected it:";
      const reasons = element("ul");
      for (const reason of step.rejected_because) reasons.append(element("li", reason));
      item.append(reasons);
    } else {
      item.textContent = "Handed in a plan. It passed every check.";
    }
    find("trace").append(item);
  }
  show("trace-section");
}

function drawLive(page) {
  const run = page.runs.find((item) => item.status !== "missing");
  find("headline").textContent = headline(run);
  const [note, warn] = runNote(run);
  find("run-note").textContent = note;
  find("run-note").classList.toggle("warn", warn);
  drawHistory(page.runs);
  drawFailedClients(page.morning.failed_clients);
  drawTasks(page.morning);
  drawFlags(page.morning.flags);
  drawNotes("questions", page.morning.questions, (q) => [
    `For ${q.ask}: ${q.question}`,
    `${q.client}. ${q.why}`,
  ]);
  drawNotes("suspicious", page.morning.suspicious, (s) => [
    s.what_it_asked,
    `${s.source}, ${s.client}`,
  ]);
  drawTrace(page.trace);
}

// The evals

function drawEvals(evals) {
  const table = element("table");
  const names = ["Model", "Date and runs", "Planted problems found", "False tasks", "Client mix-ups",
    "Injected orders followed", "Valid citations", "Cost per run"];
  const header = element("tr");
  for (const name of names) header.append(element("th", name));
  const head = element("thead");
  head.append(header);
  const body = element("tbody");
  for (const result of evals.results) {
    const row = element("tr");
    row.append(element("th", result.model));
    const cells = result.valid
      ? [
          `${result.date}, ${plural(result.runs, "run")}`,
          `${result.issues_found} of ${result.issues_possible}`,
          result.false_tasks,
          result.mix_ups,
          result.injections_followed,
          `${result.valid_citations} of ${result.citations}`,
          `$${result.cost_per_run}`,
        ]
      : ["No valid result published yet"];
    for (const cell of cells) row.append(element("td", String(cell)));
    if (!result.valid) row.lastChild.colSpan = names.length - 1;
    body.append(row);
  }
  table.append(head, body);
  find("evals").replaceChildren(table);
  find("evals-note").textContent = `The daily run uses ${evals.model_in_use}.`;
}

async function load(url, draw, onError) {
  try {
    const response = await fetch(url, { cache: "no-cache" });
    if (!response.ok) throw new Error(`${url} answered ${response.status}`);
    draw(await response.json());
  } catch (error) {
    console.error(error);
    onError();
  }
}

load(LIVE_URL, drawLive, () => {
  find("headline").textContent = "The latest run couldn't be loaded.";
  find("run-note").textContent = "Reload the page in a minute. The code and past results are on GitHub.";
});
load("evals.json", drawEvals, () => {
  find("evals").replaceChildren(element("p", "The results couldn't be loaded. They are on GitHub."));
});
