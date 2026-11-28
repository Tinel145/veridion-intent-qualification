"use strict";

const form = document.getElementById("search");
const queryInput = document.getElementById("query");
const examples = document.getElementById("examples");
const runButton = document.getElementById("run");
const download = document.getElementById("download");
const errorBox = document.getElementById("query-error");
const list = document.getElementById("company-list");
const listStatus = document.getElementById("list-status");
const filters = [...document.querySelectorAll("[data-filter]")];
const number = new Intl.NumberFormat("en");
const countries = new Intl.DisplayNames(["en"], {type: "region"});
const groupLabels = {qualified: "Qualified", needs_review: "Needs review"};

let current = null;
let selectedFilter = "all";

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function renderCompany(profile, group) {
  const entry = node("details", "company");
  const summary = node("summary");
  const identity = node("span", "company-title");
  const location = profile.country ? countries.of(profile.country.toUpperCase()) : "";
  const meta = [profile.website, location, "Profile #" + profile.profile_id].filter(Boolean);
  identity.append(node("strong", "", profile.name || profile.website || "Unnamed company"),
                  node("span", "company-meta", meta.join(" · ")));
  const chevron = node("span", "chevron", "›");
  chevron.setAttribute("aria-hidden", "true");
  summary.append(identity, node("span", "badge " + group, groupLabels[group]), chevron);
  entry.append(summary);

  entry.addEventListener("toggle", () => {
    if (!entry.open || entry.children.length > 1) return;
    const details = node("div", "details");
    if (typeof profile.semantic_similarity === "number") {
      details.append(node("p", "hint", "Retrieval cosine similarity: " + profile.semantic_similarity.toFixed(3)));
    }
    appendList(details, "Reasons to review", profile.review_reasons);
    appendList(details, "Structured evidence", profile.structured_evidence);
    if (profile.profile_excerpt) {
      details.append(node("h3", "", "Profile excerpt"), node("p", "", profile.profile_excerpt));
    }
    if (!profile.criteria.length) {
      entry.append(details);
      return;
    }
    details.append(node("h3", "", "Business criteria"));
    const criteria = node("div", "criteria");
    for (const criterion of profile.criteria) {
      const block = node("div", "criterion");
      const title = node("div", "criterion-title");
      title.append(node("strong", "", criterion.criterion),
                   node("span", "badge " + criterion.status, criterion.status));
      block.append(title);
      for (const source of criterion.evidence) {
        const excerpt = node("p");
        excerpt.append(node("strong", "", source.field + " · "), source.excerpt);
        block.append(excerpt);
      }
      criteria.append(block);
    }
    details.append(criteria);
    entry.append(details);
  });
  return entry;
}

function appendList(container, title, items) {
  if (!items.length) return;
  const ul = node("ul");
  for (const item of items) ul.append(node("li", "", item));
  container.append(node("h3", "", title), ul);
}

function renderList() {
  for (const filter of filters) {
    filter.setAttribute("aria-pressed", String(filter.dataset.filter === selectedFilter));
  }
  if (!current) return;
  const groups = selectedFilter === "all" ? Object.keys(groupLabels) : [selectedFilter];
  const results = groups.flatMap(group => current[group].map(profile => renderCompany(profile, group)));
  list.replaceChildren(...results);
  if (results.length) {
    listStatus.textContent = "Showing " + number.format(results.length) + (results.length === 1 ? " result" : " results");
  } else {
    const alternatives = selectedFilter === "qualified" && current.needs_review_count > 0;
    listStatus.textContent = alternatives
      ? "No qualified companies. Choose Needs review to see candidates."
      : "No companies in this view.";
  }
}

function showResults(result) {
  current = result;
  selectedFilter = "all";
  document.getElementById("scanned").textContent = number.format(result.profiles_scanned);
  document.getElementById("qualified-count").textContent = number.format(result.qualified_count);
  document.getElementById("review-count").textContent = number.format(result.needs_review_count);
  document.getElementById("active-query").textContent = result.query;
  const retrieval = result.retrieval;
  const checked = number.format(retrieval.shortlisted_profiles) + " candidates checked for evidence";
  const descriptions = {
    hybrid: "Semantic retrieval · " + checked,
    rules: "Rules mode · " + checked,
    semantic_only: "Semantic search only · Query criteria are unverified",
  };
  document.getElementById("retrieval-status").textContent = descriptions[retrieval.mode];
  download.disabled = false;
  renderList();
}

async function runQuery(event) {
  event.preventDefault();
  const query = queryInput.value.trim();
  if (!query) {
    queryInput.setAttribute("aria-invalid", "true");
    errorBox.textContent = "Enter a query.";
    queryInput.focus();
    return;
  }
  runButton.disabled = true;
  errorBox.textContent = "";
  queryInput.removeAttribute("aria-invalid");
  listStatus.textContent = "Qualifying companies…";
  try {
    const response = await fetch("/api/qualify", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({query}),
    });
    const result = await response.json();
    if (!response.ok) {
      if ([400, 422].includes(response.status)) {
        queryInput.setAttribute("aria-invalid", "true");
        queryInput.focus();
      }
      throw new Error(result.error);
    }
    showResults(result);
  } catch (error) {
    errorBox.textContent = error.message || "The dashboard could not reach the local server.";
    if (current) renderList();
    else listStatus.textContent = "No results yet.";
  } finally {
    runButton.disabled = false;
  }
}

form.addEventListener("submit", runQuery);
queryInput.addEventListener("input", () => {
  errorBox.textContent = "";
  queryInput.removeAttribute("aria-invalid");
  if (examples.value !== queryInput.value) examples.value = "";
});
examples.addEventListener("change", () => {
  if (!examples.value) return;
  queryInput.value = examples.value;
  queryInput.removeAttribute("aria-invalid");
  errorBox.textContent = "";
});
for (const filter of filters) {
  filter.addEventListener("click", () => {
    selectedFilter = filter.dataset.filter;
    renderList();
  });
}
download.addEventListener("click", () => {
  if (!current) return;
  const blob = new Blob([JSON.stringify(current, null, 2) + "\n"], {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const link = node("a");
  link.href = url;
  link.download = "qualification-" + (current.intent?.topic ?? "semantic-search") + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

fetch("/api/examples")
  .then(response => {
    if (!response.ok) throw new Error();
    return response.json();
  })
  .then(({examples: queries}) => {
    for (const query of queries) examples.add(new Option(query, query));
    if (queries.length && !queryInput.value) {
      examples.value = queryInput.value = queries[0];
      form.requestSubmit();
    }
  })
  .catch(() => {
    errorBox.textContent = "Example queries could not be loaded.";
  });
