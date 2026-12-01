"use strict";

const DAY = 86400000;
const dateNumber = (iso) => Date.parse(iso + "T00:00:00Z");

function ageLimit(receipt, survey) {
  const summer = (date) => Number(date.slice(5, 7)) >= 4 && Number(date.slice(5, 7)) <= 9;
  return survey >= "2024-04-01" && summer(survey) && summer(receipt) ? 35 : 9;
}

function lookup(points, receipt) {
  let lo = 0, hi = points.length;
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2);
    if (points[mid][0] <= receipt) lo = mid + 1;
    else hi = mid;
  }
  if (!lo) return null;
  const found = points[lo - 1];
  const days = (dateNumber(receipt) - dateNumber(found[0])) / DAY;
  return Number.isFinite(days) && days <= ageLimit(receipt, found[0]) ? found : null;
}

function comparison(price, gallons, benchmark) {
  const mills = Math.round(price * 1000) - Math.round(benchmark * 1000);
  return {mills, cents: Math.abs(mills) / 10, amount: Math.abs(mills * gallons / 1000)};
}

function formatDate(iso) {
  return new Intl.DateTimeFormat("en-US", {month:"short", day:"numeric", year:"numeric", timeZone:"UTC"}).format(dateNumber(iso));
}

function localToday() {
  const d = new Date();
  return [d.getFullYear(), String(d.getMonth()+1).padStart(2,"0"), String(d.getDate()).padStart(2,"0")].join("-");
}

function initialize() {
  const model = JSON.parse(document.getElementById("observations").textContent);
  const form = document.getElementById("compare");
  const state = form.elements.state, fuel = form.elements.fuel, receipt = form.elements.delivery;
  const result = document.getElementById("result");
  receipt.max = localToday();
  const defaultDate = form.dataset.last;
  receipt.value = defaultDate > receipt.max ? receipt.max : defaultDate;
  function updateOptions() {
    const available = model[state.value] || {};
    for (const option of fuel.options) option.disabled = Boolean(state.value) && !available[option.value];
    if (fuel.selectedOptions[0]?.disabled) {
      const option = Array.from(fuel.options).find(o => !o.disabled);
      if (option) fuel.value = option.value;
    }
  }
  updateOptions();
  state.addEventListener("change", updateOptions);
  form.addEventListener("input", () => result.replaceChildren());
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    result.replaceChildren();
    const points = model[state.value]?.[fuel.value] || [];
    const found = lookup(points, receipt.value);
    if (!found) {
      result.textContent = "No survey close enough to this delivery date. Check the dated observations in the CSV.";
      return;
    }
    const gallonEntry = form.elements.gallons.value;
    const {mills, cents, amount} = comparison(Number(form.elements.price.value), Number(gallonEntry), found[1]);
    const direction = mills > 0 ? "above" : "below";
    const summary = document.createElement("strong");
    summary.textContent = mills === 0 ? "Matches the survey average." : cents.toFixed(1) + "¢/gal " + direction + " the survey average.";
    const basis = document.createElement("p");
    const stateName = state.selectedOptions[0].textContent;
    basis.textContent = stateName + " " + fuel.selectedOptions[0].textContent.toLowerCase() + " averaged $" + found[1].toFixed(3) + "/gal on " + formatDate(found[0]) + ".";
    result.append(summary, basis);
    if (gallonEntry && mills !== 0) {
      const total = document.createElement("p");
      total.textContent = "On " + Number(gallonEntry).toLocaleString("en-US") + " gallons, that is " +
        amount.toLocaleString("en-US", {style:"currency",currency:"USD"}) + " " + (mills > 0 ? "more" : "less") + " before tax and fees.";
      result.append(total);
    }
  });
  for (const item of document.querySelectorAll("[data-freshness]")) {
    const asOf = item.dataset.freshness, today = localToday();
    if ((dateNumber(today) - dateNumber(asOf)) / DAY > ageLimit(today, asOf)) {
      item.hidden = false;
    }
  }
}

if (typeof document !== "undefined") initialize();
if (typeof module !== "undefined") module.exports = {lookup, ageLimit, comparison};
