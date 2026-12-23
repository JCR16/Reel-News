"use strict";

document.addEventListener("DOMContentLoaded", () => {
    const hash = document.querySelector("#article_form .form-row.field-hash");
    if (!hash) return;

    const rows = ["dateaccessed", "datepublished", "lastchecked"].map(
        name => hash.parentElement.querySelector(`.form-row.field-${name}`)
    );
    if (rows.some(row => !row)) return;

    // Move Django's existing rows intact, including date widgets and errors.
    const dates = document.createElement("details");
    dates.className = "article-dates";
    dates.open = rows.some(row => row.querySelector(".errorlist"));
    const summary = document.createElement("summary");
    summary.textContent = "Date information";
    dates.append(summary, ...rows);
    hash.after(dates);
});
