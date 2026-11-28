"use strict";

const form = document.getElementById("search");
const queryInput = document.getElementById("query");
const examples = document.getElementById("examples");
const runButton = document.getElementById("run");
const download = document.getElementById("download");
const errorBox = document.getElementById("query-error");
const list = document.getElementById("company-list");
const listStatus = document.getElementById("list-status");
const suggestionList = document.getElementById("suggestions");
const number = new Intl.NumberFormat("en");
const countries = new Intl.DisplayNames(["en"], {type: "region"});

let current = null;
let suggestionTimer;
let suggestionRequest;

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function renderCompany(profile) {
  const entry = node("details", "company");
  const summary = node("summary");
  const identity = node("span", "company-title");
  const location = profile.country ? countries.of(profile.country.toUpperCase()) : "";
  const meta = [profile.website, location, "Profile #" + profile.profile_id].filter(Boolean);
  identity.append(node("strong", "", profile.name || profile.website || "Unnamed company"),
                  node("span", "company-meta", meta.join(" · ")));
  const chevron = node("span", "chevron", "›");
  chevron.setAttribute("aria-hidden", "true");
  summary.append(identity, node("span", "badge qualified", "Qualified"), chevron);
  entry.append(summary);

  entry.addEventListener("toggle", () => {
    if (!entry.open || entry.children.length > 1) return;
    const details = node("div", "details");
    if (typeof profile.semantic_similarity === "number") {
      details.append(node("p", "hint", "Retrieval cosine similarity: " + profile.semantic_similarity.toFixed(3)));
    }
    appendList(details, "Structured evidence", profile.structured_evidence);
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
  if (!current) return;
  const results = current.qualified.map(renderCompany);
  list.replaceChildren(...results);
  listStatus.textContent = current.message || (
    "Showing " + number.format(results.length) + (results.length === 1 ? " result" : " results")
  );
}

function showResults(result) {
  current = result;
  document.getElementById("scanned").textContent = number.format(result.profiles_scanned);
  document.getElementById("qualified-count").textContent = number.format(result.qualified_count);
  document.getElementById("checked-count").textContent = number.format(result.retrieval.checked_profiles);
  document.getElementById("active-query").textContent = result.query;
  const retrieval = result.retrieval;
  const checked = number.format(retrieval.checked_profiles) + " candidates checked for evidence";
  const descriptions = {
    hybrid: "Semantic retrieval · " + checked,
    rules: "Rules mode · " + checked,
    unavailable: "",
  };
  document.getElementById("retrieval-status").textContent = descriptions[retrieval.mode];
  if (result.status === "unsupported" && result.unsupported_detail.startsWith("Unverified requirement:")) {
    document.getElementById("retrieval-status").textContent = result.unsupported_detail;
  }
  download.disabled = result.status === "unsupported";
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


function renderSuggestions(options) {
  suggestionList.replaceChildren();
  if (!options.length) return;
  suggestionList.append(node("p", "hint", "Suggested searches"));
  for (const option of options) {
    const button = node("button", "suggestion");
    button.type = "button";
    button.append(node("strong", "", option.query));
    if (option.kind === "broader") {
      button.append(node("span", "hint", "Broader search · " + option.explanation));
    }
    button.addEventListener("click", () => {
      queryInput.value = option.query;
      queryInput.dispatchEvent(new Event("input"));
      queryInput.focus();
    });
    suggestionList.append(button);
  }
}

function scheduleSuggestions() {
  clearTimeout(suggestionTimer);
  suggestionRequest?.abort();
  renderSuggestions([]);
  const query = queryInput.value.trim();
  if (query.length < 3) return;
  suggestionTimer = setTimeout(async () => {
    const request = new AbortController();
    suggestionRequest = request;
    try {
      const response = await fetch("/api/suggestions", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({query}), signal: request.signal,
      });
      if (!response.ok) return;
      const {suggestions} = await response.json();
      if (!request.signal.aborted && queryInput.value.trim() === query) {
        renderSuggestions(suggestions);
      }
    } catch (error) {
      if (error.name !== "AbortError" && queryInput.value.trim() === query) renderSuggestions([]);
    }
  }, 300);
}

form.addEventListener("submit", runQuery);
queryInput.addEventListener("input", () => {
  errorBox.textContent = "";
  queryInput.removeAttribute("aria-invalid");
  if (examples.value !== queryInput.value) examples.value = "";
  scheduleSuggestions();
});
examples.addEventListener("change", () => {
  if (!examples.value) return;
  queryInput.value = examples.value;
  queryInput.removeAttribute("aria-invalid");
  errorBox.textContent = "";
  scheduleSuggestions();
});
download.addEventListener("click", () => {
  if (!current) return;
  const blob = new Blob([JSON.stringify(current, null, 2) + "\n"], {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const link = node("a");
  link.href = url;
  link.download = "qualification-" + (current.intent?.topic ?? "search") + ".json";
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
