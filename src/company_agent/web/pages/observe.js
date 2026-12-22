// The panel that shows how an answer came about: a map, a timeline and the content of each step.
// Everything is drawn from the list of steps and one moment in time. Live, the moment is now. In a
// replay it is the position of the slider.

import { element, markdown } from "./markdown.js";

const SVG = "http://www.w3.org/2000/svg";
const ROOT = "question";
const REPLAY_SECONDS = 12;
const MANY = 4; // tool calls in a row that are folded into one line
const SHORTEST_WAIT = 2; // seconds that a pause for the person takes on the time axis
const KINDS = { model: "Model call", tool: "Tool call", approval: "Waits for you" };

function shape(name, attributes = {}, ...children) {
  const node = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

const duration = (seconds) => {
  if (seconds < 0.0995) return `${Math.max(1, Math.round(seconds * 1000))} ms`;
  if (seconds < 9.95) return `${seconds.toFixed(1)} s`;
  if (seconds < 99.5) return `${Math.round(seconds)} s`;
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)} min ${whole % 60} s`;
};
const compact = (number) => (number < 10_000 ? number.toLocaleString("en") : `${Math.round(number / 1000)}K`);
const plain = (name) => name.replaceAll("_", " ");

/** The time axis. Pauses in which everybody waits for the person are cut to a short piece. */
class Clock {
  constructor(steps, now) {
    this.start = Math.min(...steps.map((step) => step.start));
    this.last = Math.max(...steps.map((step) => step.end ?? now));
    const spans = (kinds) => steps.filter((step) => kinds.includes(step.kind)).map((step) => [step.start, step.end ?? now]);
    const work = spans(["model", "tool"]);
    const edges = [...new Set([...work, ...spans(["approval"])].flat())].sort((a, b) => a - b);
    const covers = (list, from, to) => list.some(([start, end]) => start <= from && end >= to);
    this.pauses = [];
    for (let n = 0; n + 1 < edges.length; n++) {
      const [from, to] = [edges[n], edges[n + 1]];
      const pause = covers(spans(["approval"]), from, to) && !covers(work, from, to);
      if (pause && to - from > SHORTEST_WAIT) this.pauses.push([from, to]);
    }
    this.waited = this.pauses.reduce((sum, [from, to]) => sum + to - from, 0);
    this.length = Math.max(this.at(this.last), 0.001);
  }

  /** Position on the axis in seconds. */
  at(time) {
    let position = time - this.start;
    for (const [from, to] of this.pauses) {
      if (time <= from) break;
      const inside = Math.min(time, to) - from;
      position -= inside - (inside / (to - from)) * SHORTEST_WAIT;
    }
    return position;
  }

  /** The real time for a position on the axis. */
  time(position) {
    let [low, high] = [this.start, this.last];
    for (let n = 0; n < 40; n++) {
      const middle = (low + high) / 2;
      if (this.at(middle) < position) low = middle;
      else high = middle;
    }
    return high;
  }
}

export class Observer {
  constructor(panel, opener, loadContent) {
    Object.assign(this, { panel, opener, loadContent });
    this.steps = new Map(); // turn number -> steps by id
    this.agents = { single: [], team: [] };
    this.mode = "team";
    this.turn = 0;
    this.moment = null; // null follows the present
    this.closedAgents = new Set();
    this.openGroups = new Set();
    this.build();
    opener.onclick = () => this.open(this.turn);
    // Beside the conversation when there is room. On a small window it would cover it.
    const roomy = matchMedia("(min-width: 1200px)");
    const adapt = () => this.setOpen(roomy.matches && localStorage.getItem("observe") !== "closed", false);
    roomy.onchange = adapt;
    adapt();
  }

  build() {
    this.title = element("h2", {}, "How it works");
    this.about = element("p", { className: "hint" });
    this.map = shape("svg", { class: "map", role: "img" });
    this.numbers = element("dl", { className: "numbers" });
    this.play = element("button", { type: "button", className: "secondary", onclick: () => this.replay() }, "Replay");
    this.slider = element("input", { type: "range", min: 0, max: 1000, value: 1000 });
    this.slider.setAttribute("aria-label", "Moment in time");
    this.slider.oninput = () => { this.stopReplay(); this.moveTo(this.slider.value / 1000); };
    this.time = element("output");
    this.controls = element("div", { className: "controls" }, this.play, this.slider, this.time);
    const legend = element("div", { className: "legend" },
      ...Object.entries(KINDS).map(([kind, label]) => element("span", { className: `of-${kind}` }, label)));
    this.axis = element("div", { className: "axis" });
    this.rows = element("div", { className: "rows" });
    this.timeline = element("div", { className: "timeline" }, legend, this.axis, this.rows);
    this.detail = element("div", { className: "detail", hidden: true });
    this.empty = element("p", { className: "hint empty" }, "Ask something. You will see here who works on it, when, and with what.");
    const close = element("button", { type: "button", className: "secondary", onclick: () => this.setOpen(false) }, "Close");
    this.panel.replaceChildren(
      element("header", {}, element("div", {}, this.title, this.about), close),
      this.map, this.numbers, this.controls, this.empty, this.timeline, this.detail);
  }

  // --- What the page tells the panel ----------------------------------------------------------

  setAgents(agents, mode) {
    this.agents = agents;
    this.showMode(this.steps.size ? this.mode : mode);
  }

  showMode(mode) {
    this.mode = mode;
    this.drawMap();
    this.draw();
  }

  clear() {
    this.stopReplay();
    this.steps.clear();
    this.turn = 0;
    this.moment = null;
    this.closeDetail();
    this.draw();
  }

  begin(mode, turn) {
    this.stopReplay();
    this.turn = turn;
    this.moment = null;
    this.closeDetail();
    this.showMode(mode);
  }

  load(mode, steps) {
    this.clear();
    steps.forEach((step) => this.keep(step));
    this.turn = Math.max(0, ...this.steps.keys());
    this.showMode(mode);
  }

  step(step) {
    this.keep(step);
    this.draw();
  }

  keep(step) {
    if (!this.steps.has(step.turn)) this.steps.set(step.turn, new Map());
    this.steps.get(step.turn).set(step.id, step);
  }

  open(turn) {
    this.setOpen(true);
    if (turn === this.turn) return;
    this.stopReplay();
    this.turn = turn;
    this.moment = null;
    this.closeDetail();
    this.draw();
  }

  setOpen(open, remember = true) {
    this.panel.hidden = !open;
    this.opener.hidden = open;
    document.body.classList.toggle("observing", open);
    if (remember) localStorage.setItem("observe", open ? "open" : "closed");
    this.draw();
  }

  // --- Time -----------------------------------------------------------------------------------

  get current() { return [...(this.steps.get(this.turn)?.values() ?? [])]; }

  get running() { return this.current.some((step) => step.id === ROOT && step.status === "running"); }

  moveTo(share) {
    this.moment = share >= 1 ? null : share;
    this.draw();
  }

  replay() {
    if (this.timer) return this.stopReplay();
    this.closeDetail();
    this.play.textContent = "Stop";
    const from = this.moment ?? 0;
    const began = performance.now();
    const next = () => {
      const share = from + (performance.now() - began) / 1000 / REPLAY_SECONDS;
      this.timer = share < 1 && requestAnimationFrame(next);
      this.moveTo(share);
      if (!this.timer) this.stopReplay();
    };
    this.timer = requestAnimationFrame(next);
  }

  stopReplay() {
    cancelAnimationFrame(this.timer);
    this.timer = null;
    this.play.textContent = "Replay";
  }

  // --- Drawing --------------------------------------------------------------------------------

  draw() {
    if (this.panel.hidden) return;
    const steps = this.current;
    const now = Date.now() / 1000;
    for (const node of [this.numbers, this.controls, this.timeline]) node.hidden = !steps.length;
    this.timeline.hidden ||= !this.detail.hidden;
    this.empty.hidden = steps.length > 0;
    this.about.textContent = steps.length > 0 && this.steps.size > 1 ? `Question ${this.turn} of ${this.steps.size}` : "";
    clearTimeout(this.tick);
    if (!steps.length) return this.light([], 0);
    this.clock = new Clock(steps, now);
    const moment = this.moment === null ? (this.running ? now : this.clock.last) : this.clock.time(this.moment * this.clock.length);
    this.play.disabled = this.slider.disabled = this.running;
    if (this.moment === null) this.slider.value = 1000;
    else this.slider.value = this.moment * 1000;
    this.time.textContent = duration(this.clock.at(moment));
    this.light(steps, moment);
    this.drawNumbers(steps.filter((step) => step.start <= moment), moment);
    this.drawRows(steps, moment);
    // While something runs, its bar grows.
    if (this.running && this.moment === null) this.tick = setTimeout(() => this.draw(), 250);
  }

  drawMap() {
    const agents = this.agents[this.mode];
    if (!agents.length) return;
    const [first, ...members] = agents;
    // Systems stand below the agent that uses them, so that lines do not cross.
    const systems = [...new Set([...members.flatMap((member) => member.systems), ...first.systems])];
    const [width, height] = [440, members.length ? 236 : 176];
    const spread = (count, n) => (width / count) * (n + 0.5);
    this.nodes = new Map();
    this.lines = [];
    this.map.setAttribute("viewBox", `0 0 ${width} ${height}`);
    this.map.setAttribute("aria-label", `Map: ${agents.map((agent) => `${agent.name} uses ${agent.systems.join(", ")}`).join(". ")}`);
    const [lineLayer, nodeLayer] = [shape("g"), shape("g")];
    const node = (key, label, x, y, w, kind) => {
      const count = shape("text", { x, y: y + 27, class: "count" });
      const box = shape("g", { class: `node ${kind}` },
        shape("rect", { x: x - w / 2, y: y - 13, width: w, height: 26, rx: kind === "system" ? 4 : 13 }),
        shape("text", { x, y: y + 4 }, label), count);
      nodeLayer.append(box);
      this.nodes.set(key, { box, count, x, y });
    };
    const line = (from, to, always) => {
      const [a, b] = [this.nodes.get(from), this.nodes.get(to)];
      const [top, bottom] = [a.y + 13, b.y - 13];
      const middle = (top + bottom) / 2;
      const path = shape("path", { d: `M${a.x} ${top}C${a.x} ${middle} ${b.x} ${middle} ${b.x} ${bottom}`, class: "line" });
      lineLayer.append(path);
      this.lines.push({ from, to, path, always });
    };
    node("you", "You", width / 2, 16, 56, "person");
    node("agent:", first.name, width / 2, 72, 104, "agent");
    members.forEach((member, n) => node(`agent:${member.name}`, member.name, spread(members.length, n), 138, 76, "agent"));
    systems.forEach((system, n) => node(`system:${system}`, system, spread(systems.length, n), height - 30, 69, "system"));
    line("you", "agent:", true);
    for (const system of first.systems) line("agent:", `system:${system}`, !members.length);
    for (const member of members) {
      line("agent:", `agent:${member.name}`, true);
      for (const system of member.systems) line(`agent:${member.name}`, `system:${system}`, true);
    }
    this.map.replaceChildren(lineLayer, nodeLayer);
  }

  /** Show on the map what was going on at a moment. */
  light(steps, moment) {
    if (!this.nodes) return;
    const byId = new Map(steps.map((step) => [step.id, step]));
    const agentOf = (id) => (id === ROOT || !byId.has(id) ? "agent:" : `agent:${byId.get(id).name}`);
    const state = new Map(); // node or line -> active, waiting or used
    const strength = { used: 1, waiting: 2, active: 3 };
    const mark = (key, value) => { if (strength[value] > (strength[state.get(key)] ?? 0)) state.set(key, value); };
    const counts = new Map();
    const count = (key) => counts.set(key, (counts.get(key) ?? 0) + 1);
    for (const step of steps) {
      if (step.start > moment) continue;
      // A short tool call stays lit for a moment, otherwise nobody would see it.
      const shown = step.kind === "tool" ? Math.max(step.end ?? moment, step.start + this.clock.length / 40) : step.end;
      const now = shown === null || shown > moment || (step.end === null && step.status !== "interrupted");
      const owner = agentOf(step.parent);
      if (step.kind === "model") {
        mark(owner, now ? "active" : "used");
        count(owner);
      } else if (step.kind === "tool") {
        const system = `system:${step.attributes.system}`;
        mark(system, now ? "active" : "used");
        mark(`${owner}>${system}`, now ? "active" : "used");
        count(system);
      } else if (step.kind === "approval") {
        if (now) { mark(owner, "waiting"); mark("you", "waiting"); }
      } else if (step.id === ROOT) {
        mark("you", "used");
        mark("you>agent:", now ? "active" : "used");
      } else {
        const own = agentOf(step.id);
        mark(own, "used");
        mark(`agent:>${own}`, now ? "active" : "used");
      }
    }
    for (const [key, { box, count: label }] of this.nodes) {
      for (const name of Object.keys(strength)) box.classList.toggle(name, state.get(key) === name);
      const number = counts.get(key);
      label.textContent = number ? `${number} ${number === 1 ? "call" : "calls"}` : "";
    }
    for (const { from, to, path, always } of this.lines) {
      const value = state.get(`${from}>${to}`);
      for (const name of Object.keys(strength)) path.classList.toggle(name, value === name);
      path.classList.toggle("hidden", !always && !value);
    }
  }

  drawNumbers(steps, moment) {
    const sum = (list, value) => list.reduce((total, step) => total + (value(step) ?? 0), 0);
    const models = steps.filter((step) => step.kind === "model");
    const work = sum(steps.filter((step) => step.kind === "model" || step.kind === "tool"), (step) => Math.min(step.end ?? moment, moment) - step.start);
    const finished = models.filter((step) => step.end !== null && step.end <= moment);
    const cost = sum(finished, (step) => step.attributes.usage?.cost_usd);
    const shown = [
      ["Time", duration(this.clock.at(moment))],
      ["Work added up", duration(work)],
      ["Model calls", models.length],
      ["Tool calls", steps.filter((step) => step.kind === "tool").length],
      ["Tokens read", compact(sum(finished, (step) => step.attributes.usage?.input_tokens))],
      ["Tokens written", compact(sum(finished, (step) => step.attributes.usage?.output_tokens))],
    ];
    if (cost) shown.push(["At API prices", `$${cost.toFixed(2)}`]);
    if (this.clock.waited) shown.push(["Waited for you", duration(this.clock.waited)]);
    this.numbers.replaceChildren(...shown.map(([name, value]) => element("div", {}, element("dt", {}, name), element("dd", {}, String(value)))));
  }

  drawRows(steps, moment) {
    const share = (time) => `${Math.min(100, (this.clock.at(time) / this.clock.length) * 100)}%`;
    const unit = [1, 2, 5, 10, 20, 30, 60, 120, 300, 600].find((size) => this.clock.length / size <= 5) ?? 1200;
    const marks = [];
    for (let second = 0; second < this.clock.length; second += unit) {
      const tick = element("span", {}, unit >= 60 ? `${second / 60} min` : `${second} s`);
      tick.style.left = `${(second / this.clock.length) * 100}%`;
      if (second / this.clock.length < 0.93) marks.push(tick);
    }
    this.axis.replaceChildren(element("div", { className: "track" }, ...marks));
    const children = new Map();
    for (const step of steps) children.set(step.parent, [...(children.get(step.parent) ?? []), step]);
    const rows = [];
    const add = (step, depth) => {
      const inner = (children.get(step.id) ?? []).sort((a, b) => a.start - b.start);
      const closed = this.closedAgents.has(step.id);
      const end = step.end ?? (step.status === "waiting" ? this.clock.last : Math.max(moment, step.start));
      const bar = element("i", { className: `bar of-${step.kind} is-${step.status}` });
      bar.style.left = share(step.start);
      bar.style.width = `calc(${share(end)} - ${share(step.start)})`;
      const label = step.kind === "model" ? "Model call" : step.kind === "approval" ? "Waits for you"
        : step.kind === "tool" ? plain(step.name.split("_").slice(1).join("_") || step.name) : step.name;
      const failed = step.status === "failed" || step.status === "interrupted";
      const time = element("span", { className: "time" }, step.end === null ? "…" : duration(end - step.start));
      const open = element("button", { type: "button", className: "row-open", onclick: () => this.showDetail(step) },
        element("span", { className: "name" }, label, failed ? element("em", {}, step.status === "failed" ? " failed" : " interrupted") : ""),
        element("span", { className: "track" }, bar), time);
      open.title = `${step.attributes.system ? `${step.attributes.system}: ` : ""}${label}, ${time.textContent}`;
      const row = element("div", { className: `row of-${step.kind}` });
      row.style.setProperty("--depth", depth);
      row.classList.toggle("later", step.start > moment);
      if (step.kind === "agent" && step.id !== ROOT && inner.length) {
        const toggle = element("button", { type: "button", className: "toggle", onclick: () => {
          this.closedAgents[closed ? "delete" : "add"](step.id);
          this.draw();
        } }, closed ? "▸" : "▾");
        toggle.setAttribute("aria-label", `${closed ? "Show" : "Hide"} the steps of ${step.name}`);
        toggle.setAttribute("aria-expanded", String(!closed));
        row.append(toggle);
      }
      row.append(open);
      rows.push(row);
      if (!closed) addAll(inner, depth + 1);
    };
    const addAll = (list, depth) => {
      for (let n = 0; n < list.length;) {
        let end = n;
        while (list[end]?.kind === "tool") end++;
        if (end - n >= MANY) addGroup(list.slice(n, end), depth);
        else list.slice(n, Math.max(end, n + 1)).forEach((step) => add(step, depth));
        n = Math.max(end, n + 1);
      }
    };
    const addGroup = (calls, depth) => {
      const key = calls[0].id;
      const opened = this.openGroups.has(key);
      const from = calls[0].start;
      const until = Math.max(...calls.map((step) => step.end ?? Math.max(moment, step.start)));
      const failed = calls.filter((step) => step.status === "failed").length;
      const bar = element("i", { className: `bar of-tool ${failed ? "is-failed" : ""}` });
      bar.style.left = share(from);
      bar.style.width = `calc(${share(until)} - ${share(from)})`;
      const toggle = element("button", { type: "button", className: "row-open", onclick: () => {
        this.openGroups[opened ? "delete" : "add"](key);
        this.draw();
      } }, element("span", { className: "name" }, `${opened ? "▾" : "▸"} ${calls.length} tool calls`, failed ? element("em", {}, ` ${failed} failed`) : ""),
      element("span", { className: "track" }, bar), element("span", { className: "time" }, duration(until - from)));
      toggle.setAttribute("aria-expanded", String(opened));
      const row = element("div", { className: "row group" }, toggle);
      row.style.setProperty("--depth", depth);
      row.classList.toggle("later", from > moment);
      rows.push(row);
      if (opened) calls.forEach((step) => add(step, depth + 1));
    };
    (children.get("") ?? []).forEach((step) => add(step, 0));
    const focused = [...this.rows.querySelectorAll("button")].indexOf(document.activeElement);
    this.rows.replaceChildren(...rows);
    // The rows are new, so the keyboard focus has to be put back.
    if (focused >= 0) this.rows.querySelectorAll("button")[focused]?.focus({ preventScroll: true });
    this.rows.style.setProperty("--now", this.clock.at(moment) / this.clock.length);
    this.rows.classList.toggle("replaying", this.moment !== null);
  }

  // --- One step -------------------------------------------------------------------------------

  closeDetail() {
    this.detail.hidden = true;
    this.opened = null;
  }

  async showDetail(step) {
    this.stopReplay();
    this.opened = step.id;
    const back = element("button", { type: "button", className: "secondary", onclick: () => { this.closeDetail(); this.draw(); } }, "Back to the timeline");
    const owner = this.steps.get(step.turn).get(step.parent);
    const kind = { agent: "Agent", ...KINDS }[step.kind];
    const { usage, decision, system, effort, ran } = step.attributes;
    const facts = [
      ["Agent", owner?.name],
      ["System", system],
      ["Time", step.end === null ? "still running" : duration(step.end - step.start)],
      ["Result", { ok: "completed", failed: "not completed", running: "running", waiting: "waits for you", interrupted: "interrupted" }[step.status]],
      ["Permission", decision && { automatic: ran ? "not needed" : "not available to this agent", approved: "approved by you", rejected: "rejected by you" }[decision]],
      ["Effort", effort],
      ["Tokens", usage && `${usage.input_tokens.toLocaleString("en")} read, ${usage.output_tokens.toLocaleString("en")} written`],
      ["At API prices", usage?.cost_usd ? `$${usage.cost_usd.toFixed(3)}` : null],
    ].filter(([, value]) => value);
    const body = element("div", {}, element("p", { className: "hint" }, "Loading"));
    this.detail.replaceChildren(back, element("h3", {}, step.kind === "model" ? step.name : `${kind}: ${plain(step.name)}`),
      element("dl", {}, ...facts.flatMap(([name, value]) => [element("dt", {}, name), element("dd", {}, value)])), body);
    this.detail.hidden = false;
    this.draw();
    back.focus();
    try {
      const content = await this.loadContent(step.turn, step.id);
      if (this.opened === step.id) body.replaceChildren(...this.content(step, content));
    } catch (error) {
      body.replaceChildren(element("p", { className: "error" }, error.message));
    }
  }

  content(step, { sent, received, kept }) {
    if (!sent && !received) return [element("p", { className: "hint" }, kept ? "Nothing was recorded for this step." : "The recording of contents is turned off.")];
    const title = (text) => element("h4", {}, text);
    if (step.kind === "model") {
      const messages = sent?.messages ?? [];
      return [
        title(`Sent: ${messages.length} messages`),
        element("p", { className: "hint" }, "This is all the model knew at this point."),
        ...messages.map((message, n) => this.message(message, n === messages.length - 1)),
        fold(`Tools it could use: ${sent?.tools.length ?? 0}`, element("ul", {}, ...(sent?.tools ?? []).map((name) => element("li", {}, plain(name))))),
        title("Received"),
        received?.error ? element("p", { className: "error" }, received.error) : received ? this.message(received, true) : element("p", { className: "hint" }, "Not yet."),
      ];
    }
    if (step.kind === "tool") {
      return [title("Arguments"), code(sent?.arguments), title("Result"), received ? code(received.result) : element("p", { className: "hint" }, "Not yet.")];
    }
    if (step.kind === "approval") {
      return [element("p", {}, sent?.reason ?? ""), title("What was asked"), code(sent?.arguments),
        ...(received?.reason ? [title("Your reason"), element("p", {}, received.reason)] : [])];
    }
    const text = received?.report ?? received?.answer ?? received?.error;
    return [title(step.id === ROOT ? "Question" : "Task from the coordinator"), element("p", { className: "pre" }, sent?.question ?? sent?.task ?? ""),
      title(step.id === ROOT ? "Answer" : "Report to the coordinator"), text ? element("div", { className: "answer" }, markdown(text)) : element("p", { className: "hint" }, "Not yet.")];
  }

  message({ role, name, text, calls = [] }, open) {
    const label = { instructions: "Instructions", request: "Request", reply: "Reply of the model", result: `Result of ${plain(name ?? "")}` }[role] ?? role;
    const size = calls.length ? `${calls.length} ${calls.length === 1 ? "call" : "calls"}` : `${text.length.toLocaleString("en")} characters`;
    const parts = calls.map((call) => element("div", {}, element("b", {}, `Calls ${plain(call.name)}`), code(call.arguments)));
    const box = fold(label, ...(text ? [code(text)] : []), ...parts);
    box.querySelector("summary").append(element("span", { className: "hint" }, ` ${size}`));
    box.open = open;
    return box;
  }
}

const fold = (label, ...children) => element("details", { className: "message" }, element("summary", {}, label), ...children);

function code(value) {
  let text = typeof value === "string" ? value : JSON.stringify(value ?? {}, null, 2);
  try {
    if (typeof value === "string") text = JSON.stringify(JSON.parse(value), null, 2);
  } catch { /* It is ordinary text. */ }
  return element("pre", {}, text);
}
