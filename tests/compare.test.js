"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const {lookup, comparison} = require("../assets/compare.js");
const {series} = require("../data/history.json");

test("uses the last observation at or before the delivery", () => {
  const maineOil = series.find(item => item.state === "ME" && item.fuel === "oil").points;
  assert.deepEqual(lookup(maineOil, "2026-11-23"), ["2026-11-23", 5.447]);
  assert.deepEqual(lookup(maineOil, "2026-11-22"), ["2026-11-16", 5.686]);
  assert.equal(lookup(maineOil, "2026-08-20"), null);
  assert.equal(lookup(maineOil, "2020-12-31"), null);
});

test("rejects a summer observation after the comparison window", () => {
  const points = [["2025-04-07", 3.010]];
  assert.deepEqual(lookup(points, "2025-05-12"), points[0]);
  assert.equal(lookup(points, "2025-05-13"), null);
});

test("calculates the unit and full-delivery differences", () => {
  assert.deepEqual(comparison(5.500, 150, 5.447), {mills:53, cents:5.3, amount:7.95});
  assert.deepEqual(comparison(5.447, 150, 5.447), {mills:0, cents:0, amount:0});
});
