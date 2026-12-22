import { element, markdown } from "./markdown.js";
import { Observer } from "./observe.js";

const $ = (id) => document.getElementById(id);

const EXAMPLES = [
  "Which of our projects is most at risk right now, and why?",
  "Кој е отсутен следната недела и какви итни задачи има?",
  "Write a status report for Helios in Word, for the client meeting.",
  "Make an Excel file with last month's hours per project.",
  "Log 6 hours for me on Helios for yesterday, for code review.",
  "What does Marko Nikolov earn?",
  "Is there any recent news about our client Nordlys Grid?",
];

const LONG_STEP_LIST = 5;

const observer = new Observer($("observe"), $("observe-open"),
  async (turn, id) => (await api(`/api/threads/${threadId}/trace/${turn}?id=${encodeURIComponent(id)}`)).json());

let threadId = null;
let busy = false;
let waiting = false;
let chosenMode = "team"; // for the next new conversation
let modeKnown = false;

async function api(path, body) {
  const options = body && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.error ?? `The server answered with ${response.status}.`);
  }
  return response;
}

async function* events(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const line of lines) if (line) yield JSON.parse(line);
  }
}

// --- One turn on the page -------------------------------------------------------------------

const readable = (tool) => tool.split("_").slice(1).join(" ") || tool;

function argumentList(values) {
  const list = element("dl");
  for (const [name, value] of Object.entries(values)) {
    if (value === "" || value === null) continue;
    const text = typeof value === "object" ? JSON.stringify(value, null, 1) : String(value);
    list.append(element("dt", {}, name.replaceAll("_", " ")), element("dd", {}, text));
  }
  return list;
}

class Turn {
  constructor(question) {
    this.number = document.querySelectorAll("#conversation .turn").length + 1;
    this.steps = element("ul", { className: "steps" });
    this.stepCount = element("summary");
    this.stepBox = element("details", { className: "step-box", open: true, hidden: true }, this.stepCount, this.steps);
    this.extras = element("div");
    this.answer = element("div", { className: "answer" });
    this.sources = element("div", { className: "sources" });
    this.usage = element("div", { className: "usage" });
    this.working = element("div", { className: "working", hidden: true }, "Working");
    this.byId = new Map();
    this.text = "";
    this.node = element("section", { className: "turn" },
      element("div", { className: "question" }, question),
      this.stepBox, this.answer, this.extras, this.sources, this.usage, this.working);
    $("conversation").append(this.node);
  }

  step(data) {
    let item = this.byId.get(data.id);
    if (!item) {
      item = element("li");
      this.byId.set(data.id, item);
      // The calls of a specialist are listed inside its task.
      const task = this.byId.get(data.task_id);
      if (task) task.querySelector("ul").append(item);
      else this.steps.append(item);
      this.stepBox.hidden = false;
      this.stepCount.textContent = this.byId.size === 1 ? "1 step" : `${this.byId.size} steps`;
    }
    const finished = "ok" in data;
    item.className = finished ? (data.ok ? "ok" : "failed") : "";
    if (data.specialist) return this.task(item, data, finished);
    const state = finished ? (data.ok ? "✓" : "not completed") : "…";
    item.replaceChildren(element("details", {},
      element("summary", {}, element("b", {}, data.system || "Unknown"), ` ${readable(data.tool ?? "")}`,
        element("span", { className: "state" }, state)),
      argumentList(data.arguments ?? {})));
    if (data.error) item.append(element("p", {}, data.error));
    if (data.document) this.document(data.document);
  }

  task(item, data, finished) {
    item.classList.add("task");
    const inner = item.querySelector("ul") ?? element("ul", { className: "steps" });
    const report = element("details", { hidden: !data.report }, element("summary", {}, "Report"),
      element("div", { className: "report" }, markdown(data.report ?? "")));
    const state = finished ? (data.ok ? "✓" : "no report") : "working…";
    item.replaceChildren(
      element("div", { className: "who" }, element("b", {}, `${data.system} specialist`),
        element("span", { className: "state" }, state)),
      element("p", { className: "assignment" }, data.arguments?.task ?? ""), inner, report);
    if (data.error) item.append(element("p", {}, data.error));
    (data.steps ?? []).forEach((step) => this.step(step));
  }

  document({ id, filename }) {
    this.extras.append(element("a", { className: "document", href: `/api/documents/${id}`, download: filename },
      element("b", {}, filename), element("span", {}, "Download")));
  }

  write(text) {
    this.text += text;
    this.answer.replaceChildren(markdown(this.text));
  }

  finish({ text, sources, usage }) {
    this.text = text;
    this.answer.replaceChildren(markdown(text));
    // A long list would push the answer out of view.
    this.stepBox.open = this.byId.size <= LONG_STEP_LIST;
    this.sources.textContent = sources.length ? `Sources: ${sources.join(", ")}` : "";
    const count = (number) => number.toLocaleString("en");
    this.usage.textContent = usage.model_calls
      ? `${usage.model_calls} model calls, ${count(usage.input_tokens)} tokens read, ${count(usage.output_tokens)} written` : "";
    this.usage.append(" ", element("button", { type: "button", className: "link", onclick: () => observer.open(this.number) },
      "Observe this answer"));
  }

  fail(message) {
    this.extras.append(element("p", { className: "error" }, message));
  }

  // Each action has its own buttons. The turn goes on when every action has a decision.
  approve(actions) {
    const decisions = {};
    for (const action of actions) {
      const state = this.byId.get(action.task_id)?.querySelector(".state");
      if (state) state.textContent = "waits for your decision";
      const reason = element("input", { placeholder: "Reason, if you reject (optional)", maxLength: 500 });
      reason.setAttribute("aria-label", "Reason for rejecting");
      const yes = element("button", { type: "button" }, "Approve");
      const no = element("button", { type: "button", className: "secondary" }, "Reject");
      const buttons = element("div", { className: "buttons" }, yes, no, reason);
      const card = element("div", { className: "approval" },
        element("h2", {}, `${action.system}: ${readable(action.tool)}`),
        element("p", { className: "hint", hidden: !action.agent }, `For the ${action.agent} specialist`),
        element("p", { className: "hint" }, action.reason),
        argumentList(action.arguments), buttons);
      const decide = (approved) => {
        decisions[action.id] = { approved, reason: reason.value };
        card.classList.add("decided");
        buttons.replaceChildren(approved ? "Approved" : "Rejected");
        if (Object.keys(decisions).length === actions.length) {
          follow(this, `/api/threads/${threadId}/decisions`, { decisions });
        }
      };
      yes.onclick = () => decide(true);
      no.onclick = () => decide(false);
      this.extras.append(card);
    }
  }
}

// --- Conversation ---------------------------------------------------------------------------

function update() {
  $("send").disabled = busy || waiting;
  $("person").disabled = busy;
  // A conversation keeps the mode it began with.
  $("mode").disabled = busy || threadId !== null;
  $("text").placeholder = waiting ? "Decide on the action above first" : "Ask about people, projects, hours or files";
}

function scrollDown() {
  $("conversation").scrollTop = $("conversation").scrollHeight;
}

async function follow(turn, path, body) {
  busy = true;
  waiting = false;
  turn.working.hidden = false;
  update();
  scrollDown();
  let finished = false;
  try {
    for await (const event of events(await api(path, body))) {
      if (event.type === "thread") {
        threadId = event.id;
        loadThreads();
      } else if (event.type === "step") {
        observer.step(event.step);
      } else if (event.type === "text") {
        turn.write(event.text);
      } else if (event.type === "tool_start" || event.type === "tool_end") {
        // Text before a tool call was only a remark on the way to the answer.
        turn.text = "";
        turn.answer.replaceChildren();
        turn.step(event);
      } else if (event.type === "approval") {
        waiting = finished = true;
        turn.approve(event.actions);
      } else if (event.type === "answer") {
        finished = true;
        turn.finish(event);
      } else if (event.type === "error") {
        finished = true;
        turn.fail(event.message);
      }
      scrollDown();
    }
    if (!finished) turn.fail("The connection ended early. Open the conversation again to see the result.");
  } catch (error) {
    turn.fail(error.message);
  }
  busy = false;
  turn.working.hidden = true;
  update();
  scrollDown();
}

function ask(text) {
  if (busy || waiting || !text.trim()) return;
  if (!threadId) $("conversation").replaceChildren();
  $("text").value = "";
  resize();
  const turn = new Turn(text);
  observer.begin($("mode").value, turn.number);
  follow(turn, "/api/ask", { text, thread_id: threadId, mode: $("mode").value });
}

function startPage() {
  threadId = null;
  observer.clear();
  $("mode").value = chosenMode;
  waiting = false;
  const items = EXAMPLES.map((text) =>
    element("li", {}, element("button", { type: "button", onclick: () => ask(text) }, text)));
  $("conversation").replaceChildren(element("div", { className: "start" },
    element("h1", {}, "Ask once, across all company systems"),
    element("p", {}, "The assistant sees only what you may see, and asks before it changes anything."),
    element("ul", {}, ...items)));
  loadThreads();
  update();
}

async function openThread(id) {
  if (busy) return;
  const { mode, turns, waiting: actions, running } = await (await api(`/api/threads/${id}`)).json();
  threadId = id;
  $("mode").value = mode;
  $("conversation").replaceChildren();
  let turn;
  for (const data of turns) {
    turn = new Turn(data.question);
    data.steps.forEach((step) => turn.step(step));
    turn.finish(data);
  }
  observer.load(mode, (await (await api(`/api/threads/${id}/trace`)).json()).steps);
  waiting = actions.length > 0;
  if (waiting) turn.approve(actions);
  if (running && turn) turn.fail("The assistant is still working on this. Open the conversation again in a moment.");
  loadThreads();
  update();
  scrollDown();
}

async function loadThreads() {
  const { threads } = await (await api("/api/threads")).json();
  $("threads").replaceChildren(...threads.map(({ id, title }) => {
    const button = element("button", { type: "button", title, onclick: () => openThread(id) }, title);
    if (id === threadId) button.setAttribute("aria-current", "true");
    return button;
  }));
}

// --- Person and status ----------------------------------------------------------------------

async function loadStatus() {
  const { model, mode, systems, agents, data_age_days: age } = await (await api("/api/status")).json();
  $("model").textContent = `Model: ${model}`;
  observer.setAgents(agents, chosenMode);
  if (!modeKnown) $("mode").value = chosenMode = mode;
  modeKnown = true;
  $("systems").replaceChildren(...systems.map(({ label, available }) =>
    element("li", { className: available ? "" : "down", title: available ? "Available" : "Not available" }, label)));
  $("notice").hidden = age < 3;
  $("notice").textContent = `The demo data is ${age} days old, so questions about this week can come out empty. Run "company-agent reset" to renew it.`;
}

async function choosePerson(person) {
  await api("/api/person", { email: person.email });
  $("about").textContent = `${person.title}. ${person.about}`;
  startPage();
  await loadStatus();
}

function resize() {
  $("text").style.height = "auto";
  $("text").style.height = `${$("text").scrollHeight + 2}px`;
}

const { company, people, current } = await (await api("/api/people")).json();
$("company").textContent = company;
$("person").append(...people.map(({ email, name }) => element("option", { value: email }, name)));
$("person").value = current ?? people[0].email;
const selected = () => people.find(({ email }) => email === $("person").value);
$("person").onchange = () => choosePerson(selected());
$("mode").onchange = () => { chosenMode = $("mode").value; observer.showMode(chosenMode); };
$("new").onclick = () => { if (!busy) startPage(); };
$("ask").onsubmit = (event) => { event.preventDefault(); ask($("text").value); };
$("text").oninput = resize;
$("text").onkeydown = (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    ask($("text").value);
  }
};
await choosePerson(selected());
