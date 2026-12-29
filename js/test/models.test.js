import assert from "node:assert/strict";
import { createServer } from "node:http";
import { test } from "node:test";

import * as tekmor from "../src/index.js";

/** A server that gives these answers, one after the other, and keeps what it was asked. */
async function serving(t, ...answers) {
  const asked = [];
  const server = createServer(async (request, reply) => {
    let text = "";
    for await (const part of request) text += part;
    asked.push({ body: JSON.parse(text), key: request.headers.authorization });
    const [status, body] = answers.length > 1 ? answers.shift() : answers[0];
    reply.writeHead(status).end(typeof body === "string" ? body : JSON.stringify(body));
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  t.after(() => server.close());
  return { asked, url: `http://127.0.0.1:${server.address().port}/v1/` };
}

const said = (content, more) => [200, { choices: [{ message: { content }, finish_reason: "stop", ...more }] }];

test("a server gets the shape and the key", async (t) => {
  const { asked, url } = await serving(t, said('```json\n{"a": 1}\n```'));
  const model = new tekmor.ServerModel(url, "small", { key: "secret" });
  assert.equal(await model.complete("be brief", "hello", { type: "object" }), '{"a": 1}');
  assert.equal(asked[0].key, "Bearer secret");
  assert.equal(asked[0].body.response_format.json_schema.schema.type, "object");
  assert.match(asked[0].body.messages[0].content, /^be brief\n\nReply with JSON only/);
});

test("each problem of a server has its own error", async (t) => {
  const problems = [
    [[400, "the context length is 4096"], tekmor.ContextFullError],
    [[500, "guardrail violation"], tekmor.RefusalError],
    [[401, "wrong key: secret"], tekmor.ModelError],
    [[200, "no json"], tekmor.ModelError],
    [[200, {}], tekmor.ModelError],
    [said("", { finish_reason: "length" }), tekmor.TooLongError],
    [said("", { finish_reason: "content_filter" }), tekmor.RefusalError],
  ];
  for (const [answer, kind] of problems) {
    const { url } = await serving(t, answer);
    const model = new tekmor.ServerModel(url, "small", { key: "secret" });
    await assert.rejects(model.complete("", "hello"), (error) => {
      assert.equal(error.constructor, kind);
      assert.doesNotMatch(error.message, /secret/);
      return true;
    });
  }
});

test("a busy server is asked again", async (t) => {
  const { asked, url } = await serving(t, [503, "busy"], said("hi"));
  assert.equal(await new tekmor.ServerModel(url, "small").complete("", "hello"), "hi");
  assert.equal(asked.length, 2);
});

test("Claude is asked through the client it is given", async () => {
  const replies = [
    { stop_reason: "end_turn", content: [{ type: "thinking" }, { type: "text", text: "hi" }] },
    { stop_reason: "refusal", content: [] },
    { stop_reason: "max_tokens", content: [] },
  ];
  const asked = [];
  const create = async (question) => (asked.push(question), replies.shift());
  const model = new tekmor.ClaudeModel({ messages: { create } });
  assert.equal(await model.complete("be brief", "hello", { type: "object" }), "hi");
  assert.deepEqual(asked[0].output_config, {
    effort: "low",
    format: { type: "json_schema", schema: { type: "object" } },
  });
  await assert.rejects(model.complete("", ""), tekmor.RefusalError);
  await assert.rejects(model.complete("", ""), tekmor.TooLongError);
});

test("a reply is paid for once", async () => {
  let paid = 0;
  const complete = async (_, user) => {
    paid += 1;
    if (user === "no") throw new tekmor.RefusalError("declined");
    if (user === "down") throw new tekmor.ModelError("down");
    return `${user}!`;
  };
  const model = tekmor.cached({ name: "dear", complete }, new Map());
  assert.deepEqual(await Promise.all([model.complete("", "a"), model.complete("", "a")]), ["a!", "a!"]);
  assert.equal(await model.complete("", "a"), "a!");
  assert.equal(paid, 1);
  for (const [user, times] of [["no", 1], ["down", 2]]) {
    paid = 0;
    await assert.rejects(model.complete("", user), tekmor.ModelError);
    await assert.rejects(model.complete("", user), tekmor.ModelError);
    assert.equal(paid, times, user);
  }
});
