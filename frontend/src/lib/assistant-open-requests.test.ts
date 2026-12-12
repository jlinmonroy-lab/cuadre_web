// Las peticiones de abrir la ventana (SPEC-W-021 D-07): se cuentan y se avisa a quien escucha.
import assert from "node:assert/strict";
import { test } from "node:test";

import { noOpenRequests, openRequests, requestOpen, subscribeOpenRequests } from "./assistant-open-requests.ts";

test("cada petición sube el contador y avisa a quien escucha; al dejar de escuchar ya no avisa", () => {
  const before = openRequests();
  let calls = 0;
  const stop = subscribeOpenRequests(() => (calls += 1));
  requestOpen();
  requestOpen();
  assert.equal(openRequests(), before + 2);
  assert.equal(calls, 2);
  stop();
  requestOpen();
  assert.equal(calls, 2);
  assert.equal(openRequests(), before + 3);
  assert.equal(noOpenRequests(), 0);
});
