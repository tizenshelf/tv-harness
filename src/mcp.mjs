// MCP over stdio: one JSON-RPC 2.0 message per line, each tool a call of what the CLI does.
// Only protocol messages go to stdout; the harness child's output stays in its own pipe.
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { evaluateOnTv, logOfTv, pressOnTv, shotOfTv, startOnTv, stopOnTv } from "./emulators.mjs";
import { listProfiles } from "./profiles.mjs";
import { evaluate, key, marks, perf, shotBytes } from "./remote.mjs";

const cli = fileURLToPath(new URL("../bin/tv-harness.mjs", import.meta.url));
const VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"];
const READY = / on .* at http:\/\/127\.0\.0\.1:\d+$/;
const INSTANCE = {
  type: "string",
  description: 'Harness to drive; default: the app of start_app, else "default".'
};

const TOOLS = [
  {
    name: "start_app",
    description:
      "Start a TV app (a .wgt or an app folder) and wait until it runs: in the fast browser stand-in for a TV, or with tizen on Samsung's own TV system in an emulator (slower to start, and true for that year). A second call stops the first app.",
    properties: {
      app: {
        type: "string",
        description:
          "Path of the .wgt or the app folder. With tizen also the id of an app on that TV, such as AbCdEfGhIj.App: it opens as from Home, without DevTools (no evaluate, no expect)."
      },
      profile: { type: "string", description: "TV profile, default tizen-9 (see list_profiles)." },
      full_speed: { type: "boolean", description: "Run at laptop speed, not the TV's." },
      tizen: {
        type: "string",
        description:
          "Emulator to use instead: 3.0, 4.0, 5.0, 5.5, 6.0, 6.5, 7, 8, 9 or 10. Signs and installs the .wgt there. No profile or full_speed."
      }
    },
    required: ["app"]
  },
  { name: "stop_app", description: "Stop the app that start_app started.", properties: {} },
  {
    name: "screenshot",
    description: "The screen as a PNG image, at half size (960x540).",
    properties: {
      full: {
        type: "boolean",
        description: "1920x1080, four times the cost: for small text and edges."
      }
    },
    readOnly: true,
    instance: true
  },
  {
    name: "press_key",
    description:
      "Press a remote key (ArrowUp, Enter, Back, ...; on an emulator also Home). Enter acts on whatever has focus, so it is refused unless expect is given: a CSS selector that matches only while the right element has focus; if nothing matches, nothing is sent.",
    properties: {
      key: { type: "string" },
      times: { type: "integer", description: "Repeat count, default 1." },
      expect: { type: "string", description: "Selector that must match before Enter is sent." }
    },
    required: ["key"],
    instance: true
  },
  {
    name: "evaluate",
    description:
      "Run JavaScript in the running app and return its value as JSON. It can change the app's state.",
    properties: { expression: { type: "string" } },
    required: ["expression"],
    instance: true
  },
  {
    name: "measure_keys",
    description:
      'Press keys ("ArrowRight*5,ArrowDown") and report each key\'s time to screen, frame pacing and long main-thread tasks.',
    properties: {
      keys: { type: "string" },
      render: { type: "boolean", description: "Also report raster, layers and animations per key." }
    },
    required: ["keys"],
    instance: true
  },
  {
    name: "performance_marks",
    description: "The app's performance marks.",
    readOnly: true,
    instance: true
  },
  {
    name: "tv_log",
    description:
      "The system log of the emulator that runs the app: the app's console, why it did not start, what crashed.",
    properties: {
      only: {
        type: "string",
        description: "Lines that match this pattern, such as ConsoleMessage|AbCdEfGhIj."
      },
      lines: { type: "integer", description: "The last lines, default 60." }
    },
    readOnly: true
  },
  { name: "list_profiles", description: "The TV profiles.", readOnly: true, properties: {} }
].map(({ name, description, properties = {}, required = [], readOnly, instance }) => ({
  name,
  description,
  inputSchema: {
    type: "object",
    properties: instance ? { ...properties, instance: INSTANCE } : properties,
    required,
    additionalProperties: false
  },
  ...(readOnly && { annotations: { readOnlyHint: true } })
}));

const BROWSER_ONLY = ["measure_keys", "performance_marks"];
const TYPES = { string: "a string", integer: "an integer", boolean: "true or false" };

function check(tool, args) {
  const { properties, required } = tool.inputSchema;
  if (typeof args !== "object" || args === null || Array.isArray(args)) {
    throw new Error("arguments must be an object");
  }
  for (const name of Object.keys(args)) {
    if (!properties[name]) throw new Error(`unknown argument "${name}"`);
  }
  for (const name of required) {
    if (args[name] === undefined) throw new Error(`missing argument "${name}"`);
  }
  for (const [name, value] of Object.entries(args)) {
    const type = properties[name].type;
    const ok = type === "integer" ? Number.isInteger(value) : typeof value === type;
    if (!ok) throw new Error(`argument "${name}" must be ${TYPES[type]}`);
  }
  if (args.instance !== undefined && !/^[A-Za-z0-9_-]+$/.test(args.instance)) {
    throw new Error('argument "instance": letters, digits, - and _');
  }
  for (const name of ["times", "lines"]) {
    if (args[name] !== undefined && args[name] < 1) {
      throw new Error(`argument "${name}" must be 1 or more`);
    }
  }
}

const text = (value) => ({ content: [{ type: "text", text: value }] });
const json = (value) => text(JSON.stringify(value ?? null, null, 2));

export function serve(input = process.stdin, output = process.stdout) {
  let app = null; // { child, instance, exited } in the browser, { tv } on an emulator
  const stopApp = async () => {
    if (!app) return undefined;
    const { child, exited, tv } = app;
    app = null;
    if (tv) return stopOnTv(tv);
    child.kill("SIGTERM");
    await exited;
  };

  function startApp({ app: dir, profile = "tizen-9", full_speed: fullSpeed = false }) {
    const instance = `mcp-${process.pid}`;
    const args = ["run", "--headless", "--app", dir, "--profile", profile, "--instance", instance];
    args.push("--port", "0", "--cdp-port", "0", ...(fullSpeed ? ["--full-speed"] : []));
    const child = spawn(process.execPath, [cli, ...args], { stdio: ["ignore", "pipe", "pipe"] });
    const exited = new Promise((resolve) => child.on("exit", resolve));
    app = { child, instance, exited };
    const lines = [];
    return new Promise((resolve, reject) => {
      let rest = "";
      const read = (chunk) => {
        const parts = (rest + chunk).split("\n");
        rest = parts.pop();
        for (const line of parts) {
          lines.push(line);
          if (READY.test(line)) resolve(text(line));
        }
      };
      child.stdout.on("data", read);
      child.stderr.on("data", read);
      exited.then(() => {
        app = null;
        reject(new Error(`The app did not start:\n${lines.join("\n")}`));
      });
    });
  }

  const handlers = {
    start_app: async (args) => {
      await stopApp();
      if (args.tizen === undefined) return startApp(args);
      if (args.profile !== undefined || args.full_speed !== undefined) {
        throw new Error("profile and full_speed are for the browser, not for an emulator");
      }
      app = { tv: await startOnTv(args.app, args.tizen) };
      const how = app.tv.devtools ? "" : ", opened as from Home: screenshot shows if it works";
      return text(`${app.tv.id} on Tizen ${app.tv.version}, in an emulator${how}`);
    },
    stop_app: async () => {
      const was = Boolean(app);
      await stopApp();
      return text(was ? "stopped" : "no app was running");
    },
    screenshot: async ({ full = false, instance }) => ({
      content: [
        {
          type: "image",
          mimeType: "image/png",
          data: (instance
            ? await shotBytes(instance, full ? 1 : 0.5)
            : await shotOfTv(app.tv, full ? 1920 : 960)
          ).toString("base64")
        }
      ]
    }),
    press_key: async ({ key: name, times = 1, expect, instance }) => {
      if (instance) await key(name, times, instance, expect);
      else await pressOnTv(app.tv, name, times, expect);
      return text(`pressed ${name} x${times}`);
    },
    evaluate: async ({ expression, instance }) =>
      json(
        instance ? await evaluate(expression, instance) : await evaluateOnTv(app.tv, expression)
      ),
    measure_keys: async ({ keys, render, instance }) =>
      json(await perf(keys, { render: Boolean(render) }, instance)),
    performance_marks: async ({ instance }) => json(await marks(instance)),
    tv_log: async ({ only, lines = 60 }) => {
      if (!app?.tv) throw new Error("tv_log needs an app on an emulator: start_app with tizen");
      return text((await logOfTv(app.tv, only, lines)) || "no such lines");
    },
    list_profiles: async () => text(listProfiles().join("\n"))
  };

  async function call({ name, arguments: args = {} }) {
    const tool = TOOLS.find((candidate) => candidate.name === name);
    if (!tool) return { error: { code: -32602, message: `Unknown tool "${name}"` } };
    try {
      check(tool, args);
      // No instance: the app is on an emulator.
      const instance = args.instance ?? (app?.tv ? undefined : (app?.instance ?? "default"));
      if (!instance && BROWSER_ONLY.includes(name)) {
        throw new Error(
          `${name} works in the browser only: the speed of an emulator says nothing about a TV`
        );
      }
      return { result: await handlers[name]({ ...args, instance }) };
    } catch (error) {
      return { result: { ...text(error.message), isError: true } };
    }
  }

  async function answer(message) {
    const { method, params } = message;
    if (method === "initialize") {
      const version = VERSIONS.includes(params?.protocolVersion)
        ? params.protocolVersion
        : VERSIONS[0];
      return {
        result: {
          protocolVersion: version,
          capabilities: { tools: {} },
          serverInfo: { name: "tv-harness", version: "0.1.0" }
        }
      };
    }
    if (method === "ping") return { result: {} };
    if (method === "tools/list") return { result: { tools: TOOLS } };
    if (method === "tools/call") return call(params ?? {});
    return { error: { code: -32601, message: `Method not found: ${method}` } };
  }

  const send = (message) => output.write(`${JSON.stringify({ jsonrpc: "2.0", ...message })}\n`);
  // One call after the other: two key presses must not overlap.
  let queue = Promise.resolve();
  const lines = createInterface({ input });
  lines.on("line", (line) => {
    if (!line.trim()) return;
    queue = queue.then(async () => {
      let message;
      try {
        message = JSON.parse(line);
      } catch {
        return send({ id: null, error: { code: -32700, message: "Parse error" } });
      }
      if (message === null || typeof message !== "object" || typeof message.method !== "string") {
        return send({
          id: message?.id ?? null,
          error: { code: -32600, message: "Invalid request" }
        });
      }
      // A notification has no id and gets no answer.
      if (message.id === undefined) return;
      send({ id: message.id, ...(await answer(message)) });
    });
  });
  return new Promise((resolve) => {
    lines.on("close", () => queue.then(stopApp).then(resolve));
    /* c8 ignore next -- the server killed without closing its input */
    process.once("exit", () => app?.child.kill("SIGTERM"));
  });
}
