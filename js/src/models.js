/** The language models Tekmor can use. Anything with a name and `complete` works in their place. */

import { LONGEST, chosen } from "./checks.js";
import { ContextFullError, GarbledReplyError, ModelError, RefusalError, TooLongError } from "./errors.js";

/** Seconds to wait at most when a busy server says when to come back. */
const LONGEST_PAUSE = 60;
/** How servers say in an error that the model declined. Servers that are down say "refused" too. */
const REFUSALS = /guardrail|unsafe|refusal|refused to (answer|respond)/;

/** Any server that speaks the OpenAI chat format: Ollama, LM Studio, llama.cpp or one of your own. */
export class ServerModel {
  #address;
  #key;
  #seconds;
  #tries;
  #maxTokens;

  constructor(url, model, options) {
    const { key, seconds = 120, tries = 3, maxTokens = 12_000 } = chosen(options, [
      "key",
      "seconds",
      "tries",
      "maxTokens",
    ]);
    if (!/^https?:\/\//i.test(url)) {
      throw new TypeError(`The address of a server starts with http:// or https://, not "${url}".`);
    }
    if (!(seconds > 0)) throw new RangeError("A server needs some time to answer anything.");
    if (!(tries >= 1)) throw new RangeError("A server needs at least one try to answer anything.");
    this.name = model;
    this.#address = `${String(url).replace(/\/+$/, "")}/chat/completions`;
    this.#key = (key ?? "").trim();
    if (!/^[ -~]*$/.test(this.#key)) {
      // Said here, because the error of `fetch` would show the key.
      throw new TypeError("The key has a character in it that no key can have, such as a new line.");
    }
    this.#seconds = seconds;
    this.#tries = tries;
    this.#maxTokens = maxTokens;
  }

  async complete(system, user, shape) {
    const body = { model: this.name, stream: false, temperature: 0, max_tokens: this.#maxTokens };
    let told = system;
    if (shape) {
      body.response_format = {
        type: "json_schema",
        json_schema: { name: "reply", strict: true, schema: shape },
      };
      // Some servers ignore the format, so the prompt asks for it too.
      told = `${system}\n\nReply with JSON only, in this shape: ${JSON.stringify(shape)}`;
    }
    body.messages = [
      { role: "system", content: told },
      { role: "user", content: user },
    ];
    const choice = (await this.#send(body))?.choices?.[0];
    if (!choice?.message) {
      throw new ModelError(`${this.#address} did not reply in the OpenAI chat format.`);
    }
    if (choice.message.refusal || choice.finish_reason === "content_filter") {
      throw new RefusalError(`${this.name} declined to answer.`);
    }
    if (choice.finish_reason === "length") {
      throw new TooLongError(`${this.name} stopped early: its reply was too long.`);
    }
    const text = String(choice.message.content ?? "");
    return shape ? withoutFence(text) : text;
  }

  async #send(body) {
    const headers = { "Content-Type": "application/json" };
    if (this.#key) headers.Authorization = `Bearer ${this.#key}`;
    for (let attempt = 1; ; attempt += 1) {
      const isLast = attempt >= this.#tries;
      let pause = 0.5 * 2 ** attempt;
      let reply;
      try {
        const signal = AbortSignal.timeout(Math.min(this.#seconds * 1000, LONGEST));
        reply = await fetch(this.#address, { method: "POST", headers, body: JSON.stringify(body), signal });
        if (reply.ok) return await reply.json();
      } catch (error) {
        if (error instanceof SyntaxError) {
          throw new ModelError(`${this.#address} did not reply with JSON.`, { cause: error });
        }
        if (isLast) {
          throw new ModelError(`No answer from ${this.#address}${this.#why(error)}`, { cause: error });
        }
      }
      if (reply && !reply.ok) {
        const problem = this.#explained(reply.status, await reply.text().catch(() => ""));
        const isBusy = reply.status === 429 || reply.status >= 500;
        if (isLast || !isBusy || problem.constructor !== ModelError) throw problem;
        const asked = Number(reply.headers.get("Retry-After")) || 0;
        pause = Math.max(pause, Math.min(asked, LONGEST_PAUSE));
      }
      await new Promise((done) => setTimeout(done, pause * 1000));
    }
  }

  #why(error) {
    if (error?.name !== "TimeoutError") return ". Is it running?";
    return (
      ` within ${this.#seconds} seconds. Give it more \`seconds\`, or ask it fewer questions at once ` +
      "with `workers`."
    );
  }

  #explained(code, detail) {
    const text = detail.toLowerCase();
    if (/context (size|window|length)/.test(text)) {
      return new ContextFullError(`The prompt is too long for ${this.name}.`);
    }
    if (REFUSALS.test(text)) return new RefusalError(`${this.name} declined to answer.`);
    // Some servers repeat a key that they do not accept.
    const safe = this.#key ? detail.replaceAll(this.#key, "(key)") : detail;
    return new ModelError(`${this.name} failed with ${code}: ${safe.slice(0, 200)}`);
  }
}

/** Claude, through a client of Anthropic's own package, `@anthropic-ai/sdk`. It costs money. */
export class ClaudeModel {
  #client;
  #model;
  #effort;
  #maxTokens;

  constructor(client, options) {
    const { model = "claude-haiku-5-5", effort = "low", maxTokens = 12_000 } = chosen(options, [
      "model",
      "effort",
      "maxTokens",
    ]);
    if (typeof client?.messages?.create !== "function") {
      throw new TypeError("Pass a client: new ClaudeModel(new Anthropic()).");
    }
    this.#client = client;
    this.#model = model;
    this.#effort = effort;
    this.#maxTokens = maxTokens;
    this.name = `${model}-${effort}`;
  }

  async complete(system, user, shape) {
    const config = { effort: this.#effort };
    if (shape) config.format = { type: "json_schema", schema: shape };
    let reply;
    try {
      reply = await this.#client.messages.create({
        model: this.#model,
        max_tokens: this.#maxTokens,
        system,
        messages: [{ role: "user", content: user }],
        output_config: config,
      });
    } catch (error) {
      if (/prompt is too long/i.test(String(error))) {
        throw new ContextFullError(`The prompt is too long for ${this.name}.`, { cause: error });
      }
      throw new ModelError(`${this.name} failed: ${error}`, { cause: error });
    }
    switch (reply.stop_reason) {
      case "end_turn":
        return reply.content.map((block) => (block.type === "text" ? block.text : "")).join("");
      case "refusal":
        throw new RefusalError(`${this.name} declined to answer.`);
      case "max_tokens":
        throw new TooLongError(`${this.name} stopped early: its reply was too long.`);
      case "model_context_window_exceeded":
        throw new ContextFullError(`The prompt left ${this.name} too little room to reply.`);
      case "schema_enforcement_failed":
        throw new GarbledReplyError(`${this.name} did not reply in the shape that was asked for.`);
      default:
        throw new ModelError(`${this.name} stopped early: ${reply.stop_reason}.`);
    }
  }
}

/**
 * The same model, with every usable reply kept in `store`: a Map, or anything with `get` and `set`, which may
 * be slow ones and must give back what they were given. A build that was interrupted picks up where it
 * stopped, for free.
 */
export function cached(model, store) {
  const asking = new Map(); // So that asking the same thing twice at once pays once.
  async function answered(key, question) {
    const known = await store.get(key);
    if (typeof known === "string") {
      throw new TypeError("The store must give back what it was given, so use JSON.parse on what it keeps as text.");
    }
    if (known) return known;
    let made;
    try {
      made = { reply: await model.complete(...question) };
    } catch (error) {
      if (!(error instanceof RefusalError)) throw error;
      made = { refusal: error.message };
    }
    if (made.refusal !== undefined || isUsable(made.reply, question[2])) await store.set(key, made);
    return made;
  }
  return {
    name: model.name,
    async complete(...question) {
      const key = JSON.stringify([model.name, ...question]);
      if (!asking.has(key)) {
        asking.set(key, answered(key, question).finally(() => asking.delete(key)));
      }
      const { reply, refusal } = await asking.get(key);
      if (refusal !== undefined) throw new RefusalError(refusal);
      return reply;
    },
  };
}

/** Whether it is worth keeping. One that is empty or cut off should be asked for again. */
function isUsable(reply, shape) {
  if (typeof reply !== "string") return false;
  if (!shape) return reply.trim() !== "";
  try {
    JSON.parse(reply);
    return true;
  } catch {
    return false;
  }
}

/** Small models like to wrap JSON in a code block. */
function withoutFence(text) {
  return /^```(?:json)?([^]*)```$/.exec(text.trim())?.[1].trim() ?? text.trim();
}
