/** The language models Tekmor can use. Anything with a name and `complete` works in their place. */

import { ContextFullError, ModelError, RefusalError, TooLongError } from "./errors.js";

/** Any server that speaks the OpenAI chat format: Ollama, LM Studio, llama.cpp or one of your own. */
export class ServerModel {
  #address;
  #key;
  #seconds;
  #tries;
  #maxTokens;

  constructor(url, model, { key = "", seconds = 120, tries = 3, maxTokens = 12_000 } = {}) {
    if (!(tries >= 1)) throw new RangeError("A server needs at least one try to answer anything.");
    this.name = model;
    this.#address = `${String(url).replace(/\/+$/, "")}/chat/completions`;
    this.#key = key.trim();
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
      let reply;
      try {
        const signal = AbortSignal.timeout(this.#seconds * 1000);
        reply = await fetch(this.#address, { method: "POST", headers, body: JSON.stringify(body), signal });
        if (reply.ok) return await reply.json();
      } catch (error) {
        if (error instanceof SyntaxError) {
          throw new ModelError(`${this.#address} did not reply with JSON.`, { cause: error });
        }
        if (isLast) {
          throw new ModelError(`No answer from ${this.#address}. Is it running?`, { cause: error });
        }
      }
      if (reply) {
        const problem = this.#explained(reply.status, await reply.text().catch(() => ""));
        const isBusy = reply.status === 429 || reply.status >= 500;
        if (isLast || !isBusy || problem.constructor !== ModelError) throw problem;
      }
      await new Promise((done) => setTimeout(done, 500 * 2 ** attempt));
    }
  }

  #explained(code, detail) {
    // A gateway that cannot reach its model says "connection refused", which is no refusal.
    const text = detail.toLowerCase().replaceAll("connection refused", "");
    if (/context (size|window|length)/.test(text)) {
      return new ContextFullError(`The prompt is too long for ${this.name}.`);
    }
    if (/refus|guardrail|unsafe/.test(text)) return new RefusalError(`${this.name} declined to answer.`);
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

  constructor(client, { model = "claude-haiku-5-5", effort = "low", maxTokens = 12_000 } = {}) {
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
      default:
        throw new ModelError(`${this.name} stopped early: ${reply.stop_reason}.`);
    }
  }
}

/**
 * The same model, with every reply kept in `store`: a Map, or anything with `get` and `set`, which may
 * be slow ones. A build that was interrupted picks up where it stopped, for free.
 */
export function cached(model, store) {
  const asking = new Map(); // So that asking the same thing twice at once pays once.
  async function answered(key, question) {
    const known = await store.get(key);
    if (known) return known;
    let made;
    try {
      made = { reply: await model.complete(...question) };
    } catch (error) {
      if (!(error instanceof RefusalError)) throw error;
      made = { refusal: error.message };
    }
    await store.set(key, made);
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

/** Small models like to wrap JSON in a code block. */
function withoutFence(text) {
  return /^```(?:json)?([^]*)```$/.exec(text.trim())?.[1].trim() ?? text.trim();
}
