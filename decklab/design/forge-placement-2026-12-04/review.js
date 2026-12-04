"use strict";

const concepts = Array.from(document.querySelectorAll(".concept"));
const starts = Array.from(document.querySelectorAll("[data-view]"));

for (const option of document.querySelectorAll('input[name="device"]')) {
  option.addEventListener("change", () => {
    document.documentElement.dataset.device = option.value;
  });
}

for (const option of document.querySelectorAll('input[name="variant"]')) {
  option.addEventListener("change", () => {
    for (const concept of concepts) {
      concept.toggleAttribute("data-selected", concept.dataset.variant === option.value);
    }
  });
}

for (const start of starts) {
  start.addEventListener("click", () => {
    for (const button of starts) {
      button.setAttribute("aria-pressed", String(button === start));
    }
    for (const concept of concepts) {
      const params = new URLSearchParams({variant: concept.dataset.variant, view: start.dataset.view});
      concept.querySelector("iframe").src = "frames/deck.html?" + params;
    }
  });
}

for (const concept of concepts) {
  const button = concept.querySelector(".expand");
  button.addEventListener("click", () => {
    if (document.fullscreenElement === concept) {
      document.exitFullscreen();
    } else if (concept.classList.contains("expanded")) {
      expandWithinPage(concept, false);
    } else if (document.fullscreenEnabled && concept.requestFullscreen) {
      concept.requestFullscreen().catch(() => expandWithinPage(concept, true));
    } else {
      expandWithinPage(concept, true);
    }
  });
}

function updateExpandButton(concept, expanded) {
  const button = concept.querySelector(".expand");
  button.textContent = expanded ? "Close" : "Expand";
  button.setAttribute("aria-label", button.textContent + " " + concept.querySelector("iframe").title);
}

function expandWithinPage(concept, expanded) {
  concept.classList.toggle("expanded", expanded);
  if (expanded) {
    concept.setAttribute("role", "dialog");
    concept.setAttribute("aria-modal", "true");
  } else {
    concept.removeAttribute("role");
    concept.removeAttribute("aria-modal");
  }
  for (const element of document.querySelectorAll("main > :not(.previews), .concept")) {
    if (element !== concept) element.inert = expanded;
  }
  updateExpandButton(concept, expanded);
  concept.querySelector(".expand").focus();
}

document.addEventListener("fullscreenchange", () => {
  for (const concept of concepts) {
    const expanded = concept === document.fullscreenElement;
    updateExpandButton(concept, expanded);
    if (expanded) concept.querySelector(".expand").focus();
  }
});

document.addEventListener("keydown", event => {
  const expanded = document.querySelector(".concept.expanded");
  if (event.key === "Escape" && expanded) expandWithinPage(expanded, false);
});
