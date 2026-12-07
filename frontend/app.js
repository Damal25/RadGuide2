"use strict";
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = t => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const DEFAULTS = { role: "clinician", expertise: "expert", language: "English", reading_level: "8th grade", length: "detailed", format: "bullets", specialty: "", consent: false };
const EXAMPLES = [
  { role: "clinician", expertise: "expert", request: "Scaphoid fracture: compare X-ray, CT and MRI. When is each used and what do they show?", diagnosis: "", mods: ["xray", "ct", "mri"] },
  { role: "clinician", expertise: "expert", request: "How does late gadolinium enhancement differ between myocarditis and myocardial infarction on cardiac MRI?", diagnosis: "", mods: ["mri"] },
  { role: "student", expertise: "intermediate", request: "Coronary CT angiography versus stress testing for stable chest pain: when is each preferred?", diagnosis: "", mods: ["ct"] },
  { role: "clinician", expertise: "expert", request: "What imaging findings distinguish a Stanford type A from a type B aortic dissection, and what is the first test?", diagnosis: "", mods: ["ct"] },
  { role: "patient", expertise: "layperson", request: "My chest CT report says '6 mm ground-glass nodule'. What does that mean?", diagnosis: "Ground-glass nodule, right upper lobe", mods: ["ct"] }];
const EXP_HELP = { layperson: "Plain words, terms explained.", intermediate: "Standard terms with short explanations.", expert: "Concise and technical." };
const ES = { scans: "Imágenes de ejemplo (TC, RM, rayos X)", question: "Su pregunta", answer: "Respuesta", images: "Diagrama ilustrativo", summary: "Resumen", findings: "Puntos clave", steps: "Próximos pasos sugeridos", questions: "Preguntas para su médico", cardio: "Seguimiento cardiológico", patterns: "Patrones de síntomas", sources: "Referencias", limits: "Limitaciones de los datos", report: "INFORME" };
const EN = { scans: "Example scans (CT, MRI, X-ray)", question: "Your question", answer: "Answer", images: "Labeled diagram", summary: "Overview", findings: "Key points", steps: "Suggested next steps", questions: "Questions to ask your doctor", cardio: "Cardiology follow-up", patterns: "Symptom patterns (dataset only)", sources: "References", limits: "About the data", report: "REPORT" };
const STEPS = ["Understanding your question", "Checking trusted references", "Writing your explanation", "Reviewing for accuracy"];
let profile = { ...DEFAULTS, ...JSON.parse(localStorage.getItem("radguide.profile") || "{}") };
let mods = new Set(), session = null, versions = [], active = 0;

const saveProfile = () => localStorage.setItem("radguide.profile", JSON.stringify(profile));
function syncProfileUI() {
  $$(".seg").forEach(s => $$("button", s).forEach(b => b.classList.toggle("on", profile[s.dataset.key] === b.dataset.v)));
  ["expertise", "language", "reading_level", "specialty"].forEach(k => $("#" + k).value = profile[k]);
  $("#consent").checked = profile.consent; $("#expHelp").textContent = EXP_HELP[profile.expertise] || "";
}
$$(".seg button").forEach(b => b.onclick = () => { profile[b.parentElement.dataset.key] = b.dataset.v; saveProfile(); syncProfileUI(); });
["expertise", "language", "reading_level", "specialty"].forEach(k => $("#" + k).onchange = e => { profile[k] = e.target.value; saveProfile(); syncProfileUI(); });
$("#consent").onchange = e => { profile.consent = e.target.checked; saveProfile(); };
$("#resetProfile").onclick = () => { profile = { ...DEFAULTS }; saveProfile(); syncProfileUI(); };
$("#request").oninput = e => $("#counter").textContent = `${e.target.value.length} / 4000`;
$$(".tog").forEach(b => b.onclick = () => { const m = b.dataset.mod; mods.has(m) ? mods.delete(m) : mods.add(m); b.classList.toggle("on"); });
$$("[data-ex]").forEach(b => b.onclick = () => {
  const e = EXAMPLES[+b.dataset.ex]; profile.role = e.role; profile.expertise = e.expertise; saveProfile(); syncProfileUI();
  $("#request").value = e.request; $("#request").oninput({ target: $("#request") }); $("#diagnosis").value = e.diagnosis; $("#symptoms").value = "";
  mods = new Set(e.mods); $$(".tog").forEach(t => t.classList.toggle("on", mods.has(t.dataset.mod))); if (e.diagnosis) $(".more").open = true;
});

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Please check your inputs and try again.");
  return j;
}
function busy(on) {
  let i = 0; clearInterval(busy.t); $("#generate").disabled = $("#refineBtn").disabled = on;
  if (!on) { $("#progress").textContent = ""; return; }
  const tick = () => $("#progress").innerHTML = `<span class="spinner"></span>${STEPS[Math.min(i++, STEPS.length - 1)]}…`; tick(); busy.t = setInterval(tick, 1800);
}
const showError = m => { const e = $("#error"); e.hidden = !m; e.textContent = m || ""; };

$("#generate").onclick = async () => {
  showError(""); const request = $("#request").value.trim();
  if (request.length < 3) return showError("Please type a question first.");
  if (!profile.consent) return showError("Please tick the privacy confirmation in your profile.");
  busy(true);
  try {
    const d = await api("/api/report", { profile, request, diagnosis: $("#diagnosis").value.trim(), modalities: [...mods],
      symptoms: $("#symptoms").value.split(",").map(s => s.trim()).filter(Boolean) });
    session = d.session_id; versions = [{ instruction: "Original", d }]; active = 0; render();
  } catch (e) { showError(e.message); checkHealth(); } finally { busy(false); }
};
async function refine(instruction) {
  if (!session || !instruction.trim()) return; showError(""); busy(true);
  try { const d = await api("/api/refine", { session_id: session, instruction }); versions.push({ instruction, d }); active = versions.length - 1; $("#instruction").value = ""; render(); }
  catch (e) { showError(e.message); } finally { busy(false); }
}
$("#refineBtn").onclick = () => refine($("#instruction").value);
$("#instruction").onkeydown = e => { if (e.key === "Enter") refine(e.target.value); };
$$("[data-q]").forEach(b => b.onclick = () => refine(b.dataset.q));

function cited(text, sources) {
  const num = Object.fromEntries((sources || []).map((s, i) => [s.id, i + 1])), title = Object.fromEntries((sources || []).map(s => [s.id, s.title]));
  return esc(text).replace(/\s?\[(KB-[A-Z0-9\-]+)\]/g, (_, id) => num[id] ? `<sup class="cite" title="${esc(title[id])}">[${num[id]}]</sup>` : "");
}
const ICON = { copy: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/></svg>', pdf: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v12m0 0l-4-4m4 4l4-4M5 21h14"/></svg>',
  up: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M7 11v9H4v-9zM7 11l4-8c1.5 0 2.5 1 2.2 2.5L12.8 9H19a2 2 0 0 1 2 2.3l-1 7A2 2 0 0 1 18 20H7"/></svg>', down: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="transform:rotate(180deg)"><path d="M7 11v9H4v-9zM7 11l4-8c1.5 0 2.5 1 2.2 2.5L12.8 9H19a2 2 0 0 1 2 2.3l-1 7A2 2 0 0 1 18 20H7"/></svg>' };

function render() {
  const { d } = versions[active], r = d.report, L = d.language === "Spanish" ? ES : EN, S = r.sources || [];
  $("#empty").hidden = true; $("#results").hidden = false;
  $("#tabs").innerHTML = versions.length > 1 ? versions.map((v, i) => `<button class="${i === active ? "on" : ""}" data-i="${i}">${i ? esc(v.instruction.slice(0, 26)) : "Original"}</button>`).join("") : "";
  $$("#tabs button").forEach(b => b.onclick = () => { active = +b.dataset.i; render(); });
  const list = a => a && a.length ? `<ul>${a.map(x => `<li>${cited(x, S)}</li>`).join("")}</ul>` : "";
  const sec = (h, body, cls = "") => body ? `<section class="sec ${cls}"><h3>${h}</h3>${body}</section>` : "";
  const basis = { knowledge_base: "Based on curated references", general_knowledge: "Based on general medical knowledge", mixed: "References and general medical knowledge", none: "Not covered" }[r.knowledge_basis] || "";
  const pat = (r.symptom_patterns || []).length ? `<ul>${r.symptom_patterns.map(p => `<li>${esc(p.disease)}</li>`).join("")}</ul><p class="disc">Statistical co-occurrence in the dataset, not a diagnosis.</p>` : "";
  const unexp = (r.unexplained_conditions || []).length ? `<p>Not explained by the available data: ${r.unexplained_conditions.map(esc).join(", ")}.</p>` : "";
  $("#report").innerHTML =
    `<div class="rhead"><b>${L.report} · ${d.version > 1 ? "v" + d.version : "v1"}</b><div class="tools"><button class="ibtn" id="copy">${ICON.copy} Copy</button><button class="ibtn" id="pdf">${ICON.pdf} Save as PDF</button></div></div>` +
    (r.emergency ? `<div class="alert">Your question mentions possible emergency signs. Call your local emergency number or go to the nearest emergency department now.</div>` : "") +
    (r.notice ? `<div class="warnbar">${esc(r.notice)}</div>` : "") +
    (r.phi_redacted?.length ? `<div class="warnbar">Possible personal identifiers were removed before processing (${r.phi_redacted.map(esc).join(", ")}).</div>` : "") +
    sec(L.question, `<p>“${esc(r.question || "")}”</p>`, "qecho") +
    sec(L.answer, `<p class="answer">${cited(r.direct_answer, S)}</p><div class="badges"><span class="badge ${esc(r.confidence)}">Confidence: ${esc(r.confidence)}</span>${basis ? `<span class="badge">${basis}</span>` : ""}</div>`) +
    ((r.image_queries || []).length ? `<section class="sec" id="scans"><h3>${L.scans}</h3><div id="gallery"><p class="muted small"><span class="spinner"></span>Finding example scans…</p></div></section>` : "") +
    sec(L.summary, r.summary ? `<p>${cited(r.summary, S)}</p>` : "") +
    sec(L.findings, (r.key_findings || []).map(f => `<div class="finding"><span class="basis">${f.basis === "kb" ? "Referenced" : "General knowledge"}</span><b>${esc(f.term)}</b>${cited(f.explanation, S)}</div>`).join("")) +
    sec(L.images, ((r.images || []).length ? `<div class="figs">${r.images.map(i => `<figure class="fig">${i.svg}<figcaption><b>${esc(i.title)}.</b> ${esc(i.caption)}</figcaption></figure>`).join("")}</div>` : "") +
      ((r.image_links || []).length ? `<div class="imglinks">${r.image_links.map(l => `<a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.label)} ↗</a>`).join("")}</div>` : "")) +
    sec(L.steps, list(r.next_steps)) + sec(L.questions, list(r.questions_for_doctor)) +
    sec(L.cardio, `<p>${cited(r.cardiology_followup, S)}</p>`, "callout") + sec(L.patterns, pat) +
    sec(L.sources, S.length ? `<ul class="src">${S.map((s, i) => `<li><span class="n">${i + 1}</span><span>${esc(s.title)}</span></li>`).join("")}</ul>` : "") +
    sec(L.limits, `<details class="lim"><summary>Limits of the symptom data</summary><p>${esc(r.data_limitations)}</p>${unexp}</details>`) +
    `<section class="sec"><p class="disc">${esc(r.disclaimer)}</p></section>` +
    `<div class="foot"><span class="disc">Was this helpful?</span><button class="ibtn" data-fb="1" aria-label="Helpful">${ICON.up}</button><button class="ibtn" data-fb="-1" aria-label="Not helpful">${ICON.down}</button><span class="grow disc" id="fbmsg"></span></div>`;
  $$("[data-fb]").forEach(b => b.onclick = async () => { await api("/api/feedback", { session_id: d.session_id, version: d.version, rating: +b.dataset.fb, comment: "" }); $("#fbmsg").textContent = "Thank you for your feedback."; });
  $("#pdf").onclick = () => window.print();
  $("#copy").onclick = () => navigator.clipboard.writeText($("#report").innerText).then(() => { $("#copy").lastChild.textContent = " Copied"; });
  if ((r.image_queries || []).length) loadGallery(r.image_queries, d.session_id + ":" + d.version);
  $("#results").scrollIntoView({ behavior: "smooth", block: "start" });
}

let galToken = "";
async function loadGallery(queries, token) {
  galToken = token;
  const box = () => (galToken === token ? $("#gallery") : null);
  try {
    const g = await api("/api/images", { queries });
    const el = box(); if (!el) return;
    if (!g.groups.length) { el.innerHTML = `<p class="muted small">${g.reached ? "No matching openly licensed example scans were found for this topic." : "Could not load example scans right now (check your internet connection)."} Use the image library links below.</p>`; return; }
    el.innerHTML = `<div class="gtabs" role="tablist">${g.groups.map((x, i) => `<button type="button" class="${i ? "" : "on"}" data-g="${i}">${esc(x.label)} <span>${x.images.length}</span></button>`).join("")}</div>` +
      g.groups.map((x, i) => `<div class="gal" data-pane="${i}" ${i ? "hidden" : ""}>${x.images.map(im => `<figure class="scan"><a href="${esc(im.page)}" target="_blank" rel="noopener noreferrer"><img src="${esc(im.thumb)}" alt="${esc(im.title)}" loading="lazy" referrerpolicy="no-referrer"></a><figcaption><b>${esc(im.title)}</b><span>${esc(im.artist)} · ${esc(im.license)} · <a href="${esc(im.page)}" target="_blank" rel="noopener noreferrer">source</a></span></figcaption></figure>`).join("")}</div>`).join("") +
      `<p class="disc">Real, openly licensed teaching images from Wikimedia Commons, shown as examples of the condition. They are not your patient's scans; check each image's source page for details and licence terms.</p>`;
    $$("[data-g]", el).forEach(b => b.onclick = () => { $$("[data-g]", el).forEach(x => x.classList.toggle("on", x === b)); $$("[data-pane]", el).forEach(p => p.hidden = p.dataset.pane !== b.dataset.g); });
  } catch (e) { const el = box(); if (el) el.innerHTML = `<p class="muted small">Could not load example scans right now. Use the image library links below.</p>`; }
}

async function checkHealth() {
  const chip = $("#status"), txt = $("#statusText"), bar = $("#notice");
  try {
    const h = await api("/api/health");
    chip.className = "chip-status " + (h.ready ? "ok" : h.checking ? "" : "bad");
    if (h.checking) { txt.textContent = "Connecting…"; bar.hidden = true; setTimeout(checkHealth, 2500); return; }
    txt.textContent = h.ready ? `AI connected${h.model ? " · " + h.model : ""}` : h.demo_mode ? "Demo mode (no AI)" : "AI not connected";
    bar.hidden = h.ready;
    if (!h.ready) bar.textContent = h.demo_mode ? "Demo mode: answers come from a small built-in reference set only. Add an API key to the .env file for full answers." : (h.detail || "The AI service is not connected.");
  } catch { chip.className = "chip-status bad"; txt.textContent = "Server unreachable"; bar.hidden = false; bar.textContent = "Cannot reach the RadGuide server. Make sure it is running in your terminal."; }
}
$("#status").onclick = checkHealth;
syncProfileUI(); checkHealth();
