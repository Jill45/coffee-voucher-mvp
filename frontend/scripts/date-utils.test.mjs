import assert from "node:assert/strict";
import test from "node:test";

import {
  dateInputToExpiryIso,
  defaultExpiryDate,
  expiryIsoToDateInput,
  formatExpiryDate,
} from "../src/app/date-utils.ts";

test("converts a Taipei last-valid date to the next local midnight in UTC", () => {
  assert.equal(
    dateInputToExpiryIso("2026-12-31"),
    "2026-12-31T16:00:00Z",
  );
});

test("displays an exclusive expiry as the last valid Taipei date", () => {
  const expiry = "2026-12-31T16:00:00Z";

  assert.equal(expiryIsoToDateInput(expiry), "2026-12-31");
  assert.equal(formatExpiryDate(expiry), "2026/12/31");
});

test("calculates the default date from the Taipei calendar date", () => {
  const taipeiNewYear = new Date("2026-01-15T16:00:00Z");

  assert.equal(defaultExpiryDate(taipeiNewYear), "2026-02-16");
});
