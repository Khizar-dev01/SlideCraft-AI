/* ==========================================================================
   SlideCraft AI — frontend application (vanilla JavaScript, no frameworks)
   --------------------------------------------------------------------------
   Talks to the Flask REST API:
     GET  /api/health            → honest AI provider status
     GET  /api/themes            → theme catalogue (drives the theme picker)
     POST /api/generate-outline  → topic + settings → structured outline
     POST /api/regenerate-slide  → regenerate one slide
     POST /api/validate-outline  → validate current outline
     POST /api/export-pptx       → download a real .pptx (uses latest edits)
   ========================================================================== */

"use strict";

/* ------------------------------------------------------------------ state */
const state = {
  presentation: null,   // current outline (edited copy, source of truth)
  theme: "modern_corporate",
  themes: [],
  settings: null,       // settings used for the last generation
  currentSlide: 0,
  busy: false,
};

const $ = (id) => document.getElementById(id);

/* ----------------------------------------------------------------- toasts */
function toast(message, type = "info", timeout = 4200) {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  $("toast-container").appendChild(el);
  setTimeout(() => {
    el.classList.add("hide");
    setTimeout(() => el.remove(), 350);
  }, timeout);
}

/* -------------------------------------------------------------- utilities */
function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

async function api(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch (networkError) {
    throw new Error("Cannot reach the SlideCraft AI server. Is it running?");
  }
  let data = null;
  try { data = await response.json(); } catch { /* non-JSON error page */ }
  if (!response.ok && !(data && data.errors)) {
    throw new Error(`Server error (HTTP ${response.status}).`);
  }
  if (!response.ok) {
    throw new Error((data.errors || ["Request failed."]).join("\n"));
  }
  return data;
}

const TYPE_LABELS = {
  title: "Title", content: "Content", section_divider: "Section divider",
  two_column: "Two-column", quote: "Quote", image: "Image",
  summary: "Summary", final: "Final",
};
const SLIDE_TYPES = Object.keys(TYPE_LABELS);

/* ------------------------------------------------------------- onboarding */
async function init() {
  initSlider();
  await loadThemes();
  checkHealth();
  wireForm();
}

function initSlider() {
  const slider = $("slide-count");
  const output = $("slide-count-out");
  const paint = () => {
    output.textContent = slider.value;
    const pct = ((slider.value - slider.min) / (slider.max - slider.min)) * 100;
    slider.style.setProperty("--fill", `${pct}%`);
  };
  slider.addEventListener("input", paint);
  paint();
}

async function loadThemes() {
  try {
    const data = await api("/api/themes");
    state.themes = data.themes;
    renderThemePicker();
  } catch (error) {
    toast(`Could not load themes: ${error.message}`, "error");
  }
}

function renderThemePicker() {
  const picker = $("theme-picker");
  picker.innerHTML = state.themes.map((theme) => `
    <button type="button" class="theme-option ${theme.key === state.theme ? "selected" : ""}"
            data-theme="${theme.key}" title="${escapeHtml(theme.description)}">
      <span class="theme-swatch" style="background:${theme.colors.background}">
        <span style="position:absolute;inset:6px;border-radius:6px;background:${theme.colors.accent}"></span>
      </span>
      <span class="theme-name">${escapeHtml(theme.name)}</span>
    </button>`).join("");
  picker.querySelectorAll(".theme-option").forEach((option) => {
    option.addEventListener("click", () => {
      state.theme = option.dataset.theme;
      renderThemePicker();
      renderPreview();
      toast(`Theme set to "${state.themes.find(t => t.key === state.theme)?.name}".`, "info", 2200);
    });
  });
}

async function checkHealth() {
  const badge = $("provider-badge");
  const label = $("provider-label");
  try {
    const data = await api("/api/health");
    const provider = data.provider;
    if (!provider.configured) {
      badge.className = "provider-badge off";
      label.textContent = "No AI provider";
      badge.title = provider.message;
    } else if (provider.real_model === false) {
      badge.className = "provider-badge mock";
      label.textContent = "Mock AI mode";
      badge.title = provider.message;
    } else {
      badge.className = "provider-badge ready";
      label.textContent = `AI ready · ${provider.name}`;
      badge.title = provider.message;
    }
  } catch {
    badge.className = "provider-badge off";
    label.textContent = "Server offline";
  }
}

/* ----------------------------------------------------------------- form */
function wireForm() {
  $("generate-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    await generateOutline();
  });
}

function collectSettings() {
  return {
    topic: $("topic").value.trim(),
    description: $("description").value.trim(),
    slide_count: parseInt($("slide-count").value, 10),
    language: $("language").value,
    audience: $("audience").value,
    tone: $("tone").value,
    theme: state.theme,
    author: $("author").value.trim(),
  };
}

/* --------------------------------------------------- status handling */
let statusTimer = null;
const STATUS_STAGES = [
  "Analyzing your topic…",
  "Identifying the central subject and purpose…",
  "Structuring the slide hierarchy…",
  "Writing titles and bullet points…",
  "Adding speaker notes…",
  "Polishing the outline…",
];

function showStatus(message) {
  $("status").hidden = false;
  $("status-error").hidden = true;
  $("status-warn").hidden = true;
  $("status-message").textContent = message;
}

function rotateStatus() {
  let index = 0;
  $("status-message").textContent = STATUS_STAGES[0];
  statusTimer = setInterval(() => {
    index = (index + 1) % STATUS_STAGES.length;
    $("status-message").textContent = STATUS_STAGES[index];
  }, 2600);
}

function stopStatus() {
  if (statusTimer) { clearInterval(statusTimer); statusTimer = null; }
}

function showError(errors) {
  const box = $("status-error");
  box.textContent = (Array.isArray(errors) ? errors : [errors]).join("\n");
  box.hidden = false;
  $("status").hidden = false;
}

function showWarnings(warnings) {
  const box = $("status-warn");
  if (!warnings || !warnings.length) { box.hidden = true; return; }
  box.textContent = "Notes from the AI pipeline: " + warnings.join(" · ");
  box.hidden = false;
}

/* --------------------------------------------------- outline generation */
async function generateOutline() {
  if (state.busy) return;
  const settings = collectSettings();
  if (!settings.topic) { showError(["Please enter a presentation topic first."]); return; }

  state.busy = true;
  const button = $("generate-btn");
  button.disabled = true;
  $("workspace").hidden = true;
  $("export").hidden = true;
  showStatus("Analyzing your topic…");
  rotateStatus();

  try {
    const data = await api("/api/generate-outline", {
      method: "POST",
      body: JSON.stringify(settings),
    });
    stopStatus();
    state.presentation = data.presentation;
    state.settings = settings;
    state.currentSlide = 0;
    showWarnings(data.warnings);
    if (data.provider && data.provider.real_model === false) {
      toast("Deck generated with the offline MOCK provider — content is template-based. Configure a real AI provider for genuine generation.", "info", 6500);
    } else {
      toast("Presentation outline generated.", "success");
    }
    $("status-message").textContent = "Outline ready — review and edit below.";
    openWorkspace();
  } catch (error) {
    stopStatus();
    showError(error.message.split("\n"));
    toast(error.message, "error", 6500);
  } finally {
    state.busy = false;
    button.disabled = false;
  }
}

/* ------------------------------------------------------- editor rendering */
function openWorkspace() {
  $("workspace").hidden = false;
  $("export").hidden = false;
  renderEditor();
  renderPreview();
  renderExportFacts();
  $("workspace").scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderEditor() {
  const deck = state.presentation;
  if (!deck) return;

  $("deck-title").textContent = deck.title || "Presentation";
  $("deck-slides").textContent = deck.slides.length;
  const theme = state.themes.find((t) => t.key === state.theme);
  $("deck-theme").textContent = theme ? theme.name : state.theme;
  $("deck-audience").textContent = deck.audience || "—";
  $("deck-language").textContent = deck.language || "English";

  const editor = $("editor");
  editor.innerHTML = "";

  deck.slides.forEach((slide, index) => {
    const card = document.createElement("article");
    card.className = `slide-card ${index === state.currentSlide ? "current" : ""}`;
    card.dataset.index = index;

    card.innerHTML = `
      <div class="slide-card-head">
        <span class="slide-num">${index + 1}</span>
        <input type="text" class="edit-title" value="${escapeHtml(slide.title)}"
               placeholder="Slide title" aria-label="Slide title" />
        <select class="slide-type-select" aria-label="Slide type">
          ${SLIDE_TYPES.map((t) =>
            `<option value="${t}" ${t === slide.type ? "selected" : ""}>${TYPE_LABELS[t]}</option>`
          ).join("")}
        </select>
        <div class="card-actions">
          <button class="icon-btn" data-act="up" title="Move slide up">↑</button>
          <button class="icon-btn" data-act="down" title="Move slide down">↓</button>
          <button class="icon-btn" data-act="regen" title="Regenerate this slide with AI">⟳</button>
          <button class="icon-btn" data-act="copy" title="Copy slide content">⧉</button>
          <button class="icon-btn warn" data-act="delete" title="Delete slide">✕</button>
        </div>
      </div>
      <div class="slide-card-body">
        <div class="body-row">
          <label>Subtitle</label>
          <input type="text" class="edit-subtitle" value="${escapeHtml(slide.subtitle)}"
                 placeholder="Optional subtitle" />
        </div>
        <div class="body-row">
          <label>Bullet points (one per line)</label>
          <div class="bullet-list"></div>
          <button class="bullet-add" data-act="add-bullet">+ Add bullet point</button>
        </div>
        <div class="body-row notes">
          <label>Speaker notes</label>
          <textarea class="edit-notes" rows="2"
                    placeholder="Presenter guidance for this slide">${escapeHtml(slide.speaker_notes)}</textarea>
        </div>
      </div>`;

    // bullet list (one input per bullet, removable)
    const bulletList = card.querySelector(".bullet-list");
    slide.bullet_points.forEach((bullet, bulletIndex) => {
      const line = document.createElement("div");
      line.className = "bullet-line";
      line.innerHTML = `
        <span class="b-dot"></span>
        <input type="text" value="${escapeHtml(bullet)}" placeholder="Bullet point" />
        <button class="icon-btn warn" data-act="remove-bullet" title="Remove this bullet point">✕</button>`;
      line.querySelector("input").addEventListener("input", (event) => {
        state.presentation.slides[index].bullet_points[bulletIndex] = event.target.value;
      });
      line.querySelector('[data-act="remove-bullet"]').addEventListener("click", () => {
        state.presentation.slides[index].bullet_points.splice(bulletIndex, 1);
        renderEditor(); renderPreview(); renderExportFacts();
      });
      bulletList.appendChild(line);
    });

    // bindings
    card.querySelector(".edit-title").addEventListener("input", (event) => {
      state.presentation.slides[index].title = event.target.value;
      renderPreview();
    });
    card.querySelector(".edit-subtitle").addEventListener("input", (event) => {
      state.presentation.slides[index].subtitle = event.target.value;
      renderPreview();
    });
    card.querySelector(".edit-notes").addEventListener("input", (event) => {
      state.presentation.slides[index].speaker_notes = event.target.value;
    });
    card.querySelector(".slide-type-select").addEventListener("change", (event) => {
      state.presentation.slides[index].type = event.target.value;
      renderPreview();
    });
    card.querySelector('[data-act="add-bullet"]').addEventListener("click", () => {
      state.presentation.slides[index].bullet_points.push("");
      renderEditor(); renderPreview();
    });

    card.querySelectorAll(".card-actions .icon-btn").forEach((btn) => {
      btn.addEventListener("click", () => handleSlideAction(btn.dataset.act, index, btn));
    });

    card.addEventListener("click", (event) => {
      if (event.target.closest("button, input, textarea, select")) return;
      state.currentSlide = index;
      renderEditor(); renderPreview();
    });

    editor.appendChild(card);
  });

  // "add slide" row
  const addRow = document.createElement("div");
  addRow.className = "add-slide-row";
  addRow.innerHTML = `
    <select id="new-slide-type" aria-label="New slide type">
      ${["content", "section_divider", "two_column", "quote", "summary", "image"]
        .map((t) => `<option value="${t}">${TYPE_LABELS[t]}</option>`).join("")}
    </select>
    <button class="btn-dashed" id="add-slide-btn">+ Add slide</button>`;
  addRow.querySelector("#add-slide-btn").addEventListener("click", addSlide);
  editor.appendChild(addRow);
}

function handleSlideAction(action, index, button) {
  const deck = state.presentation;
  const slides = deck.slides;
  switch (action) {
    case "up":
      if (index > 0) {
        [slides[index - 1], slides[index]] = [slides[index], slides[index - 1]];
        state.currentSlide = index - 1;
        renderEditor(); renderPreview();
      }
      break;
    case "down":
      if (index < slides.length - 1) {
        [slides[index + 1], slides[index]] = [slides[index], slides[index + 1]];
        state.currentSlide = index + 1;
        renderEditor(); renderPreview();
      }
      break;
    case "delete":
      if (slides.length <= 1) { toast("A presentation needs at least one slide.", "error"); return; }
      slides.splice(index, 1);
      state.currentSlide = Math.min(state.currentSlide, slides.length - 1);
      toast("Slide removed.", "info", 1800);
      renderEditor(); renderPreview(); renderExportFacts();
      break;
    case "copy": {
      const slide = slides[index];
      const text = [
        `${index + 1}. ${slide.title}`,
        slide.subtitle ? `Subtitle: ${slide.subtitle}` : "",
        ...slide.bullet_points.map((b) => `• ${b}`),
        slide.speaker_notes ? `Notes: ${slide.speaker_notes}` : "",
      ].filter(Boolean).join("\n");
      navigator.clipboard.writeText(text)
        .then(() => toast("Slide content copied to clipboard.", "success", 2200))
        .catch(() => toast("Clipboard access was blocked by the browser.", "error"));
      break;
    }
    case "regen":
      regenerateSlide(index, button);
      break;
  }
}

async function regenerateSlide(index, button) {
  if (state.busy) return;
  state.busy = true;
  button.classList.add("spin");
  try {
    const data = await api("/api/regenerate-slide", {
      method: "POST",
      body: JSON.stringify({
        presentation: state.presentation,
        index,
      }),
    });
    state.presentation = data.presentation;
    state.currentSlide = index;
    renderEditor(); renderPreview();
    toast(`Slide ${index + 1} regenerated.`, "success", 2200);
  } catch (error) {
    toast(`Could not regenerate the slide: ${error.message}`, "error", 5500);
  } finally {
    state.busy = false;
    button.classList.remove("spin");
  }
}

function addSlide() {
  const type = $("new-slide-type").value;
  state.presentation.slides.splice(state.currentSlide + 1, 0, {
    slide_number: 0,
    type,
    title: "New slide",
    subtitle: "",
    bullet_points: ["First point", "Second point", "Third point"],
    speaker_notes: "",
  });
  state.currentSlide += 1;
  renderEditor(); renderPreview(); renderExportFacts();
  toast(`${TYPE_LABELS[type]} slide added.`, "success", 2000);
}

/* --------------------------------------------------- preview rendering */
function themeColors() {
  const theme = state.themes.find((t) => t.key === state.theme);
  if (!theme) {
    return { background: "#0E2A54", heading: "#FFFFFF", body: "#DCE7F7",
             muted: "#9FB4D9", accent: "#3B82F6", accent2: "#66A3FF" };
  }
  const c = theme.colors;
  return { background: c.background, heading: c.heading, body: c.body,
           muted: c.muted, accent: c.accent, accent2: c.accent2 };
}

function bulletItems(slide, limit = 6) {
  return slide.bullet_points.slice(0, limit);
}

function renderPreview() {
  const deck = state.presentation;
  if (!deck) return;
  const colors = themeColors();
  const slide = deck.slides[state.currentSlide] || deck.slides[0];
  const host = $("slide-preview");

  host.style.setProperty("--sp-accent", colors.accent);
  host.style.setProperty("--sp-accent2", colors.accent2);
  host.style.background = colors.background;
  host.style.color = colors.body;

  const esc = escapeHtml;
  const rule = `<div class="sp-rule"></div>`;
  const title = (text) => `<h2 class="sp-title" style="color:${colors.heading}">${esc(text)}</h2>`;
  const subtitle = (text) => text ? `<p class="sp-subtitle" style="color:${colors.muted}">${esc(text)}</p>` : "";
  const bullets = (items) => `
    <ul class="sp-bullets" style="color:${colors.body}">
      ${items.map((b) => `<li><span>${esc(b)}</span></li>`).join("")}
    </ul>`;
  const meta = `<div class="sp-meta" style="color:${colors.muted}">
      ${esc(deck.author || "")}${deck.author ? " · " : ""}${esc(deck.title || "")}</div>`;

  let inner = "";
  switch (slide.type) {
    case "title":
      inner = `<div class="sp-big">${rule}${title(slide.title)}
        <p class="sp-subtitle" style="color:${colors.muted}">${esc(slide.subtitle || deck.subtitle || "")}</p></div>${meta}`;
      break;
    case "final":
      inner = `<div class="sp-big">${rule}${title(slide.title)}
        <p class="sp-subtitle" style="color:${colors.muted}">${esc(slide.subtitle || "")}</p></div>${meta}`;
      break;
    case "section_divider":
      inner = `<div class="sp-num" style="color:${colors.accent}">${String(state.currentSlide + 1).padStart(2, "0")}</div>
        <div class="sp-big">${title(slide.title)}${subtitle(slide.subtitle)}</div>`;
      break;
    case "quote":
      inner = `<div class="sp-mark" style="color:${colors.accent}">“</div>
        <p class="sp-quote" style="color:${colors.heading}">${esc(slide.bullet_points[0] || slide.title)}</p>
        <p class="sp-attr" style="color:${colors.accent2}">${slide.subtitle ? "— " + esc(slide.subtitle) : ""}</p>`;
      break;
    case "image":
      inner = `${title(slide.title)}<div class="sp-image"></div>
        <p class="sp-subtitle" style="color:${colors.muted}">${esc(slide.subtitle || "")}</p>
        ${bullets(bulletItems(slide, 3))}`;
      break;
    case "two_column": {
      const groups = splitColumns(slide.bullet_points);
      inner = `${title(slide.title)}<div class="sp-columns">
        ${groups.map((g) => `<div class="sp-col"><h4>${esc(g.heading)}</h4>${bullets(g.bullets.slice(0, 3))}</div>`).join("")}
      </div>`;
      break;
    }
    case "summary":
      inner = `${rule}${title(slide.title)}${bullets(slide.bullet_points.slice(0, 5).map((b, i) =>
        `<span class="sp-chip-num" style="color:${colors.accent}">${String(i + 1).padStart(2, "0")}</span>${esc(b)}`))}`;
      break;
    default:
      inner = `${rule}${title(slide.title)}${subtitle(slide.subtitle)}${bullets(bulletItems(slide))}`;
  }
  host.innerHTML = inner;

  // thumbnails
  const thumbs = $("thumbs");
  thumbs.innerHTML = deck.slides.map((s, i) => `
    <div class="thumb ${i === state.currentSlide ? "current" : ""}" data-index="${i}"
         style="background:${colors.background};color:${colors.body}">
      <span class="t-num" style="color:${colors.muted}">${i + 1}</span>
      <strong style="color:${colors.heading}">${esc(s.title || "Untitled")}</strong>
      <span style="color:${colors.muted}">${esc(s.bullet_points[0] || "")}</span>
    </div>`).join("");
  thumbs.querySelectorAll(".thumb").forEach((thumb) => {
    thumb.addEventListener("click", () => {
      state.currentSlide = parseInt(thumb.dataset.index, 10);
      renderEditor(); renderPreview();
    });
  });

  $("preview-counter").textContent = `${state.currentSlide + 1} / ${deck.slides.length}`;
}

function splitColumns(bullets) {
  const groups = [];
  bullets.forEach((bullet) => {
    const colon = bullet.indexOf(":");
    if (colon > 0 && colon < 40) {
      const heading = bullet.slice(0, colon).trim();
      const text = bullet.slice(colon + 1).trim();
      if (groups.length && groups[groups.length - 1].heading === heading) {
        groups[groups.length - 1].bullets.push(text);
      } else {
        groups.push({ heading, bullets: [text] });
      }
    } else if (groups.length) {
      groups[groups.length - 1].bullets.push(bullet);
    } else {
      groups.push({ heading: "", bullets: [bullet] });
    }
  });
  if (groups.length === 1) {
    const half = Math.ceil(groups[0].bullets.length / 2);
    return [
      { heading: "", bullets: groups[0].bullets.slice(0, half) },
      { heading: "", bullets: groups[0].bullets.slice(half) },
    ];
  }
  return groups.slice(0, 2);
}

/* ------------------------------------------------------------- validation */
async function validateOutline() {
  if (!state.presentation) return;
  try {
    const data = await api("/api/validate-outline", {
      method: "POST",
      body: JSON.stringify(state.presentation),
    });
    if (data.ok) {
      showWarnings(data.warnings);
      toast(`Outline is valid — ${data.slide_count} slides.`, "success");
    } else {
      showError(data.errors);
      toast("Validation found problems — see the details above.", "error");
    }
  } catch (error) {
    toast(error.message, "error");
  }
}

/* ---------------------------------------------------------------- export */
async function exportPptx() {
  if (!state.presentation || state.busy) return;
  state.busy = true;
  const buttons = [$("export-btn"), $("download-btn")];
  buttons.forEach((b) => { b.disabled = true; });

  try {
    const response = await fetch("/api/export-pptx", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        presentation: state.presentation,
        theme: state.theme,
      }),
    });
    if (!response.ok) {
      let message = `Export failed (HTTP ${response.status}).`;
      try {
        const data = await response.json();
        if (data.errors) message = data.errors.join("\n");
      } catch { /* ignore */ }
      throw new Error(message);
    }
    const blob = await response.blob();
    const header = response.headers.get("Content-Disposition") || "";
    const match = header.match(/filename="?([^";]+)"?/);
    const filename = match ? match[1] : "slidecraft-presentation.pptx";
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    $("export-success").hidden = false;
    $("export-success").textContent = `Downloaded "${filename}" — open it in Microsoft PowerPoint, Google Slides or LibreOffice. Every element stays editable.`;
    toast("PowerPoint file downloaded.", "success");
  } catch (error) {
    showError(error.message.split("\n"));
    toast(error.message, "error", 6000);
  } finally {
    state.busy = false;
    buttons.forEach((b) => { b.disabled = false; });
  }
}

/* -------------------------------------------------------------- misc UI */
function renderExportFacts() {
  if (!state.presentation) return;
  const theme = state.themes.find((t) => t.key === state.theme);
  $("export-title").textContent = state.presentation.title || "—";
  $("export-slides").textContent = state.presentation.slides.length;
  $("export-theme").textContent = theme ? theme.name : state.theme;
}

function resetWorkspace() {
  state.presentation = null;
  state.settings = null;
  state.currentSlide = 0;
  $("workspace").hidden = true;
  $("export").hidden = true;
  $("status").hidden = true;
  $("topic").focus();
}

/* ----------------------------------------------------------- bootstrap */
document.addEventListener("DOMContentLoaded", () => {
  init();
  $("validate-btn").addEventListener("click", validateOutline);
  $("download-btn").addEventListener("click", exportPptx);
  $("export-btn").addEventListener("click", exportPptx);
  $("new-btn").addEventListener("click", resetWorkspace);
  $("prev-slide").addEventListener("click", () => {
    if (state.presentation && state.currentSlide > 0) {
      state.currentSlide -= 1;
      renderEditor(); renderPreview();
    }
  });
  $("next-slide").addEventListener("click", () => {
    if (state.presentation && state.currentSlide < state.presentation.slides.length - 1) {
      state.currentSlide += 1;
      renderEditor(); renderPreview();
    }
  });
});
