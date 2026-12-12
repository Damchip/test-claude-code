const $ = (s) => document.querySelector(s);
/* outil en ligne relié au PC atelier : les fichiers des fiches restent sur le PC, on les lui demande */
const DISTANTS = document.body.dataset.distants === "1";
const drop = $("#drop"), fileInput = $("#file");

drop.addEventListener("click", () => fileInput.click());
["dragover", "dragenter"].forEach(e =>
  drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(e =>
  drop.addEventListener(e, ev => { ev.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", ev => { if (ev.dataTransfer.files[0]) upload(ev.dataTransfer.files[0]); });
fileInput.addEventListener("change", () => { if (fileInput.files[0]) upload(fileInput.files[0]); });

const STATUS = {
  a_confirmer: ["À confirmer", "warn"],
  testee: ["Testée", "ok"],
  validee_client: ["Validée client", "ok"],
};

async function upload(file) {
  $("#results").innerHTML = `<div class="empty"><span class="spin"></span> Analyse en cours…</div>`;
  $("#fileMeta").classList.add("hidden");
  const fd = new FormData();
  fd.append("file", file);
  // chemin : champ manuel sinon chemin relatif (dossier déposé) sinon nom
  const relpath = $("#relpath").value.trim() || file.webkitRelativePath || file.name;
  fd.append("relpath", relpath);
  const r = await fetch("/analyze", { method: "POST", body: fd });
  const data = await r.json();
  if (data.error) { $("#results").innerHTML = `<div class="empty">${data.error}</div>`; return; }
  window.lastIncoming = data.incoming;
  window.lastClientFile = file;
  renderMeta(data);
  renderResults(data);
  enableChat();
  askAI("");                       // synthèse automatique
}

function renderMeta(d) {
  const m = $("#fileMeta");
  const inc = d.incoming;
  const head = [];
  if (inc.platform) head.push(`<span class="chip hl">${esc(inc.platform)}${inc.platform_confirmed ? " ✓" : ""}</span>`);
  else if (inc.platform_bibliotheque) head.push(`<span class="chip" title="Non lu dans le fichier : repris de la fiche identique / très proche de la bibliothèque">${esc(inc.platform_bibliotheque)} · d'après la bibliothèque</span>`);
  if (inc.manufacturer) head.push(`<span class="chip hl">${esc(inc.manufacturer)}</span>`);
  const ids = (inc.typed_candidates || []).slice(0, 6)
    .map(c => `<span class="chip" title="${esc(c.type)} · ${esc(c.family)} · confiance ${Math.round(c.confidence*100)}%">${esc(c.value)}</span>`)
    .join("") || '<span class="muted">aucun identifiant détecté</span>';
  const nm = inc.name_meta || {};
  const nmBits = [nm.brand, nm.vehicle, nm.solution_type].filter(Boolean);
  const nameLine = nmBits.length
    ? `<br>D'après le nom : ${nmBits.map(x => `<span class="chip soft">${esc(x)}</span>`).join(" ")}` : "";
  const hdr = inc.header_len
    ? `<br>Header programmeur : <span class="chip soft">${inc.header_tool || "outil"} · ${inc.header_len} o retiré(s) · corps ${(inc.body_size || 0).toLocaleString("fr")} o</span>`
    : "";
  m.innerHTML = `Fichier <b>${esc(d.filename)}</b> · ${inc.size.toLocaleString("fr")} octets ·
    sha256 ${esc((inc.sha256 || "").slice(0, 12))}…${hdr}<br>
    ${head.length ? "ECU : " + head.join(" ") + "<br>" : ""}
    Identifiants : ${ids}${nameLine}`;
  m.classList.remove("hidden");
}

function typeAtomsOf(m) {
  if (m && m.type_atoms && m.type_atoms.length) return m.type_atoms;
  return String((m && m.solution_type) || "").split(/\s*\+\s*/).map(s => s.trim()).filter(Boolean);
}

function renderResults(d) {
  window.lastMatches = d.matches;
  window.lastDbSize = d.db_size;
  window.matchTypeFilter = null;
  paintMatches();
}

function paintMatches() {
  const box = $("#results");
  const all = window.lastMatches || [];
  if (!all.length) {
    box.innerHTML = `<div class="empty">Aucune solution similaire dans la base (${window.lastDbSize || 0} entrées).<br>
      Nouveau dossier à traiter.</div>
      <div class="saverow"><button id="saveBtn">+ Enregistrer comme solution</button>
        <button id="dosFromSearch" class="ghost">Ouvrir un dossier client</button></div>`;
    $("#saveBtn").onclick = openModal;
    $("#dosFromSearch").onclick = () => openDossierFromSearch();
    return;
  }
  const incoming = window.lastIncoming || {};
  const want = incoming.wanted_types || (incoming.name_meta && incoming.name_meta.solution_type
    ? typeAtomsOf({ solution_type: incoming.name_meta.solution_type }) : []);
  const atoms = [];
  for (const m of all) for (const a of typeAtomsOf(m)) if (!atoms.includes(a)) atoms.push(a);
  const filter = window.matchTypeFilter;
  const list = filter ? all.filter(m => typeAtomsOf(m).includes(filter)) : all;
  const chips = atoms.map(a =>
    `<button type="button" class="chip ${filter === a ? "hl" : (want.includes(a) ? "soft" : "")}" data-atom="${esc(a)}">${esc(a)}</button>`
  ).join(" ");
  const asked = want.length
    ? `<span class="muted small">D'après le nom : ${want.map(esc).join(", ")}</span>` : "";
  const combinable = list.filter(m => m.exact || m.same_stock || m.calibration_exact);
  const comboBar = combinable.length > 1
    ? `<div class="combo-bar">
        <button type="button" id="comboAll" class="ghost sm">Tout cocher (même stock)</button>
        <button type="button" id="comboPatch" class="patchbtn">⚙ Combiner et auto-patch (${combinable.length})</button>
        <span class="muted small">Stage 1 + FAP + E85… un seul BIN, conflits signalés</span>
      </div>` : "";
  box.innerHTML =
    `<div class="typechips">${chips}${filter ? ` <button type="button" class="chip" data-atom="">toutes</button>` : ""} ${asked}</div>` +
    comboBar +
    list.map((m, i) => {
    const [lbl, cls] = STATUS[m.tested_status] || [m.tested_status, ""];
    const pct = Math.round(m.score * 100);
    const atomsL = typeAtomsOf(m).map(a => `<span class="chip soft">${esc(a)}</span>`).join(" ");
    const stock = (m.exact || m.same_stock)
      ? `<span class="okmark">même stock</span>` : "";
    return `<div class="card ${i === 0 && !filter ? "best" : ""}">
      <div class="bar"><i style="height:${pct}%"></i></div>
      <div class="score">${pct}<small>SCORE</small></div>
      <div class="card-body">
        <h4>${esc(m.vehicle_label) || "(véhicule non libellé)"} <span class="badge ${cls}">${esc(lbl)}</span> ${stock}</h4>
        <div class="muted">${atomsL || esc(m.solution_type) || "type non précisé"}${m.ecu_version ? " · " + esc(m.ecu_version) : ""}</div>
        <div class="why">${esc(m.reason)}</div>
        ${m.solution_file ? `
        <div class="solfile" title="${esc(m.solution_file)}">📄 ${esc(m.solution_file.split(/[\\/]/).pop())}</div>
        <div class="solactions">
          ${DISTANTS ? `<button type="button" class="dlbtn" data-distant="${m.id}">⬇ Télécharger la solution (depuis le PC)</button>` : `
          <label class="patch-chk combo-chk"><input type="checkbox" class="combo-id" value="${m.id}" ${(m.exact || m.same_stock || m.calibration_exact) ? "checked" : ""}> combiner</label>
          <a class="dlbtn" href="/solution/file?id=${m.id}">⬇ Télécharger la solution</a>
          <button class="patchbtn" data-patch="${m.id}">⚙ Auto-patch</button>`}
          <button class="ghost sm" data-dos="${m.id}">Dossier client</button>
          ${m.exact ? `<span class="okmark">✓ stock identique — prête à livrer</span>`
                    : `<span class="warnmark">⚠ base similaire — à vérifier avant flash</span>`}
        </div>` : ""}
      </div>
    </div>`;
  }).join("") +
  `<div class="saverow"><button id="saveBtn" class="ghost">+ Enregistrer ce fichier comme nouvelle solution</button>
    <button id="dosFromSearch" class="ghost">Ouvrir un dossier client</button></div>`;
  $("#saveBtn").onclick = openModal;
  $("#dosFromSearch").onclick = () => openDossierFromSearch();
  box.querySelectorAll(".patchbtn").forEach(b => {
    b.onclick = () => autoPatchFromMatch(b.dataset.patch);
  });
  box.querySelectorAll("[data-dos]").forEach(b => {
    b.onclick = () => openDossierFromSearch(b.dataset.dos);
  });
  box.querySelectorAll(".typechips [data-atom]").forEach(b => {
    b.onclick = () => {
      const a = b.getAttribute("data-atom") || "";
      window.matchTypeFilter = a || null;
      paintMatches();
    };
  });
  const comboAll = $("#comboAll");
  if (comboAll) comboAll.onclick = () => {
    box.querySelectorAll(".combo-id").forEach(c => { c.checked = true; });
  };
  const comboPatch = $("#comboPatch");
  if (comboPatch) comboPatch.onclick = () => {
    const ids = [...box.querySelectorAll(".combo-id:checked")].map(c => c.value);
    autoPatchFromMatch(ids.join(","));
  };
  const hit = list.find(m => m.stock_sha256 || m.ecu_version);
  if (hit) loadStockHistory(hit.stock_sha256 || "", hit.ecu_version || "", box);
}

async function loadStockHistory(sha, ecu, box) {
  try {
    const d = await (await fetch(`/history?sha=${encodeURIComponent(sha || "")}&ecu=${encodeURIComponent(ecu || "")}`)).json();
    const jobs = d.jobs || [];
    if (!jobs.length) return;
    const html = jobs.slice(0, 8).map(j => {
      const when = j.when ? new Date(j.when * 1000).toLocaleString("fr") : "";
      const dos = j.dossier_id ? ` dossier #${j.dossier_id}` : "";
      return `<li>${esc(when)} — ${esc(j.label || "?")} · ${esc(j.verdict || "")}${dos}</li>`;
    }).join("");
    const bar = document.createElement("div");
    bar.className = "combo-bar";
    bar.innerHTML = `<b>Déjà livré sur ce stock</b><ul class="combo-list">${html}</ul>`;
    box.insertBefore(bar, box.firstChild);
  } catch (e) { /* silencieux */ }
}

/* ---- Assistant ---- */
function enableChat() { $("#q").disabled = false; $("#ask").disabled = false; }
function addMsg(text, who) {
  const c = $("#chat");
  if (c.querySelector(".center")) c.innerHTML = "";
  const div = document.createElement("div");
  div.className = "msg " + who;
  div.textContent = text;
  c.appendChild(div); c.scrollTop = c.scrollHeight;
  return div;
}
async function askAI(question) {
  if (question) addMsg(question, "me");
  const loading = addMsg("…", "ai");
  loading.innerHTML = '<span class="spin"></span>';
  const r = await fetch("/chat", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  const d = await r.json();
  loading.textContent = d.text || d.error || "—";
}
$("#ask").onclick = () => { const q = $("#q").value.trim(); if (q) { askAI(q); $("#q").value = ""; } };
$("#q").addEventListener("keydown", e => { if (e.key === "Enter") $("#ask").click(); });

/* ---- Enregistrement ---- */
function openModal() {
  const inc = window.lastIncoming || {};
  const nm = inc.name_meta || {};
  $("#m_label").value = [nm.brand, nm.vehicle].filter(Boolean).join(" ");
  $("#m_ecu").value = inc.best_ecu_version || "";
  $("#m_platform").value = inc.platform || inc.platform_bibliotheque || "";
  $("#m_type").value = nm.solution_type || "";
  $("#modal").classList.remove("hidden");
}
$("#m_cancel").onclick = () => $("#modal").classList.add("hidden");
$("#m_save").onclick = async () => {
  const body = {
    vehicle_label: $("#m_label").value, ecu_version: $("#m_ecu").value,
    ecu_platform: $("#m_platform").value,
    solution_type: $("#m_type").value, tested_status: $("#m_status").value,
    notes: $("#m_notes").value,
  };
  const r = await fetch("/save", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const d = await r.json();
  if (d.ok) { $("#dbSize").textContent = d.db_size; $("#modal").classList.add("hidden");
    ["m_label","m_ecu","m_platform","m_type","m_notes"].forEach(id => $("#"+id).value = ""); }
};

/* ===================== Onglets ===================== */
function esc(s){return (s==null?"":String(s)).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}

let DM_SANS_CHARGER = false;      // l'onglet Damos s'ouvre sans recharger sa liste : celui qui l'ouvre s'en charge (demande du fileservice)
function showView(v) {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("active", x.dataset.view === v));
  ["search", "solutions", "import", "viz", "damos", "patch", "batch", "dash", "jobs", "inbox", "enligne", "fs", "clients", "inspect"].forEach(name => {
    const el = document.getElementById("view-" + name);
    if (el) el.classList.toggle("hidden", name !== v);
  });
  if (v === "solutions") { loadSolutions(); stCharger(); }
  if (v === "viz") initViz();
  if (v === "damos" && !DM_SANS_CHARGER) loadDamos();
  if (v === "patch") initPatch();
  if (v === "dash") initDash();
  if (v === "jobs" && !window.openingDos) loadJobs();
  if (v === "inbox") loadInbox();
  if (v === "clients") { loadClients(); loadSmtp(); }
  if (v === "enligne") { loadEnLigne(); loadElReglages(); }
  if (v === "fs") { loadFs(); loadFsReglages(); loadFsBackups(false); loadFsSynthese(); loadFsSante(); loadFsStats(); loadModeles(); loadEquipe(); loadJournal(); loadMaj(); loadPasserelle(); }
}
document.querySelectorAll(".tab").forEach(t => { t.onclick = () => showView(t.dataset.view); });

/* ----- Tables touchées par les fiches : nommées par les Damos de la bibliothèque (PC de l'atelier, sans IA) ----- */
const ST = { etat: null, enCours: false, stop: false, filtre: "" };
const stS = n => n > 1 ? "s" : "";

async function stCharger() {
  if (!$("#st_bloc") || ST.enCours) return;
  try {
    const r = await fetch("/solutions/tables"), d = await r.json();
    if (!r.ok || !d.disponible) { $("#st_bloc").classList.add("hidden"); return; }
    ST.etat = d; $("#st_bloc").classList.remove("hidden"); stAfficher();
  } catch (e) { $("#st_bloc").classList.add("hidden"); }
}

function stAfficher() {
  const d = ST.etat;
  if (!d) return;
  const lues = d.lisibles - d.a_faire.length, sans = d.sans_damos.reduce((n, x) => n + x.fiches, 0);
  $("#st_resume").textContent = d.lisibles ? `— ${d.reconnues.length} fiche${stS(d.reconnues.length)} reconnue${stS(d.reconnues.length)} sur ${d.lisibles}` + (d.a_faire.length ? `, ${d.a_faire.length} à lire` : "") : "";
  $("#st_lancer").classList.toggle("hidden", ST.enCours || !d.a_faire.length);
  $("#st_lancer").textContent = `Reconnaître les tables (${d.a_faire.length} fiche${stS(d.a_faire.length)} à lire)`;
  $("#st_stop").classList.toggle("hidden", !ST.enCours);
  $("#st_oublier").classList.toggle("hidden", ST.enCours || !lues);
  const f = ST.filtre.trim().toLowerCase();
  const garde = e => !f || String(e.label).toLowerCase().includes(f) || e.cartes.some(c => (c.nom + " " + c.desc).toLowerCase().includes(f));
  const vues = d.reconnues.filter(garde);
  const signe = v => v == null ? "" : (v > 0 ? "+" : "") + (+v.toFixed(Math.abs(v) < 10 ? 1 : 0)) + " %";
  $("#st_corps").innerHTML = `<p class="small">${d.total} fiche${stS(d.total)} dans la base : <b>${d.lisibles}</b> lisible${stS(d.lisibles)}
      (${d.hors_catalogue} d'une autre prestation et ${d.sans_fichiers} sans leurs fichiers sur ce PC sont laissées de côté) · ${d.damos} Damos dans la bibliothèque.</p>`
    + (!d.damos ? '<p class="muted small">Ta bibliothèque de Damos est vide : importe un Damos dans l\'onglet Damos, les fiches de son calculateur seront nommées.</p>' : "")
    + (d.sans_damos.length ? `<details class="st-sans"${d.reconnues.length ? "" : " open"}><summary><b>${sans}</b> fiche${stS(sans)} sans Damos — les calculateurs à couvrir en premier</summary>
        <table class="dm-table"><thead><tr><th>Plateforme de la fiche</th><th>Fiches</th></tr></thead><tbody>`
        + d.sans_damos.map(x => `<tr><td>${esc(x.plateforme)}</td><td>${x.fiches}</td></tr>`).join("") + `</tbody></table>
        <p class="muted small">Aucun Damos de ta bibliothèque ne ressemble à l'ORI de ces fiches. Importer le Damos (ou l'A2L) d'un de ces calculateurs suffit : relance ensuite la reconnaissance.</p></details>` : "")
    + (d.non_lues.length ? `<details class="st-sans"><summary>${d.non_lues.length} fiche${stS(d.non_lues.length)} avec un Damos, mais sans carte nommée</summary><ul class="small">`
        + d.non_lues.map(x => `<li>${esc(x.label)} <span class="muted">(${esc(x.type)})</span> — ${esc(x.raison)}</li>`).join("") + "</ul></details>" : "")
    + (d.tables.length ? `<details class="st-sans"><summary>Les tables les plus touchées, par prestation</summary>` + d.tables.map(t => `<p class="small"><b>${esc(t.type)}</b> — ${t.fiches} fiche${stS(t.fiches)}</p>
        <table class="dm-table"><thead><tr><th>Carte</th><th>Description</th><th>Fiches</th></tr></thead><tbody>`
        + t.cartes.slice(0, 40).map(c => `<tr><td class="dm-nom">${esc(c.nom)}</td><td>${esc(c.desc)}</td><td>${c.fiches} / ${t.fiches}</td></tr>`).join("") + "</tbody></table>").join("") + "</details>" : "")
    + (d.reconnues.length ? `<div class="patch-row"><input type="search" id="st_filtre" placeholder="Filtrer : véhicule, nom ou description de carte" value="${esc(ST.filtre)}" autocomplete="off">
        <span class="muted small">${vues.length} fiche${stS(vues.length)}</span></div>
        <table class="dm-table st-fiches"><thead><tr><th>Fiche</th><th>Prestation</th><th>Damos</th><th>Confiance</th><th>Cartes touchées</th><th>Hors cartes</th></tr></thead><tbody>`
        + vues.slice(0, 200).map(e => `<tr><td>${esc(e.label)}${e.version ? ` <span class="muted small">${esc(e.version)}</span>` : ""}</td><td>${esc(e.type)}</td><td>${esc(e.damos_titre)}</td>
          <td>${e.niveau === "sur" ? `<span class="badge ok" title="L'ORI est du calculateur de ce Damos (${e.score} % de ses repères)">même calculateur</span>`
            : `<span class="badge" title="Calculateur parent seulement (${e.score} % des repères du Damos) : les cartes sont retrouvées par leur contenu ou leurs axes. À vérifier.">par ressemblance · ${e.score} %</span>`}</td>
          <td><details><summary>${e.cartes.length} carte${stS(e.cartes.length)}</summary>` + e.cartes.map(c => `<div class="small"><span class="dm-nom">${esc(c.nom)}</span> <span class="muted">${esc(c.desc)}</span>
            — ${c.cellules} / ${c.total} cellule${stS(c.total)}${c.pct_med != null ? `, ${signe(c.pct_med)} (médiane)` : ""}</div>`).join("") + `</details></td>
          <td class="muted small" title="Octets que le MOD change en dehors des cartes retrouvées : checksums, zones que le Damos ne décrit pas, cartes non retrouvées">${e.hors_cartes} / ${e.octets_differents} octet${stS(e.octets_differents)}</td></tr>`).join("")
        + "</tbody></table>" : "");
}

async function stLancer() {
  if (ST.enCours || !ST.etat) return;
  const file = ST.etat.a_faire.slice(), total = file.length;
  ST.enCours = true; ST.stop = false; stAfficher();
  let reconnues = 0, erreurs = 0;
  while (file.length && !ST.stop) {
    const id = file.shift();
    $("#st_out").textContent = `Lecture… ${total - file.length} / ${total} fiches (${reconnues} reconnue${stS(reconnues)})`;
    try {
      const r = await postJSON(`/solutions/tables/${id}`, {});
      if (r.niveau && r.cartes) reconnues++;
    } catch (e) { erreurs++; }
  }
  ST.enCours = false;
  $("#st_out").textContent = `${total - file.length} fiche${stS(total - file.length)} lue${stS(total - file.length)}, ${reconnues} reconnue${stS(reconnues)}` + (erreurs ? `, ${erreurs} illisible${stS(erreurs)}` : "") + (ST.stop && file.length ? " — arrêté à ta demande." : ".");
  await stCharger();
}

document.addEventListener("DOMContentLoaded", () => {
  if (!$("#st_bloc")) return;
  $("#st_lancer").onclick = stLancer;
  $("#st_stop").onclick = () => { ST.stop = true; };
  $("#st_oublier").onclick = async () => {
    if (!confirm("Oublier toutes les tables reconnues ? Les fiches ne sont pas touchées ; il faudra relancer la reconnaissance.")) return;
    try { await postJSON("/solutions/tables/oublier", {}); $("#st_out").textContent = ""; await stCharger(); } catch (e) { $("#st_out").textContent = e.message; }
  };
  $("#st_corps").addEventListener("input", e => {
    if (e.target.id !== "st_filtre") return;
    ST.filtre = e.target.value; const pos = e.target.selectionStart;
    stAfficher();
    const c = $("#st_filtre"); if (c) { c.focus(); c.setSelectionRange(pos, pos); }
  });
});

/* Lancer l'auto-patch depuis un résultat de recherche */
async function autoPatchFromMatch(id) {
  if (!window.lastClientFile) {
    alert("Dépose d'abord un fichier client dans l'onglet Recherche.");
    return;
  }
  await initPatch();
  showView("patch");
  const first = String(id).split(",")[0];
  choisirSolutionPatch(first, true);
  await analyzePatch(window.lastClientFile, String(id));
}

/* ===================== Import complet en tâche de fond (grande bibliothèque) ===================== */
function duree(sec) {
  if (sec == null) return "…";
  if (sec < 60) return `${sec} s`;
  const h = Math.floor(sec / 3600), m = Math.round((sec % 3600) / 60);
  return h ? `${h} h ${String(m).padStart(2, "0")}` : `${m} min`;
}
let IMP_COMPLET_TIMER = null;
async function suivreImportComplet() {
  let e;
  try { e = await (await fetch("/import/complet")).json(); } catch (err) { return; }
  const actif = e.actif;
  $("#impCompletGo").classList.toggle("hidden", actif);
  $("#impCompletStop").classList.toggle("hidden", !actif);
  if (e.base != null && $("#dbSize")) $("#dbSize").textContent = e.base;
  if (!e.etat) { $("#impCompletEtat").classList.add("hidden"); return; }
  $("#impCompletEtat").classList.remove("hidden");
  const pct = e.total ? Math.round(100 * e.index / e.total) : 0;
  $("#impCompletBar").style.width = pct + "%";
  const c = e.counts || {};
  const libelles = { exploration: "Exploration du dossier…", import: "Import en cours", termine: "Terminé", arrete: "Arrêté",
    interrompu: "Interrompu (outil fermé) — clique « Importer tout le dossier » pour reprendre", erreur: "Erreur" };
  $("#impCompletTexte").innerHTML = `<b>${esc(libelles[e.etat] || e.etat)}</b>`
    + (e.total ? ` · ${e.index} / ${e.total} (${pct} %) · <b>${c.added || 0}</b> ajoutée(s) · ${e.deja || 0} déjà en base · ${c.dup || 0} doublon(s) · ${c.errors || 0} erreur(s)` : "")
    + (actif && e.etat === "import" ? ` · temps restant ≈ <b>${duree(e.reste_s)}</b>${e.vitesse ? ` (${e.vitesse} fichier(s)/s)` : ""}` : "")
    + `<br><span class="muted">${esc(e.root || "")}${e.message ? " — " + esc(e.message) : ""}</span>`;
  const errs = e.erreurs || [];
  $("#impCompletErreursBloc").classList.toggle("hidden", !errs.length);
  $("#impCompletErreurs").innerHTML = errs.slice(-50).reverse().map(x => `<div><code>${esc(x.dossier || "")}</code> — ${esc(x.erreur || "")}</div>`).join("");
  if (actif && !IMP_COMPLET_TIMER) IMP_COMPLET_TIMER = setInterval(suivreImportComplet, 1500);
  if (!actif && IMP_COMPLET_TIMER) {
    clearInterval(IMP_COMPLET_TIMER); IMP_COMPLET_TIMER = null;
    if (e.etat === "termine") { vizSolLoaded = false; patchSolLoaded = false; }
  }
}
if ($("#impCompletGo")) {
  $("#impCompletGo").onclick = async () => {
    const path = $("#imp_path").value.trim();
    if (!path) { alert("Indique le dossier de la bibliothèque (ex : D:\\OneDrive E85\\OneDrive\\CARTOS)."); return; }
    try {
      await postJSON("/import/complet", { path, status: $("#imp_status").value, reprendre: !$("#impCompletZero").checked });
      suivreImportComplet();
    } catch (err) { alert(err.message); }
  };
  $("#impCompletStop").onclick = async () => { await postJSON("/import/complet/arreter", {}); suivreImportComplet(); };
  suivreImportComplet();
}

/* ===================== Import depuis l'interface (flux temps réel) ===================== */
const IMP_STATE = { "nouveau": "ok", "ajouté": "ok", "doublon": "", "erreur": "danger" };
let impES = null;
$("#imp_preview").onclick = () => runImport(true);
$("#imp_run").onclick = () => runImport(false);
$("#imp_browse").onclick = async () => {
  const btn = $("#imp_browse");
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = "…";
  try {
    const r = await fetch("/pick-folder", { method: "POST" });
    const d = await r.json();
    if (d.path) { $("#imp_path").value = d.path; refreshLastScan(); }
    else if (d.error) alert(d.error);
  } catch (e) {
    alert("Sélecteur indisponible. Tape le chemin à la main.");
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
};

async function refreshLastScan() {
  const path = $("#imp_path").value.trim();
  const el = $("#imp_lastscan");
  if (!path) { el.textContent = ""; return; }
  try {
    const r = await fetch("/scan-info", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    });
    const d = await r.json();
    el.textContent = d.last_scan ? `— dernier scan : ${d.last_scan}` : "— jamais scanné";
  } catch (e) { el.textContent = ""; }
}
$("#imp_path").addEventListener("change", refreshLastScan);

function showProgress(done, total) {
  $("#imp_progress").classList.remove("hidden");
  const pct = total ? Math.round(done / total * 100) : 0;
  $("#imp_bar").style.width = pct + "%";
  $("#imp_ptext").textContent = total ? `${done} / ${total} dossiers` : "préparation…";
}
function hideProgress() { $("#imp_progress").classList.add("hidden"); }

function liveSummary(c, dry) {
  $("#imp_summary").innerHTML = dry
    ? `<b>${c.new}</b> nouvelle(s) · ${c.dup} déjà en base${c.errors ? " · " + c.errors + " erreur(s)" : ""}`
    : `<b>${c.added}</b> ajoutée(s) · ${c.dup} doublon(s)${c.errors ? " · " + c.errors + " erreur(s)" : ""}`;
}

function appendImportRow(e) {
  const box = $("#imp_results");
  if (box.querySelector(".empty")) box.innerHTML = "";
  const div = document.createElement("div");
  div.className = "sol-row";
  if (e.state === "erreur") {
    div.innerHTML = `<div class="sol-main"><div class="sol-title">
      <span class="badge danger">erreur</span> ${esc(e.folder)}</div>
      <div class="sol-sub">${esc(e.error || "")}</div></div>`;
  } else {
    const cls = IMP_STATE[e.state] || "";
    const sub = [e.type, e.platform, e.ecu].filter(Boolean).map(esc).join(" · ");
    div.innerHTML = `<div class="sol-main">
      <div class="sol-title">${esc(e.vehicle) || esc(e.folder) || "(dossier)"}
        <span class="badge ${cls}">${esc(e.state)}</span></div>
      <div class="sol-sub">${sub || '<span class="muted">—</span>'}</div>
      <div class="sol-notes">📁 ${esc(e.folder)} · original : ${esc(e.original)} → solution : ${esc(e.solution) || "(aucune)"}</div>
    </div>`;
  }
  box.appendChild(div);
}

function runImport(dry) {
  const path = $("#imp_path").value.trim();
  if (!path) { $("#imp_results").innerHTML = `<div class="empty">Indique un dossier.</div>`; return; }
  if (impES) { impES.close(); impES = null; }
  $("#imp_run").classList.add("hidden");
  $("#imp_results").innerHTML = "";
  $("#imp_summary").textContent = (dry ? "Analyse" : "Import") + " en cours…";
  showProgress(0, 0);

  const qs = new URLSearchParams({ path, status: $("#imp_status").value, dry_run: dry,
                                   incremental: $("#imp_incremental").checked });
  impES = new EventSource("/import/stream?" + qs.toString());

  impES.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.event === "error") {
      impES.close(); hideProgress();
      $("#imp_results").innerHTML = `<div class="empty">${esc(ev.error)}</div>`;
      return;
    }
    if (ev.event === "start") { showProgress(0, ev.total); return; }
    if (ev.event === "item") {
      showProgress(ev.index, ev.total);
      appendImportRow(ev.entry);
      liveSummary(ev.counts, dry);
      return;
    }
    if (ev.event === "done") {
      impES.close(); impES = null; hideProgress();
      const c = ev.counts;
      $("#dbSize").textContent = ev.db_size;
      $("#imp_summary").innerHTML = dry
        ? `<b>${c.new}</b> nouvelle(s) à ajouter · ${c.dup} déjà en base${c.errors ? " · " + c.errors + " erreur(s)" : ""}. Vérifie puis « Importer maintenant ».`
        : `✓ <b>${c.added}</b> solution(s) ajoutée(s) · ${c.dup} doublon(s)${c.errors ? " · " + c.errors + " erreur(s)" : ""}`;
      $("#imp_run").classList.toggle("hidden", !(dry && c.new > 0));
      if (!dry) refreshLastScan();
    }
  };
  impES.onerror = () => { if (impES) { impES.close(); impES = null; } hideProgress(); };
}

/* ===================== Traitement par lot ===================== */
let batchES = null;
const BATCH_STATE = { patche: "ok", a_verifier: "warn", incompatible: "danger",
                      sans_solution: "", erreur: "danger" };
const BATCH_LABEL = { patche: "patché", a_verifier: "à vérifier",
                      incompatible: "incompatible", sans_solution: "sans solution", erreur: "erreur" };

$("#batch_browse").onclick = async () => {
  const btn = $("#batch_browse");
  const label = btn.textContent;
  btn.disabled = true; btn.textContent = "…";
  try {
    const r = await fetch("/pick-folder", { method: "POST" });
    const d = await r.json();
    if (d.path) $("#batch_path").value = d.path;
    else if (d.error) alert(d.error);
  } catch (e) { alert("Sélecteur indisponible. Tape le chemin à la main."); }
  finally { btn.disabled = false; btn.textContent = label; }
};

function showBatchProgress(done, total) {
  $("#batch_progress").classList.remove("hidden");
  const pct = total ? Math.round(done / total * 100) : 0;
  $("#batch_bar").style.width = pct + "%";
  $("#batch_ptext").textContent = total ? `${done} / ${total} fichier(s)` : "préparation…";
}
function hideBatchProgress() { $("#batch_progress").classList.add("hidden"); }

function batchSummary(c) {
  $("#batch_summary").innerHTML =
    `<b>${c.patche}</b> patché(s) · ${c.a_verifier} à vérifier · `
    + `${c.incompatible} incompatible(s) · ${c.sans_solution} sans solution`
    + (c.erreur ? ` · ${c.erreur} erreur(s)` : "");
}

function appendBatchRow(e) {
  const box = $("#batch_results");
  if (box.querySelector(".empty")) box.innerHTML = "";
  const div = document.createElement("div");
  div.className = "sol-row";
  const cls = BATCH_STATE[e.statut] || "";
  const lbl = BATCH_LABEL[e.statut] || e.statut;
  const sub = [e.solution, e.plateforme, e.fabricant].filter(Boolean).map(esc).join(" · ");
  const zonesInfo = e.zones ? ` · ${e.zones} zone(s) · ${e.octets_modifies} octet(s) modifié(s)` : "";
  div.innerHTML = `<div class="sol-main">
    <div class="sol-title">${esc(e.fichier)} <span class="badge ${cls}">${esc(lbl)}</span></div>
    <div class="sol-sub">${sub || '<span class="muted">—</span>'}${zonesInfo}</div>
    <div class="sol-notes">${esc(e.detail || "")}${e.sortie ? " · 📄 " + esc(e.sortie) : ""}</div>
  </div>`;
  box.appendChild(div);
}

$("#batch_run").onclick = () => {
  const path = $("#batch_path").value.trim();
  if (!path) { $("#batch_results").innerHTML = `<div class="empty">Indique un dossier.</div>`; return; }
  if (!confirm("Le traitement va analyser tous les fichiers du dossier et générer "
    + "automatiquement les fichiers patchés pour les correspondances « propres ». "
    + "Les fichiers sources ne sont jamais modifiés. Continuer ?")) return;
  if (batchES) { batchES.close(); batchES = null; }
  $("#batch_run").disabled = true;
  $("#batch_results").innerHTML = "";
  $("#batch_summary").textContent = "Traitement en cours…";
  showBatchProgress(0, 0);

  const qs = new URLSearchParams({ path, min_score: $("#batch_score").value,
                                   apply_clean: $("#batch_apply").checked });
  batchES = new EventSource("/batch/stream?" + qs.toString());

  batchES.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.event === "error") {
      batchES.close(); hideBatchProgress(); $("#batch_run").disabled = false;
      $("#batch_results").innerHTML = `<div class="empty">${esc(ev.error)}</div>`;
      return;
    }
    if (ev.event === "start") { showBatchProgress(0, ev.total); return; }
    if (ev.event === "item") {
      showBatchProgress(ev.index + 1, ev.total);
      appendBatchRow(ev.entry);
      batchSummary(ev.counts);
      return;
    }
    if (ev.event === "done") {
      batchES.close(); batchES = null; hideBatchProgress(); $("#batch_run").disabled = false;
      batchSummary(ev.counts);
      $("#batch_summary").innerHTML += ev.counts.patche
        ? `<br><span class="muted small">Fichiers patchés dans : <code>${esc(ev.out_dir)}</code>. `
          + "Vérifie les checksums avant de flasher.</span>"
        : "";
    }
  };
  batchES.onerror = () => { if (batchES) { batchES.close(); batchES = null; } hideBatchProgress(); $("#batch_run").disabled = false; };
};

/* ===================== Gestion des solutions ===================== */
let solTimer = null;
window.allSolutions = [];
window.solDim = "type";
window.solCat = null;

const SOL_DIM_EMPTY = "(non défini)";

$("#solSearch").addEventListener("input", () => {
  clearTimeout(solTimer);
  solTimer = setTimeout(applyFilters, 150);
});
$("#solDim").addEventListener("change", () => {
  window.solDim = $("#solDim").value;
  window.solCat = null;
  applyFilters();
});
$("#solDim2").addEventListener("change", applyFilters);
$("#solRepair").onclick = async () => {
  $("#solRepair").textContent = "Réparation…"; $("#solRepair").disabled = true;
  try {
    const r = await fetch("/solutions/backfill_originals", { method: "POST" });
    const d = await r.json();
    alert(`Réparation terminée :\n${d.fixed} lien(s) original reconstruit(s)\n`
      + `${d.missing} fichier(s) original introuvable(s) sur le disque\n`
      + `${d.checked} fiche(s) sans original vérifiée(s)`);
  } catch (e) { alert("Erreur : " + e.message); }
  $("#solRepair").textContent = "Réparer les liens"; $("#solRepair").disabled = false;
  vizSolLoaded = false;
};

$("#solRelabel").onclick = async () => {
  if (!confirm("Relire type, plateforme et libellé depuis les chemins (original + solution) ?\nLes champs déjà remplis ne sont pas écrasés, sauf les plateformes-bruit (dMe…) et les libellés visiblement faux.")) return;
  $("#solRelabel").textContent = "Lecture…"; $("#solRelabel").disabled = true;
  try {
    const d = await (await fetch("/solutions/backfill_metadata", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force: false }),
    })).json();
    alert(`Fiches relues :\n${d.types} type(s) rempli(s)\n`
      + `${d.platforms} plateforme(s) corrigée(s)\n`
      + `${d.labels} libellé(s) corrigé(s)\n`
      + `${d.manufacturers} fabricant(s) rempli(s)\n`
      + `${d.junk} fiche(s) suspecte(s) (.cache…) étiquetée(s)\n`
      + `${d.unchanged} inchangée(s)`);
  } catch (e) { alert("Erreur : " + e.message); }
  $("#solRelabel").textContent = "Relire les fiches"; $("#solRelabel").disabled = false;
  vizSolLoaded = false;
  loadSolutions();
};

async function rebuildFingerprints(btn) {
  if (!confirm("Lancer la file atelier (archive + empreintes v2 + versions ECU) ?\nOn reprend tout seul si ça s'arrête. Sans BIN sur le disque : pointer CARTOS d'abord.")) return;
  await runAtelierSync(btn);
}
$("#solRebuildFp").onclick = () => rebuildFingerprints($("#solRebuildFp"));
$("#solBackup").onclick = async () => {
  $("#solBackup").textContent = "Sauvegarde…"; $("#solBackup").disabled = true;
  try {
    const r = await fetch("/backup", { method: "POST" });
    const d = await r.json();
    if (d.ok) alert(`Base sauvegardée (${d.count} fiche(s)) :\n${d.path}`);
    else alert("Rien à sauvegarder (base vide).");
  } catch (e) { alert("Erreur : " + e.message); }
  $("#solBackup").textContent = "Sauvegarder"; $("#solBackup").disabled = false;
};

function renderAtelierStatus(s) {
  if (!s) return;
  const el = $("#dashAtelierStats");
  if (!el) return;
  el.innerHTML =
    `<b>${s.fp_v2}</b> / ${s.total} empreintes v2 · `
    + `<b>${s.archived}</b> archivée(s) · `
    + `<b>${s.ecu}</b> versions ECU · `
    + `<b>${s.pending}</b> en attente (BIN présents) · `
    + `${s.junk} suspect(s) · ${s.dup_groups} groupe(s) doublon · `
    + `${s.no_solution} sans fichier solution.`;
}

async function loadAtelierStatus() {
  try {
    const s = await (await fetch("/atelier/status")).json();
    renderAtelierStatus(s);
    return s;
  } catch (e) { return null; }
}

async function runAtelierSync(btn) {
  const b = btn || $("#dashAtelierGo");
  const label = b ? b.textContent : "";
  if (b) { b.disabled = true; b.textContent = "File…"; }
  const out = $("#dashAtelierOut");
  let totFp = 0, totEcu = 0, totArch = 0, totErr = 0, loops = 0;
  try {
    while (loops < 400) {
      loops += 1;
      const d = await (await fetch("/atelier/sync", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ limit: 12 }),
      })).json();
      totFp += d.fingerprints || 0;
      totEcu += d.ecu || 0;
      totArch += d.archived || 0;
      totErr += d.errors || 0;
      if (out) {
        out.textContent = `Lot ${loops} : ${d.processed} fiche(s) · `
          + `reste ${d.remaining} · empreintes +${totFp} · ECU +${totEcu} · archives +${totArch}`;
      }
      if (!d.remaining) break;
    }
    const s = await loadAtelierStatus();
    if (s && s.pending === 0 && s.missing_files === s.total) {
      alert("Aucun BIN sur cette machine. Pointe d'abord le dossier CARTOS, puis relance la file.");
    } else {
      alert(`File terminée.\nEmpreintes v2 : ${totFp}\nVersions ECU : ${totEcu}\nArchivées : ${totArch}\nErreurs : ${totErr}`);
    }
    vizSolLoaded = false; patchSolLoaded = false;
  } catch (e) {
    alert("Erreur file : " + e.message);
  }
  if (b) { b.disabled = false; b.textContent = label || "Lancer la file"; }
}

async function runCleanup(apply) {
  if (apply && !confirm("Supprimer les fiches suspectes (.cache…), fusionner les vrais doublons, rattacher les solutions orphelines ?\nLa base est d'abord sauvegardée.")) return;
  const d = await (await fetch("/atelier/cleanup", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ apply }),
  })).json();
  const j = d.junk || {}, dup = d.duplicates || {}, ln = d.linked || {};
  const txt = (apply ? "Nettoyage appliqué" : "Aperçu — rien n'est écrit")
    + `\n${j.count} suspect(s)` + (apply ? ` (supprimé(s) : ${j.deleted})` : "")
    + `\n${dup.groups} groupe(s) doublon → ${dup.removed} fiche(s) en trop`
    + `\n${ln.linked} solution(s) rattachable(s) (${ln.empty} sans fichier solution)`;
  const el = $("#dashAtelierOut");
  if (el) el.textContent = txt.replace(/\n/g, " · ");
  alert(txt);
  if (apply) { vizSolLoaded = false; loadAtelierStatus(); initDash(); }
}

$("#dashAtelierGo") && ($("#dashAtelierGo").onclick = () => {
  if (!confirm("Lancer la file atelier ? On reprend tout seul si ça s'arrête.")) return;
  runAtelierSync($("#dashAtelierGo"));
});
$("#dashCleanupTest") && ($("#dashCleanupTest").onclick = () => runCleanup(false));
$("#dashCleanupApply") && ($("#dashCleanupApply").onclick = () => runCleanup(true));

async function loadSolutions() {
  $("#solList").innerHTML = `<div class="empty"><span class="spin"></span> Chargement…</div>`;
  const r = await fetch("/solutions");
  const d = await r.json();
  $("#dbSize").textContent = d.db_size;
  if ($("#solSynchro")) $("#solSynchro").textContent = d.synchro && d.synchro.date
    ? `(« ${d.synchro.poste} », ${d.synchro.fiches} fiches, le ${d.synchro.date.slice(0, 16)})` : "(pas encore reçue)";
  window.allSolutions = d.solutions;
  applyFilters();
}

/* Fichier d'une fiche demandé au PC atelier : le PC l'envoie, le serveur le garde le temps du téléchargement */
async function demanderFichierPC(id, btn) {
  const texte = btn.textContent;
  const fin = (msg) => { btn.disabled = false; btn.textContent = texte; if (msg) alert(msg); };
  btn.disabled = true; btn.textContent = "⏳ Demande au PC…";
  try {
    const d = await postJSON("/fs/passerelle/fichiers", { id: +id, quoi: "solution" });
    const debut = Date.now();
    while (Date.now() - debut < 120000) {
      await new Promise(r => setTimeout(r, 2000));
      const e = await (await fetch(`/fs/passerelle/fichiers/${d.id}`)).json();
      if (e.error) return fin(e.error);
      if (e.statut === "pret") { window.location.href = `/fs/passerelle/fichiers/${d.id}/telecharger`; return fin(); }
      if (e.statut === "erreur" || e.statut === "expire") return fin(e.message || "Le PC n'a pas pu envoyer le fichier.");
      btn.textContent = `⏳ Envoi par le PC… ${Math.round((Date.now() - debut) / 1000)} s`;
    }
    fin("Le PC atelier n'a pas répondu à temps. Vérifie qu'il est allumé et que Carto Matcher est ouvert.");
  } catch (err) { fin(err.message); }
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-distant]");
  if (b && !b.disabled) { e.preventDefault(); demanderFichierPC(b.dataset.distant, b); }
});

/* catégories d'une fiche pour une dimension donnée (le type peut être multiple) */
function solCategories(s, dim) {
  if (dim === "type") {
    const t = (s.solution_type || "").trim();
    if (!t) return [SOL_DIM_EMPTY];
    return t.split(/\s*\+\s*/).map(x => x.trim()).filter(Boolean);
  }
  if (dim === "manufacturer") return [s.manufacturer || SOL_DIM_EMPTY];
  if (dim === "platform") return [s.ecu_platform || SOL_DIM_EMPTY];
  if (dim === "status") return [(STATUS[s.tested_status] || [s.tested_status])[0]];
  if (dim === "tags") {
    const t = (s.tags || "").split(",").map(x => x.trim()).filter(Boolean);
    return t.length ? t : ["(sans étiquette)"];
  }
  return [SOL_DIM_EMPTY];
}

function solText(s) {
  // gardé en mémoire : la recherche parcourt des milliers de fiches à chaque touche
  return s._t || (s._t = [s.vehicle_label, s.solution_type, s.ecu_platform, s.ecu_version,
          s.manufacturer, s.notes, s.tags].filter(Boolean).join(" ").toLowerCase());
}

function applyFilters() {
  const all = window.allSolutions || [];
  const q = $("#solSearch").value.trim().toLowerCase();
  const dim = window.solDim;
  // 1) filtre texte
  const mots = q.split(/\s+/).filter(Boolean);   // plusieurs mots : tous doivent être présents, dans n'importe quel ordre
  const textList = mots.length ? all.filter(s => { const t = solText(s); return mots.every(m => t.includes(m)); }) : all;
  // 2) facettes (comptage par catégorie) sur le résultat texte
  const counts = new Map();
  for (const s of textList)
    for (const c of solCategories(s, dim)) counts.set(c, (counts.get(c) || 0) + 1);
  renderFacets(counts, textList.length);
  // 3) filtre catégorie
  const list = window.solCat == null
    ? textList
    : textList.filter(s => solCategories(s, dim).includes(window.solCat));
  $("#solCount").textContent = `${list.length} / ${all.length} fiche(s)`;
  window.solLimite = SOL_PAGE;       // nouveau filtre : on repart de la première page
  renderSolutions(list, $("#solDim2").value);
  updateBulkBar();
}

function renderFacets(counts, total) {
  const box = $("#solFacets");
  const entries = [...counts.entries()].sort((a, b) =>
    b[1] - a[1] || a[0].localeCompare(b[0], "fr"));
  window._facetEntries = entries;  // catégories brutes (non échappées)
  let html = `<button class="facet${window.solCat == null ? " on" : ""}" data-idx="-1">`
    + `Tous <span class="facet-n">${total}</span></button>`;
  html += entries.map(([cat, n], i) =>
    `<button class="facet${window.solCat === cat ? " on" : ""}" data-idx="${i}">`
    + `${esc(cat)} <span class="facet-n">${n}</span></button>`).join("");
  box.innerHTML = html;
  box.querySelectorAll(".facet").forEach(b => {
    b.onclick = () => {
      const i = parseInt(b.dataset.idx, 10);
      window.solCat = i < 0 ? null : window._facetEntries[i][0];
      applyFilters();
    };
  });
}

function rowHTML(s) {
  const [lbl, cls] = STATUS[s.tested_status] || [s.tested_status, ""];
  const sub = [s.solution_type, s.ecu_platform, s.ecu_version, s.manufacturer]
    .filter(Boolean).map(esc).join(" · ");
  const size = s.stock_size ? (s.stock_size / 1024).toFixed(0) + " Ko" : "";
  const tags = (s.tags || "").split(",").map(t => t.trim()).filter(Boolean);
  const tagsHTML = tags.length
    ? `<div class="sol-tags">${tags.map(t => `<span class="tag">${esc(t)}</span>`).join("")}</div>` : "";
  return `<div class="sol-row" data-id="${s.id}">
    <input type="checkbox" class="solchk" data-id="${s.id}"${window.solSelected && window.solSelected.has(s.id) ? " checked" : ""}>
    <div class="sol-main">
      <div class="sol-title">${esc(s.vehicle_label) || "(sans libellé)"}
        <span class="badge ${cls}">${lbl}</span></div>
      <div class="sol-sub">${sub || '<span class="muted">—</span>'}</div>
      ${tagsHTML}
      ${s.notes ? `<div class="sol-notes">${esc(s.notes)}</div>` : ""}
    </div>
    <div class="sol-meta muted">${size}</div>
    <div class="sol-actions">
      ${s.solution_file ? (DISTANTS ? `<button type="button" class="ghost sm" data-distant="${s.id}">⬇ Solution</button>`
                                    : `<a class="ghost sm" href="/solution/file?id=${s.id}">⬇ Solution</a>`) : ""}
      <button class="ghost sm" data-act="edit">Modifier</button>
      <button class="ghost sm danger" data-act="del">Supprimer</button>
    </div>
  </div>`;
}

function wireRows(box) {
  const byId = new Map((window.allSolutions || []).map(s => [s.id, s]));
  box.querySelectorAll(".sol-row").forEach(row => {
    const sol = byId.get(+row.dataset.id);
    if (!sol) return;
    row.querySelector('[data-act="edit"]').onclick = () => openEdit(sol);
    row.querySelector('[data-act="del"]').onclick = () => delSolution(sol);
  });
  box.querySelectorAll(".solchk").forEach(c => {
    c.onchange = () => {
      const id = +c.dataset.id;
      if (c.checked) window.solSelected.add(id); else window.solSelected.delete(id);
      updateBulkBar();
    };
  });
}

window.solSelected = new Set();
function updateBulkBar() {
  const n = window.solSelected.size;
  $("#solBulk").classList.toggle("hidden", n === 0);
  $("#solBulkCount").textContent = `${n} fiche(s) sélectionnée(s)`;
}
$("#solBulkClear").onclick = () => { window.solSelected.clear(); updateBulkBar(); applyFilters(); };
$("#solBulkTagBtn").onclick = async () => {
  const tag = $("#solBulkTag").value.trim();
  if (!tag) return;
  await bulkApply({ add_tags: tag });
  $("#solBulkTag").value = "";
};
$("#solBulkStatusBtn").onclick = async () => {
  const st = $("#solBulkStatus").value;
  if (!st) return;
  await bulkApply({ set_status: st });
};
async function bulkApply(payload) {
  const ids = [...window.solSelected];
  if (!ids.length) return;
  await fetch("/solutions/bulk", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids, ...payload }),
  });
  await loadSolutions();   // recharge la base à jour (garde la sélection)
}

/* Affichage par pages : des dizaines de milliers de fiches ne se dessinent pas d'un coup */
const SOL_PAGE = 200;
window.solLimite = SOL_PAGE;
function boutonPlus(reste) {
  return reste > 0 ? `<div class="sol-plus"><button type="button" class="ghost sm" id="solPlus">Afficher ${Math.min(reste, SOL_PAGE)} de plus</button>
    <span class="muted small">${reste} autre(s) — ou affine la recherche</span></div>` : "";
}
function renderSolutions(list, dim2) {
  const box = $("#solList");
  if (!list.length) {
    box.innerHTML = `<div class="empty">Aucune solution${$("#solSearch").value || window.solCat ? " pour ce filtre" : " en base"}.</div>`;
    return;
  }
  const limite = window.solLimite;
  const surPlus = () => { const b = $("#solPlus"); if (b) b.onclick = () => { window.solLimite += SOL_PAGE; renderSolutions(list, dim2); }; };
  if (!dim2) {
    box.innerHTML = list.slice(0, limite).map(rowHTML).join("") + boutonPlus(list.length - limite);
    wireRows(box);
    surPlus();
    return;
  }
  // sous-groupement : regroupe par catégorie de la dimension secondaire
  const groups = new Map();
  for (const s of list)
    for (const c of solCategories(s, dim2)) {
      if (!groups.has(c)) groups.set(c, []);
      groups.get(c).push(s);
    }
  const ordered = [...groups.entries()].sort((a, b) =>
    b[1].length - a[1].length || a[0].localeCompare(b[0], "fr"));
  let places = limite, masquees = 0;
  box.innerHTML = ordered.map(([cat, rows]) => {
    const vus = rows.slice(0, Math.max(0, places));
    places -= vus.length;
    masquees += rows.length - vus.length;
    return vus.length ? `<div class="sol-group">
       <div class="sol-group-head">${esc(cat)} <span class="muted">· ${rows.length}</span></div>
       ${vus.map(rowHTML).join("")}
     </div>` : "";
  }).join("") + boutonPlus(masquees);
  wireRows(box);
  surPlus();
}

/* ---- Édition ---- */
let editingId = null;
function openEdit(s) {
  editingId = s.id;
  $("#e_label").value = s.vehicle_label || "";
  $("#e_ecu").value = s.ecu_version || "";
  $("#e_platform").value = s.ecu_platform || "";
  $("#e_manufacturer").value = s.manufacturer || "";
  $("#e_type").value = s.solution_type || "";
  $("#e_status").value = s.tested_status || "a_confirmer";
  $("#e_tags").value = s.tags || "";
  $("#e_notes").value = s.notes || "";
  $("#editModal").classList.remove("hidden");
}
$("#e_cancel").onclick = () => $("#editModal").classList.add("hidden");
$("#e_save").onclick = async () => {
  await fetch("/solutions/update", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      id: editingId,
      vehicle_label: $("#e_label").value, ecu_version: $("#e_ecu").value,
      ecu_platform: $("#e_platform").value, manufacturer: $("#e_manufacturer").value,
      solution_type: $("#e_type").value, tested_status: $("#e_status").value,
      tags: $("#e_tags").value, notes: $("#e_notes").value,
    }),
  });
  $("#editModal").classList.add("hidden");
  loadSolutions();
};

/* ---- Suppression ---- */
async function delSolution(s) {
  if (!confirm(`Supprimer la solution « ${s.vehicle_label || s.ecu_version || s.id} » ?\n(Le fichier sur ton disque n'est pas touché.)`)) return;
  const r = await fetch("/solutions/delete", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: s.id }),
  });
  const d = await r.json();
  $("#dbSize").textContent = d.db_size;
  loadSolutions();
}

/* ===================== Visualiseur (carte 2D + courbe) ===================== */
let vizSolLoaded = false;
window.vizSeries = [];
const VIZ_COLORS = ["#ff5a3c", "#39d98a", "#f5c451", "#5aa3ff"];

function vizInfo(html) { $("#viz_info").innerHTML = html; }

function vizUpdateControls() {
  const type = $("#viz_type").value;
  const src = $("#viz_source").value;
  $("#viz_disk_wrap").classList.toggle("hidden", src !== "disk");
  $("#viz_compare_wrap").classList.toggle("hidden", src !== "compare");
  $("#viz_diff_wrap").classList.toggle("hidden", src !== "compare");
  $("#viz_base_wrap").classList.toggle("hidden", src !== "base");
  $("#viz_which_wrap").classList.toggle("hidden", src !== "base");
  document.querySelectorAll(".viz-map-ctrl").forEach(e => e.classList.toggle("hidden", type !== "map"));
  document.querySelectorAll(".viz-curve-ctrl").forEach(e => e.classList.toggle("hidden", type !== "curve"));
  document.querySelectorAll(".viz-cartes-ctrl").forEach(e => e.classList.toggle("hidden", type !== "cartes"));
  $("#viz_render").textContent = type === "cartes" ? "Détecter" : "Afficher";
  const cartesWrap = $("#viz_cartes_wrap");
  if (cartesWrap) cartesWrap.classList.toggle("hidden", type !== "cartes");
  const panels = $("#viz_panels");
  if (panels) panels.classList.toggle("hidden", type !== "map");
  const curve = $("#viz_curve_wrap");
  if (curve) curve.classList.toggle("hidden", type !== "curve");
  const nav = $("#viz_nav");
  if (nav) nav.classList.toggle("hidden", type !== "curve");
}
$("#viz_type").addEventListener("change", vizUpdateControls);
$("#viz_source").addEventListener("change", vizUpdateControls);

/* Choix d'une fiche par recherche (des milliers de fiches : pas de liste déroulante) */
function selecteurFiche(prefixe, fiches) {
  const q = $(`#${prefixe}_q`), cache = $(`#${prefixe}`), liste = $(`#${prefixe}_list`);
  const afficher = () => {
    const mots = q.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const tout = fiches();
    const trouve = mots.length ? tout.filter(s => { const t = solText(s); return mots.every(m => t.includes(m)); }) : tout;
    liste.innerHTML = trouve.slice(0, 60).map(s => `<button type="button" class="patch-sol-item" data-sid="${s.id}">
        <b>${esc(libelleFiche(s))}</b><span class="muted small">${esc([s.solution_type, s.ecu_platform, s.ecu_version].filter(Boolean).join(" · "))}</span></button>`).join("")
      + (trouve.length > 60 ? `<div class="patch-sol-titre">… ${trouve.length - 60} autres : précise la recherche</div>` : "")
      + (!trouve.length ? `<div class="patch-sol-titre">Aucune fiche ne correspond.</div>` : "");
    liste.classList.remove("hidden");
  };
  const choisir = id => {
    const s = fiches().find(x => String(x.id) === String(id));
    cache.value = s ? String(s.id) : "";
    q.value = s ? `${libelleFiche(s)} — ${s.solution_type || "type ?"}` : "";
    liste.classList.add("hidden");
  };
  q.addEventListener("focus", afficher);
  q.addEventListener("input", () => { cache.value = ""; afficher(); });
  q.addEventListener("keydown", e => {
    if (e.key === "Escape") liste.classList.add("hidden");
    if (e.key === "Enter") { const b = liste.querySelector(".patch-sol-item"); if (b) { e.preventDefault(); choisir(b.dataset.sid); } }
  });
  q.addEventListener("blur", () => setTimeout(() => liste.classList.add("hidden"), 150));
  liste.addEventListener("mousedown", e => { const b = e.target.closest("[data-sid]"); if (b) { e.preventDefault(); choisir(b.dataset.sid); } });
  return choisir;
}
window.vizSolutions = [];
const choisirFicheViz = selecteurFiche("viz_sol", () => window.vizSolutions);

async function initViz() {
  if (vizSolLoaded) return;
  const r = await fetch("/solutions");
  const d = await r.json();
  window.vizSolutions = d.solutions.filter(s => s.solution_file || s.original_file);
  if (window.vizSolutions.length && !$("#viz_sol").value) choisirFicheViz(window.vizSolutions[0].id);
  vizSolLoaded = true;
  vizUpdateControls();
}

function fileBytes(file) {
  return new Promise((res, rej) => {
    const fr = new FileReader();
    fr.onload = () => res(new Uint8Array(fr.result));
    fr.onerror = rej; fr.readAsArrayBuffer(file);
  });
}
async function fetchBytes(id, which) {
  const r = await fetch(`/viz/bytes?id=${id}&which=${which}`);
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    if (e.sur_pc) return octetsDuPC(id, which === "original" ? "original" : "solution");   // outil en ligne : le fichier est sur le PC de l'atelier
    throw new Error(e.error || "lecture impossible");
  }
  return new Uint8Array(await r.arrayBuffer());
}

/* Outil en ligne : l'ORI ou le MOD d'une fiche vient du PC de l'atelier par la passerelle (le serveur ne le garde que le temps du transfert).
   Une fois reçu, il est gardé en mémoire dans cette page : la même fiche ne le redemande pas. */
const OCTETS_PC = new Map();
let ERREUR_PC = "";
async function octetsDuPC(id, quoi) {
  const cle = id + "|" + quoi;
  if (OCTETS_PC.has(cle)) return OCTETS_PC.get(cle);
  const dire = t => vizInfo(`<span class="spin"></span> ${esc(t)}`);
  ERREUR_PC = "";
  const echec = m => { ERREUR_PC = m; throw new Error(m); };
  let d;
  try { d = await postJSON("/fs/passerelle/fichiers", { id: +id, quoi }); } catch (e) { echec(e.message); }
  const debut = Date.now();
  while (Date.now() - debut < 120000) {
    dire(`Le PC de l'atelier envoie le fichier ${quoi === "original" ? "d'origine" : "modifié"}… ${Math.round((Date.now() - debut) / 1000)} s`);
    await new Promise(r => setTimeout(r, 1500));
    const e = await (await fetch(`/fs/passerelle/fichiers/${d.id}`)).json();
    if (e.error) echec(e.error);
    if (e.statut === "erreur" || e.statut === "expire") echec(e.message || "Le PC de l'atelier n'a pas pu envoyer le fichier.");
    if (e.statut === "pret") {
      const r = await fetch(`/fs/passerelle/fichiers/${d.id}/telecharger`);
      if (!r.ok) echec("Le fichier envoyé par le PC n'a pas pu être lu.");
      const octets = new Uint8Array(await r.arrayBuffer());
      if (OCTETS_PC.size >= 6) OCTETS_PC.delete(OCTETS_PC.keys().next().value);
      OCTETS_PC.set(cle, octets);
      return octets;
    }
  }
  echec("Le PC de l'atelier n'a pas répondu à temps : vérifie qu'il est allumé et que Carto Matcher y est ouvert.");
}
function diffMaskOf(a, b) {
  const m = Math.min(a.length, b.length);
  const mask = new Uint8Array(b.length);
  let changed = 0;
  for (let i = 0; i < m; i++) if (a[i] !== b[i]) { mask[i] = 1; changed++; }
  for (let i = m; i < b.length; i++) { mask[i] = 1; changed++; }
  return { mask, changed };
}

/* charge les séries de données selon la source (réutilisé carte + courbe) */
async function vizLoadSeries(forCurve) {
  const src = $("#viz_source").value;
  if (src === "disk") {
    const f = $("#viz_file").files[0];
    if (!f) throw new Error("Choisis un fichier.");
    return [{ label: f.name, bytes: await fileBytes(f), color: VIZ_COLORS[0] }];
  }
  if (src === "compare") {
    const files = Array.from($("#viz_files").files);
    if (files.length < 2) throw new Error("Choisis au moins 2 fichiers.");
    if (files.length > 4) throw new Error("Maximum 4 fichiers.");
    const all = await Promise.all(files.map(fileBytes));
    const series = files.map((f, i) => ({ label: f.name, bytes: all[i], color: VIZ_COLORS[i % 4] }));
    if (!forCurve && $("#viz_diff_chk").checked && files.length === 2) {
      const { mask, changed } = diffMaskOf(all[0], all[1]);
      series[1].diffMask = mask; series.changed = changed;
    }
    return series;
  }
  // base
  const id = $("#viz_sol").value;
  if (!id) throw new Error("Aucune solution.");
  const which = $("#viz_which").value;
  if (which === "diff") {
    const s = await fetchBytes(id, "solution");
    let o = null;
    try { o = await fetchBytes(id, "original"); } catch (e) { o = null; }
    if (!o) {
      window.vizNote = "⚠ fichier original indisponible — solution seule affichée. "
        + "Onglet Solutions → « Réparer les liens » pour activer la comparaison.";
      return [{ label: "solution", bytes: s, color: VIZ_COLORS[0] }];
    }
    window.vizNote = "";
    if (forCurve) return [
      { label: "original", bytes: o, color: VIZ_COLORS[0] },
      { label: "solution", bytes: s, color: VIZ_COLORS[1] },
    ];
    const { mask, changed } = diffMaskOf(o, s);
    const r = [{ label: "différence", bytes: s, diffMask: mask, color: VIZ_COLORS[0] }];
    r.changed = changed; return r;
  }
  return [{ label: which, bytes: await fetchBytes(id, which), color: VIZ_COLORS[0] }];
}

/* ---------- Carte 2D (octet = pixel) ---------- */
function heat(v) {
  const t = v / 255;
  return [Math.round(255 * Math.min(1, Math.max(0, t * 2 - 0.5))),
          Math.round(255 * Math.min(1, Math.max(0, 1 - Math.abs(t - 0.5) * 2))),
          Math.round(255 * Math.min(1, Math.max(0, 1.5 - t * 2)))];
}
function drawByteMap(canvas, bytes, width, mode, diffMask) {
  const n = bytes.length, rows = Math.ceil(n / width) || 1;
  canvas.width = width; canvas.height = rows;
  const ctx = canvas.getContext("2d"), img = ctx.createImageData(width, rows), data = img.data;
  for (let i = 0; i < n; i++) {
    const p = i * 4;
    if (diffMask && diffMask[i]) { data[p] = 255; data[p + 1] = 90; data[p + 2] = 20; }
    else if (mode === "heat") { const c = heat(bytes[i]); data[p] = c[0]; data[p + 1] = c[1]; data[p + 2] = c[2]; }
    else { const v = bytes[i]; data[p] = v; data[p + 1] = v; data[p + 2] = v; }
    data[p + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
}
async function doMap() {
  const width = parseInt($("#viz_width").value, 10), mode = $("#viz_mode").value;
  vizInfo(`<span class="spin"></span> rendu…`);
  window.vizNote = "";
  const series = await vizLoadSeries(false);
  const wrap = $("#viz_panels"); wrap.innerHTML = "";
  const multi = series.length > 1;
  for (const s of series) {
    const col = document.createElement("div"); col.className = "viz-panel";
    const lab = document.createElement("div"); lab.className = "viz-panel-label"; lab.textContent = s.label;
    const cv = document.createElement("canvas"); if (multi) cv.style.maxWidth = "520px";
    col.appendChild(lab); col.appendChild(cv); wrap.appendChild(col);
    drawByteMap(cv, s.bytes, width, mode, s.diffMask);
  }
  const rows = Math.ceil(series[0].bytes.length / width);
  let extra = "";
  if (series.changed != null) extra = ` · ${series.changed.toLocaleString("fr")} octets diffèrent (orange)`;
  if (window.vizNote) extra += ` · ${window.vizNote}`;
  vizInfo(`${esc(series.map(s => s.label).join(" | "))} · ${width}×${rows} px${extra}`);
}

/* ---------- Cartes 2D (Kennfeld) ---------- */
window.vizMaps = [];
window.vizMapIdx = -1;
window.vizMapSpec = null;

function readU(bytes, off, bits, be) {
  const bps = bits / 8;
  if (off == null || off < 0 || off + bps > bytes.length) return null;
  if (bits === 8) return bytes[off];
  return be ? ((bytes[off] << 8) | bytes[off + 1]) : (bytes[off] | (bytes[off + 1] << 8));
}
function asSigned(v, bits) {
  if (v == null) return v;
  const half = 1 << (bits - 1);
  return v >= half ? v - (1 << bits) : v;
}
function decodeSpec(bytes, spec, signed) {
  const bits = +(spec.bits || 16), be = spec.endian === "be";
  const rows = +spec.rows, cols = +spec.cols;
  const x = spec.axis_x_off != null
    ? Array.from({ length: cols }, (_, i) => readU(bytes, spec.axis_x_off + i * (bits / 8), bits, be))
    : null;
  const y = spec.axis_y_off != null
    ? Array.from({ length: rows }, (_, i) => readU(bytes, spec.axis_y_off + i * (bits / 8), bits, be))
    : null;
  const z = [];
  let p = +spec.data_off;
  for (let r = 0; r < rows; r++) {
    const row = [];
    for (let c = 0; c < cols; c++) {
      let v = readU(bytes, p, bits, be);
      if (signed) v = asSigned(v, bits);
      row.push(v);
      p += bits / 8;
    }
    z.push(row);
  }
  let xOut = x;
  if (signed && xOut) xOut = xOut.map(v => asSigned(v, bits));
  let yOut = y;
  if (signed && yOut) yOut = yOut.map(v => asSigned(v, bits));
  return { x: xOut, y: yOut, z, bits, rows, cols };
}
function heatT(t) {
  t = Math.max(0, Math.min(1, t));
  const stops = [
    [15, 40, 90], [30, 120, 160], [40, 170, 90],
    [210, 190, 40], [230, 110, 20], [200, 40, 30],
  ];
  const x = t * (stops.length - 1), i = Math.min(stops.length - 2, Math.floor(x)), f = x - i;
  const a = stops[i], b = stops[i + 1];
  return [
    Math.round(a[0] + (b[0] - a[0]) * f),
    Math.round(a[1] + (b[1] - a[1]) * f),
    Math.round(a[2] + (b[2] - a[2]) * f),
  ];
}
function luma(rgb) { return (rgb[0] * 299 + rgb[1] * 587 + rgb[2] * 114) / 1000; }

function renderMapList() {
  const box = $("#viz_maps_list");
  const maps = window.vizMaps || [];
  if (!maps.length) {
    box.innerHTML = `<div class="viz-grid-empty">Aucune carte 2D / 1D détectée.<br>
      Ajuste bits / endian puis redétecte, ou saisis offset + lignes × colonnes à droite.</div>`;
    return;
  }
  box.innerHTML = maps.map((m, i) => {
    const chg = m.changed ? `<span class="mi-chg">Δ ${m.changed_bytes} o</span>` : "";
    const kind = m.kind === "1d" ? "1D" : "2D";
    return `<button type="button" class="viz-map-item ${i === window.vizMapIdx ? "on" : ""}" data-i="${i}">
      <div class="mi-top"><span>${kind} ${m.kind === "1d" ? m.cols + " points" : m.rows + "×" + m.cols}${m.doute ? ' <span class="viz-doute" title="Valeurs en dents de scie : sans doute pas une carte">douteuse</span>' : ""}</span>${chg}</div>
      <div class="mi-sub">0x${Number(m.offset).toString(16)} · ${m.bits}-bit ${m.endian.toUpperCase()}
        · ${m.zmin}–${m.zmax}</div>
    </button>`;
  }).join("");
  box.querySelectorAll(".viz-map-item").forEach(btn => {
    btn.onclick = () => selectMap(+btn.dataset.i);
  });
}

function specFromForm(base) {
  const t = $("#viz_map_off").value.trim();
  const off = t.toLowerCase().startsWith("0x") ? parseInt(t, 16) : parseInt(t, 10);
  const rows = parseInt($("#viz_map_rows").value, 10);
  const cols = parseInt($("#viz_map_cols").value, 10);
  const bits = parseInt($("#viz_map_bits").value, 10);
  const endian = $("#viz_map_endian").value;
  const bps = bits / 8;
  const spec = Object.assign({}, base || {}, { rows, cols, bits, endian });
  if (!isNaN(off)) {
    // si on a des axes, on les garde ; sinon offset = data
    if (spec.axis_x_off == null) spec.data_off = off;
    else {
      const shift = off - (spec.offset || spec.axis_x_off);
      if (spec.axis_x_off != null) spec.axis_x_off += shift;
      if (spec.axis_y_off != null) spec.axis_y_off += shift;
      spec.data_off = (spec.data_off || 0) + shift;
      spec.offset = off;
    }
  }
  if (spec.axis_x_off == null) {
    spec.data_off = isNaN(off) ? (spec.data_off || 0) : off;
    spec.offset = spec.data_off;
  }
  spec.end = (spec.data_off || 0) + rows * cols * bps;
  return spec;
}

function fillFormFromSpec(spec) {
  const off = spec.offset != null ? spec.offset : spec.data_off;
  $("#viz_map_off").value = "0x" + Number(off || 0).toString(16);
  $("#viz_map_rows").value = spec.rows;
  $("#viz_map_cols").value = spec.cols;
  if (spec.bits) $("#viz_map_bits").value = String(spec.bits);
  if (spec.endian) $("#viz_map_endian").value = spec.endian;
}

function selectMap(i, specOverride) {
  const maps = window.vizMaps || [];
  window.vizMapIdx = i;
  const spec = specOverride || maps[i];
  if (!spec) {
    renderMapGrid(null);
    return;
  }
  window.vizMapSpec = spec;
  fillFormFromSpec(spec);
  renderMapList();
  renderMapGrid(spec);
}

function mapFactor() {
  const sel = $("#viz_map_factor");
  if (!sel) return 1;
  if (sel.value === "custom") {
    const v = parseFloat($("#viz_map_factor_custom").value);
    return Number.isFinite(v) && v !== 0 ? v : 1;
  }
  const v = parseFloat(sel.value);
  return Number.isFinite(v) ? v : 1;
}
function mapZOffset() {
  const v = parseFloat(($("#viz_map_zoff") || {}).value);
  return Number.isFinite(v) ? v : 0;
}
function mapUnit() {
  return (($("#viz_map_unit") || {}).value || "").trim();
}
function physZ(v) {
  if (v == null) return v;
  return v * mapFactor() + mapZOffset();
}
function fmtPhys(v) {
  if (v == null || Number.isNaN(v)) return "";
  const p = physZ(v);
  return fmtNum(p);
}
function fmtNum(p) {
  if (p == null || Number.isNaN(p)) return "";
  if (Math.abs(p - Math.round(p)) < 1e-9) return String(Math.round(p));
  const a = Math.abs(p);
  const d = a >= 100 ? 1 : a >= 10 ? 2 : a >= 1 ? 3 : 4;
  return String(+p.toFixed(d));
}

function renderMapGrid(spec) {
  const host = $("#viz_map_grid");
  const meta = $("#viz_map_meta");
  const series = window.vizSeries || [];
  if (!spec || !series.length) {
    host.innerHTML = `<div class="viz-grid-empty">Rien à afficher.</div>`;
    meta.textContent = "";
    return;
  }
  const signed = $("#viz_map_signed").checked;
  const decoded = series.map(s => decodeSpec(s.bytes, spec, signed));
  const a = decoded[0];
  const b = decoded[1] || null;
  const extra = decoded.slice(2);
  const rows = a.rows, cols = a.cols;
  const factor = mapFactor(), zoff = mapZOffset(), unit = mapUnit();
  const physOn = factor !== 1 || zoff !== 0;
  let mn = Infinity, mx = -Infinity, deltas = 0;
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const v = physZ(a.z[r][c]);
    if (v != null) { if (v < mn) mn = v; if (v > mx) mx = v; }
    if (b && b.z[r][c] != null) {
      const vb = physZ(b.z[r][c]);
      if (vb < mn) mn = vb;
      if (vb > mx) mx = vb;
      if (b.z[r][c] !== a.z[r][c]) deltas++;
    }
    extra.forEach(ex => {
      if (ex.z[r][c] != null && ex.z[r][c] !== a.z[r][c]) {
        const ve = physZ(ex.z[r][c]);
        if (ve < mn) mn = ve;
        if (ve > mx) mx = ve;
        deltas++;
      }
    });
  }
  if (!isFinite(mn)) { mn = 0; mx = 1; }
  const rng = mx - mn || 1;
  const x = a.x, y = a.y;
  let html = `<table class="viz-grid"><thead><tr><th></th>`;
  for (let c = 0; c < cols; c++) html += `<th>${x && x[c] != null ? x[c] : c}</th>`;
  html += `</tr></thead><tbody>`;
  for (let r = 0; r < rows; r++) {
    html += `<tr><th>${y && y[r] != null ? y[r] : r}</th>`;
    for (let c = 0; c < cols; c++) {
      const v0 = a.z[r][c], v1 = b ? b.z[r][c] : null;
      const others = extra.map((ex, i) => ({ v: ex.z[r][c], label: series[i + 2].label })).filter(o => o.v != null && o.v !== v0);
      const show = v1 != null ? v1 : v0;
      const t = (physZ(show) - mn) / rng;
      const rgb = heatT(t);
      const fg = luma(rgb) > 150 ? "#0e1116" : "#f4f7fb";
      const chg = (b && v0 !== v1) || others.length;
      const extraTip = others.map(o => `${o.label}:${fmtPhys(o.v)}`).join(" · ");
      const inner = chg
        ? `<span class="old">${fmtPhys(v0)}</span>${fmtPhys(show)}${others.length ? "<small>+</small>" : ""}`
        : `${fmtPhys(show)}`;
      html += `<td class="${chg ? "delta" : ""}" style="background:rgb(${rgb.join(",")});color:${fg}"
        title="${chg ? fmtPhys(v0) + " → " + fmtPhys(show) + (extraTip ? " · " + extraTip : "") : fmtPhys(show)}">${inner}</td>`;
    }
    html += `</tr>`;
  }
  html += `</tbody></table>`;
  host.innerHTML = html;
  const kind = spec.kind === "1d" ? "courbe 1D" : "Kennfeld 2D";
  const cmp = series.length > 1
    ? ` · ${series.map(s => esc(s.label)).join(" / ")} · ${deltas} cellule(s) touchée(s)`
    : "";
  const phys = physOn
    ? ` · facteur ${factor}${zoff ? " · offset " + zoff : ""}${unit ? " · " + esc(unit) : ""}`
    : " · valeurs brutes (pas de Damos)";
  meta.innerHTML = `${kind} · ${rows}×${cols} · data 0x${Number(spec.data_off).toString(16)}
    · ${spec.bits}-bit ${spec.endian.toUpperCase()}${signed ? " signé" : ""}
    · Z ${fmtNum(mn)}–${fmtNum(mx)}${cmp}${phys}`;
}

function csvEscape(s) {
  s = String(s ?? "");
  if (/[;"\n]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
  return s;
}
function csvOfGrid(a, b) {
  const factor = mapFactor(), zoff = mapZOffset(), unit = mapUnit();
  const spec = window.vizMapSpec || {};
  const rows = a.rows, cols = a.cols;
  const x = a.x, y = a.y;
  const lines = [];
  const title = [
    "Carto Matcher 2D",
    spec.data_off != null ? "data 0x" + Number(spec.data_off).toString(16) : "",
    rows + "x" + cols,
    "facteur=" + factor,
    "offset=" + zoff,
    unit ? "unite=" + unit : "",
  ].filter(Boolean).join(" · ");
  lines.push("# " + title);
  const header = [""].concat(Array.from({ length: cols }, (_, c) => x && x[c] != null ? x[c] : c));
  const emit = (grid, withOffset) => {
    const off = withOffset ? zoff : 0;
    const out = [header.map(csvEscape).join(";")];
    for (let r = 0; r < rows; r++) {
      const yv = y && y[r] != null ? y[r] : r;
      const cells = [csvEscape(yv)];
      for (let c = 0; c < cols; c++) cells.push(csvEscape(fmtNum((grid[r][c] * factor) + off)));
      out.push(cells.join(";"));
    }
    return out;
  };
  if (!b) {
    lines.push.apply(lines, emit(a.z, true));
  } else {
    lines.push("# original");
    lines.push.apply(lines, emit(a.z, true));
    lines.push("");
    lines.push("# solution");
    lines.push.apply(lines, emit(b.z, true));
    lines.push("");
    lines.push("# delta (solution - original)");
    const delta = a.z.map((row, r) => row.map((v, c) => (b.z[r][c] - v)));
    lines.push.apply(lines, emit(delta, false));
  }

  return lines.join("\n") + "\n";
}
function downloadText(name, text, mime) {
  const blob = new Blob([text], { type: mime || "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
function exportCurrentCsv() {
  const spec = window.vizMapSpec;
  const series = window.vizSeries || [];
  if (!spec || !series.length) { alert("Aucune carte à exporter."); return; }
  const signed = $("#viz_map_signed").checked;
  const a = decodeSpec(series[0].bytes, spec, signed);
  const b = series[1] ? decodeSpec(series[1].bytes, spec, signed) : null;
  downloadText("carte.csv", csvOfGrid(a, b));
}
function exportAllCsv() {
  const maps = window.vizMaps || [];
  const series = window.vizSeries || [];
  if (!maps.length || !series.length) { alert("Aucune carte à exporter."); return; }
  const signed = $("#viz_map_signed").checked;
  const changed = maps.filter(m => m.changed);
  const pool = changed.length ? changed : maps;
  const chunks = [];
  pool.forEach((spec, i) => {
    const a = decodeSpec(series[0].bytes, spec, signed);
    const b = series[1] ? decodeSpec(series[1].bytes, spec, signed) : null;
    chunks.push(csvOfGrid(a, b).replace(
      /^# Carto Matcher 2D/,
      `# carte ${i + 1} (${spec.kind || "2d"} ${spec.rows}x${spec.cols})`));
  });
  downloadText(changed.length ? "cartes_delta.csv" : "cartes.csv", chunks.join("\n"));
}



async function doCartes(preset) {
  vizInfo(`<span class="spin"></span> détection des cartes…`);
  window.vizNote = "";
  const src = $("#viz_source").value;
  const fd = new FormData();
  fd.append("bits", $("#viz_map_bits").value);
  fd.append("endian", $("#viz_map_endian").value);
  if (src === "disk") {
    const f = $("#viz_file").files[0];
    if (!f) throw new Error("Choisis un fichier.");
    fd.append("file", f);
    window.vizSeries = [{ label: f.name, bytes: await fileBytes(f), color: VIZ_COLORS[0] }];
  } else if (src === "compare") {
    const files = Array.from($("#viz_files").files);
    if (files.length < 2) throw new Error("Choisis au moins 2 fichiers.");
    fd.append("file", files[0]);
    fd.append("file2", files[1]);
    const all = await Promise.all(files.slice(0, 2).map(fileBytes));
    window.vizSeries = [
      { label: files[0].name, bytes: all[0], color: VIZ_COLORS[0] },
      { label: files[1].name, bytes: all[1], color: VIZ_COLORS[1] },
    ];
  } else {
    const id = $("#viz_sol").value;
    if (!id) throw new Error("Aucune solution.");
    const series = [];
    ERREUR_PC = "";
    try { series.push({ label: "original", bytes: await fetchBytes(id, "original"), color: VIZ_COLORS[0] }); }
    catch (e) { /* original optionnel */ }
    try { series.push({ label: "solution", bytes: await fetchBytes(id, "solution"), color: VIZ_COLORS[1] }); }
    catch (e) { /* */ }
    if (!series.length) throw new Error(ERREUR_PC || "Fichiers de la fiche introuvables. Réparer les liens ?");
    vizInfo(`<span class="spin"></span> détection des cartes…`);
    const duPC = l => OCTETS_PC.get(id + "|" + l), ori = duPC("original"), mod = duPC("solution"), vue = $("#viz_which").value;
    if (ori || mod) {
      // les fichiers sont venus du PC : le serveur ne les a pas, la page les lui passe (même choix que « Vue »)
      const [lu, autre] = vue === "original" ? [ori, null] : vue === "diff" ? [ori, mod] : [mod, ori];
      if (!lu) throw new Error(ERREUR_PC || `Le fichier ${vue === "solution" ? "modifié" : "d'origine"} de cette fiche n'a pas pu venir du PC.`);
      fd.append("file", new Blob([lu]), "fichier.bin");
      if (autre) fd.append("file2", new Blob([autre]), "autre.bin");
    } else {
      fd.append("id", id);
      fd.append("which", vue);
    }
    window.vizSeries = series;
  }
  const r = await fetch("/maps/scan", { method: "POST", body: fd });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "scan impossible");
  window.vizMaps = d.maps || [];
  const nChg = d.changed_maps || window.vizMaps.filter(m => m.changed).length;
  const note = d.header_len
    ? ` · header ${d.header_tool || ""} +0x${Number(d.header_len).toString(16)} retiré`
    : "";
  if (d.layout === "comptee") {
    // tables « à compteurs » (Bosch) : signature fiable, et l'ordre des octets est celui que le fichier montre
    const c1 = window.vizMaps.length - d.deux_d, ordre = d.endian === "be" ? "Motorola (BE)" : "Intel (LE)";
    if ($("#viz_map_endian").value !== d.endian) $("#viz_map_endian").value = d.endian;
    vizInfo(`<b>${d.deux_d}</b> carte${d.deux_d > 1 ? "s" : ""} 2D et <b>${c1}</b> courbe${c1 > 1 ? "s" : ""} · tables à compteurs (rangement Bosch), dans l'ordre des adresses${d.douteuses ? ` · dont ${d.douteuses} carte${d.douteuses > 1 ? "s" : ""} 2D douteuse${d.douteuses > 1 ? "s" : ""} (valeurs en dents de scie : souvent une liste d'identifiants), rangée${d.douteuses > 1 ? "s" : ""} en fin de liste` : ""}
      · octets ${ordre}${d.endian_demande !== d.endian ? " — détectés, la liste « Octets » a été corrigée" : ""}${d.trouvees > window.vizMaps.length ? ` · liste limitée aux ${window.vizMaps.length} premières sur ${d.trouvees}` : ""}${nChg ? " · " + nChg + " modifiée(s)" : ""}${note}`);
  } else {
    vizInfo(`${window.vizMaps.length} carte(s) possible(s) · ${d.bits}-bit ${d.endian.toUpperCase()}
      · corps ${Number(d.body_size).toLocaleString("fr")} o${nChg ? " · " + nChg + " modifiée(s)" : ""}${note}
      <br><span class="viz-doute">⚠ Ce fichier ne range pas ses tables « à compteurs » : la liste vient d'une recherche à l'aveugle, où la plupart des propositions sont fausses
      (mesuré : 3 vraies sur 80 sur un Marelli). Pour les vraies cartes de ce calculateur, il faut son Damos ou son A2L (onglet Damos).</span>`);
  }
  const idx = preset
    ? 0
    : Math.max(0, window.vizMaps.findIndex(m => m.changed));
  if (preset) {
    window.vizMaps.unshift(preset);
    selectMap(0, preset);
  } else if (window.vizMaps.length) {
    selectMap(idx);
  } else {
    window.vizMapIdx = -1;
    renderMapList();
    renderMapGrid(null);
  }
}

$("#viz_map_apply").onclick = () => {
  if (!window.vizSeries.length) return;
  const spec = specFromForm(window.vizMapSpec || { kind: "2d" });
  window.vizMapSpec = spec;
  renderMapGrid(spec);
};
$("#viz_map_swap").onclick = () => {
  const spec = specFromForm(window.vizMapSpec || {});
  const rows = spec.rows, cols = spec.cols;
  spec.rows = cols; spec.cols = rows;
  const xo = spec.axis_x_off, yo = spec.axis_y_off;
  spec.axis_x_off = yo; spec.axis_y_off = xo;
  $("#viz_map_rows").value = spec.rows;
  $("#viz_map_cols").value = spec.cols;
  window.vizMapSpec = spec;
  renderMapGrid(spec);
};
$("#viz_map_signed").onchange = () => { if (window.vizMapSpec) renderMapGrid(window.vizMapSpec); };
$("#viz_map_factor").onchange = () => {
  const custom = $("#viz_map_factor").value === "custom";
  $("#viz_map_factor_custom_wrap").classList.toggle("hidden", !custom);
  if (window.vizMapSpec) renderMapGrid(window.vizMapSpec);
};
$("#viz_map_factor_custom").oninput = () => { if (window.vizMapSpec) renderMapGrid(window.vizMapSpec); };
$("#viz_map_zoff").oninput = () => { if (window.vizMapSpec) renderMapGrid(window.vizMapSpec); };
$("#viz_map_unit").oninput = () => { if (window.vizMapSpec) renderMapGrid(window.vizMapSpec); };
$("#viz_map_csv").onclick = exportCurrentCsv;
$("#viz_map_csv_all").onclick = exportAllCsv;


async function openZoneMap(i) {
  const pd = window.patchData;
  if (!pd || !pd.zones || !pd.zones[i]) return;
  const z = pd.zones[i];
  let spec = z.map;
  if (!spec) {
    const fd = new FormData();
    fd.append("file", pd.clientFile);
    fd.append("off", z.off);
    fd.append("len", z.len);
    const r = await fetch("/maps/guess", { method: "POST", body: fd });
    if (r.ok) spec = await r.json();
  }
  if (!spec) {
    alert("Cette zone n'a pas la forme d'une table 2D (axes introuvables).");
    return;
  }
  await initViz();
  $("#viz_type").value = "cartes";
  $("#viz_source").value = "disk";
  vizUpdateControls();
  showView("viz");
  $("#viz_cartes_wrap").classList.remove("hidden");
  $("#viz_panels").classList.add("hidden");
  $("#viz_curve_wrap").classList.add("hidden");
  $("#viz_nav").classList.add("hidden");
  const before = await fileBytes(pd.clientFile);
  let after = null;
  try {
    const solId = pd.solutionId;
    after = await fetchBytes(solId, "solution");
  } catch (e) { after = null; }
  window.vizSeries = after
    ? [{ label: "client", bytes: before, color: VIZ_COLORS[0] },
       { label: "solution", bytes: after, color: VIZ_COLORS[1] }]
    : [{ label: "client", bytes: before, color: VIZ_COLORS[0] }];
  spec.changed = true;
  window.vizMaps = [spec];
  fillFormFromSpec(spec);
  vizInfo(`Zone #${z.i + 1} · 0x${z.off.toString(16)} · ${spec.rows}×${spec.cols}`);
  selectMap(0, spec);
}

/* ---------- Courbe (valeur en fonction de l'adresse) ---------- */
function sampleAt(bytes, idx, bits, be) {
  const o = idx * (bits / 8);
  if (bits === 8) return bytes[o];
  if (bits === 16) return be ? ((bytes[o] << 8) | bytes[o + 1]) : ((bytes[o + 1] << 8) | bytes[o]);
  const b0 = bytes[o], b1 = bytes[o + 1], b2 = bytes[o + 2], b3 = bytes[o + 3];
  return be ? (b0 * 16777216 + b1 * 65536 + b2 * 256 + b3)
            : (b3 * 16777216 + b2 * 65536 + b1 * 256 + b0);
}
let curveStart = 0, curveCount = 512;
function curveBps() { return parseInt($("#viz_bits").value, 10) / 8; }
function curveTotal() {
  const bps = curveBps();
  return Math.min(...window.vizSeries.map(s => Math.floor(s.bytes.length / bps)));
}

function renderCurve() {
  const series = window.vizSeries;
  if (!series || !series.length) return;
  const bits = parseInt($("#viz_bits").value, 10), be = $("#viz_endian").value === "be";
  const bps = bits / 8, plein = Math.pow(2, bits), signe = $("#viz_signe").checked;
  const lire = (octets, i) => { const v = sampleAt(octets, i, bits, be); return signe && v >= plein / 2 ? v - plein : v; };
  const total = curveTotal();
  curveCount = Math.max(16, Math.min(curveCount, total));
  const maxStart = Math.max(0, total - curveCount);
  if (curveStart > maxStart) curveStart = maxStart;
  if (curveStart < 0) curveStart = 0;
  const slider = $("#viz_pos"); slider.max = maxStart; slider.value = curveStart;

  const canvas = $("#viz_curve_canvas"), W = 1100, H = 440, PADL = 50, PADB = 18;
  canvas.width = W; canvas.height = H;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#0e1116"; ctx.fillRect(0, 0, W, H);
  const plotW = W - PADL, plotH = H - PADB;
  // bandes des zones modifiées (diff), sous la grille et les courbes
  const regs = window.vizDiffRegions || [];
  for (let k = 0; k < regs.length; k++) {
    const s0 = regs[k][0] / bps, s1 = (regs[k][1] + 1) / bps;   // bornes en échantillons
    const a = Math.max(s0, curveStart), b = Math.min(s1, curveStart + curveCount);
    if (b <= a) continue;
    const x0 = PADL + (a - curveStart) / curveCount * plotW;
    const w = Math.max(1.5, (b - a) / curveCount * plotW);
    const cur = k === window.vizDiffIdx;
    ctx.fillStyle = cur ? "rgba(255,90,30,0.30)" : "rgba(255,150,60,0.13)";
    ctx.fillRect(x0, 0, w, plotH);
    if (cur) { ctx.strokeStyle = "rgba(255,120,40,0.85)"; ctx.lineWidth = 1; ctx.strokeRect(x0, 0, w, plotH); }
  }
  // échelle verticale : tout le type, ou — par défaut — ce que la fenêtre montre vraiment (avec un peu de marge)
  let bas = signe ? -plein / 2 : 0, haut = signe ? plein / 2 - 1 : plein - 1;
  if ($("#viz_autoy").checked) {
    let mn = Infinity, mx = -Infinity;
    const pas = Math.max(1, Math.floor(curveCount / 200000));                       // très grande fenêtre : un échantillon suffit
    for (const s of series) for (let i = 0; i < curveCount && curveStart + i < total; i += pas) {
      const v = lire(s.bytes, curveStart + i);
      if (v < mn) mn = v;
      if (v > mx) mx = v;
    }
    if (mn <= mx) { const marge = Math.max(1, (mx - mn) * 0.06); bas = Math.max(bas, Math.floor(mn - marge)); haut = Math.min(haut, Math.ceil(mx + marge)); }
  }
  const etendue = Math.max(1, haut - bas), yDe = v => plotH - (Math.min(haut, Math.max(bas, v)) - bas) / etendue * plotH;
  window.curveVue = { bas, haut, bits, be, bps, signe, total };
  // grille + axe Y
  ctx.font = "10px monospace"; ctx.textBaseline = "middle";
  for (let g = 0; g <= 4; g++) {
    const y = plotH - g / 4 * plotH;
    ctx.strokeStyle = "#2a3242"; ctx.beginPath(); ctx.moveTo(PADL, y); ctx.lineTo(W, y); ctx.stroke();
    ctx.fillStyle = "#8b97a7"; ctx.textAlign = "right"; ctx.fillText(Math.round(bas + etendue * g / 4), PADL - 6, y);
  }
  // axe X (offsets)
  ctx.textAlign = "center"; ctx.textBaseline = "top";
  for (let g = 0; g <= 8; g++) {
    const x = PADL + g / 8 * plotW, off = (curveStart + Math.round(g / 8 * curveCount)) * bps;
    ctx.strokeStyle = "#1c2230"; ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, plotH); ctx.stroke();
    ctx.fillStyle = "#8b97a7"; ctx.fillText("0x" + off.toString(16), x, plotH + 3);
  }
  const start = curveStart, count = curveCount;
  const envelope = count > plotW;   // plus de valeurs que de pixels -> min/max
  for (const s of series) {
    ctx.strokeStyle = s.color; ctx.lineWidth = 1;
    if (!envelope) {
      ctx.beginPath();
      for (let i = 0; i < count && start + i < total; i++) {
        const v = lire(s.bytes, start + i);
        const x = PADL + (count > 1 ? i / (count - 1) : 0) * plotW;
        const y = yDe(v);
        i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      ctx.stroke();
      if (count <= 160) {                                                        // peu de valeurs : un point par valeur
        ctx.fillStyle = s.color;
        for (let i = 0; i < count && start + i < total; i++) ctx.fillRect(PADL + (count > 1 ? i / (count - 1) : 0) * plotW - 1.5, yDe(lire(s.bytes, start + i)) - 1.5, 3, 3);
      }
    } else {
      const spp = count / plotW;
      const colMin = new Float64Array(plotW).fill(Infinity);
      const colMax = new Float64Array(plotW).fill(-Infinity);
      for (let i = 0; i < count && start + i < total; i++) {
        const v = lire(s.bytes, start + i);
        let c = (i / spp) | 0; if (c >= plotW) c = plotW - 1;
        if (v < colMin[c]) colMin[c] = v;
        if (v > colMax[c]) colMax[c] = v;
      }
      ctx.beginPath();
      for (let c = 0; c < plotW; c++) {
        if (colMax[c] === -Infinity) continue;
        const x = PADL + c + 0.5;
        ctx.moveTo(x, yDe(colMin[c]));
        ctx.lineTo(x, yDe(colMax[c]) - 0.5);
      }
      ctx.stroke();
    }
  }
  const leg = series.map(s => `<span style="color:${s.color}">■</span> ${esc(s.label)}`).join("&nbsp;&nbsp;");
  $("#viz_pos_label").innerHTML = `${leg} &nbsp;·&nbsp; offset 0x${(start * bps).toString(16)} `
    + `· ${count.toLocaleString("fr")} valeurs ${bits}-bit ${be ? "BE" : "LE"}`
    + `${envelope ? " (enveloppe min/max)" : ""} · total ${total.toLocaleString("fr")}`;
  curveOverviewDraw();
}

/* Vue d'ensemble : tout le fichier sur une bande. En clair ce qui porte des données, en sombre le vide (00 / FF) ;
   les différences en orange ; le cadre blanc est la fenêtre de la courbe. Calculée une fois par chargement. */
const OV_W = 1100, OV_H = 30;
function curveOverviewBuild() {
  const s = window.vizSeries && window.vizSeries[0];
  if (!s) { window.curveOv = null; return; }
  const n = s.bytes.length, dens = new Float32Array(OV_W), par = n / OV_W;
  for (let c = 0; c < OV_W; c++) {
    const a = Math.floor(c * par), b = Math.max(a + 1, Math.floor((c + 1) * par)), pas = Math.max(1, Math.floor((b - a) / 96));
    let plein = 0, vus = 0;
    for (let i = a; i < b; i += pas) { const o = s.bytes[i]; if (o !== 0 && o !== 0xFF) plein++; vus++; }
    dens[c] = vus ? plein / vus : 0;
  }
  window.curveOv = { dens, n };
}
function curveOverviewDraw() {
  const cv = $("#viz_overview"), ov = window.curveOv;
  if (!cv || !ov) return;
  cv.width = OV_W; cv.height = OV_H;
  const ctx = cv.getContext("2d");
  ctx.fillStyle = "#0e1116"; ctx.fillRect(0, 0, OV_W, OV_H);
  for (let c = 0; c < OV_W; c++) {
    if (ov.dens[c] <= 0) continue;
    ctx.fillStyle = `rgba(120,170,255,${0.18 + 0.72 * ov.dens[c]})`;
    ctx.fillRect(c, OV_H - 4 - ov.dens[c] * (OV_H - 8), 1, 4 + ov.dens[c] * (OV_H - 8));
  }
  ctx.fillStyle = "rgba(255,120,40,0.9)";
  for (const r of (window.vizDiffRegions || [])) ctx.fillRect(Math.floor(r[0] / ov.n * OV_W), 0, Math.max(1, Math.ceil((r[1] - r[0] + 1) / ov.n * OV_W)), 4);
  const bps = curveBps(), x0 = curveStart * bps / ov.n * OV_W, w = Math.max(3, curveCount * bps / ov.n * OV_W);
  ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5; ctx.strokeRect(Math.min(OV_W - w, x0) + 0.75, 0.75, w - 1.5, OV_H - 1.5);
}
// La courbe s'ouvre là où le fichier porte des données, pas sur le vide du début
function curvePremierePlace() {
  const s = window.vizSeries && window.vizSeries[0];
  if (!s) return 0;
  const b = s.bytes, bps = curveBps();
  for (let i = 0; i + 64 <= b.length; i += 64) {
    let plein = 0;
    for (let k = 0; k < 64; k += 2) if (b[i + k] !== 0 && b[i + k] !== 0xFF) plein++;
    if (plein >= 8) return Math.floor(i / bps);
  }
  return 0;
}

function zoomCurve(factor, centerSample) {
  const total = curveTotal();
  const newCount = Math.max(16, Math.min(Math.round(curveCount * factor), total));
  if (centerSample == null) centerSample = curveStart + curveCount / 2;
  curveStart = Math.round(centerSample - (centerSample - curveStart) * (newCount / curveCount));
  curveCount = newCount;
  renderCurve();
}

async function doCurve() {
  vizInfo(`<span class="spin"></span> chargement…`);
  window.vizNote = "";
  window.vizSeries = await vizLoadSeries(true);
  setupCurveView();
}

function setupCurveView() {
  const w = $("#viz_window").value;
  curveCount = (w === "all") ? curveTotal() : parseInt(w, 10);
  curveStart = (w === "all") ? 0 : curvePremierePlace();
  curveOverviewBuild();
  // zones de différence si 2 séries (avant/après, original/solution, 2 fichiers)
  if (window.vizSeries.length === 2) {
    window.vizDiffRegions = diffRegions(window.vizSeries[0].bytes, window.vizSeries[1].bytes, 64);
  } else {
    window.vizDiffRegions = [];
  }
  window.vizDiffIdx = -1;
  const hasDiff = window.vizDiffRegions.length > 0;
  $("#viz_difffirst").classList.toggle("hidden", !hasDiff);
  $("#viz_diffprev").classList.toggle("hidden", !hasDiff);
  $("#viz_diffnext").classList.toggle("hidden", !hasDiff);
  $("#viz_difflast").classList.toggle("hidden", !hasDiff);
  $("#viz_nav").classList.remove("hidden");
  const note = window.vizNote ? ` · ${window.vizNote}` : "";
  const dn = hasDiff ? ` · ${window.vizDiffRegions.length} zone(s) de différence surlignées (◀ Δ / Δ ▶)` : "";
  if (hasDiff) { const bps = curveBps(); curveStart = Math.max(0, Math.floor(window.vizDiffRegions[0][0] / bps) - Math.floor(curveCount / 4)); }   // deux fichiers : on ouvre sur la première différence
  vizInfo(`Courbe — molette pour zoomer, glisser ou barre pour défiler, bande du haut pour sauter ailleurs.${dn}${note}`);
  renderCurve();
}

/* Visualiser le résultat de l'auto-patch : client (avant) vs patché (après) */
async function visualizeFromPatch() {
  const pd = window.patchData;
  if (!pd || !pd.clientFile) return;
  const before = await fileBytes(pd.clientFile);
  const fd = new FormData();
  fd.append("file", pd.clientFile);
  fd.append("id", pd.solutionId);
  fd.append("partial", $("#patch_partial").checked ? "1" : "0");
  fd.append("preview", "1");
  const r = await fetch("/patch/apply", { method: "POST", body: fd });
  if (!r.ok) { alert("Impossible de prévisualiser le patch."); return; }
  const after = new Uint8Array(await r.arrayBuffer());
  window.vizNote = "aperçu auto-patch — non enregistré";
  window.vizSeries = [
    { label: "client (avant)", bytes: before, color: VIZ_COLORS[0] },
    { label: "patché (après)", bytes: after, color: VIZ_COLORS[1] },
  ];
  $("#viz_type").value = "curve";
  showView("viz");
  vizUpdateControls();
  $("#viz_panels").classList.add("hidden");
  $("#viz_cartes_wrap").classList.add("hidden");
  $("#viz_curve_wrap").classList.remove("hidden");
  setupCurveView();
}

function diffRegions(a, b, gap) {
  const n = Math.max(a.length, b.length), regs = [];
  let start = -1, last = -1;
  for (let i = 0; i < n; i++) {
    const av = i < a.length ? a[i] : -1, bv = i < b.length ? b[i] : -2;
    if (av !== bv) { if (start < 0) start = i; last = i; }
    else if (start >= 0 && i - last > gap) { regs.push([start, last]); start = -1; }
  }
  if (start >= 0) regs.push([start, last]);
  return regs;
}

function gotoDiff(dir, absIdx) {
  const regs = window.vizDiffRegions || [];
  if (!regs.length) return;
  let idx;
  if (absIdx != null) {
    idx = absIdx < 0 ? regs.length + absIdx : absIdx;   // -1 = dernière
  } else {
    idx = (window.vizDiffIdx == null ? -1 : window.vizDiffIdx) + dir;
  }
  idx = Math.max(0, Math.min(regs.length - 1, idx));
  window.vizDiffIdx = idx;
  const bps = curveBps();
  const regStartSample = Math.floor(regs[idx][0] / bps);
  curveStart = Math.max(0, regStartSample - Math.floor(curveCount / 4));
  renderCurve();
  $("#viz_pos_label").innerHTML =
    `Δ ${idx + 1}/${regs.length} · offset 0x${regs[idx][0].toString(16)} `
    + `(longueur ${(regs[idx][1] - regs[idx][0] + 1)} octets) — ` + $("#viz_pos_label").innerHTML;
}

/* navigation / zoom courbe */
$("#viz_render").onclick = async () => {
  const type = $("#viz_type").value;
  $("#viz_panels").classList.toggle("hidden", type !== "map");
  $("#viz_curve_wrap").classList.toggle("hidden", type !== "curve");
  $("#viz_nav").classList.toggle("hidden", type !== "curve");
  $("#viz_cartes_wrap").classList.toggle("hidden", type !== "cartes");
  try {
    if (type === "map") await doMap();
    else if (type === "cartes") await doCartes();
    else await doCurve();
  }
  catch (e) { vizInfo("Erreur : " + e.message); }
};
$("#viz_pos").addEventListener("input", () => { curveStart = parseInt($("#viz_pos").value, 10); renderCurve(); });
$("#viz_prev").onclick = () => { curveStart -= curveCount; renderCurve(); };
$("#viz_next").onclick = () => { curveStart += curveCount; renderCurve(); };
$("#viz_difffirst").onclick = () => gotoDiff(0, 0);
$("#viz_diffprev").onclick = () => gotoDiff(-1);
$("#viz_diffnext").onclick = () => gotoDiff(1);
$("#viz_difflast").onclick = () => gotoDiff(0, -1);
$("#viz_zoomin").onclick = () => zoomCurve(0.5, null);
$("#viz_zoomout").onclick = () => zoomCurve(2, null);
$("#viz_window").addEventListener("change", () => {
  if (!window.vizSeries.length) return;
  const w = $("#viz_window").value;
  curveCount = (w === "all") ? curveTotal() : parseInt(w, 10);
  renderCurve();
});
["viz_bits", "viz_endian", "viz_autoy", "viz_signe"].forEach(id =>
  $("#" + id).addEventListener("change", () => { if (window.vizSeries.length) renderCurve(); }));
// bande d'ensemble : un clic (ou un glisser) y centre la fenêtre
(() => {
  const ov = $("#viz_overview"); let tenu = false;
  const aller = e => {
    if (!window.curveOv || !window.vizSeries.length) return;
    const r = ov.getBoundingClientRect(), f = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    curveStart = Math.round(f * window.curveOv.n / curveBps() - curveCount / 2); renderCurve();
  };
  ov.addEventListener("mousedown", e => { tenu = true; aller(e); });
  ov.addEventListener("mousemove", e => { if (tenu) aller(e); });
  window.addEventListener("mouseup", () => { tenu = false; });
})();
// courbe : glisser pour défiler, survol pour lire l'adresse et la valeur
(() => {
  const cv = $("#viz_curve_canvas"), PADL = 50, W = 1100; let depart = null;
  const rang = e => { const r = cv.getBoundingClientRect(); return ((e.clientX - r.left) / r.width * W - PADL) / (W - PADL); };
  cv.addEventListener("mousedown", e => { if (window.vizSeries.length) { depart = { f: rang(e), start: curveStart }; cv.style.cursor = "grabbing"; } });
  window.addEventListener("mouseup", () => { depart = null; cv.style.cursor = ""; });
  cv.addEventListener("mouseleave", () => { $("#viz_survol").textContent = ""; });
  cv.addEventListener("mousemove", e => {
    const v = window.curveVue;
    if (!v || !window.vizSeries.length) return;
    const f = rang(e);
    if (depart) { curveStart = Math.round(depart.start - (f - depart.f) * curveCount); renderCurve(); return; }
    if (f < 0 || f > 1) { $("#viz_survol").textContent = ""; return; }
    const i = Math.min(v.total - 1, curveStart + Math.round(f * (curveCount - 1))), plein = Math.pow(2, v.bits);
    const val = s => { const x = sampleAt(s.bytes, i, v.bits, v.be); return v.signe && x >= plein / 2 ? x - plein : x; };
    $("#viz_survol").textContent = `0x${(i * v.bps).toString(16).toUpperCase()} : ` + window.vizSeries.map(s => (window.vizSeries.length > 1 ? s.label + " " : "") + val(s)).join(" · ");
  });
})();
$("#viz_go").onclick = () => {
  const t = $("#viz_addr").value.trim(); if (!t) return;
  const off = t.toLowerCase().startsWith("0x") ? parseInt(t, 16) : parseInt(t, 10);
  if (isNaN(off)) return;
  curveStart = Math.floor(off / curveBps()); renderCurve();
};
$("#viz_curve_canvas").addEventListener("wheel", (e) => {
  if (!window.vizSeries.length) return;
  e.preventDefault();
  const rect = e.currentTarget.getBoundingClientRect();
  const PADL = 50, W = 1100, plotW = W - PADL;
  const cx = (e.clientX - rect.left) / rect.width * W;       // coord canvas
  const frac = Math.max(0, Math.min(1, (cx - PADL) / plotW));
  const centerSample = curveStart + frac * curveCount;
  zoomCurve(e.deltaY > 0 ? 1.5 : 1 / 1.5, centerSample);
}, { passive: false });

/* ===================== Auto-patch ===================== */
let patchSolLoaded = false;
window.patchData = null;
window.patchSolutions = [];

async function initPatch() {
  if (!patchSolLoaded) {
    const r = await fetch("/solutions");
    const d = await r.json();
    // seules les fiches qui ont un fichier solution servent à patcher (les lectures d'origine seules sont écartées)
    window.patchSolutions = d.solutions.filter(s => s.solution_file);
    patchSolLoaded = true;
    if ($("#patch_sol").value) choisirSolutionPatch($("#patch_sol").value, true);
  }
  await fillPatchDossiers();
}

/* Choix de la solution : recherche + suggestions d'après le fichier client (au lieu d'une liste déroulante) */
window.patchMatches = [];
function libelleFiche(s) { return s.vehicle_label || s.ecu_version || ("#" + s.id); }
function choisirSolutionPatch(id, silencieux) {
  const s = (window.patchSolutions || []).find(x => String(x.id) === String(id));
  $("#patch_sol").value = s ? String(s.id) : "";
  $("#patch_sol_q").value = s ? `${libelleFiche(s)} — ${s.solution_type || "type ?"}` : "";
  $("#patch_sol_list").classList.add("hidden");
  if (s && !silencieux && $("#patch_file").files[0]) analyzePatch($("#patch_file").files[0], String(s.id));
}
function afficherChoixPatch() {
  const q = $("#patch_sol_q").value.trim().toLowerCase();
  const sols = window.patchSolutions || [];
  const parId = new Map(sols.map(s => [s.id, s]));
  const ligne = (s, extra) => `<button type="button" class="patch-sol-item" data-sid="${s.id}">
      <b>${esc(libelleFiche(s))}</b>${extra || ""}
      <span class="muted small">${esc([s.solution_type, s.ecu_platform, s.ecu_version, s.manufacturer].filter(Boolean).join(" · "))}
        ${s.stock_size ? " · " + Math.round(s.stock_size / 1024) + " Ko" : ""}</span></button>`;
  let html = "";
  if (!q) {
    const sugg = (window.patchMatches || []).filter(m => parId.has(m.id)).slice(0, 12);
    html = sugg.length
      ? `<div class="patch-sol-titre">Compatibles avec le fichier client</div>` + sugg.map(m => ligne(parId.get(m.id),
          ` <span class="badge ${m.exact || m.same_stock ? "ok" : "warn"}">${m.exact ? "stock identique" : m.same_stock ? "même stock" : Math.round(m.score * 100) + " %"}</span>`)).join("")
      : `<div class="patch-sol-titre">${$("#patch_file").files[0] ? "Aucune solution compatible trouvée — cherche par véhicule, ECU…" : "Choisis d'abord le fichier client : les solutions compatibles s'affichent ici."}</div>`;
  } else {
    const mots = q.split(/\s+/);
    const trouve = sols.filter(s => {
      const t = [s.vehicle_label, s.ecu_version, s.ecu_platform, s.manufacturer, s.solution_type, s.tags, s.notes].join(" ").toLowerCase();
      return mots.every(m => t.includes(m));
    });
    html = trouve.length ? trouve.slice(0, 60).map(s => ligne(s)).join("")
      + (trouve.length > 60 ? `<div class="patch-sol-titre">… ${trouve.length - 60} autres : précise la recherche</div>` : "")
      : `<div class="patch-sol-titre">Aucune fiche avec fichier solution ne correspond.</div>`;
  }
  $("#patch_sol_list").innerHTML = html;
  $("#patch_sol_list").classList.remove("hidden");
}
$("#patch_sol_q").addEventListener("focus", async () => { await initPatch(); afficherChoixPatch(); });
$("#patch_sol_q").addEventListener("input", () => { $("#patch_sol").value = ""; afficherChoixPatch(); });
$("#patch_sol_q").addEventListener("keydown", e => {
  if (e.key === "Escape") $("#patch_sol_list").classList.add("hidden");
  if (e.key === "Enter") { const b = $("#patch_sol_list .patch-sol-item"); if (b) { e.preventDefault(); choisirSolutionPatch(b.dataset.sid); } }
});
$("#patch_sol_list").addEventListener("mousedown", e => {
  const b = e.target.closest("[data-sid]");
  if (b) { e.preventDefault(); choisirSolutionPatch(b.dataset.sid); }
});
$("#patch_sol_q").addEventListener("blur", () => setTimeout(() => $("#patch_sol_list").classList.add("hidden"), 150));
$("#patch_file").addEventListener("change", async () => {
  const f = $("#patch_file").files[0];
  window.patchMatches = [];
  if (!f) return;
  try {
    await initPatch();
    const fd = new FormData(); fd.append("file", f); fd.append("relpath", f.name);
    const d = await (await fetch("/analyze", { method: "POST", body: fd })).json();
    window.patchMatches = d.matches || [];
    if (!$("#patch_sol").value) { $("#patch_sol_q").focus(); afficherChoixPatch(); }
  } catch (e) { /* la recherche manuelle reste possible */ }
});

function bytesEqualRange(a, b, off, len) {
  for (let i = 0; i < len; i++) if (a[off + i] !== b[off + i]) return false;
  return true;
}

/* caractérisation locale d'une zone (sur l'original) + motif de changement */
function zoneFeatures(orig, sol, off, len) {
  const bits = (len >= 8 && len % 2 === 0) ? 16 : 8;
  const vals = [];
  if (bits === 16) for (let i = 0; i < len; i += 2) vals.push(orig[off + i] | (orig[off + i + 1] << 8));
  else for (let i = 0; i < len; i++) vals.push(orig[off + i]);
  let min = Infinity, max = -Infinity, sumAbs = 0, signChanges = 0, incr = 0, prevSign = 0;
  for (let i = 0; i < vals.length; i++) {
    if (vals[i] < min) min = vals[i];
    if (vals[i] > max) max = vals[i];
    if (i > 0) {
      const dlt = vals[i] - vals[i - 1];
      sumAbs += Math.abs(dlt);
      if (dlt >= 0) incr++;
      const sg = Math.sign(dlt);
      if (sg !== 0 && prevSign !== 0 && sg !== prevSign) signChanges++;
      if (sg !== 0) prevSign = sg;
    }
  }
  const range = max - min;
  const avgDelta = vals.length > 1 ? sumAbs / (vals.length - 1) : 0;
  const smooth = range > 0 ? avgDelta / range : 0;
  const monotonic = vals.length > 3 && incr >= (vals.length - 1) * 0.92 && range > 0;
  let shape;
  if (range === 0) shape = "constant";
  else if (monotonic) shape = "monotonic";
  else if (smooth < 0.18 && len >= 16) shape = "smooth";
  else shape = "noisy";

  // motif de changement (sur la solution dans la zone)
  let allZero = true, allFF = true, allSame = true;
  const first = sol[off];
  for (let i = 0; i < len; i++) {
    const b = sol[off + i];
    if (b !== 0) allZero = false;
    if (b !== 0xFF) allFF = false;
    if (b !== first) allSame = false;
  }
  let change = "mixed";
  if (allZero) change = "zeroed";
  else if (allFF) change = "ff";
  else if (allSame) change = "constant";

  // plage de la solution dans la zone
  let smin = Infinity, smax = -Infinity;
  for (let i = 0; i < len; i++) { const b = sol[off + i]; if (b < smin) smin = b; if (b > smax) smax = b; }

  return { bits, shape, change, origRange: [min, max], solRange: [smin, smax],
           signChanges, smooth: +smooth.toFixed(3) };
}

function ficheContext(ficheType) {
  const t = (ficheType || "").toLowerCase();
  if (/fap|dpf/.test(t)) return " · contexte FAP/DPF";
  if (/scr|adblue/.test(t)) return " · contexte AdBlue/SCR";
  if (/egr/.test(t)) return " · contexte EGR";
  if (/stage|stg/.test(t)) return " · contexte Stage";
  if (/dtc|mil/.test(t)) return " · contexte DTC/voyant";
  return "";
}

function localZoneLabel(f, ficheType, len) {
  let shapeWord;
  if (f.shape === "monotonic") shapeWord = "axe (croissant)";
  else if (f.shape === "constant") shapeWord = "scalaire / drapeau";
  else if (f.shape === "smooth") shapeWord = "table / cartographie";
  else if (len <= 4) shapeWord = "scalaire / limiteur";
  else shapeWord = "données";
  const ch = { zeroed: "mise à 0", ff: "0xFF", constant: "valeur forcée", mixed: "" }[f.change];
  return shapeWord + (ch ? " — " + ch : "") + ficheContext(ficheType);
}

function selectedFiche() {
  const id = +$("#patch_sol").value;
  return (window.patchSolutions || []).find(s => s.id === id) || {};
}

function renderPatchReport() {
  const pd = window.patchData;
  const rep = $("#patch_report");
  if (!pd) { rep.innerHTML = ""; return; }
  if (pd.multi && (!pd.zones || !pd.zones.length)) {
    const fl = (pd.fiches || []).map(f =>
      `<li>#${f.id} · ${esc(f.solution_type || "")} · ${esc(f.verdict || f.error || "")}
        · ${f.matched || 0}/${(f.zones || []).length} zones</li>`).join("");
    const cl = (pd.conflicts || []).slice(0, 20).map(c =>
      `<li>0x${Number(c.a_off).toString(16)} ${esc(c.a_type)} ↔ ${esc(c.b_type)} (${c.overlap} o)</li>`).join("");
    rep.innerHTML = `${pd.autoNote ? `<div class="patch-auto">${esc(pd.autoNote)}</div>` : ""}
      <div class="patch-client">Fichier client : <b>${esc(pd.clientName)}</b>
        ${pd.header_note ? `<div class="muted small">${esc(pd.header_note)}</div>` : ""}</div>
      ${pd.rsa_note ? `<div class="patch-rsa">${esc(pd.rsa_note)}</div>` : ""}
      <div class="${pd.vcls}">${esc(pd.verdict_text || pd.verdict || "")}</div>
      <div class="patch-stats">${esc(pd.stats || "")} · ${esc(pd.combined_type || "")}</div>
      <ul class="combo-list">${fl}</ul>
      ${cl ? `<div class="patch-warn">Conflits</div><ul class="combo-list">${cl}</ul>` : ""}
      <div class="patch-note">${esc((pd.checksum && pd.checksum.note) || "")}</div>
      <p><button type="button" class="ghost" id="combo2d">Cartes 2D multi-SOL</button></p>`;
    const c2 = $("#combo2d");
    if (c2) c2.onclick = openComboMaps;
    return;
  }
  const aiOn = pd.aiLabels && pd.aiLabels.length;
  const aiMap = {};
  if (aiOn) for (const l of pd.aiLabels) aiMap[l.i] = l;

  const rows = pd.zones.slice(0, 60).map(z => {
    const ai = aiMap[z.i];
    const aiCell = aiOn
      ? `<td>${ai ? esc(ai.label) + (ai.confidence ? ` <span class="muted">(${esc(ai.confidence)})</span>` : "") : "—"}</td>`
      : "";
    return `<tr class="${z.ok && !z.rsa ? "" : "zbad"}">
      <td>${z.i + 1}</td><td>0x${z.off.toString(16)}</td><td>${z.len} o</td>
      <td>${z.rsa ? "RSA — ignorée" : (z.ok ? "compatible" : "⚠ diffère")}</td>
      <td><span class="zchip zchip-${esc((z.zone && z.zone.code) || "data")}">${esc(z.localLabel)}</span></td>${aiCell}
      <td>${z.map
        ? `<button type="button" class="ghost sm" data-zi="${z.i}">2D ${z.map.rows}×${z.map.cols}</button>`
        : "—"}</td></tr>`;

  }).join("");

  rep.innerHTML = `${pd.autoNote ? `<div class="patch-auto">${esc(pd.autoNote)}</div>` : ""}
    <div class="patch-client">Fichier client : <b>${esc(pd.clientName)}</b>
      ${pd.header_note ? `<div class="muted small">${esc(pd.header_note)}</div>` : ""}</div>
    ${pd.rsa_note ? `<div class="patch-rsa">${esc(pd.rsa_note)}</div>` : ""}
    <div class="${pd.vcls}">${esc((pd.verdict_text || pd.verdict || "").replace(/[✅🟡🔴]/g, "").trim())}</div>
    <div class="patch-stats">${esc(pd.stats || "")}</div>
    <table class="patch-table"><thead><tr><th>#</th><th>Offset</th><th>Taille</th><th>État</th>
      <th>Type (local)</th>${aiOn ? "<th>Type (IA)</th>" : ""}<th>Carte</th></tr></thead>
    <tbody>${rows}</tbody></table>
    ${pd.zones.length > 60 ? `<div class="muted small">… ${pd.zones.length - 60} zone(s) de plus</div>` : ""}
    <div class="patch-note ${pd.checksum && pd.checksum.ready && !pd.rsa ? "" : "patch-warn"}">${esc((pd.checksum && pd.checksum.note)
      || "Vérifie toujours le fichier patché avant de le flasher.")}
      ${pd.checksum && !(pd.checksum.ready && !pd.rsa)
        ? " — pas « prêt à flasher » (checksums inconnus, RSA, ou non applicables)."
        : ""}</div>`;

  rep.querySelectorAll("button[data-zi]").forEach(btn => {
    btn.onclick = () => openZoneMap(+btn.dataset.zi);
  });
}

$("#patch_analyze").onclick = () => analyzePatch($("#patch_file").files[0], $("#patch_sol").value);

$("#patch_autofind").onclick = async () => {
  const f = $("#patch_file").files[0];
  const rep = $("#patch_report");
  if (!f) { rep.innerHTML = `<div class="patch-bad">Choisis d'abord un fichier client.</div>`; return; }
  $("#patch_gen").classList.add("hidden");
  $("#patch_ai").classList.add("hidden");
  rep.innerHTML = `<span class="spin"></span> recherche de la meilleure solution…`;
  try {
    const fd = new FormData();
    fd.append("file", f);
    fd.append("relpath", f.name);
    const d = await (await fetch("/analyze", { method: "POST", body: fd })).json();
    await initPatch();
    const avecFichier = new Set((window.patchSolutions || []).map(s => s.id));
    const matches = (d.matches || []).filter(m => avecFichier.has(m.id));   // une lecture d'origine seule ne patche rien
    window.patchMatches = d.matches || [];
    if (!matches.length) {
      rep.innerHTML = `<div class="patch-bad">Aucune correspondance trouvée pour ce fichier dans la base.</div>`;
      return;
    }
    const size = f.size;
    const body = (d.incoming && d.incoming.body_size) || size;
    const sameSize = matches.filter(m => m.stock_size === size || m.stock_size === body);
    const pool = sameSize.length ? sameSize : matches;
    pool.sort((a, b) => (b.exact === true) - (a.exact === true) || b.score - a.score);
    const best = pool[0];

    let why;
    if (best.exact) why = "fichier identique au stock de cette fiche";
    else if (sameSize.length) why = `même taille · similarité ${Math.round(best.score * 100)}%`;
    else why = `⚠ aucune fiche de même taille — meilleur score ${Math.round(best.score * 100)}% (vérifie la compatibilité)`;

    await initPatch();
    choisirSolutionPatch(best.id, true);
    const note = `Solution auto-sélectionnée : ${best.vehicle_label || best.ecu_version || ("#" + best.id)} — ${why}.`;
    await analyzePatch(f, String(best.id), note);
  } catch (e) {
    rep.innerHTML = `<div class="patch-bad">Erreur : ${esc(e.message)}</div>`;
  }
};

async function analyzePatch(f, id, autoNote) {
  const rep = $("#patch_report");
  $("#patch_gen").classList.add("hidden");
  $("#patch_ai").classList.add("hidden");
  window.patchData = null;
  window.patchAutoNote = autoNote || "";
  if (!f) { rep.innerHTML = `<div class="patch-bad">Choisis un fichier client.</div>`; return; }
  if (!id) { rep.innerHTML = `<div class="patch-bad">Aucune solution sélectionnée.</div>`; return; }
  rep.innerHTML = `<span class="spin"></span> analyse…`;
  try {
    const fd = new FormData();
    fd.append("file", f);
    const multi = String(id).includes(",");
    fd.append(multi ? "ids" : "id", id);
    const r = await fetch(multi ? "/patch/analyze_multi" : "/patch/analyze", { method: "POST", body: fd });
    const d = await r.json();
    if (d.error === "original_missing") {
      const fi = (window.patchSolutions || []).find(x => String(x.id) === String(id).split(",")[0]) || {};
      rep.innerHTML = DISTANTS
        ? `<div class="patch-bad">Sur l'outil en ligne, les fichiers de la bibliothèque restent sur le PC atelier :
            l'Auto-patch se fait dans Carto Matcher sur le PC.</div>`
        : `<div class="patch-bad">Le fichier <b>original</b> de cette solution est introuvable sur ce PC${fi.original_file ? ` :<br><code>${esc(fi.original_file)}</code>` : ""}.
        <br>OneDrive pas encore synchronisé ou dossier déplacé ? Tableau de bord → Fichiers CARTOS pour indiquer le bon dossier.</div>`;
      return;
    }
    if (d.error === "solution_missing") {
      rep.innerHTML = `<div class="patch-bad">Le fichier <b>solution</b> de cette fiche est introuvable sur le disque.</div>`;
      return;
    }
    if (d.error === "taille_incompatible_orig_sol") {
      rep.innerHTML = `<div class="patch-bad">Incompatible : original et solution n'ont pas la même taille
        (${esc(d.detail || "")}). Patch positionnel impossible.</div>`;
      return;
    }
    if (d.error === "taille_incompatible_client") {
      rep.innerHTML = `<div class="patch-bad">Incompatible : ${esc(d.detail || "taille client ≠ original")}.
        Même avec retrait du header programmeur, les corps ne collent pas.</div>`;
      return;
    }
    if (d.error === "solution_identique_original") {
      rep.innerHTML = `<div class="patch-warn">Cette solution est identique à son original : aucune modification à appliquer.</div>`;
      return;
    }
    if (d.error === "stocks_melanges") {
      const g = (d.groups || []).map(x => `${x.types} (${x.n})`).join(" · ");
      rep.innerHTML = `<div class="patch-bad">Stocks / calibres différents — combinaison refusée.
        ${esc(g)}. Décoche les fiches qui ne sont pas le même SW.</div>`;
      return;
    }
    if (d.error) {
      rep.innerHTML = `<div class="patch-bad">${esc(d.detail || d.error)}</div>`;
      return;
    }
    window.patchData = {
      ...d,
      clientFile: f,
      solutionId: (d.ids && d.ids.length) ? d.ids.join(",") : id,
      autoNote: window.patchAutoNote || "",
      clientName: d.clientName || f.name,
      aiLabels: null,
    };
    renderPatchReport();
    $("#patch_gen").classList.remove("hidden");
    $("#patch_partial_wrap").classList.toggle("hidden", d.allMatched);
    $("#patch_partial").checked = false;
    $("#patch_generate").disabled = false;
    $("#patch_ai").classList.remove("hidden");
    $("#patch_ai_run").disabled = !$("#patch_ai_toggle").checked;
    $("#patch_ai_status").textContent = "";
  } catch (e) {
    rep.innerHTML = `<div class="patch-bad">Erreur : ${esc(e.message)}</div>`;
  }
}

$("#patch_ai_toggle").addEventListener("change", () => {
  $("#patch_ai_run").disabled = !($("#patch_ai_toggle").checked && window.patchData);
});

$("#patch_ai_run").onclick = async () => {
  const pd = window.patchData;
  if (!pd) return;
  $("#patch_ai_run").disabled = true;
  $("#patch_ai_status").innerHTML = `<span class="spin"></span> l'IA analyse le résumé…`;
  const summary = {
    plateforme_ecu: pd.fiche.platform || null,
    fabricant: pd.fiche.manufacturer || null,
    type_solution: pd.fiche.solution_type || null,
    taille_fichier: pd.fiche.size,
    zones: pd.zones.map(z => ({
      i: z.i, offset_hex: "0x" + z.off.toString(16), taille: z.len, bits: z.feat.bits,
      forme: z.feat.shape, changement: z.feat.change,
      plage_origine: z.feat.origRange, plage_solution: z.feat.solRange,
      inversions: z.feat.signChanges, lissite: z.feat.smooth,
    })),
  };
  try {
    const r = await fetch("/zones/label", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(summary),
    });
    const d = await r.json();
    if (!d.online) {
      $("#patch_ai_status").textContent = d.error || "IA indisponible.";
    } else if (!d.labels || !d.labels.length) {
      $("#patch_ai_status").textContent = "L'IA n'a pas renvoyé d'étiquettes exploitables.";
    } else {
      pd.aiLabels = d.labels;
      renderPatchReport();
      $("#patch_ai_status").textContent = `IA : ${d.labels.length} zone(s) étiquetée(s).`;
    }
  } catch (e) {
    $("#patch_ai_status").textContent = "Erreur : " + e.message;
  }
  $("#patch_ai_run").disabled = !$("#patch_ai_toggle").checked;
};

$("#patch_generate").onclick = async () => {
  const pd = window.patchData;
  if (!pd || !pd.clientFile) return;
  const partial = $("#patch_partial").checked;
  if (!pd.allMatched && !partial && pd.verdict !== "conflit") {
    alert("Certaines zones ne correspondent pas. Coche « Forcer » pour n'appliquer que les zones compatibles, "
      + "ou choisis une autre solution.");
    return;
  }
  if (pd.verdict === "conflit" && !partial) {
    if (!confirm("Des prestas se recouvrent. Le combinateur n'écrira pas les octets en conflit. Continuer ?"))
      return;
  }
  const fd = new FormData();
  fd.append("file", pd.clientFile);
  const multi = String(pd.solutionId).includes(",");
  fd.append(multi ? "ids" : "id", pd.solutionId);
  fd.append("partial", partial ? "1" : "0");
  const dosId = ($("#patch_dossier") || {}).value;
  if (dosId) fd.append("dossier_id", dosId);
  try {
    const r = await fetch(multi ? "/patch/apply_multi" : "/patch/apply", { method: "POST", body: fd });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      alert(err.error || "Patch impossible.");
      return;
    }
    const blob = await r.blob();
    const name = pd.clientName || "fichier.bin";
    const dot = name.lastIndexOf(".");
    const base = dot > 0 ? name.slice(0, dot) : name;
    const ext = dot > 0 ? name.slice(dot) : ".bin";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `${base}_PATCHED${ext}`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    const ck = (pd.checksum && pd.checksum.note) || "Vérifie les checksums avant de flasher.";
    const ready = pd.checksum && pd.checksum.ready && !pd.rsa;
    alert(`Fichier patché généré : ${base}_PATCHED${ext}\n\n${ck}`
      + (ready ? "" : "\n\n⚠ Pas « prêt à flasher » : checksums inconnus, RSA/CSA, ou à revoir dans WinOLS."));

  } catch (e) {
    alert("Erreur : " + e.message);
  }
};

$("#patch_pack").onclick = async () => {
  const pd = window.patchData;
  if (!pd || !pd.clientFile) return;
  const partial = $("#patch_partial").checked;
  if (!pd.allMatched && !partial && pd.verdict !== "conflit" && pd.verdict !== "propre") {
    alert("Analyse incompatible. Coche « Forcer » ou change de fiche.");
    return;
  }
  if (pd.verdict === "conflit" && !confirm("Des prestas se recouvrent. Le pack n'écrira pas les octets en conflit. Continuer ?"))
    return;
  const fd = new FormData();
  fd.append("file", pd.clientFile);
  const multi = String(pd.solutionId).includes(",");
  fd.append(multi ? "ids" : "id", pd.solutionId);
  fd.append("partial", partial ? "1" : "0");
  const dosId = ($("#patch_dossier") || {}).value;
  if (dosId) fd.append("dossier_id", dosId);
  try {
    const r = await fetch("/patch/pack", { method: "POST", body: fd });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      alert(err.error || "Pack impossible.");
      return;
    }
    const blob = await r.blob();
    const dispo = r.headers.get("Content-Disposition") || "";
    const m = /filename=\"?([^\";]+)\"?/i.exec(dispo);
    const zipName = m ? m[1] : "pack.zip";
    const ready = pd.checksum && pd.checksum.ready && !pd.rsa && pd.verdict !== "conflit";
    await afterPackResponse(r, blob, zipName, ready);
  } catch (e) {
    alert("Erreur : " + e.message);
  }
};

async function afterPackResponse(r, blob, zipName, ready) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = zipName;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  const dir = r.headers.get("X-Pack-Dir") || "";
  const did = r.headers.get("X-Dossier-Id") || "";
  let msg = "Pack téléchargé : " + zipName;
  if (dir) msg += "\nDossier : " + dir;
  if (!ready) msg += "\n\n⚠ Pas « prêt à flasher ».";
  if (did) {
    if (confirm(msg + "\n\nMarquer le dossier #" + did + " comme Livré et ouvrir le dossier de livraison ?")) {
      await fetch("/dossiers/" + did + "/livre", { method: "POST" });
      if (dir) await fetch("/reveal", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: dir }),
      });
      window.dossierId = +did;
      window.openingDos = true;
      showView("jobs");
      if (typeof openDossier === "function") openDossier(+did);
      window.openingDos = false;
    }
  } else {
    alert(msg);
    if (dir && confirm("Ouvrir le dossier de livraison ?")) {
      await fetch("/reveal", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: dir }),
      });
    }
  }
}

/* ===================== Réglages (clé API, modèle d'IA) ===================== */
// Deux listes : le modèle de toutes les fonctions d'IA, et celui de la traduction (par défaut : le même). « Autre… » ouvre un champ libre.
function setModeles(d) {
  if (!d.modeles) return;
  const options = d.modeles.map(m => `<option value="${esc(m.id)}">${esc(m.nom)} — ${esc(m.note)}</option>`).join("") + '<option value="__autre">Autre identifiant…</option>';
  const poser = (sel, champ, premier, valeur) => {
    $(sel).innerHTML = `<option value="">${esc(premier)}</option>` + options;
    const connu = !valeur || d.modeles.some(m => m.id === valeur);
    $(sel).value = connu ? valeur : "__autre";
    $(champ).value = connu ? "" : valeur;
    $(champ).classList.toggle("hidden", connu);
    $(sel).onchange = () => { $(champ).classList.toggle("hidden", $(sel).value !== "__autre"); if ($(sel).value === "__autre") $(champ).focus(); };
  };
  poser("#set_model", "#set_model_autre", `Modèle d'origine (${d.modele_origine})`, d.ai_model);
  poser("#set_model_trad", "#set_model_trad_autre", "Le même que ci-dessus", d.ai_model_traduction);
}
const setModeleChoisi = (sel, champ) => $(sel).value === "__autre" ? $(champ).value.trim() : $(sel).value;
const setReglagesIA = () => ({ ai_model: setModeleChoisi("#set_model", "#set_model_autre"), ai_model_traduction: setModeleChoisi("#set_model_trad", "#set_model_trad_autre") });
async function setEnregistrerIA(plus) {
  const r = await fetch("/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...setReglagesIA(), ...plus }) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok || d.error) throw new Error(d.error || "Erreur " + r.status);
}

async function refreshSettingsStatus() {
  try {
    const d = await (await fetch("/settings")).json();
    setModeles(d);
    $("#set_model").dataset.avant = JSON.stringify(setReglagesIA());
    const el = $("#set_status");
    if (d.has_key) {
      const src = d.source === "ui" ? "saisie dans l'app" : "variable d'environnement";
      el.innerHTML = `🟢 Clé active (${src}) : <code>${esc(d.masked)}</code>`;
    } else {
      el.innerHTML = "⚪ Aucune clé — l'étiquetage IA est désactivé (le mode local fonctionne).";
    }
    $("#pw_status").innerHTML = d.has_password
      ? "🔒 Verrou actif — un mot de passe est requis pour accéder à l'outil."
      : "🔓 Pas de verrou — accès libre à qui est sur le réseau.";
    $("#logoutLink").classList.toggle("hidden", !d.has_password && !MOI);
  } catch (e) { $("#set_status").textContent = ""; }
}
$("#settingsBtn").onclick = () => {
  $("#set_key").value = "";
  $("#set_pw").value = "";
  $("#settingsModal").classList.remove("hidden");
  refreshSettingsStatus();
  loadPortalConfig();
};
$("#set_cancel").onclick = () => $("#settingsModal").classList.add("hidden");
$("#pw_save").onclick = async () => {
  const pw = $("#set_pw").value;
  if (pw && pw.length < 4) { $("#pw_status").textContent = "⚠ Mot de passe trop court (4 caractères minimum)."; return; }
  await fetch("/settings", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ access_password: pw }),
  });
  $("#set_pw").value = "";
  await refreshSettingsStatus();
};

async function loadPortalConfig() {
  try {
    const d = await (await fetch("/portal-config")).json();
    $("#pc_shop").value = d.shop_name || "";
    $("#pc_intro").value = d.intro || "";
    $("#pc_contact").value = d.contact || "";
    $("#pc_ask_contact").checked = !!d.ask_contact;
    $("#pc_show_prices").checked = !!d.show_prices;
    $("#pc_currency").value = d.currency || "€";
    $("#pc_default_price").value = (d.default_price ?? "") === null ? "" : (d.default_price ?? "");
    $("#pc_prices").value = d.prices_text || "";
    $("#pc_default_delay").value = d.default_delay || "";
    $("#pc_delays").value = d.delays_text || "";
    $("#pc_password").value = "";
    $("#pc_pw_status").innerHTML = d.has_password
      ? "🔒 Portail verrouillé — les clients doivent connaître le mot de passe."
      : "🔓 Portail public — accès libre, comme un portail client normal.";
  } catch (e) { /* portail non configuré : valeurs par défaut */ }
}

$("#pc_save").onclick = async () => {
  const body = {
    shop_name: $("#pc_shop").value,
    intro: $("#pc_intro").value,
    contact: $("#pc_contact").value,
    ask_contact: $("#pc_ask_contact").checked,
    show_prices: $("#pc_show_prices").checked,
    currency: $("#pc_currency").value,
    default_price: $("#pc_default_price").value,
    prices_text: $("#pc_prices").value,
    default_delay: $("#pc_default_delay").value,
    delays_text: $("#pc_delays").value,
  };
  await fetch("/portal-config", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  $("#pc_status").textContent = "✓ Portail mis à jour — visible immédiatement côté client.";
};
$("#pc_pw_save").onclick = async () => {
  const pw = $("#pc_password").value;
  if (pw && pw.length < 4) { $("#pc_pw_status").textContent = "⚠ Mot de passe trop court (4 caractères minimum)."; return; }
  await fetch("/portal-config", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ access_password: pw }),
  });
  $("#pc_password").value = "";
  await loadPortalConfig();
};
$("#set_save").onclick = async () => {
  // une clé laissée vide n'est pas touchée quand seul le modèle change : pour l'effacer, « Enregistrer » sans rien changer d'autre
  const cle = $("#set_key").value, avant = JSON.stringify(setReglagesIA());
  try { await setEnregistrerIA(cle.trim() || avant === $("#set_model").dataset.avant ? { api_key: cle } : {}); }
  catch (e) { $("#set_status").textContent = "Erreur : " + e.message; return; }
  $("#set_key").value = "";
  await refreshSettingsStatus();
  $("#set_model").dataset.avant = JSON.stringify(setReglagesIA());
  $("#set_status").innerHTML += " · enregistré";
};
$("#set_test").onclick = async () => {
  // sauvegarde d'abord si une clé est saisie, puis teste
  try { await setEnregistrerIA($("#set_key").value.trim() ? { api_key: $("#set_key").value } : {}); }
  catch (e) { $("#set_status").textContent = "Erreur : " + e.message; return; }
  $("#set_key").value = "";
  $("#set_model").dataset.avant = JSON.stringify(setReglagesIA());
  $("#set_status").innerHTML = `<span class="spin"></span> test en cours…`;
  try {
    const d = await (await fetch("/settings/test", { method: "POST" })).json();
    $("#set_status").innerHTML = d.ok
      ? `🟢 Clé valide (modèle ${esc(d.model)}${d.traduction ? `, traduction : ${esc(d.traduction)}` : ""}).`
      : `🔴 ${esc(d.error || "échec")}`;
  } catch (e) { $("#set_status").textContent = "Erreur : " + e.message; }
};

/* ===================== Tableau de bord ===================== */
async function initDash() {
  const all = (await (await fetch("/solutions")).json()).solutions;
  renderDashStats(all);
  loadBackups();
  loadCartosPrefix();
  loadAtelierStatus();
  $("#dashDupes").innerHTML = `<button id="dashDupBtn" class="ghost sm">Détecter les doublons</button>`;
  $("#dashDupBtn").onclick = loadDuplicates;
}

function facetBlock(all, dim, title) {
  const counts = new Map();
  for (const s of all) for (const c of solCategories(s, dim)) counts.set(c, (counts.get(c) || 0) + 1);
  const entries = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "fr"));
  const max = entries.length ? entries[0][1] : 1;
  const rows = entries.slice(0, 12).map(([c, n]) =>
    `<div class="bar-row"><span class="bar-lbl">${esc(c)}</span>
       <span class="bar"><span class="bar-fill" style="width:${Math.round(n / max * 100)}%"></span></span>
       <span class="bar-n">${n}</span></div>`).join("");
  return `<div class="dash-card"><h4>${esc(title)}</h4>${rows || '<div class="muted">—</div>'}</div>`;
}

function renderDashStats(all) {
  const total = all.length;
  const miss = (pred) => all.filter(pred).length;
  const incomplete = {
    label: miss(s => !s.vehicle_label),
    ecu: miss(s => !s.ecu_version),
    orig: miss(s => !s.original_file),
    sol: miss(s => !s.solution_file),
  };
  $("#dashStats").innerHTML = `
    <div class="dash-total">${total} <span>fiche(s) en base</span></div>
    <div class="dash-cards">
      ${facetBlock(all, "solution_type", "Par type")}
      ${facetBlock(all, "manufacturer", "Par fabricant")}
      ${facetBlock(all, "platform", "Par plateforme")}
      ${facetBlock(all, "status", "Par statut")}
    </div>
    <div class="dash-card">
      <h4>Fiches incomplètes</h4>
      <div class="incs">
        <span>Sans libellé : <b>${incomplete.label}</b></span>
        <span>Sans version ECU : <b>${incomplete.ecu}</b></span>
        <span>Sans lien original : <b>${incomplete.orig}</b></span>
        <span>Sans fichier solution : <b>${incomplete.sol}</b></span>
      </div>
    </div>`;
}

$("#dashCsv").onclick = () => { window.location = "/export.csv"; };
$("#dashBackupNow").onclick = async () => {
  const d = await (await fetch("/backup", { method: "POST" })).json();
  if (d.ok) { alert(`Sauvegarde créée (${d.count} fiches).`); loadBackups(); }
  else alert("Rien à sauvegarder (base vide).");
};

async function loadDuplicates() {
  $("#dashDupes").innerHTML = `<span class="spin"></span> recherche…`;
  const d = await (await fetch("/duplicates")).json();
  const groups = d.groups || [];
  if (!groups.length) { $("#dashDupes").innerHTML = `<div class="muted">Aucun doublon (binaire identique) détecté.</div>`; return; }
  $("#dashDupes").innerHTML = groups.map((g, gi) =>
    `<div class="dup-group"><div class="muted small">Groupe ${gi + 1} · ${g.rows.length} fiches · même binaire</div>
      ${g.rows.map(r => `<div class="dup-row" data-id="${r.id}">
        <span>${esc(r.vehicle_label || "(sans libellé)")} <span class="muted">· ${esc(r.solution_type || "")}</span></span>
        <button class="ghost sm danger" data-del="${r.id}">Supprimer</button>
      </div>`).join("")}
    </div>`).join("");
  $("#dashDupes").querySelectorAll("[data-del]").forEach(b => {
    b.onclick = async () => {
      if (!confirm("Supprimer cette fiche ? (le fichier sur le disque n'est pas touché)")) return;
      await fetch("/solutions/delete", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: +b.dataset.del }),
      });
      loadDuplicates();
    };
  });
}

async function loadBackups() {
  const d = await (await fetch("/backups")).json();
  const list = d.backups || [];
  if (!list.length) { $("#dashBackups").innerHTML = `<div class="muted">Aucune sauvegarde pour l'instant.</div>`; return; }
  $("#dashBackups").innerHTML = list.map(b => {
    const dt = new Date(b.mtime * 1000).toLocaleString("fr");
    const ko = (b.size / 1024).toFixed(0);
    return `<div class="bk-row">
      <span>${dt} · <b>${b.count != null ? b.count : "?"}</b> fiches · ${ko} Ko</span>
      <button class="ghost sm" data-restore="${esc(b.name)}">Restaurer</button>
    </div>`;
  }).join("");
  $("#dashBackups").querySelectorAll("[data-restore]").forEach(btn => {
    btn.onclick = async () => {
      if (!confirm("Restaurer cette sauvegarde ? La base actuelle sera d'abord sauvegardée, puis remplacée.")) return;
      const r = await (await fetch("/backups/restore", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: btn.dataset.restore }),
      })).json();
      if (r.ok) { alert(`Base restaurée (${r.count} fiches).`); vizSolLoaded = false; patchSolLoaded = false; initDash(); location.reload(); }
      else alert("Erreur : " + (r.error || "échec"));
    };
  });
}

$("#dashImportDb").onclick = async () => {
  const f = $("#dash_import_db").files[0];
  if (!f) { alert("Choisis un fichier .db (sauvegarde Carto Matcher)."); return; }
  if (!confirm(`Importer « ${f.name} » ? La base actuelle sera d'abord sauvegardée, puis remplacée.`)) return;
  const fd = new FormData();
  fd.append("file", f);
  const btn = $("#dashImportDb");
  btn.disabled = true;
  try {
    const r = await fetch("/backups/import", { method: "POST", body: fd });
    const d = await r.json();
    if (!d.ok) { alert("Import impossible : " + (d.error || r.status)); return; }
    alert(`Base importée : ${d.count} fiches.`);
    vizSolLoaded = false; patchSolLoaded = false;
    location.reload();
  } catch (e) {
    alert("Erreur réseau : " + e.message);
  } finally {
    btn.disabled = false;
  }
};

async function loadCartosPrefix() {
  try {
    const d = await (await fetch("/files/prefix")).json();
    if (d.old_prefix) {
      $("#dashPrefix").textContent = d.old_prefix;
      if (!$("#dash_cartos").value) $("#dash_cartos").placeholder = d.old_prefix;
    }
  } catch (e) { /* ignore */ }
}

function renderRemap(d) {
  if (!d.ok) { $("#dashRemapOut").textContent = d.error || "échec"; return; }
  const ori = `${d.originals_found} / ${d.originals} originaux`;
  const sol = `${d.solutions_found} / ${d.solutions} solutions`;
  const act = d.applied ? `Appliqué (${d.updated} fiches).` : "Test — rien n'est écrit.";
  $("#dashRemapOut").innerHTML =
    `${act} Préfixe actuel : <code>${esc(d.old_prefix || "")}</code><br>`
    + `Fichiers trouvés dans le dossier indiqué : ${ori} · ${sol}.`;
}

async function doRemap(apply) {
  const root = $("#dash_cartos").value.trim();
  if (!root) { alert("Indique le dossier CARTOS de cette machine."); return; }
  if (apply && !confirm("Réécrire tous les chemins vers ce dossier ? La base est d'abord sauvegardée.")) return;
  const d = await (await fetch("/files/remap", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ root, apply }),
  })).json();
  renderRemap(d);
  if (d.applied) {
    vizSolLoaded = false; patchSolLoaded = false; loadCartosPrefix();
    if (d.originals_found > 0) {
      if (confirm(`${d.originals_found} original(aux) trouvé(s) sur le disque.\nLancer la file atelier (archive + empreintes v2 + versions ECU) ?`)) {
        await runAtelierSync($("#dashAtelierGo"));
      }
    }
  }
}

/* Copies des fichiers dans data/files/ : option + libération de l'espace */
async function loadCopier() {
  try { $("#dashCopier").checked = !!(await (await fetch("/settings")).json()).copier_fichiers; } catch (e) { /* ignore */ }
}
$("#dashCopier").onchange = async () => {
  try { await postJSON("/settings", { copier_fichiers: $("#dashCopier").checked }); }
  catch (err) { alert(err.message); loadCopier(); }
};
async function doLiberer(apply) {
  const ph = $("#dash_cartos").placeholder;
  const root = $("#dash_cartos").value.trim() || (ph.startsWith("ex :") ? "" : ph);
  if (!root) { alert("Indique le dossier CARTOS de cette machine (champ ci-dessus)."); return; }
  if (apply && !confirm("Relier les fiches aux fichiers d'origine et supprimer les copies retrouvées ? La base est d'abord sauvegardée.")) return;
  const out = $("#dashLibererOut");
  out.innerHTML = '<span class="spin"></span> Recherche des originaux dans ' + esc(root) + "… (peut prendre quelques minutes)";
  try {
    const d = await postJSON("/files/liberer", { root, apply });
    const mo = (d.octets / 1048576).toFixed(0);
    out.innerHTML = d.copies === 0 ? "Aucune copie dans data/files/ : rien à libérer."
      : `${d.applied ? '<span class="badge ok">fait</span> ' : "Aperçu — rien n'est modifié. "}${d.retrouves} / ${d.copies} copie(s) avec original retrouvé`
        + ` → <b>${mo} Mo</b> ${d.applied ? "libérés" : "à libérer"}.${d.gardees ? ` ${d.gardees} copie(s) gardée(s) (original introuvable).` : ""}`;
  } catch (err) { out.textContent = err.message; }
}
$("#dashLibererTest").onclick = () => doLiberer(false);
$("#dashLibererGo").onclick = () => doLiberer(true);
loadCopier();

$("#dashRemapTest").onclick = () => doRemap(false);
$("#dashRemapApply").onclick = () => doRemap(true);

/* ===================== Rapport PDF d'un patch ===================== */
$("#patch_viz").onclick = visualizeFromPatch;
if ($("#patch_combo2d")) $("#patch_combo2d").onclick = openComboMaps;

async function openComboMaps() {
  const pd = window.patchData;
  if (!pd) return;
  const ids = String(pd.solutionId || "").split(",").map(s => s.trim()).filter(Boolean);
  if (!ids.length) return;
  await initViz();
  $("#viz_type").value = "cartes";
  showView("viz");
  vizUpdateControls();
  $("#viz_cartes_wrap").classList.remove("hidden");
  $("#viz_panels").classList.add("hidden");
  $("#viz_curve_wrap").classList.add("hidden");
  const series = [];
  try {
    series.push({ label: "original", bytes: await fetchBytes(ids[0], "original"), color: VIZ_COLORS[0] });
  } catch (e) {
    alert("Original introuvable.");
    return;
  }
  const labels = (pd.fiches || []).map(f => f.solution_type) ;
  for (let i = 0; i < ids.length; i++) {
    try {
      series.push({
        label: labels[i] || ("SOL " + ids[i]),
        bytes: await fetchBytes(ids[i], "solution"),
        color: VIZ_COLORS[(i + 1) % VIZ_COLORS.length],
      });
    } catch (e) { /* skip */ }
  }
  window.vizSeries = series;
  window.vizNote = "combo " + series.map(s => s.label).join(" + ");
  const fd = new FormData();
  fd.append("id", ids[0]);
  fd.append("which", "original");
  const r = await fetch("/maps/scan", { method: "POST", body: fd });
  const d = await r.json();
  window.vizMaps = d.maps || [];
  vizInfo(`${window.vizMaps.length} carte(s) · ${series.map(s => s.label).join(" / ")}`);
  if (window.vizMaps.length) selectMap(Math.max(0, window.vizMaps.findIndex(m => m.changed)));
  else { renderMapList(); renderMapGrid(null); }
}

$("#patch_pdf").onclick = () => {
  const pd = window.patchData;
  if (!pd) return;
  const aiMap = {};
  if (pd.aiLabels) for (const l of pd.aiLabels) aiMap[l.i] = l;
  const date = new Date().toLocaleString("fr");
  const rows = pd.zones.map(z => `<tr>
    <td>${z.i + 1}</td><td>0x${z.off.toString(16)}</td><td>${z.len}</td>
    <td>${z.ok ? "compatible" : "diffère"}</td><td>${esc(z.localLabel)}</td>
    <td>${aiMap[z.i] ? esc(aiMap[z.i].label) : ""}</td></tr>`).join("");
  const html = `<!doctype html><html><head><meta charset="utf-8"><title>Rapport patch</title>
    <style>
      body{font-family:Arial,sans-serif;color:#111;margin:32px;font-size:13px}
      h1{font-size:20px;margin:0 0 4px} h2{font-size:14px;margin:18px 0 6px}
      .muted{color:#666} table{border-collapse:collapse;width:100%;margin-top:6px}
      th,td{border:1px solid #ccc;padding:4px 7px;text-align:left;font-size:12px}
      th{background:#f2f2f2} .verdict{padding:8px 10px;border-radius:6px;margin:8px 0}
      .g{background:#e7f7ee} .w{background:#fdf4e0} .b{background:#fdecea}
    </style></head><body>
    <h1>Rapport d'auto-patch — Carto Matcher</h1>
    <div class="muted">Généré le ${esc(date)}</div>
    <h2>Fichier client</h2><div>${esc(pd.clientName)} · ${(pd.client_size || 0).toLocaleString("fr")} octets</div>
    <h2>Solution appliquée</h2>
    <div>${esc(pd.fiche.solution_type || "—")} · plateforme ${esc(pd.fiche.platform || "—")}
      · fabricant ${esc(pd.fiche.manufacturer || "—")}</div>
    <h2>Verdict</h2><div class="verdict">${esc((pd.verdict_text || pd.verdict || "").replace(/[✅🟡🔴]/g, "").trim())}</div>
    <div>${esc(pd.stats)}</div>
    ${pd.checksum ? `<p>${esc(pd.checksum.note || "")}</p>` : ""}
    <h2>Zones modifiées</h2>
    <table><thead><tr><th>#</th><th>Offset</th><th>Taille</th><th>État</th>
      <th>Type (local)</th><th>Type (IA)</th></tr></thead><tbody>${rows}</tbody></table>
    <p class="muted" style="margin-top:18px">${esc((pd.checksum && pd.checksum.note)
      || "Vérifier le fichier patché avant flash.")}</p>
    <script>window.onload=function(){window.print();}<\/script>
    </body></html>`;
  const w = window.open("", "_blank");
  if (!w) { alert("Autorise les pop-ups pour générer le rapport."); return; }
  w.document.write(html); w.document.close();
};

/* ===================== Dossiers client ===================== */
window.dossierId = null;
window.dossierPrestaOpts = [];
window.dossierPrestas = [];

const DOS_ST = {
  ouvert: ["Ouvert", "ouvert"],
  en_cours: ["En cours", "en_cours"],
  livre: ["Livré", "livre"],
  archive: ["Archivé", "archive"],
};

async function fillPatchDossiers() {
  const sel = $("#patch_dossier");
  if (!sel) return;
  const cur = sel.value;
  try {
    const d = await (await fetch("/dossiers")).json();
    const rows = d.dossiers || [];
    sel.innerHTML = `<option value="">— aucun —</option>` + rows
      .filter(x => x.status !== "archive")
      .map(x => `<option value="${x.id}">${esc(dosLabel(x))}</option>`).join("");
    if (cur && [...sel.options].some(o => o.value === cur)) sel.value = cur;
    else if (window.dossierId) sel.value = String(window.dossierId);
  } catch (e) { /* silencieux */ }
}

function dosLabel(d) {
  return [d.client_name || d.vehicle_label || ("#" + d.id), d.plate].filter(Boolean).join(" · ");
}

async function refreshDosCount() {
  try {
    const d = await (await fetch("/dossiers")).json();
    const n = (d.counts && d.counts.ouverts) || 0;
    const el = $("#dosCount");
    if (!el) return;
    if (n > 0) { el.textContent = n; el.classList.remove("hidden"); }
    else el.classList.add("hidden");
  } catch (e) { /* */ }
}

async function loadJobs() {
  showDosList();
  const box = $("#jobsList");
  box.innerHTML = `<div class="empty"><span class="spin"></span> Chargement…</div>`;
  const q = ($("#dos_q") && $("#dos_q").value) || "";
  const st = ($("#dos_status") && $("#dos_status").value) || "";
  const d = await (await fetch("/dossiers?q=" + encodeURIComponent(q) + "&status=" + encodeURIComponent(st))).json();
  window.dossierPrestaOpts = d.presta_options || window.dossierPrestaOpts;
  refreshDosCount();
  const rows = d.dossiers || [];
  const c = d.counts || {};
  $("#dosStats").textContent = `${c.total || 0} dossier(s) · ${(c.by_status && c.by_status.ouvert) || 0} ouvert(s) · ${(c.by_status && c.by_status.en_cours) || 0} en cours`;
  if (!rows.length) {
    box.innerHTML = `<div class="empty">Aucun dossier. Clique <b>Nouveau dossier</b> — ou depuis une demande portail / une recherche.</div>`;
  } else {
    box.innerHTML = rows.map(r => {
      const [lbl, cls] = DOS_ST[r.status] || [r.status, ""];
      const sub = [r.vehicle_label, r.ecu_platform, (r.prestas || []).join(" + ")].filter(Boolean).join(" · ");
      const when = r.updated_at ? new Date(r.updated_at * 1000).toLocaleString("fr") : "";
      return `<div class="job-row" data-did="${r.id}">
        <div class="job-main">
          <div class="dos-card-top">
            <div class="job-top"><b>${esc(r.client_name || "(sans nom)")}</b>
              ${r.plate ? `<span class="chip soft">${esc(r.plate)}</span>` : ""}
              <span class="badge ${cls}">${esc(lbl)}</span>
              ${r.dump_present ? `<span class="okmark">dump</span>` : ""}</div>
          </div>
          <div class="job-sub muted">${esc(sub || "—")} ${r.jobs_n ? " · " + r.jobs_n + " patch(s)" : ""}</div>
          <div class="job-sub muted">${esc(when)}</div>
        </div>
        <button class="ghost sm" data-opendos="${r.id}">Ouvrir</button>
      </div>`;
    }).join("");
    box.querySelectorAll("[data-opendos]").forEach(b => {
      b.onclick = () => openDossier(+b.dataset.opendos);
    });
    box.querySelectorAll(".job-row").forEach(row => {
      row.addEventListener("dblclick", () => openDossier(+row.dataset.did));
    });
  }
  const ua = d.unattached_jobs || [];
  const uab = $("#dosUnattached");
  if (!ua.length) { uab.innerHTML = ""; return; }
  uab.innerHTML = `<h3>Patchs non rattachés</h3>` + ua.map(j => {
    const dt = new Date(j.created_at * 1000).toLocaleString("fr");
    return `<div class="job-row">
      <div class="job-main">
        <div class="job-top"><b>${esc(j.client_name || "(fichier ?)")}</b> <span class="muted">· ${dt}</span></div>
        <div class="job-sub muted">${esc(j.solution_label || "")} · ${j.zones || 0} zone(s) · ${esc(j.verdict || "")}</div>
      </div>
      <button class="ghost sm" data-attach="${j.id}">Rattacher…</button>
    </div>`;
  }).join("");
  uab.querySelectorAll("[data-attach]").forEach(b => {
    b.onclick = async () => {
      const id = prompt("N° de dossier (ouvre d'abord le dossier pour le voir) :");
      if (!id) return;
      await fetch("/dossiers/" + id + "/attach_job", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: +b.dataset.attach }),
      });
      loadJobs();
    };
  });
}

function showDosList() {
  $("#dosListWrap").classList.remove("hidden");
  $("#dosDetailWrap").classList.add("hidden");
  window.dossierId = null;
}

function showDosDetail() {
  $("#dosListWrap").classList.add("hidden");
  $("#dosDetailWrap").classList.remove("hidden");
}

function fillDosForm(d) {
  d = d || {};
  $("#dos_name").value = d.client_name || "";
  $("#dos_phone").value = d.phone || "";
  $("#dos_email").value = d.email || "";
  $("#dos_company").value = d.company || "";
  $("#dos_plate").value = d.plate || "";
  $("#dos_vin").value = d.vin || "";
  $("#dos_vehicle").value = d.vehicle_label || "";
  $("#dos_ecu").value = d.ecu_version || "";
  $("#dos_platform").value = d.ecu_platform || "";
  $("#dos_manuf").value = d.manufacturer || "";
  $("#dos_st").value = d.status || "ouvert";
  $("#dos_notes").value = d.notes || "";
  window.dossierPrestas = [];
  (d.prestas || []).forEach(x => String(x).split(/\s*\+\s*/).forEach(p => {
    const t = p.trim();
    if (t && !window.dossierPrestas.includes(t)) window.dossierPrestas.push(t);
  }));
  renderDosPrestas();
  renderDosVin();
  $("#dos_title").textContent = d.id
    ? ("Dossier #" + d.id + (d.client_name ? " · " + d.client_name : ""))
    : "Nouveau dossier";
  const dump = $("#dos_dump");
  if (d.dump_present) {
    dump.innerHTML = `Archivé : <a href="/dossiers/${d.id}/dump">${esc((d.dump_file || "").split(/[\\/]/).pop())}</a>`;
  } else {
    dump.innerHTML = `<span class="muted">Pas encore de dump — dépose le fichier client ci-dessous, ou ouvre le dossier depuis une recherche / une demande.</span>`;
  }
  const jobs = d.jobs || [];
  $("#dos_jobs").innerHTML = jobs.length ? jobs.map(j => {
    const dt = new Date(j.created_at * 1000).toLocaleString("fr");
    return `<div class="job-row"><div class="job-main">
      <div class="job-top"><b>${esc(j.client_name || "")}</b> <span class="muted">· ${dt}</span></div>
      <div class="job-sub muted">${esc(j.solution_label || "")} · ${j.zones || 0} zone(s) · ${esc(j.verdict || "")}</div>
    </div></div>`;
  }).join("") : `<div class="muted small">Aucun patch rattaché. Dans Auto-patch, choisis ce dossier avant de générer.</div>`;
  renderDosDup(d.duplicates || []);
}

function renderDosPrestas() {
  const box = $("#dos_presta_chips");
  const opts = window.dossierPrestaOpts || [];
  const on = window.dossierPrestas || [];
  box.innerHTML = opts.map(a =>
    `<button type="button" class="chip ${on.includes(a) ? "hl" : ""}" data-pa="${esc(a)}">${esc(a)}</button>`
  ).join(" ");
  box.querySelectorAll("[data-pa]").forEach(b => {
    b.onclick = () => {
      const a = b.dataset.pa;
      const i = window.dossierPrestas.indexOf(a);
      if (i >= 0) window.dossierPrestas.splice(i, 1);
      else window.dossierPrestas.push(a);
      renderDosPrestas();
    };
  });
}

function renderDosVin() {
  const v = ($("#dos_vin").value || "").replace(/[^A-Za-z0-9]/g, "").toUpperCase();
  const w = $("#dos_vin_warn");
  if (!v) { w.classList.add("hidden"); return; }
  const ok = /^[A-HJ-NPR-Z0-9]{17}$/.test(v);
  w.classList.toggle("hidden", ok);
}

function renderDosDup(hits) {
  const el = $("#dosDup");
  const mine = window.dossierId;
  const list = (hits || []).filter(h => h.id !== mine);
  if (!list.length) { el.classList.add("hidden"); el.innerHTML = ""; return; }
  el.classList.remove("hidden");
  el.innerHTML = `Déjà un dossier : ` + list.map(h =>
    `<button type="button" class="ghost sm" data-opendup="${h.id}">${esc(dosLabel(h))} (${(h.why || []).join(", ")})</button>`
  ).join(" ");
  el.querySelectorAll("[data-opendup]").forEach(b => {
    b.onclick = () => openDossier(+b.dataset.opendup);
  });
}

function readDosForm() {
  return {
    client_name: $("#dos_name").value,
    phone: $("#dos_phone").value,
    email: $("#dos_email").value,
    company: $("#dos_company").value,
    plate: $("#dos_plate").value,
    vin: $("#dos_vin").value,
    vehicle_label: $("#dos_vehicle").value,
    ecu_version: $("#dos_ecu").value,
    ecu_platform: $("#dos_platform").value,
    manufacturer: $("#dos_manuf").value,
    status: $("#dos_st").value,
    notes: $("#dos_notes").value,
    prestas: window.dossierPrestas || [],
  };
}

async function openDossier(id) {
  window.openingDos = true;
  showView("jobs");
  window.openingDos = false;
  showDosDetail();
  if (!id) {
    window.dossierId = null;
    window.dosFromLast = false;
    if (!window.dossierPrestaOpts.length) {
      try {
        const d = await (await fetch("/dossiers")).json();
        window.dossierPrestaOpts = d.presta_options || [];
      } catch (e) { /* */ }
    }
    fillDosForm({});
    return;
  }
  const d = await (await fetch("/dossiers/" + id)).json();
  if (d.error) { alert(d.error); showDosList(); return; }
  window.dossierId = d.id;
  window.dosFromLast = false;
  fillDosForm(d);
}

async function openDossierFromSearch(solId) {
  window.openingDos = true;
  showView("jobs");
  window.openingDos = false;
  showDosDetail();
  window.dossierId = null;
  window.dosFromLast = true;
  const inc = window.lastIncoming || {};
  const nm = inc.name_meta || {};
  if (!window.dossierPrestaOpts.length) {
    try {
      const d = await (await fetch("/dossiers")).json();
      window.dossierPrestaOpts = d.presta_options || [];
    } catch (e) { /* */ }
  }
  fillDosForm({
    ecu_version: inc.best_ecu_version || "",
    ecu_platform: inc.platform || "",
    manufacturer: inc.manufacturer || "",
    vehicle_label: [nm.brand, nm.vehicle].filter(Boolean).join(" "),
    prestas: nm.solution_type ? [nm.solution_type] : [],
    source: "atelier",
  });
  $("#dos_save_st").textContent = "Le dump de la recherche sera archivé à l'enregistrement.";
}

async function openDossierFromInbox(fichier, rec) {
  const body = { fichier };
  if (rec && rec.contact) {
    body.client_name = rec.contact.nom || "";
    body.phone = rec.contact.tel || "";
    body.email = rec.contact.email || "";
    body.plate = rec.contact.immat || "";
    body.vin = rec.contact.vin || "";
    body.vehicle_label = rec.contact.vehicule || "";
  }
  const d = await (await fetch("/dossiers/from_inbox", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })).json();
  if (d.error) { alert(d.error); return; }
  await openDossier(d.id);
}

$("#dos_new") && ($("#dos_new").onclick = () => openDossier(null));
$("#dos_back") && ($("#dos_back").onclick = () => { showDosList(); loadJobs(); });
$("#dos_del") && ($("#dos_del").onclick = async () => {
  if (!window.dossierId) { showDosList(); return; }
  if (!confirm("Supprimer ce dossier ? Les patchs restent dans l'historique non rattaché. Le dump archivé est effacé (pas le fichier d'origine).")) return;
  await fetch("/dossiers/" + window.dossierId + "/delete", { method: "POST" });
  showDosList();
  loadJobs();
});
$("#dos_save") && ($("#dos_save").onclick = async () => {
  const body = readDosForm();
  $("#dos_save_st").textContent = "…";
  try {
    let id = window.dossierId;
    if (!id) {
      body.from_last = !!window.dosFromLast;
      const d = await (await fetch("/dossiers/create", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      })).json();
      id = d.id;
      window.dossierId = id;
      window.dosFromLast = false;
    } else {
      await fetch("/dossiers/" + id, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    }
    const fresh = await (await fetch("/dossiers/" + id)).json();
    fillDosForm(fresh);
    $("#dos_save_st").textContent = "Enregistré.";
    fillPatchDossiers();
    refreshDosCount();
  } catch (e) {
    $("#dos_save_st").textContent = "Erreur : " + e.message;
  }
});
$("#dos_vin") && $("#dos_vin").addEventListener("input", renderDosVin);
$("#dos_plate") && $("#dos_plate").addEventListener("blur", async () => {
  const plate = $("#dos_plate").value;
  const vin = $("#dos_vin").value;
  const name = $("#dos_name").value;
  if (!plate && !vin && (name || "").length < 3) return;
  const d = await (await fetch(
    "/dossiers/suggest?plate=" + encodeURIComponent(plate)
    + "&vin=" + encodeURIComponent(vin)
    + "&name=" + encodeURIComponent(name))).json();
  renderDosDup(d.hits || []);
});
let dosTimer = null;
$("#dos_q") && $("#dos_q").addEventListener("input", () => {
  clearTimeout(dosTimer);
  dosTimer = setTimeout(loadJobs, 180);
});
$("#dos_status") && ($("#dos_status").onchange = loadJobs);

$("#dos_dump_up") && ($("#dos_dump_up").onclick = async () => {
  const f = $("#dos_dump_file").files[0];
  if (!f) { alert("Choisis un fichier."); return; }
  if (!window.dossierId) {
    await $("#dos_save").onclick();
  }
  if (!window.dossierId) return;
  const fd = new FormData();
  fd.append("file", f);
  const d = await (await fetch("/dossiers/" + window.dossierId + "/dump", { method: "POST", body: fd })).json();
  if (d.error) { alert(d.error); return; }
  fillDosForm(d.dossier);
});

async function dossierDumpAsFile(id) {
  const r = await fetch("/dossiers/" + id + "/dump");
  if (!r.ok) throw new Error("Pas de dump archivé.");
  const blob = await r.blob();
  let name = "client.bin";
  const cd = r.headers.get("Content-Disposition") || "";
  const m = cd.match(/filename=([^;]+)/i);
  if (m) name = m[1].replace(/["']/g, "").trim();
  return new File([blob], name);
}

$("#dos_to_search") && ($("#dos_to_search").onclick = async () => {
  if (!window.dossierId) { alert("Enregistre d'abord le dossier."); return; }
  try {
    const f = await dossierDumpAsFile(window.dossierId);
    showView("search");
    await upload(f);
  } catch (e) { alert(e.message); }
});
$("#dos_to_patch") && ($("#dos_to_patch").onclick = async () => {
  if (!window.dossierId) { alert("Enregistre d'abord le dossier."); return; }
  try {
    const f = await dossierDumpAsFile(window.dossierId);
    await initPatch();
    $("#patch_dossier").value = String(window.dossierId);
    showView("patch");
    const dt = new DataTransfer();
    dt.items.add(f);
    $("#patch_file").files = dt.files;
    if ($("#patch_sol").value) analyzePatch(f, $("#patch_sol").value);
    else $("#patch_autofind").click();
  } catch (e) { alert(e.message); }
});

$("#patch_new_dos") && ($("#patch_new_dos").onclick = async () => {
  const f = ($("#patch_file").files[0]) || (window.patchData && window.patchData.clientFile);
  showView("jobs");
  await openDossier(null);
  window.dosFromLast = true;
  $("#dos_save_st").textContent = f
    ? "Enregistre : le dump sera archivé si une recherche vient d'être faite, sinon dépose-le ici."
    : "";
});

/* ===================== Demandes clients (portail) ===================== */
const INBOX_VERDICT = { compatible: ["ok", "compatible"], a_verifier: ["warn", "à vérifier"],
                        non_trouve: ["", "non trouvé"] };

async function refreshInboxCount() {
  try {
    const d = await (await fetch("/inbox")).json();
    const el = $("#inboxCount");
    if (d.non_traitees > 0) { el.textContent = d.non_traitees; el.classList.remove("hidden"); }
    else el.classList.add("hidden");
  } catch (e) { /* silencieux */ }
}

async function packInboxFile(name) {
  try {
    const r = await fetch("/inbox/pack", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fichier: name }),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      alert(err.error || err.detail || "Pack inbox impossible.");
      return;
    }
    const blob = await r.blob();
    const dispo = r.headers.get("Content-Disposition") || "";
    const m = /filename=\"?([^\";]+)\"?/i.exec(dispo);
    await afterPackResponse(r, blob, m ? m[1] : "pack.zip", true);
    loadInbox();
  } catch (e) {
    alert("Pack inbox : " + e.message);
  }
}

async function validateInboxCombo(name) {
  const rec = (window.lastInbox || []).find(r => r.fichier === name) || {};
  const want = rec.prestas || [];
  try {
    const blob = await (await fetch("/inbox/file?fichier=" + encodeURIComponent(name))).blob();
    const file = new File([blob], name, { type: "application/octet-stream" });
    window.lastClientFile = file;
    const ana = await (await fetch("/inbox/analyze", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fichier: name }),
    })).json();
    const matches = ana.matches || [];
    const ids = [];
    for (const m of matches) {
      const atoms = typeAtomsOf(m);
      const hit = !want.length || want.some(w => atoms.includes(w) || (m.solution_type || "").includes(w));
      if ((m.exact || m.same_stock || m.calibration_exact) && hit) ids.push(m.id);
    }
    if (!ids.length) {
      alert("Pas de fiche même stock pour cette commande. Lance une analyse manuelle.");
      return;
    }
    await autoPatchFromMatch(ids.join(","));
  } catch (e) {
    alert("Combo impossible : " + e.message);
  }
}

async function loadInbox() {
  const box = $("#inboxList");
  box.innerHTML = `<div class="empty"><span class="spin"></span> Chargement…</div>`;
  const d = await (await fetch("/inbox")).json();
  const rows = d.demandes || [];
  window.lastInbox = rows;
  refreshInboxCount();
  if (!rows.length) {
    box.innerHTML = `<div class="empty">Aucune demande pour l'instant. Les fichiers déposés
      sur le portail client apparaîtront ici automatiquement.</div>`;
    return;
  }
  const queue = rows.filter(r => !r.traite && r.present && (r.commande || (r.prestas && r.prestas.length)));
  const qbar = queue.length
    ? `<div class="combo-bar"><b>À packer (${queue.length})</b>
        <button type="button" id="packNext" class="patchbtn">Packer le suivant</button>
        <span class="muted small">${esc((queue[0].prestas || []).join(" + ") || queue[0].fichier)}</span>
      </div>` : "";
  box.innerHTML = qbar + rows.map(r => {
    const [cls, lbl] = INBOX_VERDICT[r.verdict] || ["", r.verdict || "?"];
    const c = r.contact || {};
    const contact = [c.vehicule, c.email, c.tel].filter(Boolean).map(esc).join(" · ");
    const ecu = [r.plateforme, r.fabricant].filter(Boolean).map(esc).join(" / ");
    const size = r.taille ? ` · ${(r.taille / 1024).toFixed(0)} Ko` : "";
    return `<div class="job-row ${r.traite ? "inbox-done" : ""}" data-f="${esc(r.fichier)}">
      <div class="job-main">
        <div class="job-top"><b>${esc(r.fichier)}</b>
          <span class="badge ${cls}">${esc(lbl)}</span>
          ${r.traite ? '<span class="badge ok">traité</span>' : ""}
          ${r.present ? "" : '<span class="badge danger">fichier absent</span>'}</div>
        <div class="job-sub muted">${r.date ? esc(r.date) + " · " : ""}${ecu || "calculateur ?"}${size}</div>
        <div class="job-sub">${contact || '<span class="muted">aucune coordonnée laissée</span>'}</div>
        ${ (r.prestas && r.prestas.length) ? `<div class="job-sub">Commande : <b>${esc((r.prestas||[]).join(" + "))}</b></div>` : "" }
        <div class="inbox-result muted small"></div>
      </div>
      <div class="inbox-actions">
        ${r.present ? `<button class="ghost sm" data-ana="${esc(r.fichier)}">Analyser</button>
        ${(r.prestas && r.prestas.length && !r.traite) ? `<button class="patchbtn sm" data-packinbox="${esc(r.fichier)}">Packer</button>` : ""}
        <button class="ghost sm" data-comboinbox="${esc(r.fichier)}">Valider le combo</button>
        <button class="ghost sm" data-dosinbox="${esc(r.fichier)}">Dossier</button>
        <a class="ghost sm btn-link" href="/inbox/file?fichier=${encodeURIComponent(r.fichier)}">Télécharger</a>` : ""}
        <button class="ghost sm" data-mark="${esc(r.fichier)}" data-to="${r.traite ? 0 : 1}">
          ${r.traite ? "Rouvrir" : "Marquer traité"}</button>
        <button class="ghost sm danger" data-delinbox="${esc(r.fichier)}">Supprimer</button>
      </div>
    </div>`;
  }).join("");

  box.querySelectorAll("[data-dosinbox]").forEach(b => {
    b.onclick = () => openDossierFromInbox(b.dataset.dosinbox);
  });
  box.querySelectorAll("[data-comboinbox]").forEach(b => {
    b.onclick = () => validateInboxCombo(b.dataset.comboinbox);
  });
  box.querySelectorAll("[data-packinbox]").forEach(b => {
    b.onclick = () => packInboxFile(b.dataset.packinbox);
  });
  const pn = $("#packNext");
  if (pn && queue[0]) pn.onclick = () => packInboxFile(queue[0].fichier);
  box.querySelectorAll("[data-ana]").forEach(b => {
    b.onclick = async () => {
      const row = b.closest(".job-row");
      const out = row.querySelector(".inbox-result");
      out.innerHTML = `<span class="spin"></span> analyse…`;
      try {
        const d = await (await fetch("/inbox/analyze", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ fichier: b.dataset.ana }),
        })).json();
        if (d.error) { out.innerHTML = esc(d.error); return; }
        const m = d.matches || [];
        if (!m.length) { out.innerHTML = "Aucune solution connue en base pour ce fichier."; return; }
        out.innerHTML = m.slice(0, 3).map(x =>
          `→ <b>${esc(x.vehicle_label || "#" + x.id)}</b> (${esc(x.solution_type || "?")}) — score ${(x.score * 100).toFixed(0)} %${x.exact ? " · exact" : ""}`
        ).join("<br>");
      } catch (e) { out.innerHTML = "Erreur d'analyse."; }
    };
  });
  box.querySelectorAll("[data-mark]").forEach(b => {
    b.onclick = async () => {
      await fetch("/inbox/mark", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fichier: b.dataset.mark, traite: b.dataset.to === "1" }),
      });
      loadInbox();
    };
  });
  box.querySelectorAll("[data-delinbox]").forEach(b => {
    b.onclick = async () => {
      if (!confirm("Supprimer cette demande (et son fichier déposé) ?")) return;
      await fetch("/inbox/delete", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fichier: b.dataset.delinbox }),
      });
      loadInbox();
    };
  });
}

/* ===================== Inspecteur de fichier ===================== */
window.inspStrings = [];
window.inspMeta = null;

$("#insp_run").onclick = async () => {
  const f = $("#insp_file").files[0];
  if (!f) { $("#insp_head").innerHTML = `<div class="patch-bad">Choisis un fichier.</div>`; return; }
  $("#insp_head").innerHTML = `<span class="spin"></span> inspection…`;
  $("#insp_strings").innerHTML = "";
  $("#insp_filter").classList.add("hidden");
  $("#insp_copy").classList.add("hidden");
  try {
    const fd = new FormData(); fd.append("file", f);
    const d = await (await fetch("/inspect", { method: "POST", body: fd })).json();
    if (d.error) { $("#insp_head").innerHTML = `<div class="patch-bad">${esc(d.error)}</div>`; return; }
    const cands = (d.candidates || []).map(c => `${c.value} (${c.type}, ${c.confidence})`);
    window.inspMeta = { d, cands };
    window.inspStrings = d.strings;
    $("#insp_head").innerHTML = `
      <div><b>${esc(d.filename)}</b> · ${d.size.toLocaleString("fr")} octets</div>
      <div>Plateforme : <b>${esc(d.platform || "—")}</b> · Fabricant : <b>${esc(d.manufacturer || "—")}</b></div>
      <div>Identifiants : ${cands.length ? cands.map(esc).join(" · ") : "<span class='muted'>aucun</span>"}</div>
      <div class="muted small">${d.strings.length} chaîne(s) récupérée(s) sur ${d.strings_total} au total`
      + `${d.strings_total > d.strings.length ? " (limité aux " + d.strings.length + " premières)" : ""}`
      + ` · [Z] = isolée par des octets nuls</div>`;
    $("#insp_filter").classList.remove("hidden");
    $("#insp_q").value = ""; $("#insp_zonly").checked = false;
    renderInspStrings();
    $("#insp_copy").classList.remove("hidden");
  } catch (e) {
    $("#insp_head").innerHTML = `<div class="patch-bad">Erreur : ${esc(e.message)}</div>`;
  }
};

function inspFiltered() {
  const q = $("#insp_q").value.trim().toLowerCase();
  const zonly = $("#insp_zonly").checked;
  return window.inspStrings.filter(s => {
    if (zonly && !s.nb) return false;
    if (!q) return true;
    return s.value.toLowerCase().includes(q) || ("0x" + s.offset.toString(16)).includes(q);
  });
}

function renderInspStrings() {
  const list = inspFiltered();
  $("#insp_count").textContent = `${list.length} affichée(s) sur ${window.inspStrings.length}`;
  $("#insp_strings").innerHTML = list.length
    ? list.map(s =>
        `<div class="insp-line"><span class="insp-off">0x${s.offset.toString(16).padStart(6, "0")}</span>`
        + `<span class="insp-z">${s.nb ? "[Z]" : "   "}</span>`
        + `<span class="insp-val">${esc(s.value)}</span></div>`).join("")
    : `<div class="muted">Aucune chaîne pour ce filtre.</div>`;
}

let inspTimer = null;
$("#insp_q").addEventListener("input", () => { clearTimeout(inspTimer); inspTimer = setTimeout(renderInspStrings, 120); });
$("#insp_zonly").addEventListener("change", renderInspStrings);

$("#insp_copy").onclick = async () => {
  const d = window.inspMeta.d, cands = window.inspMeta.cands;
  const list = inspFiltered();
  const lines = [
    `Fichier: ${d.filename}  (${d.size} octets)`,
    `Plateforme: ${d.platform || "-"}   Fabricant: ${d.manufacturer || "-"}`,
    `Identifiants: ${cands.join(" | ") || "(aucun)"}`,
    `Chaines ASCII (${list.length} affichées / ${d.strings_total} au total`
      + `${$("#insp_q").value || $("#insp_zonly").checked ? ", filtrées" : ""}):`,
    ...list.map(s => `0x${s.offset.toString(16).padStart(6, "0")}\t${s.nb ? "Z" : " "}\t${s.value}`),
  ];
  const report = lines.join("\n");
  try {
    await navigator.clipboard.writeText(report);
  } catch (e) {
    const ta = document.createElement("textarea");
    ta.value = report; document.body.appendChild(ta); ta.select();
    document.execCommand("copy"); ta.remove();
  }
  $("#insp_copy").textContent = "Copié ✓";
  setTimeout(() => { $("#insp_copy").textContent = "Copier le rapport"; }, 1500);
};

// Affiche le lien de déconnexion si un verrou d'accès est actif
refreshSettingsStatus();
// Compteur de demandes clients non traitées (badge sur l'onglet),
// rafraîchi automatiquement pour voir arriver les dépôts en direct.
refreshInboxCount();
refreshDosCount();
setInterval(refreshInboxCount, 30000);
setInterval(refreshDosCount, 30000);

/* ===== Clients du fileservice ===== */
const CLIENT_STATUT = { en_attente: ["warn", "en attente"], actif: ["ok", "actif"], bloque: ["danger", "bloqué"] };

async function postJSON(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok || d.error) throw new Error(d.error || "Erreur " + r.status);
  return d;
}

async function refreshClientsCount(rows) {
  try {
    if (!rows) rows = (await (await fetch("/clients")).json()).clients || [];
    const n = rows.filter(c => c.statut === "en_attente").length;
    const el = $("#clientsCount");
    el.textContent = n;
    el.classList.toggle("hidden", !n);
  } catch (e) { /* silencieux */ }
}

async function loadClients() {
  const box = $("#clientsList");
  box.innerHTML = `<div class="empty"><span class="spin"></span> Chargement…</div>`;
  const cd = await (await fetch("/clients")).json();
  const rows = cd.clients || [];
  FS_PACKS = cd.packs || [];
  const NIVEAUX = Object.keys(cd.niveaux || { Standard: 0, Partenaire: 10, VIP: 20 });
  const ncNiv = $("#nc_niveau");
  if (ncNiv && !ncNiv.options.length) ncNiv.innerHTML = NIVEAUX.map(n => `<option>${esc(n)}</option>`).join("");
  refreshClientsCount(rows);
  if (!rows.length) {
    box.innerHTML = `<div class="empty">Aucun client pour l'instant. Les inscriptions faites sur
      l'espace client du portail (/inscription) apparaîtront ici.</div>`;
    return;
  }
  box.innerHTML = rows.map(c => {
    const [cls, lbl] = CLIENT_STATUT[c.statut] || ["", c.statut];
    const actions = c.statut === "en_attente"
      ? `<button class="patchbtn sm" data-cstat="actif" data-id="${c.id}">Valider</button>
         <button class="ghost sm" data-cstat="bloque" data-id="${c.id}">Refuser</button>`
      : c.statut === "actif"
        ? `<button class="ghost sm" data-cstat="bloque" data-id="${c.id}">Bloquer</button>`
        : c.email.endsWith("@invalid") ? `<span class="muted small">supprimé</span>`
        : `<button class="ghost sm" data-cstat="actif" data-id="${c.id}">Débloquer</button>`;
    const suppr = c.email.endsWith("@invalid") ? "" : `<button class="ghost sm" data-cinv="${c.id}" title="Nouveau lien pour choisir son mot de passe (7 jours)">Renvoyer l'invitation</button>
      <button class="ghost sm" data-csuppr="${c.id}" title="Droit à l'effacement (RGPD)">Supprimer le compte</button>`;
    return `<div class="job-row" data-id="${c.id}">
      <div class="job-main">
        <div class="job-top"><b>${esc(c.societe)}</b> <span class="badge ${cls}">${esc(lbl)}</span>
          <span class="badge">${esc(c.niveau)}</span> <span class="muted small">${c.credits} crédits</span></div>
        <div class="job-sub muted">SIRET ${esc(c.siret)}${c.tva ? " · TVA " + esc(c.tva) : ""} · inscrit le ${esc(c.cree_le.slice(0, 10))}</div>
        <div class="job-sub">${[c.contact, c.email, c.tel].filter(Boolean).map(esc).join(" · ")}</div>
        ${(c.utilisateurs || []).length ? `<div class="job-sub muted small">Utilisateurs : ${c.utilisateurs.map(u => esc(u.nom) + (u.actif ? "" : " (désactivé)")).join(", ")}</div>` : ""}
        <div class="job-sub patch-row" style="margin-top:6px">
          <label>Crédits <input type="text" class="c-montant" placeholder="+440 ou -59" style="width:100px"></label>
          <input type="text" class="c-libelle" placeholder="motif (ex : pack 400 + 40, virement du 24/09)" style="flex:1">
          <button class="ghost sm" data-ccred="${c.id}">Appliquer</button>
          <select class="c-niveau" data-cniv="${c.id}">
            ${[...new Set([...NIVEAUX, c.niveau])].map(n => `<option ${n === c.niveau ? "selected" : ""}>${esc(n)}</option>`).join("")}
          </select>
        </div>
        <details class="job-sub" style="margin-top:6px">
          <summary class="muted small">Paiement reçu hors ligne (virement, chèque…) : créditer + facturer</summary>
          <div class="patch-row" style="margin-top:6px">
            <select class="c-pack">${FS_PACKS.map((p, i) => `<option value="${i}">${p.label}</option>`).join("")}<option value="">Autre montant…</option></select>
            <label>Crédits <input type="text" class="c-fcred" value="${FS_PACKS[0] ? FS_PACKS[0].credits : ""}" style="width:80px"></label>
            <label>Montant HT (€) <input type="text" class="c-fht" value="${FS_PACKS[0] ? FS_PACKS[0].ht : ""}" style="width:90px"></label>
            <label>Règlement <select class="c-fpay"><option>Virement</option><option>Chèque</option><option>Espèces</option><option>Carte bancaire sur place</option></select></label>
            <label>Référence <input type="text" class="c-fref" placeholder="ex : VIR 24/09 n°123" style="width:150px"></label>
            <button class="patchbtn sm" data-cfac="${c.id}">Créditer et facturer</button>
          </div>
          <div class="c-facs muted small" data-cfacs="${c.id}"></div>
        </details>
        ${c.email.endsWith("@invalid") ? "" : `<details class="job-sub" style="margin-top:6px">
          <summary class="muted small">Changer le mot de passe du client</summary>
          <div class="patch-row" style="margin-top:6px">
            ${(c.utilisateurs || []).filter(u => u.actif).length ? `<label>Compte <select class="c-mdp-qui">
              <option value="">${esc(c.contact || "Titulaire")} — ${esc(c.email)}</option>
              ${c.utilisateurs.filter(u => u.actif).map(u => `<option value="${u.id}">${esc(u.nom)} — ${esc(u.email)}</option>`).join("")}
            </select></label>` : ""}
            <input type="text" class="c-mdp" placeholder="nouveau mot de passe (10 caractères minimum)" autocomplete="off" spellcheck="false" style="flex:1;min-width:220px">
            <button class="ghost sm" data-cmdpgen="${c.id}" title="Propose un mot de passe aléatoire">Générer</button>
            <button class="patchbtn sm" data-cmdp="${c.id}">Enregistrer</button>
          </div>
          <div class="muted small" style="margin-top:4px">Le client garde son accès actuel jusqu'à l'enregistrement. Le mot de passe n'est ni envoyé par e-mail ni gardé en clair : note-le et transmets-le toi-même.</div>
        </details>`}
        <div class="c-out muted small"></div>
      </div>
      <div class="inbox-actions">${actions}${suppr}</div>
    </div>`;
  }).join("");
}

// Mot de passe aléatoire tiré sans biais dans `alpha` (générateur du navigateur)
function motDePasseAleatoire(alpha, n) {
  const out = [], limite = 256 - (256 % alpha.length), tirage = new Uint8Array(1);
  while (out.length < n) {
    crypto.getRandomValues(tirage);
    if (tirage[0] < limite) out.push(alpha[tirage[0] % alpha.length]);
  }
  return out.join("");
}

// Packs de crédits (catalogue.py), fournis par /clients
let FS_PACKS = [];

async function loadClientFactures(cid) {
  const box = document.querySelector(`[data-cfacs="${cid}"]`);
  if (!box) return;
  const d = await (await fetch(`/clients/${cid}/factures`)).json();
  box.innerHTML = d.factures.length ? "Factures : " + d.factures.map(f =>
    `<a class="btn-link" href="/fs/factures/${encodeURIComponent(f.numero)}" target="_blank">${esc(f.numero)}</a> (${f.ttc.toFixed(2)} € TTC)`).join(" · ") : "Aucune facture.";
}

$("#clientsList").addEventListener("toggle", e => {
  if (e.target.tagName === "DETAILS" && e.target.open) {
    const b = e.target.querySelector("[data-cfac]");
    if (b) loadClientFactures(b.dataset.cfac);
  }
}, true);

$("#clientsList").addEventListener("click", async e => {
  const row = e.target.closest(".job-row");
  if (!row) return;
  const out = row.querySelector(".c-out");
  try {
    if (e.target.dataset.cinv) {
      const d = await postJSON("/clients/inviter", { id: +e.target.dataset.cinv });
      alert(d.mail + (d.lien ? "\n\nLien à transmettre au client :\n" + d.lien : ""));
      return;
    }
    if (e.target.dataset.cmdpgen) {
      // 16 caractères sans 0/O, 1/l/I : faciles à dicter au téléphone
      const alpha = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
      const champ = row.querySelector(".c-mdp");
      champ.value = motDePasseAleatoire(alpha, 16);
      champ.focus(); champ.select();
      return;
    }
    if (e.target.dataset.cmdp) {
      const champ = row.querySelector(".c-mdp"), mdp = champ.value;
      const sel = row.querySelector(".c-mdp-qui");
      const qui = sel && sel.value ? sel.options[sel.selectedIndex].textContent.trim() : row.querySelector(".job-top b").textContent;
      if (mdp.length < 10) { out.textContent = "Le mot de passe doit faire au moins 10 caractères."; return; }
      if (!confirm(`Remplacer le mot de passe de ${qui} ?\nL'ancien ne fonctionnera plus.`)) return;
      const d = await postJSON("/clients/mdp", { id: +e.target.dataset.cmdp, mdp, utilisateur_id: sel && sel.value ? +sel.value : null });
      out.textContent = d.mail;
      champ.focus(); champ.select();   // encore affiché : à copier avant de quitter la page
      return;
    }
    if (e.target.dataset.csuppr) {
      const ok = prompt("Supprimer définitivement les données personnelles et les fichiers de ce client ?\n"
        + "Les factures sont conservées (obligation légale de 10 ans). Tape SUPPRIMER pour confirmer.");
      if (ok !== "SUPPRIMER") return;
      const d = await postJSON("/clients/supprimer", { id: +e.target.dataset.csuppr, confirmation: "SUPPRIMER" });
      alert(`Compte anonymisé, fichiers de ${d.demandes} demande(s) supprimés.`);
      await loadClients();
      return;
    }
    if (e.target.dataset.cfac) {
      const cid = e.target.dataset.cfac, i = row.querySelector(".c-pack").value;
      const body = { id: +cid, credits: row.querySelector(".c-fcred").value, ht: row.querySelector(".c-fht").value,
        paiement: row.querySelector(".c-fpay").value, reference: row.querySelector(".c-fref").value,
        designation: i !== "" ? FS_PACKS[+i].designation : "Crédits fileservice" };
      if (!confirm(`Créditer ${body.credits} crédits et émettre une facture de ${body.ht} € HT ?`)) return;
      const d = await postJSON("/clients/facture", body);
      alert(d.nouvelle ? `Facture ${d.numero} émise, crédits ajoutés.` : `Déjà facturé (${d.numero}) : rien n'a été ajouté.`);
      await loadClients();
      return;
    }
    if (e.target.dataset.cstat) {
      const d = await postJSON("/clients/statut", { id: +e.target.dataset.id, statut: e.target.dataset.cstat });
      await loadClients();
      if (d.mail) alert(d.mail);
    } else if (e.target.dataset.ccred) {
      const montant = row.querySelector(".c-montant").value.trim();
      const libelle = row.querySelector(".c-libelle").value.trim();
      if (!montant) { out.textContent = "Indique un nombre de crédits (négatif pour retirer)."; return; }
      if (!confirm(`Appliquer ${montant} crédits à ce client ?`)) return;
      await postJSON("/clients/credits", { id: +e.target.dataset.ccred, montant, libelle });
      await loadClients();
    }
  } catch (err) { out.textContent = err.message; }
});

$("#clientsList").addEventListener("change", async e => {
  if (e.target.classList.contains("c-pack")) {
    const row = e.target.closest(".job-row"), p = FS_PACKS[+e.target.value];
    if (e.target.value !== "" && p) { row.querySelector(".c-fcred").value = p.credits; row.querySelector(".c-fht").value = p.ht; }
    return;
  }
  if (!e.target.dataset.cniv) return;
  try { await postJSON("/clients/niveau", { id: +e.target.dataset.cniv, niveau: e.target.value }); }
  catch (err) { e.target.closest(".job-row").querySelector(".c-out").textContent = err.message; }
});

async function loadSmtp() {
  const d = await (await fetch("/clients/smtp")).json();
  for (const k of ["host", "port", "user", "from", "atelier", "public_url"]) $("#smtp_" + k).value = d[k] || "";
  $("#smtp_password").value = "";
  $("#smtp_password").placeholder = d.password_set ? "inchangé si vide" : "mot de passe de la boîte";
}

$("#smtpSave").onclick = async () => {
  const body = {};
  for (const k of ["host", "port", "user", "password", "from", "atelier", "public_url"]) body[k] = $("#smtp_" + k).value;
  try { await postJSON("/clients/smtp", body); $("#smtpOut").textContent = "Réglages enregistrés."; loadSmtp(); }
  catch (err) { $("#smtpOut").textContent = err.message; }
};

$("#smtpTest").onclick = async () => {
  $("#smtpOut").textContent = "Envoi en cours…";
  try {
    const d = await postJSON("/clients/smtp/test", { to: $("#smtp_test_to").value });
    $("#smtpOut").textContent = d.ok ? "E-mail de test envoyé : vérifie la boîte de réception." : d.error;
  } catch (err) { $("#smtpOut").textContent = err.message; }
};

refreshClientsCount();

/* ===== Fileservice : demandes des clients ===== */
const FS_STATUT = { recu: ["", "reçu"], en_cours: ["en_cours", "en traitement"], attente: ["warn", "info requise"],
                    pret: ["ok", "prêt"], refuse: ["danger", "refusé"] };
const FS_VERDICT = { compatible: ["ok", "solution en base"], a_verifier: ["warn", "à vérifier"], non_trouve: ["", "pas en base"] };
let fsFiltre = "ouverts", fsRows = [], fsSel = null, fsDetailCourant = null;

function fsDate(s) { return s ? `${s.slice(8, 10)}/${s.slice(5, 7)} ${s.slice(11, 16)}` : ""; }
function fsVeh(d) { const v = d.vehicule || {}; return [v.marque, v.modele].filter(Boolean).join(" ") || "Véhicule ?"; }
function fsEcu(d) { return (d.lecture || {}).ecu || (d.detection || {}).plateforme || "calculateur ?"; }
function fsAuteur() { return $("#fsAuteur").value.trim(); }
try { $("#fsAuteur").value = localStorage.getItem("fs_auteur") || ""; } catch (e) { /* stockage indisponible */ }
$("#fsAuteur").addEventListener("change", () => { try { localStorage.setItem("fs_auteur", fsAuteur()); } catch (e) {} });

async function refreshFsCount() {
  try {
    const d = await (await fetch("/fs/demandes")).json();
    const n = d.stats.counts.recu + d.stats.counts.en_cours
      + d.demandes.filter(x => x.non_lus && x.statut !== "refuse").filter(x => !["recu", "en_cours"].includes(x.statut)).length;
    const el = $("#fsCount");
    el.textContent = n;
    el.classList.toggle("hidden", !n);
    return d;
  } catch (e) { return null; }
}

async function loadFs() {
  const box = $("#fsList");
  box.innerHTML = `<div class="empty"><span class="spin"></span> Chargement…</div>`;
  const d = await refreshFsCount();
  if (!d) { box.innerHTML = `<div class="empty">Erreur de chargement.</div>`; return; }
  const st = d.stats;
  $("#fsStats").textContent = `${st.counts.recu} reçu(s) · ${st.counts.en_cours} en traitement · ${st.counts.attente} en attente client`
    + (st.delai_moyen != null ? ` · délai moyen ${st.delai_moyen} min (30 j)` : "") + ` · ${st.livres_mois} livré(s) ce mois`;
  fsRows = d.demandes;
  renderFsList();
}

function renderFsList() {
  const q = $("#fsSearch").value.trim().toLowerCase();
  const rows = fsRows.filter(d => {
    const okF = fsFiltre === "ouverts" ? ["recu", "en_cours"].includes(d.statut) || (d.non_lus && d.statut !== "refuse")
      : !fsFiltre || d.statut === fsFiltre;
    const txt = [d.numero, d.societe, fsVeh(d), fsEcu(d), (d.vehicule || {}).immat, (d.vehicule || {}).vin].join(" ").toLowerCase();
    return okF && (!q || txt.includes(q));
  });
  // à traiter : l'express d'abord, puis les plus anciennes
  if (fsFiltre === "ouverts") rows.sort((a, b) => (b.express - a.express) || (a.id - b.id));
  const box = $("#fsList");
  if (!rows.length) { box.innerHTML = `<div class="empty">Aucune demande ici.</div>`; return; }
  box.innerHTML = rows.map(d => {
    const [cls, lbl] = FS_STATUT[d.statut] || ["", d.statut];
    return `<div class="job-row fs-row ${fsSel === d.id ? "sel" : ""}" data-fsid="${d.id}">
      <div class="job-main">
        <div class="job-top"><b>${esc(d.numero)}</b> <span class="badge ${cls}">${esc(lbl)}</span>
          ${d.express ? `<span class="badge danger" title="Option express payée : à traiter en priorité">⚡ express</span>` : ""}
          ${d.non_lus ? `<span class="badge warn">${d.non_lus} msg</span>` : ""}</div>
        <div class="job-sub"><b>${esc(fsVeh(d))}</b> · ${esc(fsEcu(d))}</div>
        <div class="job-sub muted">${esc(d.societe)} · ${esc(d.lignes.filter(l => l.credits > 0).map(l => l.nom).join(" + "))} · ${d.total} cr. · ${esc(fsDate(d.cree_le))}</div>
      </div></div>`;
  }).join("");
}

$("#fsFilters").addEventListener("click", e => {
  const b = e.target.closest("[data-fsf]");
  if (!b) return;
  fsFiltre = b.dataset.fsf;
  $("#fsFilters").querySelectorAll("[data-fsf]").forEach(x => x.classList.toggle("active", x === b));
  renderFsList();
});
$("#fsSearch").addEventListener("input", renderFsList);
$("#fsList").addEventListener("click", e => {
  const r = e.target.closest("[data-fsid]");
  if (r) openFs(+r.dataset.fsid);
});

async function openFs(id) {
  fsSel = id;
  renderFsList();
  const box = $("#fsDetail");
  box.innerHTML = `<div class="empty"><span class="spin"></span></div>`;
  const r = await fetch(`/fs/demandes/${id}`);
  const x = await r.json();
  if (x.error) { box.innerHTML = `<div class="empty">${esc(x.error)}</div>`; return; }
  const d = x.demande, v = d.vehicule || {}, l = d.lecture || {}, det = d.detection || {};
  fsDetailCourant = d;
  const [cls, lbl] = FS_STATUT[d.statut] || ["", d.statut];
  const [vcls, vlbl] = FS_VERDICT[det.verdict] || ["", det.verdict || "—"];
  const kv = (k, val) => val ? `<dt>${k}</dt><dd>${esc(val)}</dd>` : "";
  const ferme = d.statut === "refuse";
  box.innerHTML = `
    <div class="fs-actions" style="justify-content:space-between">
      <div><h3>${esc(d.numero)} · ${esc(fsVeh(d))} <span class="badge ${cls}">${esc(lbl)}</span>
        ${d.express ? `<span class="badge danger">⚡ express</span>` : ""}</h3>
        <div class="muted small">${esc(d.societe)} · ${esc(d.email)}${d.tel ? " · " + esc(d.tel) : ""} · reçu le ${esc(fsDate(d.cree_le))}${d.envoye_par ? " · envoyé par " + esc(d.envoye_par) : ""}${d.sms_actif ? " · 📱 SMS" : ""}${x.appareils_push ? ` · 📲 appli (${x.appareils_push})` : ""}</div></div>
    </div>
    <div class="fs-sec" style="display:grid;grid-template-columns:1fr 1fr;gap:14px">
      <dl class="fs-kv">${kv("Moteur", v.moteur)}${kv("Année", v.annee)}${kv("Boîte", v.boite)}${kv("Km", v.km)}${kv("VIN", v.vin)}${kv("Immat.", v.immat)}</dl>
      <dl class="fs-kv">${kv("Outil", l.outil)}${kv("Méthode", l.methode)}${kv("ECU saisi", l.ecu)}${kv("ECU détecté", [det.plateforme, det.fabricant].filter(Boolean).join(" / ") + (det.plateforme_source === "bibliothèque" ? " (d'après la bibliothèque)" : ""))}
        <dt>Bibliothèque</dt><dd><span class="badge ${vcls}">${esc(vlbl)}</span></dd></dl>
    </div>
    <div class="fs-sec">
      <b>${esc(d.lignes.filter(z => z.credits > 0).map(z => z.nom).join(" + "))}</b> — ${d.total} crédits${d.lignes.some(z => z.credits < 0) ? " (" + esc(d.lignes.filter(z => z.credits < 0).map(z => z.nom).join(", ")) + ")" : ""}${d.siege ? " · <b>ouverture au siège</b>" + (d.retour ? " (retour " + esc(d.retour) + ")" : "") : ""}${d.garantie ? " · garantie " + esc(d.garantie === "g2" ? "2 ans" : "1 an") : ""}
      ${d.commentaire ? `<div class="muted" style="white-space:pre-wrap;margin-top:4px">« ${esc(d.commentaire)} »</div>` : ""}
      ${ferme ? `<div class="muted" style="margin-top:4px">Refusé : ${esc(d.motif_refus)}${d.rembourse ? " · remboursé" : ""}</div>` : ""}
    </div>
    <div class="fs-sec fs-actions">
      <a class="ghost sm btn-link" href="/fs/demandes/${d.id}/original">Télécharger l'original</a>
      <a class="ghost sm btn-link" href="/fs/demandes/${d.id}/recapitulatif" target="_blank" rel="noopener">Récapitulatif</a>
      ${(x.annexes || []).map(a => `<a class="ghost sm btn-link" href="/fs/demandes/${d.id}/annexe/${a.id}" title="Fichier complémentaire envoyé par le client">📎 ${esc(a.nom)}</a>`).join("")}
      <button class="ghost sm" data-fsact="analyser">Analyser</button>
      ${ferme ? "" : `<button class="patchbtn sm" data-fsact="unclic" title="Solution même stock en bibliothèque + patch propre + checksums prêts">⚡ Livrer en un clic</button>`}
      <button class="ghost sm" data-fsact="autopatch">Auto-patch</button>
      <button class="ghost sm" data-fsact="damos" title="Ouvre le fichier du client dans l'onglet Damos : cartes nommées, retouches, contrôle, puis livraison dans cette demande">Éditeur Damos</button>
      ${!ferme && d.statut !== "en_cours" ? `<button class="ghost sm" data-fsstat="en_cours">Passer en traitement</button>` : ""}
    </div>
    <div class="fs-ana muted small"></div>
    ${ferme ? "" : `
    <div class="fs-sec">
      <b>Livrer le fichier modifié</b>
      <div class="fs-actions" style="margin-top:6px"><input type="file" id="fsLivFile">
        <input type="text" id="fsLivNote" placeholder="note visible par le client (optionnel)" style="flex:1">
        <button class="patchbtn sm" data-fsact="livrer">Livrer ${x.livrables.length ? "une nouvelle version" : ""}</button></div>
    </div>`}
    ${x.livrables.length ? `<div class="fs-sec"><b>Versions livrées</b><br>${x.livrables.map(z =>
      `<a class="fs-link" href="/fs/demandes/${d.id}/livre/${z.version}">v${z.version} · ${esc(z.nom)}</a>
       <span class="muted small">${esc(fsDate(z.cree_le))}${z.note ? " · " + esc(z.note) : ""}</span>`).join("<br>")}
       ${d.telecharge_le ? `<div class="muted small">Téléchargé par le client le ${esc(fsDate(d.telecharge_le))}</div>` : ""}</div>` : ""}
    <div class="fs-sec">
      <b>Conversation</b>
      <div class="fs-thread">${x.messages.length ? x.messages.map(m => `<div class="fs-msg ${m.auteur}">`
        + `<div class="fs-meta">${m.auteur === "atelier" ? "Atelier" + (m.auteur_nom ? " · " + esc(m.auteur_nom) : "") : esc(m.auteur_nom || "Client")} · ${esc(fsDate(m.cree_le))}</div>`
        + `<div class="fs-txt">${esc(m.texte)}</div>`
        + (m.pj_fichier ? `<a class="fs-link" href="/fs/demandes/${d.id}/pj/${m.id}">📎 ${esc(m.pj_nom)}</a>` : "") + `</div>`).join("")
        : `<span class="muted small">Aucun message.</span>`}</div>
      ${ferme ? "" : `<select id="fsModele" class="fs-modele"><option value="">Réponse type…</option>${FS_MODELES.map(m => `<option value="${m.id}">${esc(m.titre)}</option>`).join("")}</select>
      <textarea id="fsMsg" placeholder="Écrire au client…"></textarea>
      <div class="fs-actions" style="margin-top:6px"><input type="file" id="fsMsgPj">
        <label class="muted small"><input type="checkbox" id="fsMsgAttente"> demander une info (passe en « info requise »)</label>
        <button class="patchbtn sm" data-fsact="message">Envoyer</button></div>`}
    </div>
    ${ferme || d.livre_le ? "" : `
    <div class="fs-sec fs-actions">
      <input type="text" id="fsMotif" placeholder="motif du refus (affiché au client)" style="flex:1">
      <button class="ghost sm" data-fsact="refuser">Refuser et rembourser ${d.total} cr.</button>
    </div>`}
    <div class="fs-out muted small" style="margin-top:8px"></div>`;
}

/* ===== Réponses types ===== */
let FS_MODELES = [], FS_ATELIER = "E85-FRANCE";
async function loadModeles() {
  try {
    const d = await (await fetch("/fs/modeles")).json();
    FS_MODELES = d.modeles || []; FS_ATELIER = d.atelier || FS_ATELIER;
  } catch (e) { return; }
  $("#mdListe").innerHTML = FS_MODELES.length ? FS_MODELES.map(m => `<div class="job-row" data-mdid="${m.id}">
      <div class="job-main"><div class="job-top"><b>${esc(m.titre)}</b> ${m.attente ? '<span class="badge warn">info requise</span>' : ""}</div>
        <div class="job-sub muted small" style="white-space:pre-wrap">${esc(m.texte.length > 180 ? m.texte.slice(0, 180) + "…" : m.texte)}</div></div>
      <div class="inbox-actions"><button class="ghost sm" data-mdedit="1">Modifier</button><button class="ghost sm" data-mdsuppr="1">Supprimer</button></div>
    </div>`).join("") : '<div class="empty">Aucune réponse type.</div>';
}
function viderModele() { $("#mdId").value = ""; $("#mdTitre").value = ""; $("#mdTexte").value = ""; $("#mdAttente").checked = false; }
$("#mdNouveau").onclick = () => { viderModele(); $("#mdTitre").focus(); };
$("#mdEnregistrer").onclick = async () => {
  try {
    await postJSON("/fs/modeles", { id: $("#mdId").value, titre: $("#mdTitre").value, texte: $("#mdTexte").value, attente: $("#mdAttente").checked });
    $("#mdOut").textContent = "Réponse type enregistrée."; viderModele(); loadModeles();
  } catch (err) { $("#mdOut").textContent = err.message; }
};
$("#mdListe").addEventListener("click", async e => {
  const row = e.target.closest("[data-mdid]");
  if (!row || e.target.tagName !== "BUTTON") return;
  const m = FS_MODELES.find(x => x.id === +row.dataset.mdid);
  if (!m) return;
  if (e.target.dataset.mdedit) {
    $("#mdId").value = m.id; $("#mdTitre").value = m.titre; $("#mdTexte").value = m.texte; $("#mdAttente").checked = !!m.attente;
    $("#mdTitre").focus();
  } else if (confirm(`Supprimer la réponse type « ${m.titre} » ?`)) {
    await postJSON("/fs/modeles/supprimer", { id: m.id }); loadModeles();
  }
});
function remplirModele(m, d) {
  const champs = { contact: (d.contact || d.societe || "").split(" ")[0] || d.societe, client: d.societe, numero: d.numero,
                   vehicule: fsVeh(d), atelier: FS_ATELIER };
  return m.texte.replace(/\{(contact|client|numero|vehicule|atelier)\}/g, (_, k) => champs[k] || "");
}
document.addEventListener("change", e => {
  if (e.target.id !== "fsModele" || !e.target.value) return;
  const m = FS_MODELES.find(x => x.id === +e.target.value);
  const d = fsRows.find(x => x.id === fsSel) || fsDetailCourant;
  if (m && d) {
    const zone = $("#fsMsg");
    zone.value = (zone.value.trim() ? zone.value.trim() + "\n\n" : "") + remplirModele(m, d);
    if (m.attente && $("#fsMsgAttente")) $("#fsMsgAttente").checked = true;
    zone.style.height = Math.min(360, zone.scrollHeight + 4) + "px";
    zone.focus();
  }
  e.target.value = "";
});

/* ===== Statistiques ===== */
let ST_DONNEES = null;
const MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
const moisCourt = m => MOIS_COURTS[+m.slice(5, 7) - 1] + " " + m.slice(2, 4);
const nbFr = (v, dec = 0) => v.toLocaleString("fr-FR", { minimumFractionDigits: dec, maximumFractionDigits: dec });

function barresVerticales(el, points, fmt) {
  const max = Math.max(...points.map(p => p.v || 0), 0);
  if (points.every(p => p.v == null || (!p.v && !max))) { el.innerHTML = '<div class="empty">Pas encore de données sur la période.</div>'; return; }
  const dernier = points.length - 1, pas = Math.ceil(points.length / 6);   // une étiquette de mois sur deux (ou quatre)
  el.innerHTML = points.map((p, i) => {
    const h = p.v && max ? Math.max(2, Math.round((p.v / max) * 100)) : 0;
    // étiquette directe : le maximum et le mois en cours seulement (pas de chiffre sur chaque barre)
    const etiquette = p.v && (p.v === max || i === dernier) ? `<span class="st-val">${esc(fmt(p.v))}</span>` : "";
    return `<div class="st-col" tabindex="0" data-tip="${esc(moisCourt(p.m) + " : " + (p.v == null ? "—" : fmt(p.v)))}">
      <div class="st-piste">${etiquette}<div class="st-barre" style="height:${h}%"></div></div>
      <span class="st-lab">${(dernier - i) % pas === 0 ? esc(moisCourt(p.m)) : ""}</span></div>`;
  }).join("");
}
function barresHorizontales(el, items, fmt) {
  if (!items.length) { el.innerHTML = '<div class="empty">Pas encore de données sur la période.</div>'; return; }
  const max = Math.max(...items.map(x => x.v));
  el.innerHTML = items.map(x => `<div class="st-ligne" tabindex="0" data-tip="${esc(x.tip)}">
      <span class="st-nom" title="${esc(x.nom)}">${esc(x.nom)}</span>
      <span class="st-hpiste"><span class="st-hbarre" style="width:${Math.max(1, Math.round(x.v / max * 100))}%"></span></span>
      <span class="st-hval">${esc(fmt(x.v))}</span></div>`).join("");
}
async function loadFsStats() {
  let d;
  try { d = await (await fetch("/fs/statistiques?mois=" + $("#stMois").value)).json(); } catch (e) { return; }
  ST_DONNEES = d;
  const t = d.totaux;
  const tuile = (lbl, val, sous) => `<div class="st-tuile"><span class="muted small">${lbl}</span><b>${val}</b>${sous ? `<span class="muted small">${sous}</span>` : ""}</div>`;
  $("#stTuiles").innerHTML = tuile("Chiffre d'affaires HT", nbFr(t.ca_ht) + " €")
    + tuile("Demandes", nbFr(t.demandes), t.refusees ? `${t.refusees} refusée(s)` : "")
    + tuile("Crédits consommés", nbFr(t.credits), `≈ ${nbFr(t.credits * 2.5)} € HT`)
    + tuile("Délai médian de livraison", t.delai_median_h == null ? "—" : (t.delai_median_h < 1 ? Math.round(t.delai_median_h * 60) + " min" : nbFr(t.delai_median_h, 1) + " h"))
    + tuile("Clients actifs", nbFr(t.clients_actifs), t.express_pct ? `${t.express_pct} % en express` : "");
  barresVerticales($("#stCa"), d.mois.map(m => ({ m: m.mois, v: m.ca_ht })), v => nbFr(v) + " €");
  barresVerticales($("#stDem"), d.mois.map(m => ({ m: m.mois, v: m.demandes })), v => nbFr(v));
  barresVerticales($("#stDelai"), d.mois.map(m => ({ m: m.mois, v: m.delai_moyen_h })), v => nbFr(v, 1) + " h");
  barresHorizontales($("#stPrest"), d.prestations.map(p => ({ nom: p.nom, v: p.nombre, tip: `${p.nom} : ${p.nombre} demande(s), ${nbFr(p.credits)} crédits` })), v => nbFr(v));
  barresHorizontales($("#stClients"), d.clients.map(c => ({ nom: c.societe, v: c.credits, tip: `${c.societe} : ${nbFr(c.credits)} crédits, ${c.demandes} demande(s)` })), v => nbFr(v) + " cr.");
  if (!$("#stTableau").classList.contains("hidden")) stTableau();
}
function stTableau() {
  const d = ST_DONNEES;
  if (!d) return;
  $("#stTableau").innerHTML = `<table class="fs-table"><thead><tr><th>Mois</th><th>CA HT</th><th>Factures</th><th>Demandes</th><th>Refusées</th><th>Express</th><th>Crédits consommés</th><th>Délai moyen</th></tr></thead><tbody>`
    + d.mois.map(m => `<tr><td>${esc(moisCourt(m.mois))}</td><td>${nbFr(m.ca_ht, 2)} €</td><td>${m.factures}</td><td>${m.demandes}</td><td>${m.refusees}</td>
      <td>${m.express}</td><td>${nbFr(m.credits)}</td><td>${m.delai_moyen_h == null ? "—" : nbFr(m.delai_moyen_h, 1) + " h"}</td></tr>`).join("") + "</tbody></table>";
}
$("#stMois").onchange = loadFsStats;
$("#stTable").onclick = () => {
  const cache = !$("#stTableau").classList.toggle("hidden");
  $("#stTable").textContent = cache ? "Masquer le tableau" : "Voir en tableau";
  if (cache) stTableau();
};

async function fsPostForm(url, fd) {
  const r = await fetch(url, { method: "POST", body: fd });
  const d = await r.json().catch(() => ({}));
  if (!r.ok || d.error) throw new Error(d.error || "Erreur " + r.status);
  return d;
}

$("#fsDetail").addEventListener("click", async e => {
  const b = e.target.closest("[data-fsact],[data-fsstat]");
  if (!b || !fsSel) return;
  const out = $("#fsDetail .fs-out");
  const id = fsSel;
  try {
    if (b.dataset.fsstat) {
      await postJSON(`/fs/demandes/${id}/statut`, { statut: b.dataset.fsstat });
    } else if (b.dataset.fsact === "analyser") {
      const ana = $("#fsDetail .fs-ana");
      ana.innerHTML = `<span class="spin"></span> analyse…`;
      const d = await postJSON(`/fs/demandes/${id}/analyser`, {});
      const m = d.matches || [];
      ana.innerHTML = m.length ? m.slice(0, 5).map(x =>
        `→ <b>${esc(x.vehicle_label || "#" + x.id)}</b> (${esc(x.solution_type || "?")}) — score ${(x.score * 100).toFixed(0)} %${x.exact ? " · exact" : ""}${x.same_stock ? " · même stock" : ""}`
      ).join("<br>") : "Aucune solution connue en base pour ce fichier.";
      return;
    } else if (b.dataset.fsact === "unclic") {
      const ana = $("#fsDetail .fs-ana");
      ana.innerHTML = `<span class="spin"></span> préparation…`;
      const p = await postJSON(`/fs/demandes/${id}/preparer`, {});
      if (!p.ok) { ana.innerHTML = `<span class="badge warn">traitement manuel</span> ${esc(p.raison)}`; return; }
      const cr = p.compte_rendu;
      ana.innerHTML = `<span class="badge ok">prêt</span> ${esc(cr.types.join(" + "))} · fiche(s) : ${esc(cr.fiches.join(", "))}
        · checksum : ${esc(cr.checksum || "OK")}${cr.checksum_note ? " — " + esc(cr.checksum_note) : ""}`;
      if (!confirm(`Livrer maintenant au client ?\n\n${cr.types.join(" + ")}\nFiche(s) : ${cr.fiches.join(", ")}\nChecksum : ${cr.checksum || "OK"}\n\nLe client est prévenu par e-mail.`)) return;
      const d = await postJSON(`/fs/demandes/${id}/livrer-auto`, { auteur: fsAuteur() });
      alert(`Version ${d.version} livrée. ${d.mail || ""}`);
    } else if (b.dataset.fsact === "damos") {
      out.textContent = "Ouverture dans l'éditeur Damos…";
      const d = await postJSON(`/fs/demandes/${id}/damos`, {});
      out.textContent = "";
      await dmDepuisDemande(d);
      return;
    } else if (b.dataset.fsact === "autopatch") {
      const row = fsRows.find(r => r.id === id) || {};
      const blob = await (await fetch(`/fs/demandes/${id}/original`)).blob();
      window.lastClientFile = new File([blob], row.fichier_nom || "original.bin", { type: "application/octet-stream" });
      const d = await postJSON(`/fs/demandes/${id}/analyser`, {});
      const ids = (d.matches || []).filter(x => x.exact || x.same_stock || x.calibration_exact).map(x => x.id);
      if (!ids.length) { out.textContent = "Pas de fiche même stock en base : traitement manuel."; return; }
      await autoPatchFromMatch(ids.join(","));
      return;
    } else if (b.dataset.fsact === "livrer") {
      const f = $("#fsLivFile").files[0];
      if (!f) { out.textContent = "Choisis le fichier modifié."; return; }
      if (!confirm(`Livrer ${f.name} au client ? Il sera prévenu par e-mail.`)) return;
      const fd = new FormData();
      fd.append("file", f); fd.append("note", $("#fsLivNote").value);
      const d = await fsPostForm(`/fs/demandes/${id}/livrer`, fd);
      alert(`Version ${d.version} livrée. ${d.mail || ""}`);
    } else if (b.dataset.fsact === "message") {
      const fd = new FormData();
      fd.append("texte", $("#fsMsg").value); fd.append("auteur", fsAuteur());
      if ($("#fsMsgPj").files[0]) fd.append("pj", $("#fsMsgPj").files[0]);
      if ($("#fsMsgAttente").checked) fd.append("attente", "1");
      const d = await fsPostForm(`/fs/demandes/${id}/message`, fd);
      out.textContent = d.mail || "";
    } else if (b.dataset.fsact === "refuser") {
      const motif = $("#fsMotif").value.trim();
      if (!motif) { out.textContent = "Indique le motif du refus."; return; }
      if (!confirm("Refuser la demande et rembourser le client ?")) return;
      const d = await postJSON(`/fs/demandes/${id}/refuser`, { motif });
      alert(d.mail || "Demande refusée.");
    }
    await loadFs();
    await openFs(id);
  } catch (err) { out.textContent = err.message; }
});

/* Réglages du fileservice */
const FS_SOCIETE = [["raison_sociale", "Raison sociale"], ["forme", "Forme (SAS, SARL…)"], ["capital", "Capital"],
  ["adresse", "Adresse"], ["code_postal", "Code postal"], ["ville", "Ville"], ["siret", "SIRET"], ["rcs", "RCS (ex : RCS Lyon 123 456 789)"],
  ["tva", "N° TVA"], ["email", "E-mail de contact"], ["tel", "Téléphone"],
  ["directeur_publication", "Directeur de la publication"], ["hebergeur", "Hébergeur (nom, adresse, téléphone)"]];
const FS_JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"];

let fsPortail = "";
async function loadFsReglages() {
  const d = await (await fetch("/fs/reglages")).json();
  // Adresse du portail : l'adresse publique si renseignée, sinon le portail local (port 5001)
  fsPortail = (d.public_url || `${location.protocol}//${location.hostname}:5001`).replace(/\/$/, "");
  $("#fsSociete").innerHTML = FS_SOCIETE.map(([k, lbl]) =>
    `<label>${lbl} <input type="text" data-soc="${k}" value="${esc(d.societe[k] || "")}"></label>`).join("");
  $("#fsHoraires").innerHTML = FS_JOURS.map((j, i) => {
    const h = d.horaires[String(i)];
    return `<label>${j} <span><input type="number" min="0" max="24" data-hj="${i}" data-hk="0" value="${h ? h[0] : ""}" style="width:64px"> –
      <input type="number" min="0" max="24" data-hj="${i}" data-hk="1" value="${h ? h[1] : ""}" style="width:64px"> h</span></label>`;
  }).join("");
  $("#fsPages").innerHTML = Object.entries(d.pages).map(([k, p]) => `<details class="fs-page">
    <summary><b>${esc(p.titre)}</b> ${p.a_completer ? '<span class="badge warn">informations à compléter</span>' : '<span class="badge ok">complète</span>'}
      · <a class="fs-link" href="${esc(fsPortail)}/legal/${k}" target="_blank">voir la page</a> <span class="muted small">(portail)</span></summary>
    <textarea data-page="${k}" rows="14" style="margin-top:6px;font-family:var(--mono);font-size:12px">${esc(p.texte)}</textarea>
  </details>`).join("");
  $("#fsAutoLivraison").checked = !!d.livraison_auto;
  $("#fsApiActive").checked = !!d.api_active;
  $("#rlSolde").checked = !!d.relances.solde_bas; $("#rlSeuil").value = d.relances.seuil;
  $("#rlDl").checked = !!d.relances.non_telecharge; $("#rlDelai").value = d.relances.delai_h;
  $("#fsRemises").innerHTML = Object.entries(d.remises).map(([n, v]) =>
    `<label>${esc(n)} <span><input type="text" data-remise="${esc(n)}" value="${v}" style="width:60px"> %</span></label>`).join("")
    + `<label>Nouveau niveau <span><input type="text" id="fsNiveauNom" placeholder="ex : Revendeur" style="width:110px">
       <input type="text" id="fsNiveauPct" placeholder="%" style="width:50px"></span></label>`;
  const st = d.stripe;
  $("#fsStripeKey").value = ""; $("#fsStripeWh").value = "";
  $("#fsStripeKey").placeholder = st.secret_key_set ? "enregistrée (vide = inchangée)" : "sk_live_… ou sk_test_…";
  $("#fsStripeWh").placeholder = st.webhook_secret_set ? "enregistré (vide = inchangé)" : "whsec_…";
  $("#fsStripeEtat").textContent = st.secret_key_set ? `Paiement en ligne actif (${st.mode === "test" ? "mode test" : "mode réel"})${st.webhook_secret_set ? "" : " · webhook non configuré"}` : "Paiement en ligne désactivé";
  $("#fsWebhookUrl").textContent = (d.public_url || "https://portail.ton-domaine.fr") + "/stripe/webhook";
  $("#exActif").checked = !!d.express.actif; $("#exCredits").value = d.express.credits;
  const sm = d.sms;
  $("#smsActif").checked = !!sm.actif; $("#smsFournisseur").value = sm.fournisseur; $("#smsCompte").value = sm.compte || "";
  $("#smsExp").value = sm.expediteur || ""; $("#smsCle").value = "";
  $("#smsCle").placeholder = sm.cle_set ? "enregistrée (vide = inchangée)" : "";
  majSmsFournisseur();
  const se = d.sauvegarde_externe;
  $("#seMode").value = se.mode; $("#seEmail").value = se.email;
  $("#seHost").value = se.ftp.host || ""; $("#sePort").value = se.ftp.port || 21; $("#seUser").value = se.ftp.user || "";
  $("#seDossier").value = se.ftp.dossier || ""; $("#seGarder").value = se.garder; $("#seTls").checked = se.ftp.tls !== false;
  $("#seFichiers").checked = !!se.fichiers; $("#sePass").value = "";
  $("#sePass").placeholder = se.ftp.password_set ? "enregistré (vide = inchangé)" : "";
  majSeMode();
}

function majSmsFournisseur() { $("#smsCompteLab").classList.toggle("hidden", $("#smsFournisseur").value !== "twilio"); }
$("#smsFournisseur").onchange = majSmsFournisseur;
function smsForm() {
  return { actif: $("#smsActif").checked, fournisseur: $("#smsFournisseur").value, cle: $("#smsCle").value,
           compte: $("#smsCompte").value, expediteur: $("#smsExp").value };
}
$("#smsTest").onclick = async () => {
  const out = $("#smsOut");
  try {
    await postJSON("/fs/reglages", { sms: smsForm() });
    const r = await postJSON("/fs/sms/test", { numero: $("#smsTestNum").value });
    out.innerHTML = `<span class="badge ok">OK</span> ${esc(r.message)}`;
  } catch (err) { out.innerHTML = `<span class="badge danger">échec</span> ${esc(err.message)}`; }
};

function majSeMode() {
  $("#seFtpBloc").classList.toggle("hidden", $("#seMode").value !== "ftp");
  $("#seEmailBloc").classList.toggle("hidden", $("#seMode").value !== "email");
}
$("#seMode").onchange = majSeMode;
function sauvegardeExterneForm() {
  return { mode: $("#seMode").value, email: $("#seEmail").value, garder: $("#seGarder").value, fichiers: $("#seFichiers").checked,
           ftp: { host: $("#seHost").value, port: $("#sePort").value, user: $("#seUser").value, password: $("#sePass").value,
                  dossier: $("#seDossier").value, tls: $("#seTls").checked } };
}
$("#seTest").onclick = async () => {
  const out = $("#seOut");
  out.innerHTML = '<span class="spin"></span> Envoi en cours…';
  try {
    await postJSON("/fs/reglages", { sauvegarde_externe: sauvegardeExterneForm() });
    const r = await postJSON("/fs/sauvegarde-externe", {});
    out.innerHTML = `<span class="badge ok">OK</span> ${esc(r.message)}`;
  } catch (err) { out.innerHTML = `<span class="badge danger">échec</span> ${esc(err.message)}`; }
  loadFsSante();
};

async function loadFsSante() {
  let d;
  try { d = await (await fetch("/fs/sante")).json(); } catch (e) { return; }
  $("#fsSanteBadge").innerHTML = d.ok ? '<span class="badge ok">tout va bien</span>' : `<span class="badge danger">${d.problemes.length} problème(s)</span>`;
  const ext = d.sauvegarde_externe;
  $("#fsSante").innerHTML = (d.problemes.length ? `<ul class="fs-sante-liste">${d.problemes.map(p => `<li class="danger">⚠ ${esc(p)}</li>`).join("")}</ul>` : "")
    + (d.avertissements.length ? `<ul class="fs-sante-liste">${d.avertissements.map(p => `<li>· ${esc(p)}</li>`).join("")}</ul>` : "")
    + `<div>Tâches planifiées : ${d.taches ? "dernière exécution " + esc(d.taches) : "jamais exécutées (portail arrêté ou tâche cron absente)"}`
    + (ext ? ` · Sauvegarde externe : ${ext.ok ? "OK" : "échec"} le ${esc(ext.date)}` : "") + "</div>"
    + (d.mails_echecs.length ? `<details style="margin-top:8px"><summary>${d.mails_echecs.length} e-mail(s) non envoyé(s)</summary>
        <table class="fs-table"><thead><tr><th>Date</th><th>À</th><th>Sujet</th><th>Erreur</th></tr></thead><tbody>`
        + d.mails_echecs.map(m => `<tr><td style="white-space:nowrap">${esc(m.date)}</td><td>${esc(m.a)}</td><td>${esc(m.sujet)}</td><td>${esc(m.erreur)}</td></tr>`).join("")
        + `</tbody></table><button class="ghost sm" id="fsSanteVu" style="margin-top:6px">Marquer comme vus</button>
        <span class="muted small">Le texte des e-mails est gardé dans data/mails_non_envoyes.log.</span></details>` : "");
  const vu = $("#fsSanteVu");
  if (vu) vu.onclick = async () => { await postJSON("/fs/sante/acquitter", {}); loadFsSante(); };
}

async function loadFsBackups(post) {
  try {
    const d = post ? await postJSON("/fs/sauvegarde", {}) : await (await fetch("/fs/sauvegarde")).json();
    $("#fsFilesDir").textContent = d.dossier_fichiers;
    const b = d.sauvegardes || [];
    $("#fsBackupOut").textContent = b.length
      ? `Dernière : ${b[0].nom.slice(12, 20).replace(/(\d{4})(\d{2})(\d{2})/, "$3/$2/$1")} ${b[0].nom.slice(21, 23)}h${b[0].nom.slice(23, 25)} · ${b.length} récente(s)` + (post ? " — sauvegarde faite." : "")
      : "Aucune sauvegarde pour l'instant.";
  } catch (err) { $("#fsBackupOut").textContent = err.message; }
}
$("#fsBackup").onclick = () => loadFsBackups(true);

async function loadFsSynthese() {
  const d = await (await fetch("/fs/synthese")).json();
  const eur = v => v.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
  const moisFr = m => new Date(m + "-01T12:00:00").toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
  $("#fsSynthese").innerHTML = (d.mois.length ? `<table class="fs-table"><thead><tr><th>Mois</th><th>Factures</th>
      <th>CA HT</th><th>TVA</th><th>TTC</th><th>Crédits vendus</th><th>Crédits consommés</th></tr></thead><tbody>`
    + d.mois.map(m => `<tr><td>${esc(moisFr(m.mois))}</td><td>${m.factures}</td><td>${eur(m.ht)}</td><td>${eur(m.tva)}</td>
      <td>${eur(m.ttc)}</td><td>${m.credits_vendus}</td><td>${m.credits_consommes}</td></tr>`).join("")
    + `</tbody></table>` : "Aucune vente pour l'instant.")
    + `<div style="margin-top:6px">Crédits en circulation (soldes clients non consommés) : <b>${d.credits_en_circulation}</b></div>`;
}
$("#fsCsv").onclick = () => {
  const q = new URLSearchParams({ debut: $("#fsCsvDebut").value, fin: $("#fsCsvFin").value });
  window.location = "/fs/factures.csv?" + q.toString();
};

$("#fsSaveReglages").onclick = async () => {
  const societe = {};
  document.querySelectorAll("[data-soc]").forEach(i => { societe[i.dataset.soc] = i.value; });
  const horaires = {};
  for (let j = 0; j < 7; j++) {
    const o = document.querySelector(`[data-hj="${j}"][data-hk="0"]`).value, f = document.querySelector(`[data-hj="${j}"][data-hk="1"]`).value;
    horaires[j] = o !== "" && f !== "" ? [+o, +f] : null;
  }
  try {
    const pages = {};
    document.querySelectorAll("[data-page]").forEach(t => { pages[t.dataset.page] = t.value; });
    const remises = {};
    document.querySelectorAll("[data-remise]").forEach(i => { remises[i.dataset.remise] = i.value; });
    if ($("#fsNiveauNom").value.trim()) remises[$("#fsNiveauNom").value.trim()] = $("#fsNiveauPct").value || "0";
    const relances = { solde_bas: $("#rlSolde").checked, seuil: $("#rlSeuil").value,
                       non_telecharge: $("#rlDl").checked, delai_h: $("#rlDelai").value };
    await postJSON("/fs/reglages", { societe, horaires, pages, remises, relances, sauvegarde_externe: sauvegardeExterneForm(), sms: smsForm(), express: { actif: $("#exActif").checked, credits: $("#exCredits").value }, livraison_auto: $("#fsAutoLivraison").checked, api_active: $("#fsApiActive").checked, stripe: { secret_key: $("#fsStripeKey").value, webhook_secret: $("#fsStripeWh").value } });
    $("#fsReglagesOut").textContent = "Réglages enregistrés.";
    loadFsReglages();
  } catch (err) { $("#fsReglagesOut").textContent = err.message; }
};

refreshFsCount();

/* ===== Alertes en direct : nouveau fichier, message client, inscription ===== */
const ALERTE_INTERVALLE = 20000;
let alerteEtat = null;          // dernier instantané connu
const titreBase = document.title;

function alertesActives() {
  try { return localStorage.getItem("fs_alertes") !== "off"; } catch (e) { return true; }
}
function majBoutonAlertes() {
  const b = $("#fsNotifBtn");
  if (!b) return;
  const perm = ("Notification" in window) ? Notification.permission : "indisponible";
  b.textContent = alertesActives() ? (perm === "granted" ? "🔔 Alertes activées" : "🔔 Alertes (son)") : "🔕 Alertes coupées";
}
$("#fsNotifBtn").onclick = async () => {
  const actif = alertesActives();
  if (actif && "Notification" in window && Notification.permission === "default") {
    await Notification.requestPermission();        // demande seulement sur clic
  } else {
    try { localStorage.setItem("fs_alertes", actif ? "off" : "on"); } catch (e) {}
  }
  bip(); majBoutonAlertes();
};

function bip() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [880, 1320].forEach((f, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = f; o.connect(g); g.connect(ctx.destination);
      const t = ctx.currentTime + i * 0.18;
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + 0.16);
      o.start(t); o.stop(t + 0.17);
    });
  } catch (e) { /* pas de son disponible */ }
}

function notifier(titre, texte) {
  if (!alertesActives()) return;
  bip();
  if ("Notification" in window && Notification.permission === "granted") {
    try {
      const n = new Notification(titre, { body: texte, tag: "carto-fs" });
      n.onclick = () => { window.focus(); showView("fs"); n.close(); };
    } catch (e) { /* notifications indisponibles (réseau local sans HTTPS) */ }
  }
}

// Bandeau « service en ligne » : visible sur tous les onglets tant qu'un problème n'est pas réglé
function majBandeauSante(problemes) {
  const el = $("#santeBandeau");
  if (!el) return;
  el.classList.toggle("hidden", !problemes.length);
  if (!problemes.length) return;
  // première phrase du premier problème : le détail (et les autres) est dans État du service, ouvert au clic
  const autres = problemes.length - 1;
  el.textContent = `⚠ Service en ligne — ${problemes[0].split(". ")[0].replace(/\.$/, "")}`
    + (autres ? ` · et ${autres} autre${autres > 1 ? "s" : ""} problème${autres > 1 ? "s" : ""}` : "") + " — voir État du service";
  el.onclick = () => { showView("fs"); const c = $("#fsSanteCard"); if (c) c.scrollIntoView({ behavior: "smooth", block: "center" }); };
}

async function surveiller() {
  let a;
  try { a = await (await fetch("/fs/alertes")).json(); } catch (e) { return; }
  const total = a.a_traiter + a.non_lus + a.inscriptions;
  document.title = total ? `(${total}) ${titreBase}` : titreBase;
  const el = $("#fsCount");
  const nFs = a.a_traiter + a.non_lus;
  el.textContent = nFs; el.classList.toggle("hidden", !nFs);
  const ec = $("#clientsCount");
  ec.textContent = a.inscriptions; ec.classList.toggle("hidden", !a.inscriptions);
  majBandeauSante(a.sante_problemes || []);
  if (alerteEtat && a.mails_echecs > (alerteEtat.mails_echecs || 0)) {
    notifier("Fileservice : e-mail non envoyé", "Un e-mail aux clients n'est pas parti : voir Fileservice → État du service.");
    if (!$("#view-fs").classList.contains("hidden")) loadFsSante();
  }
  if (alerteEtat) {
    const msgs = [];
    if (a.derniere_demande > alerteEtat.derniere_demande) msgs.push(`${a.derniere_demande - alerteEtat.derniere_demande} nouveau(x) fichier(s)`);
    if (a.dernier_message > alerteEtat.dernier_message) msgs.push("nouveau message client");
    if (a.inscriptions > alerteEtat.inscriptions) msgs.push("nouvelle inscription");
    if (msgs.length) {
      notifier("Fileservice E85-FRANCE", msgs.join(" · "));
      // liste à jour si l'onglet est ouvert (sans perdre la demande sélectionnée)
      if (!$("#view-fs").classList.contains("hidden")) loadFs();
      if (!$("#view-clients").classList.contains("hidden") && a.inscriptions > alerteEtat.inscriptions) loadClients();
    }
  }
  alerteEtat = a;
}
majBoutonAlertes();
surveiller();
setInterval(surveiller, ALERTE_INTERVALLE);

/* ===== Équipe de l'atelier et journal ===== */
let MOI = null;

async function initSession() {
  try {
    const d = await (await fetch("/equipe")).json();
    MOI = d.moi;
    if (MOI) {
      const lk = $("#logoutLink");
      lk.classList.remove("hidden");
      lk.textContent = `${MOI.nom} ⎋`;
      lk.title = `Connecté : ${MOI.nom} (${MOI.role}) — se déconnecter`;
      // signature automatique : plus besoin du champ
      const lab = $("#fsAuteur").closest("label");
      if (lab) lab.innerHTML = `<span class="muted small">Connecté : <b>${esc(MOI.nom)}</b></span>`;
      if (MOI.role !== "admin") {
        ["#fsReglages", "#fsEquipeForm", "#majCard", "#pcCard"].forEach(sel => { const el = $(sel); if (el) el.classList.add("hidden"); });
        document.body.classList.add("role-technicien");
      }
      majDoubleAuth(d);
      if (d.exiger_double_auth && !MOI.double_auth) {
        // double authentification obligatoire et pas encore activée : on amène le technicien au bon endroit
        document.querySelector('.tab[data-view="fs"]').click();
        $("#dfaOut").innerHTML = '<span class="badge danger">obligatoire</span> L\'atelier exige la double authentification : active-la pour continuer.';
        setTimeout(() => $("#dfaBloc").scrollIntoView({ behavior: "smooth", block: "center" }), 300);
      }
    }
  } catch (e) { /* outil sans comptes */ }
}

/* Double authentification (TOTP) du compte connecté */
function majDoubleAuth(d) {
  const bloc = $("#dfaBloc");
  if (!MOI) { bloc.classList.add("hidden"); return; }
  bloc.classList.remove("hidden");
  $("#dfaEtat").innerHTML = MOI.double_auth
    ? `<span class="badge ok">activée</span> ${MOI.codes_secours} code(s) de secours restant(s)`
    : '<span class="badge warn">non activée</span>';
  $("#dfaActiver").textContent = MOI.double_auth ? "Changer de téléphone" : "Activer sur mon compte";
  $("#dfaDesactiver").classList.toggle("hidden", !MOI.double_auth || d.exiger_double_auth);
  $("#dfaExigerLab").classList.toggle("hidden", MOI.role !== "admin");
  $("#dfaExiger").checked = !!d.exiger_double_auth;
}
$("#dfaActiver").onclick = async () => {
  try {
    const d = await postJSON("/equipe/2fa/debut", {});
    const qr = qrcode(0, "M"); qr.addData(d.uri); qr.make();
    $("#dfaQr").innerHTML = qr.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
    $("#dfaSecret").textContent = d.secret.replace(/(.{4})/g, "$1 ").trim();
    $("#dfaConfig").classList.remove("hidden"); $("#dfaCodes").classList.add("hidden");
    $("#dfaCode").value = ""; $("#dfaCode").focus();
  } catch (err) { $("#dfaOut").textContent = err.message; }
};
$("#dfaValider").onclick = async () => {
  try {
    const d = await postJSON("/equipe/2fa/activer", { code: $("#dfaCode").value });
    $("#dfaConfig").classList.add("hidden");
    $("#dfaCodes").classList.remove("hidden");
    $("#dfaCodes").innerHTML = `<p class="muted small"><b>Codes de secours</b> (un seul usage chacun, si tu perds ton téléphone) :
      note-les maintenant, ils ne seront plus affichés.</p><div class="dfa-liste">${d.codes_secours.map(c => `<code>${esc(c)}</code>`).join("")}</div>`;
    $("#dfaOut").textContent = "Double authentification activée : le code sera demandé à chaque connexion.";
    await initSession(); loadEquipe();
  } catch (err) { $("#dfaOut").textContent = err.message; }
};
$("#dfaCode").addEventListener("keydown", e => { if (e.key === "Enter") $("#dfaValider").click(); });
$("#dfaDesactiver").onclick = async () => {
  const mdp = prompt("Pour désactiver la double authentification, saisis ton mot de passe :");
  if (!mdp) return;
  try { await postJSON("/equipe/2fa/desactiver", { mdp }); $("#dfaOut").textContent = "Double authentification désactivée."; await initSession(); loadEquipe(); }
  catch (err) { $("#dfaOut").textContent = err.message; }
};
$("#dfaExiger").onchange = async e => {
  try { await postJSON("/equipe/securite", { exiger_double_auth: e.target.checked });
        $("#dfaOut").textContent = e.target.checked ? "Double authentification obligatoire pour tous les comptes." : "Double authentification facultative."; }
  catch (err) { e.target.checked = !e.target.checked; $("#dfaOut").textContent = err.message; }
};

async function loadEquipe() {
  const d = await (await fetch("/equipe")).json();
  const intro = $("#fsEquipeIntro");
  if (!d.active) {
    intro.innerHTML = "Aucun compte pour l'instant : l'outil est accessible sans identifiant (ou avec le mot de passe unique des Réglages). "
      + "<b>Crée ton compte administrateur</b> : dès lors, chaque technicien se connecte avec son identifiant, ses messages sont signés "
      + "automatiquement et ses actions sont tracées dans le journal.";
    $("#eqRole").value = "admin"; $("#eqRole").disabled = true;
    $("#eqCreer").textContent = "Créer mon compte administrateur";
  } else {
    intro.textContent = MOI && MOI.role !== "admin" ? "Seul un administrateur peut gérer les comptes."
      : "Administrateur : tout, dont crédits, factures, suppressions et réglages. Technicien : traitement des demandes et validation des inscriptions.";
    if ($("#eqRole").disabled) $("#eqRole").value = "technicien";   // après le 1er compte (forcément admin)
    $("#eqRole").disabled = false;
    $("#eqCreer").textContent = "Créer le compte";
  }
  $("#fsEquipeListe").innerHTML = (d.techniciens || []).map(t => `<div class="job-row" data-tid="${t.id}">
    <div class="job-main"><div class="job-top"><b>${esc(t.nom)}</b> <span class="muted small">${esc(t.identifiant)}</span>
      <span class="badge ${t.role === "admin" ? "ok" : ""}">${t.role === "admin" ? "administrateur" : "technicien"}</span>
      ${t.actif ? "" : '<span class="badge danger">désactivé</span>'}
      ${t.double_auth ? '<span class="badge ok" title="Double authentification activée">2FA</span>' : ""}</div>
      <div class="job-sub muted small">Dernière connexion : ${esc(t.derniere_connexion || "jamais")}</div></div>
    <div class="inbox-actions">
      <button class="ghost sm" data-eqrole="${t.role === "admin" ? "technicien" : "admin"}">${t.role === "admin" ? "Passer technicien" : "Passer admin"}</button>
      <button class="ghost sm" data-eqactif="${t.actif ? 0 : 1}">${t.actif ? "Désactiver" : "Réactiver"}</button>
      <button class="ghost sm" data-eqmdp="1">Nouveau mot de passe</button>
      ${t.double_auth ? '<button class="ghost sm" data-eq2fa="1" title="Téléphone perdu : le technicien devra la réactiver">Retirer la 2FA</button>' : ""}
    </div></div>`).join("");
  window.fsEquipe = d.techniciens || [];
}

$("#eqCreer").onclick = async () => {
  try {
    const d = await postJSON("/equipe/creer", { identifiant: $("#eqId").value, nom: $("#eqNom").value,
                                                role: $("#eqRole").value, mdp: $("#eqMdp").value });
    $("#eqOut").textContent = d.premier ? "Compte administrateur créé : tu es connecté avec. Crée maintenant les comptes des techniciens."
                                        : "Compte créé.";
    ["#eqId", "#eqNom", "#eqMdp"].forEach(sel => { $(sel).value = ""; });
    await initSession(); loadEquipe(); loadJournal();
  } catch (err) { $("#eqOut").textContent = err.message; }
};

$("#fsEquipeListe").addEventListener("click", async e => {
  const row = e.target.closest("[data-tid]");
  if (!row || e.target.tagName !== "BUTTON") return;
  const t = (window.fsEquipe || []).find(x => x.id === +row.dataset.tid);
  if (!t) return;
  const body = { id: t.id, nom: t.nom, role: t.role, actif: !!t.actif };
  if (e.target.dataset.eqrole) body.role = e.target.dataset.eqrole;
  if (e.target.dataset.eqactif) body.actif = e.target.dataset.eqactif === "1";
  if (e.target.dataset.eq2fa) {
    if (!confirm(`Retirer la double authentification de ${t.nom} ? (téléphone perdu) Il pourra se connecter avec son seul mot de passe puis la réactiver.`)) return;
    body.retirer_double_auth = true;
  }
  if (e.target.dataset.eqmdp) {
    const mdp = prompt(`Nouveau mot de passe pour ${t.nom} (10 caractères minimum) :`);
    if (!mdp) return;
    body.mdp = mdp;
  }
  try { await postJSON("/equipe/modifier", body); $("#eqOut").textContent = "Compte mis à jour."; loadEquipe(); loadJournal(); }
  catch (err) { $("#eqOut").textContent = err.message; }
});

async function loadJournal() {
  const q = $("#jnQ").value.trim();
  const d = await (await fetch("/equipe/journal?q=" + encodeURIComponent(q))).json();
  $("#jnListe").innerHTML = d.journal.length ? `<table class="fs-table"><thead><tr><th>Date</th><th>Qui</th><th>Action</th><th>Sur</th><th>Détail</th></tr></thead><tbody>`
    + d.journal.map(j => `<tr><td style="white-space:nowrap">${esc(j.date.slice(8, 10) + "/" + j.date.slice(5, 7) + " " + j.date.slice(11, 16))}</td>
      <td>${esc(j.technicien || "—")}</td><td>${esc(j.action)}</td><td>${esc(j.cible)}</td><td>${esc(j.detail)}</td></tr>`).join("")
    + "</tbody></table>" : "Aucune action enregistrée.";
}
$("#jnRefresh").onclick = loadJournal;
$("#jnQ").addEventListener("change", loadJournal);

initSession();

/* ===== Création manuelle d'un compte client ===== */
$("#nc_mdp_moi").addEventListener("change", e => $("#nc_mdp").classList.toggle("hidden", !e.target.checked));
$("#ncCreer").onclick = async () => {
  const body = {};
  ["societe", "email", "pays", "siret", "tva", "contact", "tel", "adresse", "code_postal", "ville", "niveau", "langue", "credits"]
    .forEach(k => { body[k] = $("#nc_" + k).value; });
  if ($("#nc_mdp_moi").checked) body.mdp = $("#nc_mdp").value;
  const out = $("#ncOut");
  try {
    const d = await postJSON("/clients/creer", body);
    out.innerHTML = `<span class="badge ok">compte créé</span> ${esc(d.mail || "")}`
      + (d.lien ? `<br>Lien à transmettre au client : <code>${esc(d.lien)}</code>` : "");
    ["societe", "email", "siret", "tva", "contact", "tel", "adresse", "code_postal", "ville", "credits", "mdp"]
      .forEach(k => { $("#nc_" + k).value = ""; });
    loadClients();
  } catch (err) { out.textContent = err.message; }
};


/* ===== Mise à jour du logiciel (administrateurs) ===== */
let MAJ = null;
async function loadMaj() {
  let d;
  try { const r = await fetch("/maj"); if (!r.ok) { $("#majCard").classList.add("hidden"); return; } d = await r.json(); } catch (e) { return; }
  MAJ = d;
  const e = d.etat || {};
  const nouvelle = e.derniere_version && versionPlusRecente(e.derniere_version, d.locale);
  $("#majBadge").innerHTML = nouvelle ? `<span class="badge warn">v${esc(e.derniere_version)} disponible</span>` : "";
  $("#majEtat").innerHTML = `Version installée : <b>v${esc(d.locale)}</b>`
    + (d.en_memoire !== d.locale ? ` <span class="badge warn">redémarrage nécessaire (v${esc(d.en_memoire)} en cours d'exécution)</span>` : "")
    + ` · mode ${d.git ? "Git" : "archive .zip"}`
    + (e.derniere_verification ? ` · dernière recherche ${esc(e.derniere_verification.slice(0, 16))}` : "")
    + (e.installee_le ? ` · mise à jour le ${esc(e.installee_le.slice(0, 16))} (depuis v${esc(e.precedente || "?")})` : "")
    + ((e.journal || []).length ? `<br>Dernier événement : ${esc(e.journal[e.journal.length - 1].date.slice(0, 16))} — ${esc(e.journal[e.journal.length - 1].texte)}` : "");
  $("#majInstaller").classList.toggle("hidden", !nouvelle);
  $("#majInstaller").textContent = nouvelle ? `Installer la version ${e.derniere_version}` : "Installer";
  $("#majRevenir").classList.toggle("hidden", !(e.sauvegarde || e.commit_precedent));
  $("#majNotesBloc").classList.toggle("hidden", !(nouvelle && e.notes));
  $("#majNotes").textContent = e.notes || "";
  $("#majDepot").value = d.reglages.depot; $("#majAuto").checked = !!d.reglages.auto;
  $("#majJeton").value = ""; $("#majJeton").placeholder = d.reglages.jeton_set ? "enregistré (vide = inchangé)" : "";
}
function versionPlusRecente(a, b) {
  const t = v => String(v).replace(/^v/, "").split(".").map(Number);
  const x = t(a), y = t(b);
  for (let i = 0; i < 3; i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); }
  return false;
}
function majMotDePasse() {
  if (!MOI) return "";                       // outil sans comptes : pas de mot de passe à confirmer
  return prompt("Pour installer, confirme ton mot de passe :") || null;
}
function majResultat(r) {
  $("#majOut").innerHTML = `<span class="badge ok">v${esc(r.version)} installée</span> ${esc((r.journal || []).join(" "))}\n${esc(r.redemarrage || "")}`;
  loadMaj();
}
$("#majVerifier").onclick = async () => {
  $("#majOut").innerHTML = '<span class="spin"></span> Recherche…';
  try {
    const v = await postJSON("/maj/verifier", {});
    $("#majOut").textContent = v.nouvelle ? `Version ${v.disponible} disponible (installée : ${v.locale}).` : `Le logiciel est à jour (v${v.locale}).`;
  } catch (err) { $("#majOut").textContent = err.message; }
  loadMaj();
};
$("#majInstaller").onclick = async () => {
  const mdp = majMotDePasse();
  if (mdp === null) return;
  if (!confirm("Installer la nouvelle version ? Le code actuel est sauvegardé pour pouvoir revenir en arrière.")) return;
  $("#majOut").innerHTML = '<span class="spin"></span> Téléchargement, vérification et installation… (jusqu\'à quelques minutes)';
  try { majResultat(await postJSON("/maj/installer", { mdp })); } catch (err) { $("#majOut").textContent = err.message; loadMaj(); }
};
$("#majZipBtn").onclick = async () => {
  const f = $("#majZip").files[0];
  if (!f) { $("#majOut").textContent = "Choisis d'abord le fichier .zip."; return; }
  const mdp = majMotDePasse();
  if (mdp === null) return;
  const fd = new FormData(); fd.append("zip", f); fd.append("mdp", mdp);
  $("#majOut").innerHTML = '<span class="spin"></span> Vérification et installation…';
  try {
    const r = await fetch("/maj/zip", { method: "POST", body: fd });
    const d = await r.json();
    if (!r.ok || d.error) throw new Error(d.error || "Installation impossible.");
    majResultat(d);
  } catch (err) { $("#majOut").textContent = err.message; loadMaj(); }
};
$("#majRevenir").onclick = async () => {
  const mdp = majMotDePasse();
  if (mdp === null) return;
  if (!confirm("Revenir à la version d'avant la dernière mise à jour ?")) return;
  try { majResultat(await postJSON("/maj/revenir", { mdp })); } catch (err) { $("#majOut").textContent = err.message; loadMaj(); }
};
$("#majSauver").onclick = async () => {
  try {
    await postJSON("/maj/reglages", { depot: $("#majDepot").value, jeton: $("#majJeton").value, auto: $("#majAuto").checked });
    $("#majOut").textContent = "Réglages de mise à jour enregistrés."; loadMaj();
  } catch (err) { $("#majOut").textContent = err.message; }
};

/* ===== Fenêtres (modales) : croix de fermeture, touche Échap, clic à côté ===== */
document.querySelectorAll(".modal").forEach(m => {
  const box = m.querySelector(".modal-box");
  if (box && !box.querySelector(".modal-x")) {
    const x = document.createElement("button");
    x.type = "button"; x.className = "modal-x"; x.title = "Fermer (Échap)"; x.setAttribute("aria-label", "Fermer");
    x.textContent = "×";
    x.onclick = () => m.classList.add("hidden");
    box.prepend(x);
  }
  m.addEventListener("mousedown", e => { if (e.target === m) m.classList.add("hidden"); });
});
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  document.querySelectorAll(".modal:not(.hidden)").forEach(m => m.classList.add("hidden"));
});

/* ===== Passerelle PC atelier — côté serveur : clés des postes ===== */
async function loadPasserelle() {
  const box = $("#pcListe");
  if (!box) return;
  let d;
  try { const r = await fetch("/fs/passerelle"); if (!r.ok) { $("#pcCard").classList.add("hidden"); return; } d = await r.json(); } catch (e) { return; }
  box.innerHTML = d.cles.length ? d.cles.map(c => `<div class="job-row" data-pcid="${c.id}">
      <div class="job-main"><div class="job-top"><b>${esc(c.nom)}</b> <span class="muted small mono">${esc(c.prefixe)}…</span></div>
        <div class="job-sub muted small">créée le ${esc(c.cree_le.slice(0, 16))} · ${c.derniere_utilisation
          ? "dernière connexion " + esc(c.derniere_utilisation.slice(0, 16)) + (c.derniere_ip ? " (" + esc(c.derniere_ip) + ")" : "")
          : "jamais connecté"}</div></div>
      ${c.connecte ? '<span class="badge ok">en ligne</span>' : '<span class="badge">hors ligne</span>'}
      <div class="inbox-actions"><button class="ghost sm" data-pcrevoquer="1">Révoquer</button></div></div>`).join("")
    : '<div class="empty">Aucun poste connecté.</div>';
  const b = d.base || {};
  $("#pcBase").textContent = b.date ? `Liste des solutions reçue du poste « ${b.poste} » le ${b.date.slice(0, 16)} : ${b.fiches} fiches (sans les fichiers).`
    : "Liste des solutions : pas encore reçue du PC.";
}
if ($("#pcCreer")) {
  $("#pcCreer").onclick = async () => {
    try {
      const d = await postJSON("/fs/passerelle/creer", { nom: $("#pcNom").value });
      $("#pcOut").innerHTML = `<span class="badge ok">clé créée</span> Copie-la maintenant, elle ne sera plus affichée.<br>
        Adresse : <code>${esc(d.url)}</code><br>Clé : <code style="user-select:all">${esc(d.cle)}</code>`;
      $("#pcNom").value = ""; loadPasserelle();
    } catch (err) { $("#pcOut").textContent = err.message; }
  };
  $("#pcListe").addEventListener("click", async e => {
    const row = e.target.closest("[data-pcid]");
    if (!row || !e.target.dataset.pcrevoquer) return;
    if (!confirm("Révoquer cette clé ? Le PC concerné ne pourra plus livrer.")) return;
    await postJSON("/fs/passerelle/revoquer", { id: +row.dataset.pcid }); loadPasserelle();
  });
}

/* ===== Tarifs des prestations (administrateurs) ===== */
const TARIFS_SECTIONS = { prestations: "Prestations", services: "Services (tous véhicules)", packs: "Packs",
  garanties: "Garanties", retours: "Retour du boîtier (en €)", packs_credits: "Packs de crédits (prix en € HT, crédits offerts)" };
const TARIFS_CHAMPS = { prix: "prix", prix_siege: "ouverture au siège", prix_eur: "€ HT", bonus: "crédits offerts" };
let TARIFS_AJOUT = { cibles: [], types: [], nom_max: 60, desc_max: 120 };

function afficherTarifs(lignes, ajout) {
  if (ajout) { TARIFS_AJOUT = ajout; majFormulaireAjout(); }
  let html = "", section = null, cat = null;
  for (const l of lignes) {
    if (l.section !== section) {
      if (section) html += "</tbody></table>";
      section = l.section; cat = null;
      html += `<h4 class="tarifs-titre">${esc(TARIFS_SECTIONS[section] || section)}</h4><table class="tarifs"><tbody>`;
    }
    if (l.categorie && l.categorie !== cat) { cat = l.categorie; html += `<tr><td colspan="3" class="muted small tarifs-cat">${esc(cat)}</td></tr>`; }
    const champs = Object.entries(l.champs).map(([c, v]) => `<label class="tarifs-champ">${esc(TARIFS_CHAMPS[c] || c)}
      <input type="number" min="0" step="${c === "prix_eur" ? "0.01" : "1"}" data-champ="${c}" value="${v.valeur ?? ""}"
        data-origine="${v.origine ?? ""}" ${l.perso && c === "prix_siege" ? 'placeholder="—"' : ""}
        class="${v.valeur !== v.origine ? "modifie" : ""}"
        title="${l.perso ? (c === "prix_siege" ? "Vide : ouverture au siège non proposée" : "") : "origine : " + esc(v.origine)}"></label>`).join("");
    // nom et description modifiables (prestations, services, packs, garanties, retours) ; les packs de crédits n'ont pas de nom
    const textes = l.textes || [];
    const nomModifie = !l.perso && l.nom !== l.nom_origine, descModifiee = !l.perso && "desc" in l && l.desc !== l.desc_origine;
    const nom = textes.includes("nom")
      ? `<input type="text" class="tarifs-nom ${nomModifie ? "modifie" : ""}" value="${esc(l.nom)}" maxlength="${TARIFS_AJOUT.nom_max}"
           aria-label="Nom" title="${l.perso ? "Nom affiché au client" : "nom d'origine : " + esc(l.nom_origine)}">`
      : esc(l.nom);
    const desc = textes.includes("desc")
      ? `<input type="text" class="tarifs-desc ${descModifiee ? "modifie" : ""}" value="${esc(l.desc)}" maxlength="${TARIFS_AJOUT.desc_max}"
           aria-label="Description" placeholder="description (une ligne, sous le nom)" title="${l.perso ? "Description affichée sous le nom" : "description d'origine : " + esc(l.desc_origine)}">`
      : "";
    const coche = l.masquable ? `<input type="checkbox" class="tarifs-actif" ${l.masque ? "" : "checked"} title="Décoche pour retirer de l'offre">` : "";
    const etat = [l.perso ? "ajoutée par l'atelier" + (l.type ? ` · livraison en un clic : ${esc(l.type)}` : "") : "",
      !l.perso && Object.values(l.champs).some(v => v.valeur !== v.origine) ? "prix modifié" : "",
      nomModifie || descModifiee ? "renommée" : "", l.masque ? "retirée de l'offre" : ""].filter(Boolean).join(" · ");
    html += `<tr data-section="${l.section}" data-cle="${esc(l.cle)}"${l.perso ? ` data-perso="1" data-code="${esc(l.code)}" data-cible="${esc(l.cible)}" data-type="${esc(l.type)}"` : ""}>
      <td><div class="tarifs-libelle">${coche}<div class="tarifs-textes">${nom}${desc}</div></div></td>
      <td class="tarifs-champs">${champs}</td>
      <td class="muted small">${etat}${l.perso ? ` <button type="button" class="ghost sm tarifs-suppr" title="Supprime cette prestation de l'offre">Supprimer</button>` : ""}</td></tr>`;
  }
  $("#tarifsListe").innerHTML = html + (section ? "</tbody></table>" : "");
}

function majFormulaireAjout() {
  if (!$("#taCible")) return;
  const cible = $("#taCible").value, type = $("#taType").value;
  $("#taCible").innerHTML = TARIFS_AJOUT.cibles.map(c => `<option value="${esc(c.code)}">${esc(c.nom)}</option>`).join("");
  $("#taType").innerHTML = '<option value="">non — traitée à la main</option>'
    + TARIFS_AJOUT.types.map(t => `<option value="${esc(t)}">${esc(t)}</option>`).join("");
  if (cible) $("#taCible").value = cible;
  if (type) $("#taType").value = type;
  $("#taNom").maxLength = TARIFS_AJOUT.nom_max; $("#taDesc").maxLength = TARIFS_AJOUT.desc_max;
}

async function loadTarifs() {
  if (!$("#tarifsListe")) return;
  try {
    const r = await fetch("/fs/tarifs");
    if (!r.ok) { $("#tarifsCard").classList.add("hidden"); return; }
    const d = await r.json();
    afficherTarifs(d.lignes, d.ajout);
  } catch (e) { /* hors ligne */ }
}

// Ce qui est à l'écran : prix, noms, descriptions, retraits et prestations ajoutées.
// origine = true : prix d'origine et tout dans l'offre ; les noms et les prestations ajoutées sont gardés.
function tarifsSaisis(origine) {
  const tarifs = { masques: [], ajouts: [] };
  document.querySelectorAll("#tarifsListe tr[data-cle]").forEach(tr => {
    const sec = tr.dataset.section, cle = tr.dataset.cle;
    const nom = tr.querySelector(".tarifs-nom"), desc = tr.querySelector(".tarifs-desc");
    if (tr.dataset.perso) {
      const a = { code: tr.dataset.code, categorie: tr.dataset.cible, type: tr.dataset.type || "", nom: nom.value, desc: desc ? desc.value : "" };
      tr.querySelectorAll("input[data-champ]").forEach(i => { a[i.dataset.champ] = i.value; });
      tarifs.ajouts.push(a);
    } else {
      const e = {};
      tr.querySelectorAll("input[data-champ]").forEach(i => {
        const v = origine ? i.dataset.origine : i.value;
        if (v !== "" && v != null) e[i.dataset.champ] = v;
      });
      if (nom) e.nom = nom.value;
      if (desc) e.desc = desc.value;
      if (Object.keys(e).length) (tarifs[sec] = tarifs[sec] || {})[cle] = e;
    }
    const a = tr.querySelector(".tarifs-actif");
    if (!origine && a && !a.checked) tarifs.masques.push(cle);
  });
  return tarifs;
}

async function enregistrerTarifs(tarifs, message) {
  try {
    const d = await postJSON("/fs/tarifs", { tarifs });
    afficherTarifs(d.lignes, d.ajout);
    $("#tarifsOut").innerHTML = `<span class="badge ok">enregistré</span> ${esc(message || "Appliqué aux nouvelles demandes.")}`;
    return true;
  } catch (err) { $("#tarifsOut").textContent = err.message; return false; }
}

if ($("#tarifsCard")) {
  $("#tarifsCard").addEventListener("toggle", e => { if (e.target === $("#tarifsCard") && $("#tarifsCard").open) loadTarifs(); });
  $("#tarifsSauver").onclick = () => enregistrerTarifs(tarifsSaisis(false));
  $("#tarifsOrigine").onclick = () => {
    if (confirm("Remettre tous les prix d'origine et toutes les prestations dans l'offre ?\nLes noms modifiés et les prestations ajoutées sont conservés."))
      enregistrerTarifs(tarifsSaisis(true), "Prix d'origine rétablis.");
  };
  $("#taAjouter").onclick = async () => {
    const nom = $("#taNom").value.trim();
    if (nom.length < 2) { $("#tarifsOut").textContent = "Donne un nom à la prestation."; $("#taNom").focus(); return; }
    if ($("#taPrix").value === "") { $("#tarifsOut").textContent = "Indique le prix en crédits."; $("#taPrix").focus(); return; }
    const tarifs = tarifsSaisis(false);
    tarifs.ajouts.push({ categorie: $("#taCible").value, nom, desc: $("#taDesc").value, prix: $("#taPrix").value,
      prix_siege: $("#taSiege").value, type: $("#taType").value });
    if (await enregistrerTarifs(tarifs, `« ${nom} » ajoutée : elle est proposée dès maintenant aux clients.`))
      for (const id of ["taNom", "taDesc", "taPrix", "taSiege", "taType"]) $("#" + id).value = "";
  };
  $("#tarifsListe").addEventListener("click", e => {
    if (!e.target.classList.contains("tarifs-suppr")) return;
    const tr = e.target.closest("tr"), nom = tr.querySelector(".tarifs-nom").value;
    if (!confirm(`Supprimer la prestation « ${nom} » ?\nLes demandes déjà passées la gardent sur leur récapitulatif.`)) return;
    tr.remove();
    enregistrerTarifs(tarifsSaisis(false), `« ${nom} » supprimée.`);
  });
}

/* ===== Damos : projets WinOLS (.ols) et recherche de leurs cartes dans le fichier à modifier ===== */
const DM = { liste: [], id: "", cible: null, lignes: [], carte: null, vue: "fichier", charge: false, base: 0, taille: 0, winols: false, vocabulaire: [], approches: new Map(), recherche: [], modifs: null, prepare: null, sel: null, confirmees: new Set(), autre: null, appris: null, apprisCartes: null, apprisFiches: 0, apprisTrouvees: null, apprisStop: false, controle: null, recal: null, jeton: 0, livre: null, projets: [], projetOuvert: false, projetMessage: "", histo: [], refaire: [], graphe: false, selAxe: null, travaux: [] };
const DM_C = { i: 0, nom: 1, desc: 2, type: 3, cols: 4, rows: 5, unite: 6, dossiers: 7, adrDamos: 8, adr: 9, statut: 10, confiance: 11, modifiee: 12, axes: 13, octets: 14, retouches: 15, manuel: 16 };
const DM_STATUTS = { identique: ["ok", "identique"], modifiee: ["warn", "valeurs différentes"], deduite: ["", "position déduite"], introuvable: ["danger", "introuvable"] };
const DM_MAX_LIGNES = 300;
const dmHex = v => v == null ? "—" : "0x" + v.toString(16).toUpperCase();
// Dans la liste : position dans le fichier (0x7362F0) ou, si la case est cochée, l'adresse telle que WinOLS l'affiche (F362F0)
// Ce qu'on ajoute à une position pour avoir une adresse du calculateur : côté Damos, ou côté fichier à modifier
const dmBase = cible => cible ? (DM.cible && DM.cible.base != null ? DM.cible.base : DM.base) : DM.base;
// Dans la liste. Damos A2L : toujours l'adresse du calculateur, celle que l'A2L donne. Projet WinOLS : la position dans
// le fichier (0x7362F0) ou, si la case est cochée, l'adresse telle que WinOLS l'affiche (F362F0).
const dmAdr = (v, cible) => v == null ? "—" : DM.source === "a2l" ? dmHex(v + dmBase(cible))
  : DM.winols && dmBase(cible) ? (v + dmBase(cible)).toString(16).toUpperCase() : dmHex(v);
// Sur la fiche : l'adresse principale, et l'autre écriture entre parenthèses quand elle diffère
const dmPrincipale = (v, cible) => v == null ? "—" : dmHex(DM.source === "a2l" ? v + dmBase(cible) : v);
const dmWinols = (v, cible) => v == null || !dmBase(cible) ? ""
  : DM.source === "a2l" ? ""
  : ` <span class="muted small" title="Adresse affichée par WinOLS">(WinOLS ${(v + dmBase(cible)).toString(16).toUpperCase()})</span>`;
const dmNorm = t => t.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

/* Distance d'édition, abandonnée dès qu'elle dépasse maxi. */
function dmDistance(a, b, maxi) {
  if (Math.abs(a.length - b.length) > maxi) return maxi + 1;
  let avant = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const ligne = [i];
    let mini = i;
    for (let j = 1; j <= b.length; j++) {
      ligne[j] = Math.min(avant[j] + 1, ligne[j - 1] + 1, avant[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (ligne[j] < mini) mini = ligne[j];
    }
    if (mini > maxi) return maxi + 1;
    avant = ligne;
  }
  return avant[b.length];
}

/* Mots du Damos qui ressemblent au mot tapé à une faute près (deux pour un mot long) : « stoichiometric » trouve
   « Stoichometric ». Le mot tapé peut être incomplet : on le compare au début des mots du Damos. */
function dmApproches(mot) {
  if (mot.length < 6 || !/^[a-z]+$/.test(mot)) return [];
  if (DM.approches.has(mot)) return DM.approches.get(mot);
  const maxi = mot.length >= 10 ? 2 : 1, out = [];
  for (const t of DM.vocabulaire) {
    if (t.length < mot.length - maxi || t.includes(mot)) continue;
    let ok = false;
    for (let n = mot.length - maxi; n <= mot.length + maxi && !ok; n++)
      if (n <= t.length && t[0] === mot[0] && dmDistance(mot, t.slice(0, n), maxi) <= maxi) ok = true;
    if (ok) out.push(t);
    if (out.length >= 40) break;
  }
  DM.approches.set(mot, out);
  return out;
}

/* Un mot tapé qui est une adresse, entière ou seulement son début (F362F0, f362, 0x7362F0, 730222h).
   Renvoie { debut, positions } : debut = les chiffres tapés (une adresse qui commence ainsi convient), positions = ce
   que l'adresse entière peut désigner dans le binaire (pour trouver la carte qui la contient). */
function dmAdresses(mot) {
  const m = /^(0x)?([0-9a-f]+)h?$/.exec(mot);
  if (!m) return null;
  const chiffres = m[2].replace(/^0+/, "");
  // Sans « 0x » : dès 2 caractères s'il y a un chiffre (736, f3) ; 4 pour des lettres seules, qui sont d'abord un mot (add, fac)
  if (!chiffres || chiffres.length > 8 || (!m[1] && chiffres.length < (/[0-9]/.test(chiffres) ? 2 : 4))) return null;
  const v = parseInt(chiffres, 16), positions = new Set();
  if (m[1] || chiffres.length >= 5) {
    positions.add(v);
    for (const base of new Set([dmBase(false), dmBase(true)])) if (base && v >= base) positions.add(v - base);
    if (DM.taille && v >= DM.taille && !(DM.taille & (DM.taille - 1))) positions.add(v % DM.taille);   // base inconnue : modulo la taille
  }
  return { debut: chiffres, positions: [...positions] };
}

/* Les écritures possibles d'une adresse : position dans le binaire et adresse WinOLS. */
function dmEcritures(v, cible) {
  if (v == null) return [];
  const base = dmBase(cible);
  return base ? [v.toString(16), (v + base).toString(16)] : [v.toString(16)];
}

/* L'adresse tapée désigne-t-elle l'élément de n octets placé en v ? (son début, ou une adresse entière qui tombe dedans) */
function dmDesigne(adr, v, n, cible) {
  return v != null && (adr.positions.some(p => p >= v && p < v + n) || dmEcritures(v, cible).some(t => t.startsWith(adr.debut)));
}
const dmDims = l => l[DM_C.type] === "carte" ? `carte ${l[DM_C.cols]}×${l[DM_C.rows]}` : l[DM_C.type] === "courbe" ? `courbe ${l[DM_C.cols]}` : "valeur";

async function dmJSON(url, options) {
  const r = await fetch(url, options);
  const d = await r.json().catch(() => ({}));
  if (!r.ok || d.error) throw new Error(d.error || "Erreur " + r.status);
  return d;
}

async function loadDamos(garder) {
  if (!$("#dm_sel")) return;
  let d;
  try { d = await dmJSON("/damos"); } catch (e) { $("#dm_out").textContent = e.message; return; }
  DM.liste = d.damos;
  $("#dm_reglage").classList.toggle("hidden", !d.en_ligne);
  $("#dm_enligne").checked = d.autorise;
  DM.tradReglage = d.traduction || { autorisee: false, cle: false };
  $("#dm_interdit").classList.toggle("hidden", d.autorise);
  $("#dm_corps").classList.toggle("hidden", !d.autorise);
  if (!d.autorise) return;
  const avant = garder || DM.id;
  $("#dm_sel").innerHTML = DM.liste.length
    ? DM.liste.map(m => `<option value="${m.id}">${esc(m.titre)}</option>`).join("")
    : '<option value="">— aucun Damos importé —</option>';
  if (DM.liste.some(m => m.id === avant)) $("#dm_sel").value = avant;
  dmProjetsCharger();
  if ($("#dm_sel").value !== DM.id || !DM.charge) await dmChoisir();
}

async function dmChoisir() {
  DM.id = $("#dm_sel").value; DM.cible = null; DM.carte = null; DM.charge = true; DM.histo = []; DM.refaire = []; DM.modifs = null; DM.prepare = null; DM.sel = null;
  DM.trad = null; DM.tradStop = true; DM.tradEnCours = false; $("#dm_trad").classList.add("hidden"); $("#dm_trad_out").textContent = "";
  DM.favoris = null; $("#dm_fav_wrap").classList.add("hidden"); $("#dm_favoris").value = ""; $("#dm_fav_demande").innerHTML = "";
  DM.confirmees = new Set(); DM.autre = null; DM.report = null; DM.appris = null; DM.apprisTrouvees = null; DM.controle = null; DM.projetOuvert = false; dmControleAfficher(); dmBandeau(); dmComparaison(); dmProjetLigne();
  $("#dm_appris_out").textContent = ""; $("#dm_appris_lancer").classList.add("hidden");
  $("#dm_detail").innerHTML = ""; $("#dm_bilan").innerHTML = ""; $("#dm_out").textContent = "";
  $("#dm_seul").classList.add("hidden");
  const m = DM.liste.find(x => x.id === DM.id);
  $("#dm_suppr").disabled = !m; $("#dm_analyser").disabled = !m;
  if (!m) { DM.lignes = []; $("#dm_meta").textContent = ""; $("#dm_filtres").classList.add("hidden"); $("#dm_export").classList.add("hidden"); $("#dm_liste").innerHTML = ""; $("#dm_count").textContent = ""; return; }
  dmMeta(m, m.cartes);
  $("#dm_liste").innerHTML = '<div class="muted small">Lecture du Damos…</div>';
  const jeton = ++DM.jeton;
  try {
    const d = await dmJSON(`/damos/${DM.id}/cartes`);
    if (jeton !== DM.jeton) return;                      // un autre Damos a été choisi, ou une analyse lancée, entre-temps
    dmAfficher(d);
    dmApprisCharger(); dmTravauxCharger(); dmFavorisCharger(); dmTradCharger();
  } catch (e) { $("#dm_liste").innerHTML = ""; $("#dm_out").textContent = e.message; }
}

/* ----- Traduction des descriptions par le service d'IA (sur autorisation d'un administrateur, désactivée de base) ----- */
function dmIndexer() {
  const t = DM.trad && DM.trad.par;
  DM.recherche = DM.lignes.map(l => dmNorm(l[DM_C.nom] + " " + l[DM_C.desc] + (t && t.has(l[DM_C.i]) ? " " + t.get(l[DM_C.i]) : "")));   // on cherche dans les deux langues
  const mots = new Set();
  for (const x of DM.recherche) for (const y of x.split(/[^a-z]+/)) if (y.length >= 5) mots.add(y);
  DM.vocabulaire = [...mots]; DM.approches = new Map();
}

const dmTraduite = i => (DM.trad && DM.trad.voir && DM.trad.par.get(i)) || "";

function dmDescCellule(l) {
  const fr = dmTraduite(l[DM_C.i]);
  return fr ? `<td title="Description d'origine : ${esc(l[DM_C.desc])}">${esc(fr)}` : `<td>${esc(l[DM_C.desc])}`;
}

function dmDescDetail(c) {
  const fr = dmTraduite(DM.carte);
  return fr ? `${esc(fr)} <span class="muted small" title="Description d'origine, telle que le Damos l'écrit">· ${esc(c.desc)}</span>` : esc(c.desc);
}

function dmTradBarre() {
  const T = DM.trad, R = T || DM.tradReglage || {};
  $("#dm_trad").classList.toggle("hidden", !DM.id || !DM.lignes.length);
  $("#dm_trad_ok").checked = !!R.autorisee;
  $("#dm_trad_note").classList.toggle("hidden", !!R.autorisee);
  const pret = !!(T && T.autorisee && T.cle && T.restantes > 0 && !DM.tradEnCours);
  $("#dm_trad_voir_wrap").classList.toggle("hidden", !(T && T.par.size));
  $("#dm_trad_voir").checked = !!(T && T.voir);
  $("#dm_trad_vues").classList.toggle("hidden", !pret);
  $("#dm_trad_tout").classList.toggle("hidden", !pret);
  $("#dm_trad_stop").classList.toggle("hidden", !DM.tradEnCours);
  if (pret) $("#dm_trad_tout").textContent = `Traduire tout le Damos (${T.restantes} description${T.restantes > 1 ? "s" : ""}, ${T.caracteres < 1000 ? T.caracteres : Math.round(T.caracteres / 1000) + " 000"} caractères)`;
  if (DM.tradEnCours) return;
  const out = $("#dm_trad_out");
  if (T && T.autorisee && !T.cle) out.textContent = "Aucune clé d'IA : renseigne-la dans les réglages de l'outil (⚙).";
  else if (T && T.autorisee && !T.restantes && T.par.size) out.textContent = "Toutes les descriptions de ce Damos sont traduites.";
  else if (/^(Aucune clé|Toutes les)/.test(out.textContent)) out.textContent = "";
}

async function dmTradCharger() {
  const id = DM.id;
  try {
    const d = await dmJSON(`/damos/${id}/traductions`);
    if (id !== DM.id) return;
    let voir = true;
    try { voir = localStorage.getItem("dm_trad_voir") !== "0"; } catch (e) { /* stockage indisponible */ }
    DM.trad = { autorisee: d.autorisee, cle: d.cle, lot: d.lot, restantes: d.restantes, caracteres: d.caracteres, voir, par: new Map(Object.entries(d.traductions).map(([i, t]) => [+i, t])) };
    if (DM.trad.par.size) { dmIndexer(); dmFiltrer(); if (DM.detail && DM.carte != null) dmDetail(); }
    dmTradBarre();
  } catch (e) { /* la liste marche sans traduction */ }
}

// Envoie, par petits lots, les descriptions de ces cartes qui n'ont pas encore de traduction. S'arrête à la première erreur.
async function dmTraduire(indices) {
  const T = DM.trad, id = DM.id;
  if (!T || DM.tradEnCours) return;
  const avec = new Set(DM.lignes.filter(l => /\p{L}{3,}/u.test(l[DM_C.desc])).map(l => l[DM_C.i]));
  const file = indices.filter(i => avec.has(i) && !T.par.has(i)), total = file.length, out = $("#dm_trad_out");
  if (!total) { out.textContent = "Rien à traduire ici : ces descriptions le sont déjà, ou sont vides."; return; }
  if (total > 300 && !confirm(`Envoyer au service d'IA (Anthropic) les descriptions de ${total} cartes ? Seul leur texte part ; la traduction est facturée sur la clé d'IA de l'outil. Tu peux arrêter en cours de route : ce qui est traduit est gardé.`)) return;
  DM.tradEnCours = true; DM.tradStop = false; dmTradBarre();
  let nouvelles = 0, message = "";
  try {
    while (file.length && !DM.tradStop && id === DM.id) {
      const lot = [];
      while (file.length && lot.length < T.lot) { const i = file.shift(); if (!T.par.has(i)) lot.push(i); }   // une même description sert souvent à plusieurs cartes
      if (!lot.length) break;
      out.textContent = `Traduction… ${total - file.length - lot.length} / ${total} cartes`;
      const r = await dmJSON(`/damos/${id}/traduire`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cartes: lot }) });
      if (id !== DM.id) return;
      for (const [i, t] of Object.entries(r.traductions)) T.par.set(+i, t);
      T.restantes = r.restantes; T.caracteres = r.caracteres; nouvelles += r.nouvelles;
      file.unshift(...r.reportees);                        // trop de texte d'un coup : le reste du lot repasse
      dmIndexer(); dmFiltrer();
    }
    message = `${nouvelles} description${nouvelles > 1 ? "s" : ""} traduite${nouvelles > 1 ? "s" : ""}` + (DM.tradStop && file.length ? " — arrêté à ta demande." : ".");
  } catch (e) { message = e.message + (nouvelles ? ` — ${nouvelles} traduction${nouvelles > 1 ? "s" : ""} gardée${nouvelles > 1 ? "s" : ""}.` : ""); }
  if (id !== DM.id) return;
  DM.tradEnCours = false; out.textContent = message; dmTradBarre();
  if (DM.detail && DM.carte != null && nouvelles) dmDetail();
}

/* ----- Favoris par prestation : les cartes qu'on retouche d'habitude pour une prestation ----- */
const DM_FAV_LOT = 200;                                  // au-delà, on ne propose plus de ranger d'un coup les cartes affichées

function dmFavorisPoser(d) {
  const par = {}, carte = new Map();
  for (const p of d.prestations) {
    par[p] = new Set(d.favoris[p] || []);
    for (const i of par[p]) { if (!carte.has(i)) carte.set(i, []); carte.get(i).push(p); }
  }
  DM.favoris = { prestations: d.prestations, par, carte };
  const sel = $("#dm_favoris"), choix = sel.value;
  sel.innerHTML = '<option value="">Toutes les cartes</option>' + d.prestations.map(p => `<option value="${esc(p)}">★ ${esc(p)} (${par[p].size})</option>`).join("");
  sel.value = d.prestations.includes(choix) ? choix : "";
  $("#dm_fav_wrap").classList.toggle("hidden", !d.prestations.length);
  dmFavorisDemande();
}

async function dmFavorisCharger() {
  const id = DM.id;
  try {
    const d = await dmJSON(`/damos/${id}/favoris`);
    if (id !== DM.id) return;
    dmFavorisPoser(d); dmFiltrer();
    if (DM.detail && DM.carte != null && $("#dm_favs")) $("#dm_favs").innerHTML = dmFavorisPuces();
  } catch (e) { /* la liste marche sans favoris */ }
}

// Les prestations de la demande d'où vient le fichier, quand le catalogue les relie à un type de solution
function dmFavorisDeLaDemande() {
  const t = DM.cible && DM.cible.demande && DM.cible.demande.types;
  return DM.favoris && Array.isArray(t) ? t.filter(p => DM.favoris.prestations.includes(p)) : [];
}

function dmFavorisDemande() {
  const avec = dmFavorisDeLaDemande().filter(p => DM.favoris.par[p].size);
  $("#dm_fav_demande").innerHTML = avec.length ? "Pour cette demande : " + avec.map(p => `<button type="button" class="ghost sm" data-fav="${esc(p)}" title="N'afficher que tes favoris « ${esc(p)} »">★ ${esc(p)} (${DM.favoris.par[p].size})</button>`).join(" ") : "";
}

function dmFavorisPuces() {
  if (!DM.favoris || !DM.favoris.prestations.length || DM.carte == null) return "";
  const la = DM.favoris.carte.get(DM.carte) || [];
  return '<span class="muted small">Favori pour</span> ' + DM.favoris.prestations.map(p => `<button type="button" class="dm-fav${la.includes(p) ? " on" : ""}" data-p="${esc(p)}" aria-pressed="${la.includes(p)}"
    title="${la.includes(p) ? "Retirer des" : "Mettre dans les"} favoris « ${esc(p)} » (pour tous les Damos qui nomment cette carte pareil)">${la.includes(p) ? "★" : "☆"} ${esc(p)}</button>`).join(" ");
}

async function dmFavori(prestation, cartes, garder) {
  const id = DM.id;
  try {
    const d = await dmJSON(`/damos/${id}/favoris`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prestation, cartes, garder }) });
    if (id !== DM.id) return;
    dmFavorisPoser(d); dmFiltrer();
    if ($("#dm_favs")) $("#dm_favs").innerHTML = dmFavorisPuces();
  } catch (e) { $("#dm_out").textContent = e.message; }
}

/* ----- Ce que la base de solutions apprend à ce Damos (PC de l'atelier uniquement) ----- */
const dmPct = v => (v > 0 ? "+" : "") + (+v.toFixed(Math.abs(v) < 10 ? 1 : 0)) + " %";
const dmSigne = v => v == null ? "—" : (v > 0 ? "+" : "") + (+v.toFixed(4));

async function dmApprisCharger() {
  const id = DM.id;
  DM.appris = null; DM.apprisTrouvees = null; dmApprisAfficher();
  try {
    const d = await dmJSON(`/damos/${id}/appris`);
    if (id === DM.id) { DM.appris = d; dmApprisAfficher(); }
  } catch (e) { /* en ligne ou Damos illisible : le bloc reste caché */ }
}

/* La prestation choisie dans le filtre : ses cartes (i → ce que les fiches en disent) et son nombre de fiches. */
function dmApprisChoix() {
  const t = DM.appris && DM.appris.types.find(x => x.type === $("#dm_appris_type").value);
  DM.apprisCartes = t ? new Map(t.cartes.map(c => [c.i, c])) : null;
  DM.apprisFiches = t ? t.fiches.length : 0;
}

function dmApprisTexte(c) {
  const ecart = c.ecart_min === c.ecart_max ? dmSigne(c.ecart_min) : `${dmSigne(c.ecart_min)} à ${dmSigne(c.ecart_max)}`;
  return c.pct_med == null ? ecart : (dmPct(c.pct_min) === dmPct(c.pct_max) ? dmPct(c.pct_med) : `${dmPct(c.pct_min)} à ${dmPct(c.pct_max)}, médiane ${dmPct(c.pct_med)}`);
}

function dmApprisAfficher() {
  const d = DM.appris, ok = !!(d && d.disponible && DM.id);
  $("#dm_appris_bloc").classList.toggle("hidden", !ok);
  const types = ok ? d.types : [], sel = $("#dm_appris_type"), avant = sel.value;
  $("#dm_appris_wrap").classList.toggle("hidden", !types.length);
  sel.innerHTML = '<option value="">—</option>' + types.map(t => `<option value="${esc(t.type)}">${esc(t.type)} (${t.fiches.length} fiche${t.fiches.length > 1 ? "s" : ""})</option>`).join("");
  sel.value = types.some(t => t.type === avant) ? avant : "";
  dmApprisChoix();
  if (!ok) return;
  const n = types.reduce((a, t) => a + t.fiches.length, 0);
  $("#dm_appris_resume").textContent = n ? `— ${n} fiche${n > 1 ? "s" : ""} apprise${n > 1 ? "s" : ""}` : "";
  $("#dm_appris_bilan").innerHTML = types.map(t => {
    const toutes = t.cartes.filter(c => c.fiches === t.fiches.length).length;
    return `<div class="dm-appris-type"><b>${esc(t.type)}</b> — ${t.fiches.length} fiche${t.fiches.length > 1 ? "s" : ""} · ${t.cartes.length} carte${t.cartes.length > 1 ? "s" : ""} touchée${t.cartes.length > 1 ? "s" : ""}`
      + (t.fiches.length > 1 ? `, dont ${toutes} dans toutes les fiches` : "")
      + ` <button type="button" class="ghost sm" data-appris-voir="${esc(t.type)}">Voir ces cartes dans la liste</button>
      <details><summary class="muted small">Les fiches</summary><table class="dm-table dm-rep-table"><tbody>`
      + t.fiches.map(f => `<tr><td>${esc(f.label)}</td><td class="muted small">${esc(f.version || "")}</td><td>${f.cartes} carte${f.cartes > 1 ? "s" : ""}`
        + `${f.hors_cartes ? ` <span class="muted small" title="Octets que le MOD change hors des cartes retrouvées : checksums, zones que le Damos ne décrit pas">· ${f.hors_cartes} octets hors des cartes</span>` : ""}`
        + `${f.non_comparees ? ` <span class="muted small">· ${f.non_comparees} cartes non retrouvées dans son ORI</span>` : ""}</td>
        <td><button type="button" class="ghost sm" data-appris-reporter="${f.id}" ${DM.cible ? "" : 'disabled title="Dépose d\'abord le fichier à modifier"'}>Reporter ce travail</button>
          <button type="button" class="ghost sm" data-appris-oublier="${f.id}">Oublier</button></td></tr>`).join("")
      + "</tbody></table></details></div>";
  }).join("") + (n ? '<div><button type="button" class="ghost sm" id="dm_appris_tout_oublier">Tout oublier pour ce Damos</button></div>' : "");
}

async function dmApprisChercher() {
  const out = $("#dm_appris_out");
  out.textContent = "Lecture des fiches de la base…"; $("#dm_appris_chercher").disabled = true; $("#dm_appris_lancer").classList.add("hidden");
  try {
    const d = await postJSON(`/damos/${DM.id}/appris/chercher`, {});
    DM.apprisTrouvees = d.fiches;
    const a_faire = d.fiches.filter(f => !f.appris).length, e = d.ecartees;
    out.innerHTML = `<b>${d.fiches.length} fiche${d.fiches.length > 1 ? "s" : ""}</b> de ce calculateur (${d.fiches.length - a_faire} déjà apprise${d.fiches.length - a_faire > 1 ? "s" : ""}, ${a_faire} à apprendre)`
      + ` · laissées de côté : ${e.type} d'une autre prestation, ${e.autre_calculateur} d'un autre calculateur, ${e.fichiers} sans ORI ou MOD sur ce PC`;
    $("#dm_appris_lancer").textContent = `Apprendre ${a_faire > 1 ? `les ${a_faire} fiches` : "la fiche"}`;
    $("#dm_appris_lancer").classList.toggle("hidden", !a_faire);
  } catch (e) { out.textContent = e.message; }
  $("#dm_appris_chercher").disabled = false;
}

async function dmApprisLancer() {
  const liste = (DM.apprisTrouvees || []).filter(f => !f.appris), out = $("#dm_appris_out"), id = DM.id, echecs = [];
  DM.apprisStop = false;
  $("#dm_appris_lancer").classList.add("hidden"); $("#dm_appris_stop").classList.remove("hidden"); $("#dm_appris_chercher").disabled = true;
  let faites = 0;
  for (const f of liste) {
    if (DM.apprisStop || id !== DM.id) break;
    out.textContent = `Fiche ${faites + echecs.length + 1} sur ${liste.length} : ${f.label}… (jusqu'à une demi-minute si la version du logiciel est différente)`;
    try { await postJSON(`/damos/${id}/appris/${f.id}`, {}); f.appris = true; faites++; }
    catch (e) { echecs.push(`${f.label} : ${e.message}`); }
  }
  $("#dm_appris_stop").classList.add("hidden"); $("#dm_appris_chercher").disabled = false;
  if (id !== DM.id) return;
  out.innerHTML = `<b>${faites} fiche${faites > 1 ? "s" : ""} apprise${faites > 1 ? "s" : ""}</b>` + (DM.apprisStop ? " · arrêté" : "")
    + (echecs.length ? ` · ${echecs.length} non lue${echecs.length > 1 ? "s" : ""} : ${esc(echecs.slice(0, 3).join(" ; "))}${echecs.length > 3 ? "…" : ""}` : "");
  try { DM.appris = await dmJSON(`/damos/${id}/appris`); dmApprisAfficher(); dmFiltrer(); } catch (e) { out.textContent = e.message; }
}

function dmMeta(m, n) {
  const i = m.infos || {};
  $("#dm_meta").textContent = [`${n.carte} cartes, ${n.courbe} courbes, ${n.valeur} valeurs seules`,
    `binaire de ${(m.taille_binaire / 1048576).toFixed(m.taille_binaire % 1048576 ? 2 : 0)} Mo (${m.gros_boutiste ? "gros" : "petit"}-boutiste)`,
    i.materiel ? "matériel " + i.materiel : "", i.annee || "", i.puissance || "",
    m.source === "a2l" ? `description A2L + ${m.memoire || "mémoire"}` : "",
    m.hors_binaire ? (m.source === "a2l" ? `${m.hors_binaire} calibrations hors de la mémoire fournie` : `${m.hors_binaire} variables de mesure ignorées`) : "",
    m.raisons && Object.keys(m.raisons).length ? "non reprises : " + Object.entries(m.raisons).map(([r, n]) => `${n} × ${r}`).join(", ") : "",
    m.potentielles ? `${m.potentielles} cartes potentielles (sans nom) ignorées` : "",
    m.ignorees && m.source !== "a2l" ? `${m.ignorees} cartes d'un type inconnu ignorées` : "",
    m.lues && m.annoncees && m.lues < m.annoncees ? `⚠ lecture incomplète : ${m.lues} enregistrements lus sur ${m.annoncees}` : "",
    "importé le " + m.importe_le.slice(0, 10),
    m.base === undefined && m.source !== "a2l" ? "importé avant la 1.72.1 : réimporte le projet pour voir les adresses comme dans WinOLS" : ""].filter(Boolean).join(" · ");
}

function dmAfficher(d) {
  DM.lignes = d.lignes;
  DM.base = d.base || 0; DM.taille = d.taille_binaire || 0; DM.source = d.source || "ols";
  dmIndexer();
  const n = { carte: 0, courbe: 0, valeur: 0 };
  for (const l of d.lignes) n[l[DM_C.type]]++;
  const m = DM.liste.find(x => x.id === DM.id);
  if (m) dmMeta(m, n);
  $("#dm_winols_wrap").classList.toggle("hidden", !DM.base || DM.source === "a2l");
  $("#dm_winols_base").textContent = DM.base ? "+0x" + DM.base.toString(16).toUpperCase() : "";
  const dossier = $("#dm_dossier").value;
  $("#dm_dossier").innerHTML = '<option value="">Tous</option>' + d.dossiers.map(x => `<option value="${x[0]}">${esc(x[1])} (${x[2]})</option>`).join("");
  $("#dm_dossier").value = d.dossiers.some(x => String(x[0]) === dossier) ? dossier : "";
  $("#dm_filtres").classList.remove("hidden");
  $("#dm_statut_wrap").classList.toggle("hidden", !DM.cible);
  if (!DM.cible) $("#dm_statut").value = "";
  $("#dm_csv").href = `/damos/${DM.id}/export.csv` + (DM.cible ? `?cible=${DM.cible.sha}` : "");
  dmFavorisDemande(); dmTradBarre();
  dmExport();
  dmBilan();
  dmFiltrer();
}

/* Ligne d'export A2L : le Damos seul à ses adresses, ou recalé aux adresses retrouvées dans le fichier à modifier. */
function dmExport() {
  $("#dm_export").classList.remove("hidden");
  const base = dmBase(!!DM.cible), hex = !!(DM.cible && DM.cible.forme && DM.cible.forme !== "bin");
  $("#dm_a2l").textContent = DM.cible ? "Exporter le Damos recalé (A2L)" : "Exporter le Damos en A2L";
  $("#dm_a2l_adr_wrap").classList.toggle("hidden", !base);
  $("#dm_a2l_adr").value = hex || (!DM.cible && DM.source === "a2l") ? "calculateur" : "fichier";
  $("#dm_a2l_adr").options[1].textContent = "adresses du calculateur" + (base ? ` (+0x${base.toString(16).toUpperCase()})` : "");
  $("#dm_a2l_ded_wrap").classList.toggle("hidden", !DM.cible);
  $("#dm_a2l_out").textContent = "";
}

async function dmExporterA2l() {
  const out = $("#dm_a2l_out"), q = new URLSearchParams({ adresses: $("#dm_a2l_adr").value });
  if (DM.cible) { q.set("cible", DM.cible.sha); q.set("nom", DM.cible.nom); if ($("#dm_a2l_ded").checked) q.set("deduites", "1"); }
  out.textContent = "Écriture de la description…"; $("#dm_a2l").disabled = true;
  try {
    const r = await fetch(`/damos/${DM.id}/export.a2l?${q}`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Export impossible.");
    const b = JSON.parse(r.headers.get("X-Damos-Export") || "{}"), nom = (/filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "") || [])[1] || "damos.a2l";
    const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = nom; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    out.innerHTML = `<b>${esc(nom)}</b> : ${b.cartes} carte${b.cartes > 1 ? "s" : ""}, ${b.axes} axe${b.axes > 1 ? "s" : ""}`
      + (b.adresses === "calculateur" && b.base ? ` · adresses du calculateur (base 0x${b.base.toString(16).toUpperCase()})` : " · adresses = positions dans le fichier (à l'import, décalage 0)")
      + (b.introuvables ? ` · ${b.introuvables} introuvable${b.introuvables > 1 ? "s" : ""} laissée${b.introuvables > 1 ? "s" : ""} de côté` : "")
      + (b.deduites ? (b.deduites_incluses ? ` · ${b.deduites} position${b.deduites > 1 ? "s" : ""} déduite${b.deduites > 1 ? "s" : ""} marquée${b.deduites > 1 ? "s" : ""} « à vérifier »` : ` · ${b.deduites} position${b.deduites > 1 ? "s" : ""} déduite${b.deduites > 1 ? "s" : ""} laissée${b.deduites > 1 ? "s" : ""} de côté`) : "")
      + (b.axes_sans_points ? ` · ${b.axes_sans_points} axe${b.axes_sans_points > 1 ? "s" : ""} sans points (absent du Damos ou non retrouvé) écrit${b.axes_sans_points > 1 ? "s" : ""} en indices` : "");
  } catch (e) { out.textContent = e.message; }
  $("#dm_a2l").disabled = false;
}

function dmBilan() {
  if (!DM.cible) { $("#dm_bilan").innerHTML = ""; return; }
  const noms = { carte: "cartes", courbe: "courbes", valeur: "valeurs seules" };
  const lignes = Object.keys(noms).map(t => {
    const n = { identique: 0, modifiee: 0, deduite: 0, introuvable: 0 };
    let total = 0;
    for (const l of DM.lignes) if (l[DM_C.type] === t) { n[l[DM_C.statut]]++; total++; }
    if (!total) return "";
    const pc = Math.round(100 * (total - n.introuvable) / total);
    return `<div><b>${total} ${noms[t]}</b> : ${pc} % retrouvées — <span class="badge ok">${n.identique} à l'identique</span>
      <span class="badge warn">${n.modifiee} valeurs différentes</span> <span class="badge">${n.deduite} positions déduites</span>
      <span class="badge danger">${n.introuvable} introuvables</span></div>`;
  }).join("");
  const c = DM.cible;
  $("#dm_bilan").innerHTML = (c.demande ? `<div class="dm-demande">Demande <b>${dmDemandeTexte(c.demande)}</b> <button type="button" class="ghost sm" id="dm_vers_demande">Retour à la demande</button></div>` : "")
    + `<div class="muted small">${esc(c.nom)} · ${(c.taille / 1048576).toFixed(2)} Mo${c.meme_taille ? "" : " · taille différente du binaire du Damos"}${c.forme && c.forme !== "bin" ? ` · fichier ${c.forme === "hex" ? "HEX" : "S-Record"} mis à plat, premier octet à l'adresse ${dmHex(c.base)}` : ""}</div>` + lignes;
}

function dmFiltrer() {
  const mots = dmNorm($("#dm_q").value).split(/\s+/).filter(Boolean).map(m => ({ m, adr: dmAdresses(m), approches: dmApproches(m) }));
  const type = $("#dm_type").value, statut = $("#dm_statut").value, dossier = $("#dm_dossier").value, appris = DM.apprisCartes;
  const fav = DM.favoris ? $("#dm_favoris").value : "", favs = fav ? DM.favoris.par[fav] : null, etoiles = DM.favoris ? DM.favoris.carte : null;
  const exacts = [], parAdresse = [], parAdresseFichier = [], approchants = [];
  let masques = 0;
  for (let k = 0; k < DM.lignes.length; k++) {
    const l = DM.lignes[k], texte = DM.recherche[k];
    let approche = false, adresse = 0, garde = true;
    for (const { m, adr, approches } of mots) {
      if (texte.includes(m)) continue;
      if (adr && dmDesigne(adr, l[DM_C.adrDamos], l[DM_C.octets])) { adresse = adresse || 1; continue; }
      if (adr && dmDesigne(adr, l[DM_C.adr], l[DM_C.octets], true)) { adresse = 2; continue; }
      if (approches.some(t => texte.includes(t))) { approche = true; continue; }
      garde = false; break;
    }
    if (!garde) continue;
    if ((type === "cc" ? l[DM_C.type] === "valeur" : type && l[DM_C.type] !== type)
      || (statut === "autre" ? !(DM.autre && DM.autre.diff.has(l[DM_C.i])) : statut === "retouche" ? !l[DM_C.retouches] : statut === "manuel" ? !l[DM_C.manuel] : statut === "trouve" ? l[DM_C.statut] === "introuvable" : statut && l[DM_C.statut] !== statut)
      || (dossier && !l[DM_C.dossiers].includes(+dossier)) || (appris && !appris.has(l[DM_C.i])) || (favs && !favs.has(l[DM_C.i]))) { masques++; continue; }
    (approche ? approchants : adresse === 2 ? parAdresseFichier : adresse ? parAdresse : exacts).push(l);
  }
  if (appris) exacts.sort((x, y) => appris.get(y[DM_C.i]).fiches - appris.get(x[DM_C.i]).fiches);   // les cartes les plus souvent touchées d'abord
  parAdresse.sort((x, y) => x[DM_C.adrDamos] - y[DM_C.adrDamos]);                // dans l'ordre des adresses, comme dans WinOLS
  parAdresseFichier.sort((x, y) => x[DM_C.adr] - y[DM_C.adr]);                   // puis celles que l'adresse désigne dans le fichier
  const total = exacts.length + parAdresse.length + parAdresseFichier.length + approchants.length;
  const out = exacts.concat(parAdresse, parAdresseFichier, approchants).slice(0, DM_MAX_LIGNES);   // texte, adresse, à peu près
  const approx = new Set(approchants.map(l => l[DM_C.i]));
  let compte = total ? `${total} résultat${total > 1 ? "s" : ""}` + (approchants.length ? `, dont ${approchants.length} par orthographe approchante (≈)` : "")
    + (total > out.length ? ` — les ${out.length} premiers sont affichés, précise la recherche` : "") : "Aucune carte ne correspond.";
  if (masques && (mots.length || !total)) compte += ` · ${masques} autre${masques > 1 ? "s" : ""} masquée${masques > 1 ? "s" : ""} par les filtres (type, résultat, dossier, favoris) <button type="button" class="ghost sm" id="dm_tout">Tout afficher</button>`;
  DM.vus = exacts.concat(parAdresse, parAdresseFichier, approchants).map(l => l[DM_C.i]);      // toutes les cartes que les filtres gardent
  // les cartes affichées se rangent d'un coup dans les favoris d'une prestation (ou en sortent, quand on regarde ces favoris)
  DM.favLot = null;
  if (DM.favoris && DM.favoris.prestations.length && total && total <= DM_FAV_LOT && total < DM.lignes.length) {
    DM.favLot = DM.vus;
    const quoi = total > 1 ? `ces ${total} cartes` : "cette carte";
    if (!DM.favoris.prestations.includes(DM.favLotChoix)) DM.favLotChoix = dmFavorisDeLaDemande()[0] || DM.favoris.prestations[0];
    compte += fav ? ` · <button type="button" class="ghost sm" id="dm_fav_lot_retirer" title="Elles sortent des favoris « ${esc(fav)} » pour tous les Damos qui les nomment pareil">Retirer ${quoi} des favoris « ${esc(fav)} »</button>`
      : ` · <span class="dm-fav-lot">★ Mettre ${quoi} en favoris pour <select id="dm_fav_lot">${DM.favoris.prestations.map(p => `<option${p === DM.favLotChoix ? " selected" : ""}>${esc(p)}</option>`).join("")}</select>
        <button type="button" class="ghost sm" id="dm_fav_lot_ok">Ajouter</button></span>`;
  }
  $("#dm_count").innerHTML = compte;
  const avecCible = !!DM.cible;
  $("#dm_liste").innerHTML = out.length ? `<table class="dm-table"><thead><tr><th>Nom</th><th>Description</th><th>Forme</th><th>Unité</th>
      <th>Adresse Damos</th>${avecCible ? "<th>Adresse fichier</th><th>Résultat</th>" : ""}${appris ? "<th>Dans ta base</th>" : ""}</tr></thead><tbody>` + out.map(l => {
    const st = DM_STATUTS[l[DM_C.statut]], ap = appris && appris.get(l[DM_C.i]), et = etoiles && etoiles.get(l[DM_C.i]);
    return `<tr data-i="${l[DM_C.i]}" class="${DM.carte === l[DM_C.i] ? "sel" : ""}"><td class="dm-nom">${esc(l[DM_C.nom])}${et ? ` <span class="dm-etoile" title="Favori : ${esc(et.join(", "))}">★</span>` : ""}${approx.has(l[DM_C.i]) ? ' <span class="badge" title="Trouvée par orthographe approchante : le Damos ne l\'écrit pas comme toi">≈</span>' : ""}</td>${dmDescCellule(l)}</td>
      <td>${dmDims(l)}</td><td>${esc(l[DM_C.unite])}</td><td class="dm-adr">${dmAdr(l[DM_C.adrDamos])}</td>`
      + (avecCible ? `<td class="dm-adr">${dmAdr(l[DM_C.adr], true)}</td><td>${st ? `<span class="badge ${st[0]}">${st[1]}</span>` : ""}${l[DM_C.axes] === "partiel" ? ' <span class="badge danger" title="Un axe au moins n\'a pas été retrouvé">axe ?</span>' : ""}${l[DM_C.manuel] ? ` <span class="badge dm-pastille" title="${l[DM_C.manuel] === 2 ? "Place reprise d'un fichier du même logiciel, où elle avait été fixée à la main" : "Place fixée à la main"}">à la main</span>` : ""}${l[DM_C.retouches] ? ` <span class="badge dm-pastille" title="${l[DM_C.retouches]} cellule(s) retouchée(s)">retouchée</span>` : ""}${DM.autre && DM.autre.diff.has(l[DM_C.i]) ? ` <span class="badge dm-autre-pastille" title="Cellules différentes dans l'autre fichier">≠ ${DM.autre.diff.get(l[DM_C.i]).cellules}</span>` : ""}</td>` : "")
      + (ap ? `<td class="dm-appris"><span class="badge ${ap.fiches === DM.apprisFiches ? "ok" : ""}" title="Nombre de fiches de cette prestation qui touchent cette carte">${ap.fiches} / ${DM.apprisFiches}</span> <span class="muted small" title="Ce que les fiches y changent (${ap.cellules} cellule${ap.cellules > 1 ? "s" : ""} en médiane)">${dmApprisTexte(ap)}</span></td>` : "") + "</tr>";
  }).join("") + "</tbody></table>" : "";
}

function dmNombre(v, dec) {
  if (v == null) return "—";
  const d = Math.max(0, Math.min(dec || 0, 4));
  return Number.isInteger(v) && !d ? String(v) : v.toFixed(d || (Number.isInteger(v) ? 0 : 2));
}

async function dmOuvrir(i) {
  DM.carte = i;
  document.querySelectorAll("#dm_liste tr.sel").forEach(tr => tr.classList.remove("sel"));
  const tr = document.querySelector(`#dm_liste tr[data-i="${i}"]`);
  if (tr) tr.classList.add("sel");
  $("#dm_detail").innerHTML = '<div class="muted small">Lecture…</div>';
  try {
    DM.detail = await dmJSON(`/damos/${DM.id}/carte/${i}` + (DM.cible ? `?cible=${DM.cible.sha}` + (DM.autre ? `&autre=${DM.autre.sha}` : "") : ""));
    DM.vue = DM.detail.valeurs.z_cible ? (DM.autre && DM.autre.diff.has(i) ? "ecart_autre" : "fichier") : "damos";
    DM.sel = null; DM.selAxe = null;
    if (!DM.recal || DM.recal.i !== i) DM.recal = { i, adresse: DM.detail.adresse, x: null, y: null, essai: null, places: null, ouvert: null, message: "" };
    dmDetail();
  } catch (e) { $("#dm_detail").innerHTML = `<div class="muted small">${esc(e.message)}</div>`; }
}

/* ----- Recaler une carte à la main : l'essayer à une adresse du fichier, puis fixer cette adresse ----- */
/* Une adresse tapée, en hexadécimal. Comme dans WinOLS (base ajoutée) si elle sort du fichier : la base est retirée. */
function dmAdresseTapee(texte) {
  const t = texte.trim().toLowerCase().replace(/^0x/, "").replace(/h$/, "").replace(/[\s_]/g, "");
  if (!/^[0-9a-f]{1,9}$/.test(t)) return null;
  let v = parseInt(t, 16);
  const base = dmBase(true), taille = DM.cible ? DM.cible.taille : 0;
  if (base && (DM.source === "a2l" ? v >= base : v >= taille) && v - base < taille) v -= base;
  return v;
}
const dmAdresseDite = v => v == null ? "" : dmPrincipale(v, true);

function dmRecalBloc() {
  const c = DM.detail, r = DM.recal;
  if (!DM.cible || !r) return "";
  const ouvert = r.ouvert == null ? c.statut === "introuvable" || c.statut === "deduite" : r.ouvert;   // ouvert d'office là où il sert
  const axes = ["x", "y"].filter(k => c.axes[k] && !c.axes[k].fixe);
  const etat = c.manuel === 1 ? "place fixée à la main" : c.manuel === 2 ? "place reprise d'un fichier du même logiciel" : "";
  return `<details id="dm_recal" class="dm-recal" ${ouvert ? "open" : ""}>
    <summary>Recaler cette carte à la main${etat ? ` <span class="badge dm-pastille">${etat}</span>` : ""}</summary>
    <div class="muted small dm-aide">Essaie la carte à une adresse de ton fichier : ses valeurs s'affichent telles qu'elles seraient lues là, à côté de celles du Damos.
      Quand c'est la bonne place, fixe-la : elle est retenue pour ce fichier et pour les fichiers du même logiciel.</div>
    <div class="patch-row dm-rc-ligne">
      <label>Adresse dans le fichier <input id="dm_rc_adr" size="11" placeholder="0x…" autocomplete="off" value="${dmAdresseDite(r.adresse)}"></label>
      <button type="button" class="sm" id="dm_rc_essayer">Essayer</button>
      <span class="dm-rc-pas">${[["-ligne", "◀ ligne"], ["-cellule", "◀ cellule"], ["-octet", "◀ octet"], ["+octet", "octet ▶"], ["+cellule", "cellule ▶"], ["+ligne", "ligne ▶"]]
        .filter(p => c.type !== "valeur" || p[0].endsWith("octet")).filter(p => c.type === "carte" || !p[0].endsWith("ligne"))
        .map(p => `<button type="button" class="ghost sm" data-rc="${p[0]}">${p[1]}</button>`).join("")}</span>
      <button type="button" class="ghost sm" id="dm_rc_proposer">Proposer des places</button>
    </div>
    ${axes.length ? `<div class="patch-row dm-rc-ligne">${axes.map(k => `<label>Axe ${k.toUpperCase()} <input id="dm_rc_${k}" size="11" placeholder="${dmAdresseDite(c.axes[k].adresse) || "non retrouvé"}" autocomplete="off" value="${dmAdresseDite(r[k])}"></label>`).join("")}
      <span class="muted small">à remplir seulement si un axe n'est pas à la bonne place</span></div>` : ""}
    <div id="dm_rc_places">${dmRecalPlaces()}</div>
    <div id="dm_rc_essai">${dmRecalEssai()}</div>
    <div class="patch-row dm-rc-ligne">
      <button type="button" id="dm_rc_fixer" ${r.essai && !r.essai.hors ? "" : "disabled"}>Fixer cette adresse</button>
      ${c.manuel ? '<button type="button" class="ghost sm" id="dm_rc_retirer">Retirer le recalage</button>' : ""}
      <span id="dm_rc_out" class="muted small">${esc(r.message || "")}</span>
    </div>
  </details>`;
}

const dmRessemblance = e => `${e.egales} cellule${e.egales > 1 ? "s" : ""} sur ${e.total} identique${e.egales > 1 ? "s" : ""} au Damos` + (e.correlation == null ? "" : ` · ressemblance ${e.correlation.toFixed(2).replace(".", ",")}`);

function dmRecalPlaces() {
  const p = DM.recal && DM.recal.places;
  if (!p) return "";
  if (p.supposee == null) return '<div class="muted small">Aucune carte voisine n\'a été retrouvée : la place ne peut pas être supposée. Tape une adresse.</div>';
  return `<div class="dm-rc-places">Place supposée d'après les cartes voisines : <a href="#" data-rc-adr="${p.supposee}">${dmAdresseDite(p.supposee)}</a>
    <span class="muted small">(cherché de ${dmAdresseDite(p.debut)} à ${dmAdresseDite(p.fin)})</span>`
    + (p.places.length ? p.places.map(x => `<div><a href="#" data-rc-adr="${x.adresse}">${dmAdresseDite(x.adresse)}</a> — ${dmRessemblance(x)}</div>`).join("")
      : '<div class="muted small">Aucune place de cette zone ne ressemble assez aux valeurs du Damos (ou la carte est trop petite, plate, à virgule ou à masque de bits) : essaie à la main.</div>') + "</div>";
}

function dmRecalEssai() {
  const e = DM.recal && DM.recal.essai, c = DM.detail;
  if (!e) return "";
  if (e.hors) return `<div class="dm-rc-alerte">À ${dmAdresseDite(e.adresse)}, la carte sort du fichier.</div>`;
  const ref = c.valeurs.z, LIGNES = 14, COLS = 20;
  const lignes = e.z.slice(0, LIGNES).map((ligne, r) => "<tr>" + ligne.slice(0, COLS).map((v, k) =>
    `<td class="${v !== ref[r][k] ? "dm-diff" : ""}" title="Damos : ${dmNombre(ref[r][k], c.decimales)}">${dmNombre(v, c.decimales)}</td>`).join("") + (ligne.length > COLS ? "<td>…</td>" : "") + "</tr>").join("");
  const axe = (k, v) => v ? `<div class="muted small">Axe ${k} lu à ${dmAdresseDite(e["adresse_" + k.toLowerCase()])} : ${v.slice(0, 12).map(n => dmNombre(n, (c.axes[k.toLowerCase()] || {}).decimales)).join(" · ")}${v.length > 12 ? " …" : ""}</div>` : "";
  return `<div class="dm-rc-essai"><div>À <b>${dmAdresseDite(e.adresse)}</b> : ${dmRessemblance(e)}</div>
    ${e.chevauche.length ? `<div class="dm-rc-alerte">Cette place chevauche ${e.chevauche.length > 1 ? "des cartes déjà retrouvées" : "une carte déjà retrouvée"} : ${e.chevauche.map(x => esc(x.nom)).join(", ")}${e.chevauche.length === 5 ? "…" : ""}</div>` : ""}
    <div class="dm-valeurs-wrap dm-rc-table"><table class="dm-valeurs"><tbody>${lignes}</tbody></table></div>
    ${e.z.length > LIGNES ? `<div class="muted small">Les ${LIGNES} premières lignes sur ${e.z.length}.</div>` : ""}
    <div class="muted small">Encadrées : les cellules qui diffèrent du Damos.</div>${axe("X", c.type !== "valeur" && e.adresse_x != null ? e.x : null)}${axe("Y", c.type === "carte" && e.adresse_y != null ? e.y : null)}</div>`;
}

function dmRecalRafraichir() {
  if ($("#dm_rc_places")) $("#dm_rc_places").innerHTML = dmRecalPlaces();
  if ($("#dm_rc_essai")) $("#dm_rc_essai").innerHTML = dmRecalEssai();
  if ($("#dm_rc_fixer")) $("#dm_rc_fixer").disabled = !(DM.recal.essai && !DM.recal.essai.hors);
  if ($("#dm_rc_out")) $("#dm_rc_out").textContent = DM.recal.message || "";
}

/* Lit les adresses tapées ; renvoie false (et le dit) si l'une est illisible. */
function dmRecalLire() {
  const r = DM.recal;
  for (const [k, id] of [["adresse", "#dm_rc_adr"], ["x", "#dm_rc_x"], ["y", "#dm_rc_y"]]) {
    const el = $(id);
    if (!el) { if (k !== "adresse") r[k] = null; continue; }
    const v = el.value.trim() ? dmAdresseTapee(el.value) : null;
    if (el.value.trim() && v == null) { r.message = "Adresse illisible : tape-la en hexadécimal, par exemple 0x7362F0."; dmRecalRafraichir(); return false; }
    r[k] = v;
  }
  if (r.adresse == null) { r.message = "Tape une adresse, ou clique « Proposer des places »."; dmRecalRafraichir(); return false; }
  return true;
}

async function dmRecalEssayer() {
  const r = DM.recal, i = r.i;
  r.message = ""; r.ouvert = true;
  try {
    const q = new URLSearchParams({ cible: DM.cible.sha, adresse: r.adresse });
    if (r.x != null) q.set("x", r.x);
    if (r.y != null) q.set("y", r.y);
    const e = await dmJSON(`/damos/${DM.id}/carte/${i}/essai?${q}`);
    if (DM.recal.i !== i) return;
    r.essai = e;
    if ($("#dm_rc_adr")) $("#dm_rc_adr").value = dmAdresseDite(r.adresse);
  } catch (err) { r.essai = null; r.message = err.message; }
  dmRecalRafraichir();
}

async function dmRecalProposer() {
  const r = DM.recal, i = r.i;
  r.message = "Recherche des places…"; r.ouvert = true; dmRecalRafraichir();
  try {
    const p = await dmJSON(`/damos/${DM.id}/carte/${i}/places?cible=${DM.cible.sha}`);
    if (DM.recal.i !== i) return;
    r.places = p; r.message = "";
    const premiere = p.places.length ? p.places[0].adresse : p.supposee;
    if (r.adresse == null && premiere != null) { r.adresse = premiere; if ($("#dm_rc_adr")) $("#dm_rc_adr").value = dmAdresseDite(premiere); dmRecalRafraichir(); return dmRecalEssayer(); }
  } catch (err) { r.message = err.message; }
  dmRecalRafraichir();
}

async function dmRecalFixer(retirer) {
  const r = DM.recal, i = r.i;
  if (!retirer && !dmRecalLire()) return;
  try {
    const d = await postJSON(`/damos/${DM.id}/carte/${i}/recaler?cible=${DM.cible.sha}`, retirer ? { adresse: null } : { adresse: r.adresse, x: r.x, y: r.y });
    DM.lignes[i] = d.ligne; DM.detail = d.detail;
    DM.recal = { i, adresse: d.detail.adresse, x: null, y: null, essai: null, places: null, ouvert: true,
      message: retirer ? "Recalage retiré : la carte reprend le résultat de la recherche." : `Place fixée à ${dmAdresseDite(d.detail.adresse)}. La carte peut maintenant être retouchée.` };
    DM.vue = d.detail.valeurs.z_cible ? "fichier" : "damos"; DM.sel = null;
    dmBilan(); dmFiltrer(); dmDetail();
  } catch (err) { r.message = err.message; dmRecalRafraichir(); }
}

const DM_EXPLICATIONS = {
  identique: "Retrouvée à l'identique : mêmes octets que dans le Damos, à l'adresse indiquée.",
  modifiee: "Retrouvée, avec des valeurs différentes de celles du Damos (les cellules qui diffèrent sont encadrées).",
  deduite: "Position plausible mais pas prouvée (déduite de ses voisines, ou valeur seule au bord d'un bloc déplacé) : à vérifier avant de modifier.",
  introuvable: "Non retrouvée dans ce fichier : seules les valeurs du Damos sont affichées.",
};

/* Dépose le fichier à modifier (ou reprend celui que « Trouver le Damos » a déjà déposé) et cherche les cartes. */
async function dmAnalyser(fd) {
  $("#dm_out").textContent = "Recherche des cartes… (de quelques secondes à une minute)"; $("#dm_analyser").disabled = true;
  const jeton = ++DM.jeton;
  try {
    const d = await dmJSON(`/damos/${DM.id}/analyser`, { method: "POST", body: fd });
    if (jeton !== DM.jeton) return;
    DM.cible = d.cible; DM.carte = null; $("#dm_detail").innerHTML = ""; $("#dm_out").textContent = "";
    DM.modifs = d.modifs || null; DM.prepare = null; DM.sel = null; DM.confirmees = new Set(); DM.autre = null; DM.report = null; DM.controle = null; DM.livre = null; DM.histo = []; DM.refaire = []; dmControleAfficher(); dmBandeau(); dmComparaison();
    $("#dm_seul").classList.remove("hidden");
    dmAfficher(d);
    dmProjetLigne(); dmProjetsAfficher();
  } catch (e) { $("#dm_out").textContent = e.message; }
  $("#dm_analyser").disabled = false;
}

/* Ligne « Comparer avec un autre fichier » : visible une fois le fichier à modifier analysé ; résumé de la comparaison. */
function dmComparaison() {
  $("#dm_comparer_row").classList.toggle("hidden", !DM.cible);
  $("#dm_report_bloc").classList.toggle("hidden", !DM.cible);
  if (!DM.cible || !DM.report) { DM.report = null; $("#dm_rep_plan").innerHTML = ""; $("#dm_rep_out").textContent = ""; }
  $("#dm_comparer_fin").classList.toggle("hidden", !DM.autre);
  $("#dm_ctl_autre").classList.toggle("hidden", !DM.autre);
  if (DM.controle && (!DM.cible || (DM.controle.source === "autre" && !DM.autre))) { DM.controle = null; dmControleAfficher(); }
  dmApprisAfficher();                                   // « Reporter ce travail » n'est offert qu'avec un fichier à modifier
  const out = $("#dm_comparer_out");
  if (!DM.autre) { out.textContent = ""; return; }
  const b = DM.autre.bilan, n = b.differentes.length;
  out.innerHTML = `<b>${n} carte${n > 1 ? "s" : ""} différente${n > 1 ? "s" : ""}</b> entre ${esc(DM.cible.nom)} et ${esc(DM.autre.nom)}
    (${b.comparees} comparées${b.non_comparees ? `, ${b.non_comparees} non retrouvées donc non comparées` : ""})`
    + (b.mode === "memes_adresses"
      ? ` · ${b.octets_differents} octet${b.octets_differents > 1 ? "s" : ""} différent${b.octets_differents > 1 ? "s" : ""}`
        + (b.hors_cartes ? `, dont <b>${b.hors_cartes} hors des cartes retrouvées</b> <span title="Checksums, zones que le Damos ne décrit pas, cartes non retrouvées">(${b.plages_hors.slice(0, 6).map(p => dmAdr(p[0], true)).join(", ")}${b.plages_hors_total > 6 ? "…" : ""})</span>` : ", tous dans des cartes retrouvées")
      : " · les deux fichiers n'ont pas le même découpage : les cartes ont été cherchées dans chacun");
}

/* ----- Reporter un travail existant (ORI + MOD d'un autre fichier) sur le fichier à modifier ----- */
const DM_ETATS_REPORT = {
  identique: ["ok", "identique à l'ORI du travail", "La carte de ton fichier est la même que dans l'ORI du travail : le report est exact."],
  differente: ["warn", "diffère déjà de l'ORI du travail", "Autre version du logiciel : la carte n'a pas les mêmes valeurs de départ. Le pourcentage du travail est appliqué à tes valeurs ; à relire."],
  axes: ["danger", "axes différents", "Les axes de cette carte n'ont pas les mêmes points dans les deux logiciels : une même cellule ne correspond plus au même point de fonctionnement."],
  axes_travail: ["danger", "le travail change les axes", "Le MOD du travail change aussi les axes de cette carte. Ils ne sont pas reportés, et un report cellule à cellule ne correspond plus aux mêmes points de fonctionnement."],
  deduite: ["", "position à vérifier", "La position de cette carte dans ton fichier n'est pas prouvée : vérifie-la avant de reporter."],
  introuvable: ["danger", "introuvable dans ton fichier", "Carte non retrouvée dans ton fichier : rien ne peut y être reporté."],
};
const DM_FACONS_REPORT = [["pct", "Pourcentage", "+10 % dans le travail = +10 % sur ta valeur"], ["ecart", "Écart", "+2 dans le travail = +2 sur ta valeur"], ["valeur", "Valeur du MOD", "la cellule prend la valeur du MOD"]];

/* La façon de reporter une carte du plan : rien à choisir quand le report est exact (mêmes valeurs de départ). */
function dmFaconReport(x) {
  if (x.etat === "introuvable") return "—";
  if (!x.relu && !x.touchees_differentes) return `<span class="muted small" title="Les cellules à changer partent de la même valeur que dans l'ORI du travail : elles prennent la valeur du MOD.">exact</span>`;
  return `<select class="dm-rep-facon" data-i="${x.i}" data-propose="${x.facon}">` + DM_FACONS_REPORT.map(f =>
    `<option value="${f[0]}" title="${f[2]}" ${f[0] === x.facon ? "selected" : ""}>${f[1]}${x.relu ? (f[0] === "valeur" ? ", cellule à cellule" : ", relu sur tes axes") : ""}</option>`).join("") + "</select>"
    + (x.facon === "ecart" ? `<div class="muted small" title="Un pourcentage n'a pas de sens quand une valeur part de zéro, ou quand les valeurs sont de part et d'autre de zéro (cartes de correction).">valeurs autour de zéro : écart proposé</div>` : "");
}

function dmPlanReport() {
  const d = DM.report, el = $("#dm_rep_plan");
  if (!d) { el.innerHTML = ""; return; }
  const n = d.cartes.length, signe = v => v == null ? "—" : (v > 0 ? "+" : "") + (+v.toFixed(4));
  const pct = v => (v > 0 ? "+" : "") + (+v.toFixed(Math.abs(v) < 10 ? 1 : 0)) + " %";
  const pcts = x => pct(x.pct_min) === pct(x.pct_max) ? pct(x.pct_min) : `de ${pct(x.pct_min)} à ${pct(x.pct_max)}`;
  // un travail gardé revient avec ses cartes cochées et leurs façons
  const choix = d.travail && d.travail.choix && d.travail.choix.cartes.length ? d.travail.choix : null, retenues = choix && new Set(choix.cartes);
  if (!n) { el.innerHTML = `<div class="muted small">Entre ${esc(d.ori.nom)} et ${esc(d.mod.nom)}, aucune carte de ce Damos ne diffère${d.hors_cartes ? ` (mais ${d.hors_cartes} octets diffèrent hors des cartes retrouvées)` : ""}.</div>`; return; }
  el.innerHTML = `<div class="dm-rep-tete">Entre <b>${esc(d.ori.nom)}</b> et <b>${esc(d.mod.nom)}</b>, <b>${n} carte${n > 1 ? "s" : ""}</b> de ce Damos ${n > 1 ? "changent" : "change"}.
      ${d.hors_cartes ? `<span class="muted small">${d.hors_cartes} octets changent aussi hors des cartes retrouvées (checksums, zones non décrites) : ils ne sont pas reportés.</span>` : ""}
      ${d.non_comparees ? `<span class="muted small">${d.non_comparees} cartes non retrouvées dans l'ORI du travail n'ont pas pu être comparées.</span>` : ""}</div>
    <table class="dm-table dm-rep-table"><thead><tr><th></th><th>Carte</th><th>Description</th><th>Cellules changées</th><th>Dans le travail</th><th>Dans ton fichier</th><th>Façon de reporter</th></tr></thead><tbody>`
    + d.cartes.map(x => {
      const l = DM.lignes[x.i] || [], e = DM_ETATS_REPORT[x.etat];
      let precision = "";
      if (x.etat === "axes") precision = x.relu ? "le pourcentage ou l'écart du travail est relu aux points de tes axes" : "axes illisibles ou non croissants : report cellule à cellule";
      else if (x.etat !== "identique" && x.etat !== "introuvable") precision = x.touchees_differentes ? `${x.touchees_differentes} des cellules à changer n'ont pas la même valeur de départ` : (x.differentes_de_la_source ? "mais les cellules à changer ont la même valeur de départ" : "");
      return `<tr><td><input type="checkbox" class="dm-rep-coche" value="${x.i}" ${(retenues ? retenues.has(x.i) && x.etat !== "introuvable" : x.coche) ? "checked" : ""} ${x.etat === "introuvable" ? "disabled" : ""}></td>
        <td class="dm-nom"><a href="#" data-ouvrir-carte="${x.i}">${esc(l[DM_C.nom] || "")}</a></td><td>${esc(l[DM_C.desc] || "")}</td>
        <td>${x.cellules} / ${x.total}</td><td class="dm-adr">${x.ecart_min === x.ecart_max ? signe(x.ecart_min) : `de ${signe(x.ecart_min)} à ${signe(x.ecart_max)}`} ${esc(l[DM_C.unite] || "")}
          ${x.pct_min == null ? "" : `<div class="muted small">${pcts(x)}</div>`}</td>
        <td><span class="badge ${e[0]}" title="${e[2]}">${e[1]}</span>${precision ? ` <span class="muted small">${precision}</span>` : ""}</td>
        <td>${dmFaconReport(x)}</td></tr>`;
    }).join("") + `</tbody></table>
    <div class="patch-row dm-rep-actions">
      <label>Cartes qui diffèrent : reporter <select id="dm_rep_mode">
        <option value="auto">la façon proposée (le pourcentage ; l'écart autour de zéro)</option>
        <option value="pct">le même pourcentage (+10 % dans le travail = +10 % ici)</option>
        <option value="ecart">le même écart (+2 dans le travail = +2 ici)</option>
        <option value="valeur">la valeur du MOD (la cellule prend la valeur du MOD)</option></select></label>
      <button type="button" class="ghost sm" id="dm_rep_tout">Cocher tout ce qui est reportable</button>
      <button type="button" id="dm_rep_appliquer">Reporter les cartes cochées</button>
    </div>
    ${d.source === "fiche" ? "" : `<div class="patch-row dm-rep-garder">
      <label class="dm-case" title="Le travail (son ORI, son MOD, les cartes cochées et leur façon) est gardé : il se reportera d'un clic sur les prochains fichiers de ce calculateur">
        <input type="checkbox" id="dm_rep_garder" checked> ${d.travail ? "Mettre à jour le travail gardé" : "Garder ce travail pour les prochains fichiers"}</label>
      <label>sous le nom <input type="text" id="dm_rep_nom" maxlength="120" value="${esc(d.travail ? d.travail.nom : d.mod.nom.replace(/\.[A-Za-z0-9]{1,8}$/, ""))}"></label>
    </div>`}
    <div id="dm_rep_fait" class="muted small">Une carte identique à l'ORI du travail est cochée d'office : son report est exact. Une carte qui diffère n'est pas cochée ; si tu la coches, elle reçoit le pourcentage du travail appliqué à tes valeurs — l'écart pour une carte autour de zéro, où un pourcentage n'a pas de sens. La façon se choisit carte par carte dans la dernière colonne. Le report s'ajoute aux retouches de l'éditeur : tu le relis et tu peux l'annuler.${choix ? " <b>Travail gardé :</b> les cartes et les façons sont celles de la dernière fois." : ""}</div>`;
  if (choix) {
    $("#dm_rep_mode").value = choix.mode;
    document.querySelectorAll(".dm-rep-facon").forEach(f => { if (choix.modes[f.dataset.i]) f.value = choix.modes[f.dataset.i]; });
  }
}

/* ----- Travaux gardés : un travail (ORI + MOD), ses cartes cochées et leurs façons, à reporter d'un clic ----- */
async function dmTravauxCharger() {
  const id = DM.id;
  try { const d = await dmJSON(`/damos/${id}/travaux`); if (id === DM.id) DM.travaux = d.travaux; } catch (e) { DM.travaux = []; }
  dmTravauxAfficher();
}

function dmTravauxAfficher() {
  const liste = DM.travaux || [];
  $("#dm_trav_n").textContent = liste.length ? `— ${liste.length} travail${liste.length > 1 ? "x" : ""} gardé${liste.length > 1 ? "s" : ""}`.replace("travailx", "travaux") : "";
  $("#dm_trav").innerHTML = liste.length ? `<table class="dm-table dm-rep-table"><thead><tr><th>Travail gardé</th><th>ORI → MOD</th><th>Cartes cochées</th><th>Reporté</th><th>Dernière fois</th><th></th></tr></thead><tbody>`
    + liste.map(f => `<tr><td><b>${esc(f.nom)}</b></td><td class="muted small">${esc(f.nom_ori)} → ${esc(f.nom_mod)}</td>
      <td title="${esc(f.cartes.slice(0, 40).join(", "))}">${f.cartes.length}</td><td>${f.reports} fois</td><td>${dmJour(f.maj_le)}</td>
      <td class="dm-projet-actions"><button type="button" class="sm" data-trav-reporter="${f.id}">Reporter sur ce fichier</button>
        <button type="button" class="ghost sm" data-trav-renommer="${f.id}" data-nom="${esc(f.nom)}">Renommer</button>
        <button type="button" class="ghost sm" data-trav-supprimer="${f.id}" data-nom="${esc(f.nom)}">Supprimer</button></td></tr>`).join("") + "</tbody></table>" : "";
}

async function dmTravailReporter(tid) {
  const out = $("#dm_rep_out"), fd = new FormData();
  fd.append("travail", tid);
  out.textContent = "Lecture du travail gardé… (jusqu'à une demi-minute si le logiciel est différent)";
  try { DM.report = await dmJSON(`/damos/${DM.id}/report?cible=${DM.cible.sha}`, { method: "POST", body: fd }); out.textContent = ""; dmPlanReport(); $("#dm_rep_plan").scrollIntoView({ behavior: "smooth", block: "nearest" }); }
  catch (e) { out.textContent = e.message; }
}

/* ----- Éditeur : sélection de cellules et retouches du fichier à modifier ----- */
const dmEditable = () => !!(DM.cible && DM.detail && DM.detail.adresse != null && DM.detail.valeurs.z_cible);

function dmRect() {
  const s = DM.sel;
  return s ? { r1: Math.min(s.r1, s.r2), r2: Math.max(s.r1, s.r2), k1: Math.min(s.k1, s.k2), k2: Math.max(s.k1, s.k2) } : null;
}

function dmSelection(remplir) {
  const q = dmRect();
  document.querySelectorAll("#dm_detail td[data-r]").forEach(td => {
    const r = +td.dataset.r, k = +td.dataset.k;
    td.classList.toggle("dm-sel", !!q && r >= q.r1 && r <= q.r2 && k >= q.k1 && k <= q.k2);
  });
  const info = $("#dm_ed_sel"), champ = $("#dm_ed_val");
  if (!info) return;
  const n = q ? (q.r2 - q.r1 + 1) * (q.k2 - q.k1 + 1) : 0;
  info.textContent = n > 1 ? `${n} cellules sélectionnées` : n ? "1 cellule sélectionnée" : "aucune cellule sélectionnée";
  if (remplir && q && champ) {
    const v = DM.detail.valeurs.z_cible[DM.sel.r1][DM.sel.k1];
    champ.value = n === 1 && v != null ? String(+v.toFixed(6)) : "";
    champ.focus(); champ.select();
  }
}

function dmChoisirCellule(r, k, etendre) {
  if (!dmEditable()) return;
  DM.sel = etendre && DM.sel ? { r1: DM.sel.r1, k1: DM.sel.k1, r2: r, k2: k } : { r1: r, k1: k, r2: r, k2: k };
}

function dmDeplacer(dr, dk) {
  if (!DM.sel) return;
  const c = DM.detail;
  const r = Math.max(0, Math.min(c.rows - 1, DM.sel.r1 + dr)), k = Math.max(0, Math.min(c.cols - 1, DM.sel.k1 + dk));
  DM.sel = { r1: r, k1: k, r2: r, k2: k };
  dmSelection(true);
  const td = document.querySelector(`#dm_detail td[data-r="${r}"][data-k="${k}"]`);
  if (td) td.scrollIntoView({ block: "nearest", inline: "nearest" });
}

/* Applique une opération aux cellules sélectionnées : fixer, ajouter, pct (pour cent), retablir. */
async function dmRetoucher(op) {
  const c = DM.detail, q = dmRect(), out = $("#dm_ed_out");
  if (!q) { out.textContent = "Clique d'abord une cellule."; return; }
  let x = null;
  if (op !== "retablir") {
    x = parseFloat($("#dm_ed_val").value.replace(/\s/g, "").replace(",", "."));
    if (!Number.isFinite(x)) { out.textContent = "Tape un nombre."; return; }
  }
  const z = c.valeurs.z_cible, cellules = [];
  for (let r = q.r1; r <= q.r2; r++) for (let k = q.k1; k <= q.k2; k++) {
    const v = z[r][k];
    if (op !== "fixer" && op !== "retablir" && v == null) continue;
    cellules.push([r, k, op === "retablir" ? null : op === "fixer" ? x : op === "ajouter" ? v + x : v * (1 + x / 100)]);
  }
  await dmEcrire(cellules);
}

/* ----- Confort de l'éditeur : annuler / refaire, coller un bloc, interpoler, lisser, graphique ----- */
const DM_HISTO_MAX = 100;

/* Écrit des cellules [[ligne, colonne, valeur ou null]] dans la carte ouverte et retient de quoi annuler.
   sens : undefined (retouche), "annuler" ou "refaire" (l'historique est alors tenu par l'appelant). */
async function dmEcrire(cellules, message, sens) {
  const c = DM.detail, out = $("#dm_ed_out");
  if (!cellules.length) return false;
  let confirme = DM.confirmees.has(c.i);
  if (c.statut === "deduite" && !confirme) {
    if (!confirm("La position de cette carte dans ton fichier n'est pas prouvée (« position déduite »).\nVérifie que les valeurs affichées sont bien les siennes avant de la modifier.\n\nModifier quand même ?")) return false;
    confirme = true; DM.confirmees.add(c.i);
  }
  // ce que valent ces cellules avant : leur valeur si elles sont déjà retouchées, sinon null (« rendre l'origine »)
  const z = c.valeurs.z_cible, zo = c.valeurs.z_origine;
  const avant = cellules.map(([r, k]) => [r, k, zo && z[r][k] !== zo[r][k] ? z[r][k] : null]);
  if (out) out.textContent = "…";
  try {
    const d = await postJSON(`/damos/${DM.id}/carte/${c.i}/modifier?cible=${DM.cible.sha}`, { cellules, confirme });
    if (!sens) { DM.histo.push({ i: c.i, avant, apres: cellules }); if (DM.histo.length > DM_HISTO_MAX) DM.histo.shift(); DM.refaire = []; }
    dmApresRetouche(d);
    if ($("#dm_ed_out")) $("#dm_ed_out").textContent = [message || "", d.bornees ? `${d.bornees} valeur${d.bornees > 1 ? "s" : ""} ramenée${d.bornees > 1 ? "s" : ""} à la limite de la cellule.` : ""].filter(Boolean).join(" ");
    return true;
  } catch (e) { if ($("#dm_ed_out")) $("#dm_ed_out").textContent = e.message; return false; }
}

/* ----- Retoucher les points d'un axe rangé dans le fichier ----- */
const dmAxeEditable = k => { const a = DM.detail && DM.detail.axes[k]; return !!(a && !a.fixe && a.adresse != null && DM.detail.valeurs[k + "_cible"]); };

function dmChoisirAxe(axe, rang) {
  DM.sel = null; DM.selAxe = { axe, rang };
  dmSelection(false);
  document.querySelectorAll("#dm_detail th[data-axe]").forEach(th => th.classList.toggle("dm-sel", th.dataset.axe === axe && +th.dataset.rang === rang));
  const v = DM.detail.valeurs[axe + "_cible"][rang], champ = $("#dm_ed_val");
  $("#dm_ed_sel").textContent = `point ${rang + 1} de l'axe ${axe.toUpperCase()} sélectionné`;
  champ.value = v != null ? String(+v.toFixed(6)) : ""; champ.focus(); champ.select();
}

/* Écrit des points [[rang, valeur ou null]] dans un axe de la carte ouverte ; même historique que les cellules. */
async function dmEcrireAxe(axe, points, message, sens, partage) {
  const c = DM.detail, out = $("#dm_ed_out");
  let confirme = DM.confirmees.has(c.i);
  if (c.statut === "deduite" && !confirme) {
    if (!confirm("La position de cette carte dans ton fichier n'est pas prouvée (« position déduite »).\n\nModifier quand même ?")) return false;
    confirme = true; DM.confirmees.add(c.i);
  }
  const actuel = c.valeurs[axe + "_cible"], o = c.valeurs[axe + "_origine"];
  const avant = points.map(([rang]) => [rang, o && actuel[rang] !== o[rang] ? actuel[rang] : null]);
  out.textContent = "…";
  try {
    const r = await fetch(`/damos/${DM.id}/carte/${c.i}/axe?cible=${DM.cible.sha}`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ axe, points, confirme, partage: !!partage }) });
    const d = await r.json();
    if (r.status === 409 && d.partage) {
      out.textContent = "";
      if (!confirm(`${d.a_confirmer}\n\nLe modifier déplace les points de fonctionnement de toutes ces cartes. Continuer ?`)) return false;
      return dmEcrireAxe(axe, points, message, sens, true);
    }
    if (!r.ok || d.error) throw new Error(d.error || "Retouche impossible.");
    if (!sens) { DM.histo.push({ i: c.i, axe, avant, apres: points }); if (DM.histo.length > DM_HISTO_MAX) DM.histo.shift(); DM.refaire = []; }
    const garde = DM.selAxe;
    dmApresRetouche(d);
    if (garde && $("#dm_ed_val")) dmChoisirAxe(garde.axe, garde.rang);
    if ($("#dm_ed_out")) $("#dm_ed_out").textContent = [message || `Axe ${axe.toUpperCase()} retouché.`, d.bornees ? "Valeur ramenée à la limite du point." : ""].filter(Boolean).join(" ");
    return true;
  } catch (e) { if ($("#dm_ed_out")) $("#dm_ed_out").textContent = e.message; return false; }
}

/* L'opération de la barre appliquée au point d'axe sélectionné. */
async function dmRetoucherAxe(op) {
  const { axe, rang } = DM.selAxe, v = DM.detail.valeurs[axe + "_cible"][rang], out = $("#dm_ed_out");
  if (op === "retablir") return dmEcrireAxe(axe, [[rang, null]], "Point d'axe rendu à sa valeur d'origine.");
  const x = parseFloat($("#dm_ed_val").value.replace(/\s/g, "").replace(",", "."));
  if (!Number.isFinite(x)) { out.textContent = "Tape un nombre."; return false; }
  return dmEcrireAxe(axe, [[rang, op === "fixer" ? x : op === "ajouter" ? v + x : v * (1 + x / 100)]]);
}

/* Annuler (sens "annuler") ou refaire la dernière retouche de l'éditeur, quelle que soit la carte. */
async function dmRevenir(sens) {
  const pile = sens === "annuler" ? DM.histo : DM.refaire, autre = sens === "annuler" ? DM.refaire : DM.histo;
  const pas = pile[pile.length - 1];
  if (!pas || !DM.cible) return;
  if (DM.detail == null || DM.detail.i !== pas.i) { await dmOuvrir(pas.i); if (!DM.detail || DM.detail.i !== pas.i) return; }
  pile.pop();
  const n = pas.apres.length;
  const quoi = sens === "annuler" ? pas.avant : pas.apres;
  if (pas.axe) DM.selAxe = null;
  if (await (pas.axe ? dmEcrireAxe(pas.axe, quoi, `${sens === "annuler" ? "Annulé" : "Refait"} : axe ${pas.axe.toUpperCase()}.`, sens)
                     : dmEcrire(quoi, `${sens === "annuler" ? "Annulé" : "Refait"} : ${n} cellule${n > 1 ? "s" : ""}.`, sens))) autre.push(pas);
  else pile.push(pas);
  dmHistoBoutons();
}

function dmHistoBoutons() {
  if ($("#dm_ed_annuler")) $("#dm_ed_annuler").disabled = !DM.histo.length;
  if ($("#dm_ed_refaire")) $("#dm_ed_refaire").disabled = !DM.refaire.length;
}

/* Un bloc copié d'un tableur (lignes séparées par des retours, cellules par des tabulations ou des « ; »). */
function dmBlocColle(texte) {
  const lignes = texte.replace(/\r/g, "").replace(/\n+$/, "").split("\n");
  if (lignes.length < 2 && !/[\t;]/.test(lignes[0] || "")) return null;          // une seule valeur : le collage ordinaire suffit
  const sep = lignes.some(l => l.includes("\t")) ? "\t" : ";";
  return lignes.map(l => l.split(sep).map(t => { const n = parseFloat(t.replace(/\s/g, "").replace(",", ".")); return Number.isFinite(n) ? n : null; }));
}

async function dmColler(texte) {
  const c = DM.detail, q = dmRect();
  let bloc = dmBlocColle(texte);
  if (!bloc || !q) return false;
  let note = "";
  if (bloc.length === c.rows + 1 && bloc.every(l => l.length === c.cols + 1)) { bloc = bloc.slice(1).map(l => l.slice(1)); note = " (axes du tableau copié laissés de côté)"; }
  const cellules = [];
  let hors = 0;
  bloc.forEach((ligne, dr) => ligne.forEach((v, dk) => {
    const r = q.r1 + dr, k = q.k1 + dk;
    if (v == null) return;
    if (r >= c.rows || k >= c.cols) { hors++; return; }
    cellules.push([r, k, v]);
  }));
  if (!cellules.length) { $("#dm_ed_out").textContent = "Rien à coller : le bloc ne contient pas de nombres."; return true; }
  DM.sel = { r1: q.r1, k1: q.k1, r2: Math.max(...cellules.map(x => x[0])), k2: Math.max(...cellules.map(x => x[1])) };
  await dmEcrire(cellules, `${cellules.length} cellule${cellules.length > 1 ? "s" : ""} collée${cellules.length > 1 ? "s" : ""}${note}${hors ? ` ; ${hors} hors de la carte ignorée${hors > 1 ? "s" : ""}` : ""}.`);
  return true;
}

/* Une suite croissante de nombres peut servir de règle pour interpoler ; sinon on prend le rang des cellules. */
function dmRegle(axe, n) {
  const ok = axe && axe.length >= n && axe.slice(0, n).every((v, k) => v != null && (k === 0 || v > axe[k - 1]));
  return ok ? axe : Array.from({ length: n }, (_, k) => k);
}

/* Interpole l'intérieur de la sélection entre ses bords : en ligne ou en colonne entre les deux bouts, en zone entre les quatre coins. */
async function dmInterpoler() {
  const c = DM.detail, q = dmRect(), out = $("#dm_ed_out"), z = c.valeurs.z_cible;
  if (!q) { out.textContent = "Sélectionne d'abord une zone."; return; }
  const X = dmRegle(c.valeurs.x_cible || c.valeurs.x, c.cols), Y = dmRegle(c.valeurs.y_cible || c.valeurs.y, c.rows);
  const nr = q.r2 - q.r1, nk = q.k2 - q.k1;
  if (nr + nk < 2 || (nr === 1 && nk === 1)) { out.textContent = "Sélectionne au moins trois cellules en ligne ou en colonne, ou une zone plus grande : les bords servent de repères."; return; }
  const coins = [z[q.r1][q.k1], z[q.r1][q.k2], z[q.r2][q.k1], z[q.r2][q.k2]];
  if (coins.some(v => v == null)) { out.textContent = "Un bord de la sélection n'a pas de valeur."; return; }
  const cellules = [];
  for (let r = q.r1; r <= q.r2; r++) for (let k = q.k1; k <= q.k2; k++) {
    if ((r === q.r1 || r === q.r2) && (k === q.k1 || k === q.k2)) continue;       // les coins ne bougent pas
    const u = nk ? (X[k] - X[q.k1]) / (X[q.k2] - X[q.k1]) : 0, w = nr ? (Y[r] - Y[q.r1]) / (Y[q.r2] - Y[q.r1]) : 0;
    const haut = coins[0] + (coins[1] - coins[0]) * u, bas = coins[2] + (coins[3] - coins[2]) * u;
    cellules.push([r, k, haut + (bas - haut) * w]);
  }
  await dmEcrire(cellules, `${cellules.length} cellule${cellules.length > 1 ? "s" : ""} interpolée${cellules.length > 1 ? "s" : ""} entre les ${nr && nk ? "quatre coins" : "deux bouts"}.`);
}

/* Lisse la sélection : chaque cellule se rapproche de la moyenne de ses voisines directes (haut, bas, gauche, droite). */
async function dmLisser() {
  const c = DM.detail, q = dmRect(), out = $("#dm_ed_out"), z = c.valeurs.z_cible;
  if (!q) { out.textContent = "Sélectionne d'abord une zone."; return; }
  const cellules = [];
  for (let r = q.r1; r <= q.r2; r++) for (let k = q.k1; k <= q.k2; k++) {
    const v = z[r][k];
    if (v == null) continue;
    const voisines = [[r - 1, k], [r + 1, k], [r, k - 1], [r, k + 1]].filter(([a, b]) => a >= 0 && a < c.rows && b >= 0 && b < c.cols && z[a][b] != null).map(([a, b]) => z[a][b]);
    if (voisines.length) cellules.push([r, k, (2 * v + voisines.reduce((s, x) => s + x, 0)) / (2 + voisines.length)]);
  }
  await dmEcrire(cellules, `${cellules.length} cellule${cellules.length > 1 ? "s" : ""} lissée${cellules.length > 1 ? "s" : ""}.`);
}

/* Les valeurs en courbes : une ligne de la carte par courbe, en trait plein ; en pointillé, la même avant retouche. */
function dmGraphe(c, z, zo, x, y) {
  if (c.type === "valeur" || c.cols < 2) return "";
  const L = 900, H = 280, mg = { g: 56, d: 14, h: 12, b: 26 };
  const X = dmRegle(x, c.cols), pas = Math.max(1, Math.ceil(z.length / 24)), rangs = z.map((_, r) => r).filter(r => r % pas === 0);
  let mini = Infinity, maxi = -Infinity;
  for (const m of [z, zo || z]) for (const r of rangs) for (const v of m[r]) if (v != null) { mini = Math.min(mini, v); maxi = Math.max(maxi, v); }
  if (!(maxi > mini)) { maxi = mini + 1; mini -= 1; }
  const px = k => mg.g + (X[k] - X[0]) / (X[c.cols - 1] - X[0]) * (L - mg.g - mg.d), py = v => mg.h + (maxi - v) / (maxi - mini) * (H - mg.h - mg.b);
  const trace = ligne => ligne.map((v, k) => v == null ? "" : `${px(k).toFixed(1)},${py(v).toFixed(1)}`).filter(Boolean).join(" ");
  const nombre = v => +v.toFixed(Math.abs(v) >= 100 ? 0 : 2);
  const courbes = rangs.map((r, n) => {
    const teinte = rangs.length > 1 ? Math.round(200 - 200 * n / (rangs.length - 1)) : 28, titre = y && y[r] != null ? `${nombre(y[r])}${c.axes.y && c.axes.y.unite ? " " + esc(c.axes.y.unite) : ""}` : `ligne ${r + 1}`;
    const change = zo && zo[r].some((v, k) => v !== z[r][k]);
    return (change ? `<polyline points="${trace(zo[r])}" fill="none" stroke="hsl(${teinte} 60% 55%)" stroke-width="1" stroke-dasharray="4 3" opacity=".7"/>` : "")
      + `<polyline points="${trace(z[r])}" fill="none" stroke="hsl(${teinte} 70% 58%)" stroke-width="${change ? 2 : 1.3}"><title>${titre}</title></polyline>`;
  }).join("");
  const graduations = [0, 0.25, 0.5, 0.75, 1].map(t => { const v = mini + (maxi - mini) * t, yy = py(v);
    return `<line x1="${mg.g}" x2="${L - mg.d}" y1="${yy}" y2="${yy}" stroke="currentColor" opacity=".12"/><text x="${mg.g - 6}" y="${yy + 4}" text-anchor="end" font-size="11" fill="currentColor" opacity=".7">${nombre(v)}</text>`; }).join("");
  const reperes = [0, Math.floor((c.cols - 1) / 2), c.cols - 1].filter((k, n, t) => t.indexOf(k) === n).map(k =>
    `<text x="${px(k)}" y="${H - 8}" text-anchor="${k === 0 ? "start" : k === c.cols - 1 ? "end" : "middle"}" font-size="11" fill="currentColor" opacity=".7">${nombre(X[k])}${x && X === x && c.axes.x && c.axes.x.unite ? " " + esc(c.axes.x.unite) : ""}</text>`).join("");
  return `<div class="dm-graphe"><svg viewBox="0 0 ${L} ${H}" role="img" aria-label="Valeurs de la carte en courbes">${graduations}${reperes}${courbes}</svg>
    <div class="muted small">Une courbe par ligne de la carte${pas > 1 ? ` (une ligne sur ${pas})` : ""}, du bleu (première) à l'orange (dernière) ; survole une courbe pour sa valeur d'axe.${zo ? " En pointillé : avant retouche." : ""}</div></div>`;
}

/* Après une retouche ou une annulation : la fiche, le compteur de la liste et le bandeau suivent. */
function dmApresRetouche(d) {
  DM.livre = null;                                                       // le fichier livré ne contient pas cette retouche
  if (DM.cible && DM.cible.projet) dmProjetsCharger();                    // le projet vient de recevoir la retouche
  if (DM.controle && DM.controle.source === "retouches") { DM.controle = null; dmControleAfficher(); }      // il ne décrit plus les retouches
  DM.modifs = d.modifs; DM.prepare = null;
  for (const l of DM.lignes) l[DM_C.retouches] = 0;
  for (const m of d.modifs.cartes) if (DM.lignes[m.i]) DM.lignes[m.i][DM_C.retouches] = m.cellules;
  if (d.carte) { d.carte.base_cible = DM.detail && DM.detail.base_cible; DM.detail = d.carte; }
  const liste = $("#dm_liste"), haut = liste.scrollTop, cadre = document.querySelector("#dm_detail .dm-valeurs-wrap");
  const pos = cadre ? [cadre.scrollTop, cadre.scrollLeft] : null;
  dmFiltrer(); liste.scrollTop = haut;
  dmBandeau();
  if (d.carte) {
    dmDetail();
    const neuf = document.querySelector("#dm_detail .dm-valeurs-wrap");
    if (neuf && pos) { neuf.scrollTop = pos[0]; neuf.scrollLeft = pos[1]; }
    dmSelection(false);
    if ($("#dm_ed_val")) $("#dm_ed_val").focus();
  }
}

/* Bandeau des retouches : ce qui a été modifié, préparation et téléchargement du fichier. */
/* ----- Projets de travail : le fichier à modifier, ses retouches et des notes, gardés au-delà de 48 h ----- */
const dmJour = t => t ? new Date(t * 1000).toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit", year: "numeric" }) : "";
const dmRattache = f => [f.dossier ? "dossier " + f.dossier.libelle : "", f.demande ? "demande " + f.demande.numero + " · " + f.demande.societe : ""].filter(Boolean).join(" — ");

async function dmProjetsCharger() {
  try { DM.projets = (await dmJSON("/damos/projets")).projets; } catch (e) { DM.projets = []; }
  dmProjetsAfficher();
}

function dmProjetsAfficher() {
  const liste = DM.projets || [], el = $("#dm_projets_liste");
  $("#dm_projets_n").textContent = liste.length ? `(${liste.length})` : "";
  el.innerHTML = liste.length ? `<table class="dm-table dm-rep-table"><thead><tr><th>Projet</th><th>Fichier</th><th>Damos</th><th>Rattaché à</th><th>Retouches</th><th>Modifié le</th><th></th></tr></thead><tbody>`
    + liste.map(f => `<tr class="${DM.cible && DM.cible.projet && DM.cible.projet.id === f.id ? "sel" : ""}"><td><b>${esc(f.nom)}</b>${f.notes ? `<div class="muted small dm-notes">${esc(f.notes.length > 160 ? f.notes.slice(0, 160) + "…" : f.notes)}</div>` : ""}</td>
      <td>${esc(f.fichier)} <span class="muted small">${(f.taille / 1048576).toFixed(2)} Mo</span></td>
      <td>${esc(f.damos_titre)}${f.damos_present ? "" : ' <span class="badge warn" title="Ce Damos n\'est plus dans la bibliothèque : réimporte-le pour rouvrir le projet">Damos absent</span>'}</td>
      <td>${esc(dmRattache(f)) || "—"}</td><td>${f.cellules} cellule${f.cellules > 1 ? "s" : ""}${f.cartes ? ` · ${f.cartes} carte${f.cartes > 1 ? "s" : ""}` : ""}</td><td>${dmJour(f.maj_le)}</td>
      <td class="dm-projet-actions"><button type="button" class="sm" data-projet-ouvrir="${f.id}" ${f.damos_present ? "" : "disabled"}>Ouvrir</button>
        <button type="button" class="ghost sm" data-projet-supprimer="${f.id}" data-nom="${esc(f.nom)}">Supprimer</button></td></tr>`).join("") + "</tbody></table>"
    : '<div class="muted small">Aucun projet enregistré. Dépose un fichier à modifier, puis « Enregistrer comme projet de travail ».</div>';
}

/* Sous le bilan du fichier : son projet de travail (nom, notes, dossier), ou de quoi en faire un. */
function dmProjetLigne() {
  const el = $("#dm_projet");
  el.classList.toggle("hidden", !DM.cible);
  if (!DM.cible) { el.innerHTML = ""; return; }
  const f = DM.cible.projet, ouvert = DM.projetOuvert;
  el.innerHTML = `<details ${ouvert ? "open" : ""}><summary>${f
      ? `Projet de travail : <b>${esc(f.nom)}</b> <span class="badge ok">gardé</span> <span class="muted small">chaque retouche y est enregistrée${dmRattache(f) ? " · " + esc(dmRattache(f)) : ""}</span>`
      : 'Projet de travail : aucun <span class="muted small">— ce fichier et ses retouches seront effacés 48 h après le dépôt</span>'}</summary>
    <div class="patch-row dm-projet-form">
      <label>Nom <input type="text" id="dm_pj_nom" maxlength="120" value="${esc(f ? f.nom : DM.cible.nom.replace(/\.[A-Za-z0-9]{1,8}$/, ""))}"></label>
      <label>Dossier de l'atelier <select id="dm_pj_dossier"><option value="">— aucun —</option>${f && f.dossier ? `<option value="${f.dossier.id}" selected>${esc(f.dossier.libelle)}</option>` : ""}</select></label>
    </div>
    <label class="dm-projet-notes">Notes <textarea id="dm_pj_notes" rows="3" maxlength="5000" placeholder="Ce qui a été fait, ce qu'il reste à voir, le retour du client…">${esc(f ? f.notes : "")}</textarea></label>
    <div class="patch-row"><button type="button" id="dm_pj_enregistrer">${f ? "Enregistrer le nom, les notes et le dossier" : "Enregistrer comme projet de travail"}</button>
      <span id="dm_pj_out" class="muted small">${esc(DM.projetMessage || "")}</span></div></details>`;
  DM.projetMessage = "";
  if (ouvert) dmProjetDossiers();
}

/* La liste des dossiers de l'atelier, chargée quand on déplie le projet. */
async function dmProjetDossiers() {
  const sel = $("#dm_pj_dossier");
  if (!sel || sel.dataset.charge) return;
  sel.dataset.charge = "1";
  try {
    const choisi = sel.value, d = await dmJSON("/dossiers");
    sel.innerHTML = '<option value="">— aucun —</option>' + d.dossiers.slice(0, 500).map(x =>
      `<option value="${x.id}">${esc([x.client_name || x.company, x.plate, x.vehicle_label].filter(Boolean).join(" · ") || "dossier " + x.id)}</option>`).join("");
    sel.value = choisi;
    if (choisi && sel.value !== choisi) { sel.insertAdjacentHTML("beforeend", `<option value="${choisi}">dossier ${choisi}</option>`); sel.value = choisi; }
  } catch (e) { /* pas de dossiers d'atelier ici : le projet s'enregistre sans */ }
}

async function dmProjetEnregistrer() {
  const out = $("#dm_pj_out");
  try {
    const d = await postJSON(`/damos/${DM.id}/projet?cible=${DM.cible.sha}`, { fichier: DM.cible.nom, nom: $("#dm_pj_nom").value, notes: $("#dm_pj_notes").value,
      dossier_id: +$("#dm_pj_dossier").value || null });
    DM.projetMessage = DM.cible.projet ? "Enregistré." : "Projet créé : ce travail est gardé, chaque retouche y sera enregistrée.";
    DM.cible.projet = d.projet; DM.projetOuvert = true;
    dmProjetLigne(); dmProjetsCharger();
  } catch (e) { out.textContent = e.message; }
}

async function dmProjetOuvrir(pid) {
  const el = $("#dm_projets_n");
  try {
    const d = await postJSON(`/damos/projets/${pid}/ouvrir`, {});
    if (DM.id !== d.projet.damos) { $("#dm_sel").value = d.projet.damos; await dmChoisir(); }
    $("#dm_projets_bloc").open = false; DM.projetOuvert = false; $("#dm_trouves").innerHTML = "";
    const fd = new FormData(); fd.append("sha", d.cible.sha); fd.append("nom", d.cible.nom);
    await dmAnalyser(fd);
  } catch (e) { el.textContent = "— " + e.message; }
}

/* Les Damos de la bibliothèque qui ressemblent à un fichier déposé, avec un bouton « Utiliser » pour chacun. */
function dmRessemblants(d) {
  const bons = d.damos.filter(x => x.score >= 10);
  return bons.length ? `<div class="muted small">Damos qui ressemblent à <b>${esc(d.cible.nom)}</b> — part des repères du Damos retrouvés dans le fichier :</div>` + bons.map(x =>
    `<div><button type="button" class="${x.id === bons[0].id ? "" : "ghost"} sm" data-damos="${x.id}" data-sha="${d.cible.sha}" data-nom="${esc(d.cible.nom)}">Utiliser</button>
      <b>${esc(x.titre)}</b> — ${x.score} % <span class="muted small">(${x.trouves} repères sur ${x.blocs})
      ${x.score >= 97 ? "· même logiciel" : x.score >= 50 ? "· même calculateur, autre version du logiciel" : "· ressemblance partielle"}</span></div>`).join("")
    : `<span class="muted small">Aucun Damos de la bibliothèque ne correspond à ${esc(d.cible.nom)}${d.damos.length ? "" : " (la bibliothèque est vide)"}.</span>`;
}

/* ----- Fileservice : le fichier d'une demande ouvert dans l'éditeur, puis le fichier retouché livré dans la demande ----- */
const dmDemandeTexte = l => `${esc(l.numero)} · ${esc(l.societe)}${l.prestations ? " · " + esc(l.prestations) : ""}`;

/* d : la réponse de /fs/demandes/<id>/damos (ou /enligne/…) — le fichier est déjà déposé et lié à sa demande. */
async function dmDepuisDemande(d) {
  DM_SANS_CHARGER = true; showView("damos"); DM_SANS_CHARGER = false;
  const meilleur = d.damos.find(x => x.score >= 50);
  await loadDamos(meilleur ? meilleur.id : undefined);
  $("#dm_trouves").innerHTML = `<div class="dm-demande">Demande <b>${dmDemandeTexte(d.demande)}</b></div>` + dmRessemblants(d)
    + (meilleur ? "" : '<div class="muted small">Aucun Damos de ce calculateur dans la bibliothèque : importe-le, puis rouvre la demande dans l\'éditeur.</div>');
  if (!meilleur || !$("#dm_corps") || $("#dm_corps").classList.contains("hidden")) return;
  if (DM.id !== meilleur.id) { $("#dm_sel").value = meilleur.id; await dmChoisir(); }
  const fd = new FormData(); fd.append("sha", d.cible.sha); fd.append("nom", d.cible.nom);
  await dmAnalyser(fd);
}

/* Retour à la demande d'où vient le fichier à modifier. */
function dmVersDemande(l) {
  if (l.origine === "enligne") { showView("enligne"); if (typeof ouvrirEl === "function") ouvrirEl(l.did); }
  else { showView("fs"); openFs(l.did); }
}

async function dmLivrer(confirme) {
  const l = DM.cible.demande, out = $("#dm_prep_out"), b = $("#dm_livrer");
  if (!confirme && !confirm(`Livrer le fichier retouché dans la demande ${l.numero} (${l.societe}) ?\n\nLe client est prévenu par e-mail.`)) return;
  if (b) b.disabled = true;
  out.textContent = "Contrôle et livraison…";
  try {
    const r = await fetch(`/damos/${DM.id}/modifs/livrer?cible=${DM.cible.sha}`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ note: ($("#dm_liv_note") || {}).value || "", confirme: !!confirme }) });
    const d = await r.json();
    if (r.status === 409 && d.a_confirmer) {
      out.textContent = "";
      if (confirm("Avant de livrer :\n\n— " + d.a_confirmer.join("\n— ") + "\n\nLivrer quand même ? La note visible du client dira que les checksums sont à corriger s'ils ne le sont pas.")) return dmLivrer(true);
      out.textContent = "Livraison annulée."; if (b) b.disabled = false; return;
    }
    if (!r.ok || d.error) throw new Error(d.error || "Livraison impossible.");
    DM.livre = { version: d.version, mail: d.mail || "", nom: d.nom };
    dmBandeau();
  } catch (e) { out.textContent = e.message; if (b) b.disabled = false; }
}

/* ----- Contrôle avant envoi : ce que les retouches (ou un fichier retouché ailleurs) ont de remarquable ----- */
const DM_NIVEAUX = { ok: ["ok", "sans remarque"], attention: ["warn", "à regarder"], alerte: ["danger", "alerte"] };

async function dmControler(autre) {
  const el = $("#dm_controle");
  el.classList.remove("hidden");
  el.innerHTML = `<span class="muted small">Contrôle${autre ? " du second fichier (checksums compris : jusqu'à une demi-minute)" : ""}…</span>`;
  try {
    DM.controle = await postJSON(`/damos/${DM.id}/controle?cible=${DM.cible.sha}` + (autre ? `&autre=${DM.autre.sha}` : ""), { nom: DM.cible.nom, nom_autre: autre ? DM.autre.nom : "" });
    dmControleAfficher();
  } catch (e) { DM.controle = null; el.innerHTML = `<span class="muted small">${esc(e.message)}</span> <button type="button" class="ghost sm" id="dm_ctl_fermer">Fermer</button>`; }
}

function dmControleAfficher() {
  const d = DM.controle, el = $("#dm_controle");
  el.classList.toggle("hidden", !d);
  if (!d) { el.innerHTML = ""; return; }
  const verdict = d.alertes ? ["danger", `${d.alertes} alerte${d.alertes > 1 ? "s" : ""}`] : d.attentions ? ["warn", `${d.attentions} point${d.attentions > 1 ? "s" : ""} à regarder`] : ["ok", "rien à signaler"];
  const ordre = { alerte: 0, attention: 1, ok: 2 };
  const ecart = c => (c.ecart_min === c.ecart_max ? dmSigne(c.ecart_min) : `${dmSigne(c.ecart_min)} à ${dmSigne(c.ecart_max)}`) + (c.unite ? " " + esc(c.unite) : "")
    + (c.pct_min == null ? "" : ` <span class="muted small">(${dmPct(c.pct_min) === dmPct(c.pct_max) ? dmPct(c.pct_min) : `${dmPct(c.pct_min)} à ${dmPct(c.pct_max)}`})</span>`);
  el.innerHTML = `<div class="dm-ctl-tete"><b>Contrôle avant envoi</b> ${d.source === "autre" ? `— ${esc(DM.autre ? DM.autre.nom : "second fichier")} comparé à ${esc(DM.cible.nom)}` : "— retouches de " + esc(DM.cible.nom)}
      <span class="badge ${verdict[0]}">${verdict[1]}</span>
      <button type="button" class="ghost sm" id="dm_ctl_copier">Copier le résumé</button>
      <button type="button" class="ghost sm" id="dm_ctl_txt">Télécharger le résumé (.txt)</button>
      <button type="button" class="ghost sm" id="dm_ctl_fermer">Fermer</button> <span id="dm_ctl_out" class="muted small"></span></div>
    <div class="dm-ctl-points">` + [...d.points].sort((a, b) => ordre[a.niveau] - ordre[b.niveau]).map(x =>
      `<div><span class="badge ${DM_NIVEAUX[x.niveau][0]}">${DM_NIVEAUX[x.niveau][1]}</span> <b>${esc(x.titre)}</b> — ${esc(x.detail)}</div>`).join("") + `</div>`
    + (d.cartes.length ? `<details ${d.cartes.length <= 12 ? "open" : ""}><summary class="muted small">Les ${d.cartes.length} carte${d.cartes.length > 1 ? "s" : ""} retouchée${d.cartes.length > 1 ? "s" : ""}</summary>
      <table class="dm-table dm-rep-table"><thead><tr><th>Carte</th><th>Description</th><th>Cellules</th><th>Écart</th><th>Valeurs après</th><th>Remarques</th></tr></thead><tbody>`
      + d.cartes.map(c => `<tr><td class="dm-nom"><a href="#" data-ouvrir-carte="${c.i}">${esc(c.nom)}</a></td><td>${esc(c.desc)}</td><td>${c.cellules} / ${c.total}</td>
        <td class="dm-adr">${ecart(c)}</td><td class="dm-adr">${c.apres_min == null ? "—" : c.apres_min === c.apres_max ? +c.apres_min.toFixed(4) : `${+c.apres_min.toFixed(4)} à ${+c.apres_max.toFixed(4)}`}</td>
        <td>${[c.a_la_limite ? `<span class="badge warn" title="Cellules à la plus petite ou la plus grande valeur possible">${c.a_la_limite} en butée</span>` : "",
          c.forts ? `<span class="badge warn">${c.forts} au-delà de 50 %</span>` : "", c.signe ? `<span class="badge warn">${c.signe} changent de signe</span>` : "",
          c.position === "deduite" ? '<span class="badge">position déduite</span>' : c.position === "manuel" ? '<span class="badge">placée à la main</span>' : "",
          c.partage.length ? `<span class="badge warn" title="${esc(c.partage.join(", "))}">chevauche ${esc(c.partage[0])}</span>` : ""].filter(Boolean).join(" ")}</td></tr>`).join("")
      + "</tbody></table></details>" : "");
}

function dmBandeau() {
  const el = $("#dm_modifs");
  el.classList.toggle("hidden", !DM.cible);
  if (!DM.cible) return;
  const m = DM.modifs || { cellules: 0, cartes: [] };
  if (!m.cellules) {
    el.innerHTML = `<span class="muted small"><b>Éditeur</b> — ouvre une carte retrouvée, clique une cellule et tape sa nouvelle valeur. Ton fichier déposé n'est jamais modifié : tu télécharges une copie retouchée.</span>`;
    return;
  }
  const p = DM.prepare;
  const nom = DM.cible.nom.replace(/(\.[A-Za-z0-9]{1,8})?$/, "_modifie$1").replace(/^_modifie$/, "fichier_modifie.bin");
  el.innerHTML = `<div><b>${m.cellules} cellule${m.cellules > 1 ? "s" : ""} retouchée${m.cellules > 1 ? "s" : ""}</b> dans ${m.cartes.length} carte${m.cartes.length > 1 ? "s" : ""} :
      ${m.cartes.slice(0, 12).map(x => `<button type="button" class="ghost sm" data-ouvrir="${x.i}" title="${x.cellules} cellule(s)">${esc(x.nom)}</button>`).join(" ")}${m.cartes.length > 12 ? ` <span class="muted small">et ${m.cartes.length - 12} autres (filtre « Retouchées »)</span>` : ""}</div>
    <div class="patch-row">
      <button type="button" id="dm_preparer">Préparer le fichier modifié</button>
      <button type="button" class="ghost sm" id="dm_garder_travail" title="Garde ces retouches comme un travail : elles se reporteront d'un clic sur les prochains fichiers de ce calculateur">Garder comme travail</button>
      <button type="button" class="ghost" id="dm_controler" title="Axes, valeurs en butée, écarts forts, octets hors des cartes, checksums — et un résumé pour le dossier">Contrôler avant envoi</button>
      <a class="btn ghost sm" target="_blank" rel="noopener" href="/damos/${DM.id}/modifs/rapport?cible=${DM.cible.sha}&nom=${encodeURIComponent(DM.cible.nom)}" title="Le détail des retouches, cellule par cellule, avec le contrôle avant envoi : à imprimer ou à enregistrer en PDF">Rapport</a>
      <a class="btn ghost sm" href="/damos/${DM.id}/modifs/rapport.csv?cible=${DM.cible.sha}&nom=${encodeURIComponent(DM.cible.nom)}" title="Les mêmes retouches, cellule par cellule, pour un tableur">Rapport CSV</a>
      <button type="button" class="ghost sm" id="dm_tout_annuler">Tout annuler</button>
      <span id="dm_prep_out" class="muted small">${p ? "" : "Le fichier d'origine reste intact."}</span>
    </div>
    ${p ? `<div class="dm-prepare"><span class="badge ${p.checksum.pret ? "ok" : "warn"}">${p.checksum.pret ? "checksums corrigés" : "checksums à vérifier"}</span>
      ${esc(p.checksum.note || "")} <a class="btn" href="/damos/${DM.id}/modifs/fichier?cible=${DM.cible.sha}&nom=${encodeURIComponent(DM.cible.nom)}">Télécharger ${esc(nom)}</a>
      <span class="muted small">${(p.taille / 1048576).toFixed(2)} Mo${p.forme === "hex" ? " · HEX" : p.forme === "srec" ? " · S-Record" : ""}</span></div>` : ""}
    ${p && DM.cible.demande ? (DM.livre
      ? `<div class="dm-prepare"><span class="badge ok">livré (v${DM.livre.version})</span> ${esc(DM.livre.nom)} dans la demande ${esc(DM.cible.demande.numero)}. ${esc(DM.livre.mail)}
          <button type="button" class="ghost sm" id="dm_vers_demande2">Voir la demande</button></div>`
      : `<div class="patch-row dm-livrer"><input type="text" id="dm_liv_note" placeholder="note visible par le client (optionnel)" maxlength="300">
          <button type="button" id="dm_livrer" title="Le contrôle avant envoi est refait ; le client est prévenu par e-mail">Livrer dans la demande ${esc(DM.cible.demande.numero)}</button></div>`) : ""}`;
}

function dmDetail() {
  const c = DM.detail, v = c.valeurs;
  const zF = v.z_cible, zO = v.z_origine || v.z_cible;              // fichier (retouché s'il l'est), fichier d'origine
  const fichier = DM.vue !== "damos" && zF;
  const zA = v.z_autre || null;                                    // le second fichier, s'il y a une comparaison
  if ((DM.vue === "autre" || DM.vue === "ecart_autre") && !zA) DM.vue = "fichier";
  const z = DM.vue === "damos" || !zF ? v.z : DM.vue === "autre" ? zA : zF;
  const x = (fichier && v.x_cible) || v.x, y = (fichier && v.y_cible) || v.y;
  const ecart = (DM.vue === "ecart" || DM.vue === "origine" || DM.vue === "ecart_autre") && zF;
  const refEcart = DM.vue === "origine" ? zO : DM.vue === "ecart_autre" ? zF : v.z;
  const editable = dmEditable();
  let mini = Infinity, maxi = -Infinity;
  for (const ligne of z) for (const n of ligne) { if (n == null) continue; if (n < mini) mini = n; if (n > maxi) maxi = n; }
  let differentes = 0, retouchees = 0, autres = 0;
  const cellule = (r, k) => {
    const n = z[r][k], ref = v.z[r][k], f = zF ? zF[r][k] : null, o = zO ? zO[r][k] : null;
    const differe = f != null && f !== ref, retouche = !!v.z_origine && f !== o;
    if (differe) differentes++;
    if (retouche) retouchees++;
    const a = zA ? zA[r][k] : null, autre = zA != null && a !== f;
    if (autre) autres++;
    const t = n == null ? null : maxi > mini ? (n - mini) / (maxi - mini) : 0.5;
    const base = ecart ? refEcart[r][k] : null, val = DM.vue === "ecart_autre" ? a : f;
    const texte = ecart ? (val != null && base != null && val !== base ? (val - base > 0 ? "+" : "") + dmNombre(val - base, Math.max(c.decimales, 1)) : "·") : dmNombre(n, c.decimales);
    const bulle = [retouche ? `origine : ${dmNombre(o, c.decimales)}` : "", differe ? `Damos : ${dmNombre(ref, c.decimales)}` : "",
      autre ? `fichier : ${dmNombre(f, c.decimales)} · autre fichier : ${dmNombre(a, c.decimales)}` : ""].filter(Boolean).join(" · ");
    return `<td data-r="${r}" data-k="${k}" class="${differe ? "dm-diff" : ""}${retouche ? " dm-ret" : ""}${autre && (DM.vue === "autre" || DM.vue === "ecart_autre") ? " dm-autre" : ""}" style="background:hsla(${Math.round(210 - 210 * (t || 0))},70%,45%,${ecart || t == null ? 0 : .28})"
      title="${bulle}">${texte}</td>`;
  };
  const ax = c.axes.x, ay = c.axes.y;
  // un point d'axe se retouche s'il est rangé dans le fichier et qu'on regarde le fichier
  const axeEd = (k, rang) => {
    if (!editable || !fichier || !dmAxeEditable(k)) return "";
    const o = v[k + "_origine"], actuel = v[k + "_cible"];
    return ` data-axe="${k}" data-rang="${rang}" class="dm-axe-ed${o && o[rang] !== actuel[rang] ? " dm-ret" : ""}" title="${o && o[rang] !== actuel[rang] ? "Point retouché — avant : " + dmNombre(o[rang], c.axes[k].decimales) + ". " : ""}Clique pour retoucher ce point de l'axe ${k.toUpperCase()}"`;
  };
  let table = "";
  if (c.type === "valeur") {
    table = `<table class="dm-valeurs${editable ? " dm-editable" : ""}"><tbody><tr>${cellule(0, 0)}</tr></tbody></table>`;
  } else {
    const tete = `<tr><th class="dm-coin">${ay ? esc(ay.unite || "Y") + " \\ " : ""}${esc((ax && ax.unite) || "X")}</th>`
      + Array.from({ length: c.cols }, (_, k) => `<th${axeEd("x", k)}>${x ? dmNombre(x[k], ax ? ax.decimales : 0) : k + 1}</th>`).join("") + "</tr>";
    table = `<table class="dm-valeurs${editable ? " dm-editable" : ""}"><thead>${tete}</thead><tbody>` + z.map((ligne, r) =>
      `<tr><th${c.type === "carte" ? axeEd("y", r) : ""}>${c.type === "carte" ? (y ? dmNombre(y[r], ay ? ay.decimales : 0) : r + 1) : esc(c.unite || "valeur")}</th>${ligne.map((_, k) => cellule(r, k)).join("")}</tr>`).join("") + "</tbody></table>";
  }
  const axe = (nom, a) => a ? `<div>Axe ${nom}${a.nom ? " (" + esc(a.nom) + ")" : ""} : ${a.fixe ? "valeurs fixes du projet" : `Damos ${dmPrincipale(a.adresse_damos)}${dmWinols(a.adresse_damos)}`
    + (DM.cible ? ` → fichier <b>${dmPrincipale(a.adresse, true)}</b>${dmWinols(a.adresse, true)}` + (a.statut && a.statut !== "identique" ? ` <span class="badge ${DM_STATUTS[a.statut][0]}">${DM_STATUTS[a.statut][1]}</span>` : "") : "")}${a.unite ? " · " + esc(a.unite) : ""}${a.facteur !== 1 ? " · facteur " + a.facteur : ""}</div>` : "";
  const st = DM_STATUTS[c.statut];
  const limites = c.mini != null && c.maxi != null ? ` Valeurs possibles : de ${dmNombre(c.mini, c.decimales)} à ${dmNombre(c.maxi, c.decimales)}${c.pas && c.pas !== 1 ? `, par pas de ${+c.pas.toPrecision(6)}` : ""}.` : "";
  $("#dm_detail").innerHTML = `
    <h3 class="dm-titre">${esc(c.nom)}</h3>
    <div class="dm-desc">${dmDescDetail(c)}${c.dossier ? ` <span class="muted small">· ${esc(c.dossier)}</span>` : ""}</div>
    <div class="dm-favs" id="dm_favs">${dmFavorisPuces()}</div>
    ${DM.cible ? `<div class="dm-statut">${st ? `<span class="badge ${st[0]}">${st[1]}</span>` : ""} ${DM_EXPLICATIONS[c.statut] || ""}
      ${c.adresse != null && c.statut !== "identique" ? `<span class="muted small">Confiance ${c.confiance} / 100.</span>` : ""}</div>` : ""}
    <div class="dm-faits">
      <div>${c.type === "carte" ? `Carte ${c.cols} × ${c.rows}` : c.type === "courbe" ? `Courbe de ${c.cols} points` : "Valeur seule"} · ${c.flottant ? "nombres à virgule sur 32 bits" : `cellules de ${c.taille * 8} bits ${c.signe ? "signées" : "non signées"}`}, ${c.gros_boutiste ? "gros" : "petit"}-boutiste${c.masque ? ` · seuls les bits 0x${c.masque.toString(16).toUpperCase()} comptent` : ""}
        · ${c.unite ? esc(c.unite) + " · " : ""}facteur ${c.facteur}${c.decalage ? " · décalage " + c.decalage : ""}</div>
      <div>Données : Damos ${dmPrincipale(c.adresse_damos)}${dmWinols(c.adresse_damos)}${DM.cible ? ` → fichier <b class="dm-adresse">${dmPrincipale(c.adresse, true)}</b>${dmWinols(c.adresse, true)}` : ""}
        ${c.adresse != null ? `<button type="button" class="ghost sm" id="dm_copie_adr" title="Copier l'adresse dans le fichier">Copier</button>` : ""}</div>
      ${axe("X", ax)}${axe("Y", ay)}
    </div>
    <div class="patch-row dm-vues">
      ${zF ? `<button type="button" class="${DM.vue === "fichier" ? "" : "ghost"} sm" data-vue="fichier">Valeurs du fichier</button>
        <button type="button" class="${DM.vue === "damos" ? "" : "ghost"} sm" data-vue="damos">Valeurs du Damos</button>
        <button type="button" class="${DM.vue === "ecart" ? "" : "ghost"} sm" data-vue="ecart" data-compte="damos">Écart avec le Damos</button>
        <button type="button" class="${DM.vue === "origine" ? "" : "ghost"} sm" data-vue="origine" data-compte="origine">Écart avec l'origine</button>
        ${zA ? `<button type="button" class="${DM.vue === "autre" ? "" : "ghost"} sm" data-vue="autre">Autre fichier</button>
          <button type="button" class="${DM.vue === "ecart_autre" ? "" : "ghost"} sm" data-vue="ecart_autre" data-compte="autre">Écart avec l'autre fichier</button>` : ""}` : ""}
      <button type="button" class="ghost sm" id="dm_copie_tab">Copier le tableau</button>
      ${c.type !== "valeur" && c.cols > 1 ? `<button type="button" class="${DM.graphe ? "" : "ghost"} sm" id="dm_graphe" title="Affiche les valeurs en courbes sous le tableau">Graphique</button>` : ""}
      <span id="dm_copie_out" class="muted small"></span>
    </div>
    ${editable ? `<div class="patch-row dm-edit">
        <input id="dm_ed_val" inputmode="decimal" placeholder="valeur" autocomplete="off" size="10">
        <button type="button" class="sm" data-op="fixer" title="Donner cette valeur aux cellules sélectionnées (Entrée)">= Fixer</button>
        <button type="button" class="ghost sm" data-op="ajouter" title="Ajouter cette valeur (négative pour retrancher)">+ Ajouter</button>
        <button type="button" class="ghost sm" data-op="pct" title="Augmenter de ce pourcentage (négatif pour diminuer)">± %</button>
        <button type="button" class="ghost sm" data-op="retablir" title="Rendre aux cellules sélectionnées leur valeur d'origine">Rétablir la sélection</button>
        <button type="button" class="ghost sm" id="dm_ed_carte" ${c.retouches ? "" : "disabled"}>Rétablir la carte</button>
        <button type="button" class="ghost sm" id="dm_ed_interpoler" title="Recalcule l'intérieur de la sélection entre ses bords : entre les deux bouts d'une ligne ou d'une colonne, entre les quatre coins d'une zone (en suivant les axes)">Interpoler</button>
        <button type="button" class="ghost sm" id="dm_ed_lisser" title="Rapproche chaque cellule sélectionnée de la moyenne de ses voisines">Lisser</button>
        <button type="button" class="ghost sm" id="dm_ed_annuler" title="Annuler la dernière retouche (Ctrl+Z)" ${DM.histo.length ? "" : "disabled"}>↶ Annuler</button>
        <button type="button" class="ghost sm" id="dm_ed_refaire" title="Refaire (Ctrl+Y)" ${DM.refaire.length ? "" : "disabled"}>↷ Refaire</button>
        <span id="dm_ed_sel" class="muted small"></span> <span id="dm_ed_out" class="muted small"></span>
      </div>
      <div class="muted small dm-aide">Clique une cellule (glisse ou Maj+clic pour une zone), tape la valeur puis Entrée. Flèches haut/bas et Tab pour passer à la cellule voisine. Ctrl+V colle un bloc copié d'un tableur à partir de la cellule choisie ; Ctrl+Z annule, Ctrl+Y refait.${dmAxeEditable("x") || dmAxeEditable("y") ? " Un point d'axe se retouche de la même façon : clique-le dans l'en-tête." : ""}${limites}
        Les cellules retouchées sont sur fond orange ; celles qui diffèrent du Damos sont encadrées.</div>` : DM.cible && c.adresse == null ? '<div class="muted small dm-aide">Carte non retrouvée dans ton fichier : elle ne peut pas être modifiée ici.</div>' : ""}
    <div class="dm-valeurs-wrap">${table}</div>
    ${DM.graphe && !ecart ? dmGraphe(c, z, fichier && DM.vue === "fichier" && v.z_origine ? zO : null, x, y) : ""}
    ${dmRecalBloc()}`;
  for (const b of document.querySelectorAll("#dm_detail [data-compte]")) {
    const n = b.dataset.compte === "damos" ? differentes : b.dataset.compte === "autre" ? autres : retouchees;
    b.textContent += ` (${n} cellule${n > 1 ? "s" : ""})`;
    b.disabled = !n;
  }
  dmSelection(false);
}

function dmCopier(texte, message) {
  const fin = () => { $("#dm_copie_out").textContent = message; setTimeout(() => { if ($("#dm_copie_out")) $("#dm_copie_out").textContent = ""; }, 2500); };
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(texte).then(fin, () => { $("#dm_copie_out").textContent = "Copie refusée par le navigateur."; });
  else $("#dm_copie_out").textContent = "Copie indisponible dans ce navigateur.";
}

if ($("#dm_sel")) {
  $("#dm_sel").onchange = dmChoisir;
  $("#dm_q").oninput = dmFiltrer;
  for (const id of ["dm_type", "dm_statut", "dm_dossier", "dm_favoris"]) $("#" + id).onchange = dmFiltrer;
  $("#dm_fav_demande").addEventListener("click", e => {
    const b = e.target.closest("button[data-fav]");
    if (!b) return;
    $("#dm_favoris").value = b.dataset.fav; $("#dm_q").value = ""; $("#dm_type").value = ""; $("#dm_statut").value = ""; $("#dm_dossier").value = "";
    dmFiltrer();
  });
  $("#dm_count").addEventListener("change", e => { if (e.target.id === "dm_fav_lot") DM.favLotChoix = e.target.value; });
  $("#dm_detail").addEventListener("click", e => {
    const b = e.target.closest("button.dm-fav");
    if (b && DM.carte != null) dmFavori(b.dataset.p, [DM.carte], !b.classList.contains("on"));
  });
  try { DM.winols = localStorage.getItem("dm_winols") === "1"; } catch (e) { /* stockage indisponible */ }
  $("#dm_winols").checked = DM.winols;
  $("#dm_winols").onchange = e => {
    DM.winols = e.target.checked;
    try { localStorage.setItem("dm_winols", DM.winols ? "1" : "0"); } catch (err) { /* stockage indisponible */ }
    dmFiltrer();
  };
  $("#dm_count").addEventListener("click", e => {
    if (e.target.id === "dm_fav_lot_ok" && DM.favLot) return void dmFavori($("#dm_fav_lot").value, DM.favLot, true);
    if (e.target.id === "dm_fav_lot_retirer" && DM.favLot) {
      const p = $("#dm_favoris").value, n = DM.favLot.length;
      if (confirm(`Retirer ${n > 1 ? `ces ${n} cartes` : "cette carte"} des favoris « ${p} » ? Elles en sortent pour tous les Damos qui les nomment pareil.`)) dmFavori(p, DM.favLot, false);
      return;
    }
    if (e.target.id !== "dm_tout") return;
    for (const id of ["dm_type", "dm_statut", "dm_dossier", "dm_favoris"]) $("#" + id).value = "";
    dmFiltrer();
  });
  $("#dm_liste").addEventListener("click", e => { const tr = e.target.closest("tr[data-i]"); if (tr) dmOuvrir(+tr.dataset.i); });
  $("#dm_trad_ok").onchange = async e => {
    try {
      const r = await postJSON("/damos/traduction/reglage", { autorisee: e.target.checked });
      DM.tradReglage = r.traduction;
      if (DM.trad) { DM.trad.autorisee = r.traduction.autorisee; DM.trad.cle = r.traduction.cle; }
      $("#dm_trad_out").textContent = "";
    } catch (err) { $("#dm_trad_out").textContent = err.message; }
    dmTradBarre();
  };
  $("#dm_trad_voir").onchange = e => {
    if (!DM.trad) return;
    DM.trad.voir = e.target.checked;
    try { localStorage.setItem("dm_trad_voir", DM.trad.voir ? "1" : "0"); } catch (err) { /* stockage indisponible */ }
    dmFiltrer();
    if (DM.detail && DM.carte != null) dmDetail();
  };
  $("#dm_trad_vues").onclick = () => dmTraduire(DM.vus || []);
  $("#dm_trad_tout").onclick = () => dmTraduire(DM.lignes.map(l => l[DM_C.i]));
  $("#dm_trad_stop").onclick = () => { DM.tradStop = true; };
  $("#dm_enligne").onchange = async e => {
    try { await postJSON("/damos/reglage", { en_ligne: e.target.checked }); DM.charge = false; loadDamos(); }
    catch (err) { e.target.checked = !e.target.checked; $("#dm_out").textContent = err.message; }
  };
  $("#dm_import").onclick = async () => {
    const fichiers = [...$("#dm_ols").files];
    if (!fichiers.length) { $("#dm_out").textContent = "Choisis un projet .ols, ou une description .a2l avec son fichier de mémoire."; return; }
    if (fichiers.length > 2) { $("#dm_out").textContent = "Deux fichiers au plus : la description .a2l et sa mémoire (.hex, .s19 ou .bin)."; return; }
    const fd = new FormData();
    for (const f of fichiers) fd.append("fichier", f);
    $("#dm_out").textContent = "Lecture… (quelques secondes pour un gros Damos, plus le temps d'envoi)"; $("#dm_import").disabled = true;
    try {
      const m = await dmJSON("/damos/importer", { method: "POST", body: fd });
      $("#dm_ols").value = ""; DM.charge = false;
      await loadDamos(m.id);
      $("#dm_out").innerHTML = `<span class="badge ok">importé</span> ${esc(m.titre)}`;
    } catch (e) { $("#dm_out").textContent = e.message; }
    $("#dm_import").disabled = false;
  };
  $("#dm_suppr").onclick = async () => {
    const m = DM.liste.find(x => x.id === DM.id);
    if (!m || !confirm(`Supprimer le Damos « ${m.titre} » de la bibliothèque ?\nLe projet .ols d'origine reste chez toi : tu pourras le réimporter.`)) return;
    try { await postJSON(`/damos/${DM.id}/supprimer`, {}); DM.charge = false; DM.id = ""; loadDamos(); }
    catch (e) { $("#dm_out").textContent = e.message; }
  };
  $("#dm_analyser").onclick = () => {
    const f = $("#dm_fichier").files[0];
    if (!f) { $("#dm_out").textContent = "Choisis le fichier à modifier."; return; }
    const fd = new FormData(); fd.append("fichier", f);
    dmAnalyser(fd);
  };
  $("#dm_trouver").onclick = async () => {
    const f = $("#dm_fichier").files[0], out = $("#dm_trouves");
    if (!f) { $("#dm_out").textContent = "Choisis d'abord le fichier du véhicule."; return; }
    const fd = new FormData(); fd.append("fichier", f);
    out.innerHTML = '<span class="muted small">Comparaison avec les Damos de la bibliothèque…</span>'; $("#dm_trouver").disabled = true;
    try {
      const d = await dmJSON("/damos/reconnaitre", { method: "POST", body: fd });
      out.innerHTML = dmRessemblants(d);
    } catch (e) { out.textContent = e.message; }
    $("#dm_trouver").disabled = false;
  };
  $("#dm_trouves").addEventListener("click", async e => {
    const b = e.target.closest("[data-damos]");
    if (!b) return;
    $("#dm_sel").value = b.dataset.damos;
    await dmChoisir();
    const fd = new FormData(); fd.append("sha", b.dataset.sha); fd.append("nom", b.dataset.nom);
    dmAnalyser(fd);
  });
  $("#dm_comparer").onclick = async () => {
    const f = $("#dm_autre").files[0], out = $("#dm_comparer_out");
    if (!f) { out.textContent = "Choisis le fichier à comparer."; return; }
    const fd = new FormData(); fd.append("fichier", f);
    out.textContent = "Comparaison…"; $("#dm_comparer").disabled = true;
    try {
      const d = await dmJSON(`/damos/${DM.id}/comparer?cible=${DM.cible.sha}`, { method: "POST", body: fd });
      DM.autre = { sha: d.autre.sha, nom: d.autre.nom, bilan: d, diff: new Map(d.differentes.map(x => [x.i, x])) };
      $("#dm_statut").value = d.differentes.length ? "autre" : "";
      $("#dm_q").value = ""; DM.carte = null; $("#dm_detail").innerHTML = "";
      dmComparaison(); dmFiltrer();
    } catch (e) { out.textContent = e.message; }
    $("#dm_comparer").disabled = false;
  };
  $("#dm_a2l").onclick = dmExporterA2l;
  $("#dm_projets_liste").addEventListener("click", async e => {
    const b = e.target.dataset;
    if (b.projetOuvrir) { e.target.disabled = true; await dmProjetOuvrir(b.projetOuvrir); e.target.disabled = false; }
    else if (b.projetSupprimer && confirm(`Supprimer le projet « ${b.nom} » ?\n\nSon fichier, ses retouches et ses notes sont effacés pour de bon.`)) {
      try {
        await postJSON(`/damos/projets/${b.projetSupprimer}/supprimer`, {});
        if (DM.cible && DM.cible.projet && DM.cible.projet.id === b.projetSupprimer) { DM.cible.projet = null; dmProjetLigne(); }
        dmProjetsCharger();
      } catch (err) { $("#dm_projets_n").textContent = "— " + err.message; }
    }
  });
  $("#dm_projet").addEventListener("toggle", e => { if (e.target.tagName === "DETAILS") { DM.projetOuvert = e.target.open; if (e.target.open) dmProjetDossiers(); } }, true);
  $("#dm_projet").addEventListener("click", e => { if (e.target.id === "dm_pj_enregistrer") dmProjetEnregistrer(); });
  $("#dm_bilan").addEventListener("click", e => { if (e.target.id === "dm_vers_demande" && DM.cible && DM.cible.demande) dmVersDemande(DM.cible.demande); });
  $("#dm_ctl_autre").onclick = () => dmControler(true);
  $("#dm_controle").addEventListener("click", e => {
    const d = DM.controle;
    if (e.target.dataset.ouvrirCarte) { e.preventDefault(); dmOuvrir(+e.target.dataset.ouvrirCarte); }
    else if (e.target.id === "dm_ctl_fermer") { DM.controle = null; dmControleAfficher(); }
    else if (e.target.id === "dm_ctl_copier" && d) {
      const fin = t => { $("#dm_ctl_out").textContent = t; };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(d.resume).then(() => fin("Résumé copié."), () => fin("Copie refusée par le navigateur."));
      else fin("Copie indisponible dans ce navigateur.");
    } else if (e.target.id === "dm_ctl_txt" && d) {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["\ufeff" + d.resume.replace(/\n/g, "\r\n")], { type: "text/plain;charset=utf-8" }));
      a.download = "controle_" + DM.cible.nom.replace(/\.[A-Za-z0-9]{1,8}$/, "").replace(/[^A-Za-z0-9._-]+/g, "_") + ".txt";
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    }
  });
  $("#dm_appris_chercher").onclick = dmApprisChercher;
  $("#dm_appris_lancer").onclick = dmApprisLancer;
  $("#dm_appris_stop").onclick = () => { DM.apprisStop = true; };
  $("#dm_appris_type").onchange = () => { dmApprisChoix(); dmFiltrer(); };
  $("#dm_appris_bilan").addEventListener("click", async e => {
    const b = e.target.dataset, out = $("#dm_appris_out");
    if (b.apprisVoir) {
      $("#dm_appris_type").value = b.apprisVoir; $("#dm_q").value = ""; $("#dm_type").value = ""; $("#dm_statut").value = ""; $("#dm_dossier").value = ""; $("#dm_favoris").value = "";
      dmApprisChoix(); dmFiltrer(); $("#dm_filtres").scrollIntoView({ behavior: "smooth", block: "start" });
    } else if (b.apprisReporter && DM.cible) {
      const fd = new FormData(); fd.append("fiche", b.apprisReporter);
      out.textContent = "Lecture de l'ORI et du MOD de la fiche…"; e.target.disabled = true;
      try {
        DM.report = await dmJSON(`/damos/${DM.id}/report?cible=${DM.cible.sha}`, { method: "POST", body: fd });
        out.textContent = ""; $("#dm_report_bloc").open = true; dmPlanReport(); $("#dm_report_bloc").scrollIntoView({ behavior: "smooth", block: "start" });
      } catch (err) { out.textContent = err.message; }
      e.target.disabled = false;
    } else if (b.apprisOublier || e.target.id === "dm_appris_tout_oublier") {
      if (e.target.id === "dm_appris_tout_oublier" && !confirm("Oublier tout ce que la base a appris à ce Damos ? Les fiches de la base ne sont pas touchées.")) return;
      try {
        const d = await postJSON(`/damos/${DM.id}/appris/oublier`, b.apprisOublier ? { id: +b.apprisOublier } : {});
        DM.appris = { disponible: true, types: d.types }; DM.apprisTrouvees = null; $("#dm_appris_lancer").classList.add("hidden"); out.textContent = "";
        dmApprisAfficher(); dmFiltrer();
      } catch (err) { out.textContent = err.message; }
    }
  });
  $("#dm_trav").addEventListener("click", async e => {
    const b = e.target.dataset, out = $("#dm_rep_out");
    try {
      if (b.travReporter) { e.target.disabled = true; await dmTravailReporter(b.travReporter); e.target.disabled = false; }
      else if (b.travRenommer) {
        const nom = prompt("Nouveau nom du travail :", b.nom);
        if (nom && nom.trim()) { await postJSON(`/damos/travaux/${b.travRenommer}`, { nom }); dmTravauxCharger(); }
      } else if (b.travSupprimer && confirm(`Supprimer le travail gardé « ${b.nom} » ?\n\nSon ORI et son MOD sont effacés pour de bon.`)) {
        await postJSON(`/damos/travaux/${b.travSupprimer}/supprimer`, {});
        if (DM.report && DM.report.travail && DM.report.travail.id === b.travSupprimer) { DM.report.travail = null; DM.report.source = "fichiers"; dmPlanReport(); }
        dmTravauxCharger();
      }
    } catch (err) { out.textContent = err.message; }
  });
  $("#dm_rep_voir").onclick = async () => {
    const ori = $("#dm_rep_ori").files[0], mod = $("#dm_rep_mod").files[0], out = $("#dm_rep_out");
    if (!ori || !mod) { out.textContent = "Choisis l'ORI et le MOD du travail."; return; }
    const fd = new FormData(); fd.append("ori", ori); fd.append("mod", mod);
    out.textContent = "Comparaison de l'ORI et du MOD… (jusqu'à une demi-minute si le logiciel est différent)"; $("#dm_rep_voir").disabled = true;
    try { DM.report = await dmJSON(`/damos/${DM.id}/report?cible=${DM.cible.sha}`, { method: "POST", body: fd }); out.textContent = ""; dmPlanReport(); }
    catch (e) { out.textContent = e.message; }
    $("#dm_rep_voir").disabled = false;
  };
  $("#dm_rep_plan").addEventListener("change", e => {
    if (e.target.id === "dm_rep_mode") document.querySelectorAll(".dm-rep-facon").forEach(f => { f.value = e.target.value === "auto" ? f.dataset.propose : e.target.value; });
  });
  $("#dm_rep_plan").addEventListener("click", async e => {
    if (e.target.dataset.ouvrirCarte) { e.preventDefault(); dmOuvrir(+e.target.dataset.ouvrirCarte); return; }
    if (e.target.id === "dm_rep_tout") { document.querySelectorAll(".dm-rep-coche:not(:disabled)").forEach(c => { c.checked = true; }); return; }
    if (e.target.id !== "dm_rep_appliquer") return;
    const cartes = [...document.querySelectorAll(".dm-rep-coche:checked")].map(c => +c.value), fait = $("#dm_rep_fait");
    if (!cartes.length) { fait.textContent = "Coche au moins une carte."; return; }
    const modes = {};
    document.querySelectorAll(".dm-rep-facon").forEach(f => { if (cartes.includes(+f.dataset.i)) modes[f.dataset.i] = f.value; });
    e.target.disabled = true; fait.textContent = "Report…";
    try {
      const d = await postJSON(`/damos/${DM.id}/report/appliquer?cible=${DM.cible.sha}`, { ori: DM.report.ori.sha, mod: DM.report.mod.sha, mode: $("#dm_rep_mode").value, modes, cartes,
        garder: $("#dm_rep_garder") && $("#dm_rep_garder").checked ? { nom: $("#dm_rep_nom").value, nom_ori: DM.report.ori.nom, nom_mod: DM.report.mod.nom } : null });
      if (d.travail) { DM.report.travail = Object.assign({}, d.travail, { choix: { cartes, modes, mode: $("#dm_rep_mode").value } }); dmTravauxCharger(); }
      DM.histo = []; DM.refaire = [];                                    // le report a pu réécrire des cellules de l'historique
      dmApresRetouche({ modifs: d.modifs });
      $("#dm_statut").value = "retouche"; $("#dm_q").value = ""; $("#dm_favoris").value = ""; dmFiltrer();
      fait.innerHTML = `<b>${d.cartes} carte${d.cartes > 1 ? "s" : ""} reportée${d.cartes > 1 ? "s" : ""}</b> (${d.cellules} cellules)`
        + (d.relues ? ` · ${d.relues} relue${d.relues > 1 ? "s" : ""} aux points de tes axes` : "")
        + (d.en_ecart ? ` · ${d.en_ecart} cellule${d.en_ecart > 1 ? "s" : ""} reportée${d.en_ecart > 1 ? "s" : ""} en écart (départ nul dans le travail : pas de pourcentage)` : "")
        + (d.bornees ? ` · ${d.bornees} valeur${d.bornees > 1 ? "s" : ""} ramenée${d.bornees > 1 ? "s" : ""} à la limite de la cellule` : "")
        + (d.refusees.length ? ` · ${d.refusees.length} non reportée${d.refusees.length > 1 ? "s" : ""} : ${esc(d.refusees[0].raison)}` : "")
        + ". Relis-les dans la liste (filtre « Retouchées »), puis prépare le fichier."
        + (d.travail ? ` Travail gardé sous « ${esc(d.travail.nom)} » : il se reportera d'un clic sur les prochains fichiers.` : "");
      if (DM.carte != null) dmOuvrir(DM.carte);
    } catch (err) { fait.textContent = err.message; }
    e.target.disabled = false;
  });
  $("#dm_comparer_fin").onclick = () => {
    DM.autre = null; $("#dm_autre").value = "";
    if ($("#dm_statut").value === "autre") $("#dm_statut").value = "";
    dmComparaison(); dmFiltrer();
    if (DM.carte != null) dmOuvrir(DM.carte);
  };
  $("#dm_seul").onclick = () => { $("#dm_fichier").value = ""; dmChoisir(); };
  // --- éditeur : sélection à la souris, opérations, clavier
  let dmGlisse = false;
  $("#dm_detail").addEventListener("mousedown", e => {
    const th = e.target.closest("th[data-axe]");
    if (th && dmEditable()) { e.preventDefault(); dmChoisirAxe(th.dataset.axe, +th.dataset.rang); return; }
    const td = e.target.closest("td[data-r]");
    if (!td || !dmEditable()) return;
    e.preventDefault();
    DM.selAxe = null; document.querySelectorAll("#dm_detail th.dm-sel").forEach(x => x.classList.remove("dm-sel"));
    dmChoisirCellule(+td.dataset.r, +td.dataset.k, e.shiftKey);
    dmGlisse = true; dmSelection(false);
  });
  $("#dm_detail").addEventListener("mouseover", e => {
    const td = e.target.closest("td[data-r]");
    if (!td || !dmGlisse || !DM.sel) return;
    DM.sel.r2 = +td.dataset.r; DM.sel.k2 = +td.dataset.k; dmSelection(false);
  });
  document.addEventListener("mouseup", () => { if (dmGlisse) { dmGlisse = false; dmSelection(true); } });
  $("#dm_detail").addEventListener("paste", e => {
    if (e.target.id !== "dm_ed_val" || !dmEditable()) return;
    const texte = (e.clipboardData || window.clipboardData).getData("text");
    if (dmBlocColle(texte)) { e.preventDefault(); dmColler(texte); }           // un bloc de tableur ; une valeur seule se colle comme d'habitude
  });
  $("#dm_detail").addEventListener("keydown", e => {
    if (e.target.id !== "dm_ed_val") return;
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "z" && !e.shiftKey) { e.preventDefault(); dmRevenir("annuler"); return; }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key.toLowerCase() === "y" || (e.key.toLowerCase() === "z" && e.shiftKey))) { e.preventDefault(); dmRevenir("refaire"); return; }
    if (e.key === "Enter") { e.preventDefault(); DM.selAxe ? dmRetoucherAxe("fixer") : dmRetoucher("fixer"); }
    else if (e.key === "ArrowDown") { e.preventDefault(); dmDeplacer(1, 0); }
    else if (e.key === "ArrowUp") { e.preventDefault(); dmDeplacer(-1, 0); }
    else if (e.key === "Tab") { e.preventDefault(); dmDeplacer(0, e.shiftKey ? -1 : 1); }
    else if (e.key === "Escape") { DM.sel = null; dmSelection(false); }
  });
  $("#dm_modifs").addEventListener("click", async e => {
    if (e.target.dataset.ouvrir) { dmOuvrir(+e.target.dataset.ouvrir); return; }
    if (e.target.id === "dm_tout_annuler") {
      if (!confirm("Annuler toutes les retouches de ce fichier ?")) return;
      try {
        const d = await postJSON(`/damos/${DM.id}/modifs/annuler?cible=${DM.cible.sha}`, {});
        DM.histo = []; DM.refaire = [];
        dmApresRetouche(d);
        if (DM.carte != null) dmOuvrir(DM.carte);
      } catch (err) { $("#dm_prep_out").textContent = err.message; }
    }
    if (e.target.id === "dm_controler") { dmControler(false); return; }
    if (e.target.id === "dm_garder_travail") {
      const nom = prompt("Nom du travail à garder (ces retouches se reporteront sur les prochains fichiers) :", DM.cible.nom.replace(/\.[A-Za-z0-9]{1,8}$/, ""));
      if (!nom || !nom.trim()) return;
      try {
        const d = await postJSON(`/damos/${DM.id}/travaux?cible=${DM.cible.sha}`, { nom, fichier: DM.cible.nom });
        $("#dm_prep_out").textContent = `Travail gardé sous « ${d.travail.nom} » (${d.travail.cartes.length} carte${d.travail.cartes.length > 1 ? "s" : ""}) : retrouve-le dans « Reporter un travail existant ».`;
        dmTravauxCharger();
      } catch (err) { $("#dm_prep_out").textContent = err.message; }
      return;
    }
    if (e.target.id === "dm_livrer") { dmLivrer(false); return; }
    if (e.target.id === "dm_vers_demande2") { dmVersDemande(DM.cible.demande); return; }
    if (e.target.id === "dm_preparer") {
      e.target.disabled = true; $("#dm_prep_out").textContent = "Fabrication du fichier et contrôle des checksums… (jusqu'à une demi-minute)";
      try { DM.prepare = await postJSON(`/damos/${DM.id}/modifs/preparer?cible=${DM.cible.sha}`, {}); dmBandeau(); if (DM.controle && DM.controle.source === "retouches") dmControler(false); }
      catch (err) { e.target.disabled = false; $("#dm_prep_out").textContent = err.message; }
    }
  });
  $("#dm_detail").addEventListener("toggle", e => { if (e.target.id === "dm_recal" && DM.recal) DM.recal.ouvert = e.target.open; }, true);
  $("#dm_detail").addEventListener("keydown", e => {
    if (e.key === "Enter" && ["dm_rc_adr", "dm_rc_x", "dm_rc_y"].includes(e.target.id)) { e.preventDefault(); if (dmRecalLire()) dmRecalEssayer(); }
  });
  $("#dm_detail").addEventListener("click", e => {
    const t = e.target;
    if (!t.closest || !t.closest("#dm_recal") || !DM.recal) return;
    if (t.dataset.rcAdr) { e.preventDefault(); DM.recal.adresse = +t.dataset.rcAdr; $("#dm_rc_adr").value = dmAdresseDite(DM.recal.adresse); if (dmRecalLire()) dmRecalEssayer(); }
    else if (t.dataset.rc) {
      if (!dmRecalLire()) return;
      const c = DM.detail, pas = { octet: 1, cellule: c.taille, ligne: (c.par_colonnes ? c.rows : c.cols) * c.taille }[t.dataset.rc.slice(1)];
      DM.recal.adresse = Math.max(0, DM.recal.adresse + (t.dataset.rc[0] === "-" ? -pas : pas));
      $("#dm_rc_adr").value = dmAdresseDite(DM.recal.adresse); dmRecalEssayer();
    }
    else if (t.id === "dm_rc_essayer") { if (dmRecalLire()) dmRecalEssayer(); }
    else if (t.id === "dm_rc_proposer") dmRecalProposer();
    else if (t.id === "dm_rc_fixer") dmRecalFixer(false);
    else if (t.id === "dm_rc_retirer") dmRecalFixer(true);
  });
  $("#dm_detail").addEventListener("click", async e => {
    if (e.target.dataset.op) { DM.selAxe ? dmRetoucherAxe(e.target.dataset.op) : dmRetoucher(e.target.dataset.op); return; }
    if (e.target.id === "dm_ed_carte") {
      const z = DM.detail.valeurs.z_cible, zo = DM.detail.valeurs.z_origine || z, cellules = [];
      z.forEach((ligne, r) => ligne.forEach((v, k) => { if (v !== zo[r][k]) cellules.push([r, k, null]); }));
      await dmEcrire(cellules, "Carte rendue à ses valeurs d'origine.");
      return;
    }
    if (e.target.id === "dm_ed_interpoler") { dmInterpoler(); return; }
    if (e.target.id === "dm_ed_lisser") { dmLisser(); return; }
    if (e.target.id === "dm_ed_annuler") { dmRevenir("annuler"); return; }
    if (e.target.id === "dm_ed_refaire") { dmRevenir("refaire"); return; }
    if (e.target.id === "dm_graphe") { DM.graphe = !DM.graphe; dmDetail(); return; }
    if (e.target.dataset.vue) { DM.vue = e.target.dataset.vue; dmDetail(); }
    if (e.target.id === "dm_copie_adr") dmCopier(dmPrincipale(DM.detail.adresse, true), "Adresse copiée.");
    if (e.target.id === "dm_copie_tab") {
      const lignes = [...document.querySelectorAll("#dm_detail .dm-valeurs tr")].map(tr => [...tr.children].map(td => td.textContent.trim()).join("\t"));
      dmCopier(lignes.join("\n"), "Tableau copié (à coller dans un tableur).");
    }
  });
}

/* ===== Passerelle PC atelier — côté PC : onglet « En ligne » ===== */
let EL_ROWS = [], EL_SEL = null, EL_VUS = null;
async function loadElReglages() {
  if (!$("#elUrl")) return;
  try {
    const d = await (await fetch("/enligne/reglages")).json();
    $("#elUrl").value = d.url || ""; $("#elAuto").checked = !!d.auto; $("#elCle").value = "";
    $("#elBase").checked = !!d.base; $("#elFichiers").checked = !!d.fichiers;
    $("#elCle").placeholder = d.cle_set ? "enregistrée (vide = inchangée)" : "e85pc_…";
    $("#elConnexion").textContent = d.url && d.cle_set ? `— ${d.url}` : "— non configurée";
    if (!(d.url && d.cle_set)) $("#elReglagesCard").open = true;
    const a = d.automate;
    $("#elAutoEtat").textContent = d.auto && a ? `Livraison automatique : ${a.date ? "dernier passage " + a.date.slice(11, 16) + " — " + a.message : "démarrage…"} · ${a.livrees} livrée(s) depuis l'ouverture de l'outil`
      : (d.auto ? "Livraison automatique : active au prochain démarrage de l'outil." : "");
    const lignes = [];
    if (d.base && d.etat_base && d.etat_base.date) lignes.push(`Liste des solutions : ${d.etat_base.message} (${d.etat_base.date.slice(11, 16)})`);
    if (d.fichiers && d.etat_fichiers && d.etat_fichiers.date) lignes.push(`Fichiers demandés en ligne : ${d.etat_fichiers.message} (${d.etat_fichiers.date.slice(11, 16)}) · ${d.etat_fichiers.envoyes} envoyé(s) depuis l'ouverture`);
    $("#elSyncEtat").textContent = lignes.join(" · ");
  } catch (e) { /* outil en ligne : pas d'onglet */ }
}
async function loadEnLigne(silencieux) {
  if (!$("#elListe")) return;
  let d;
  try {
    const r = await fetch("/enligne/demandes" + ($("#elTous").checked ? "?tous=1" : ""));
    d = await r.json();
    if (!r.ok) throw new Error(d.error || "Erreur");
  } catch (err) {
    $("#elEtat").innerHTML = `<span class="badge danger">hors ligne</span> ${esc(err.message)}`;
    if (!silencieux) $("#elListe").innerHTML = `<div class="empty">${esc(err.message)}</div>`;
    return;
  }
  EL_ROWS = d.demandes;
  const ouvertes = EL_ROWS.filter(x => ["recu", "en_cours"].includes(x.statut));
  $("#elEtat").innerHTML = `<span class="badge ok">connecté</span> ${ouvertes.length} à traiter`;
  const c = $("#elCount"); c.textContent = ouvertes.length; c.classList.toggle("hidden", !ouvertes.length);
  const ids = new Set(EL_ROWS.map(x => x.id));
  if (EL_VUS) {
    const nouvelles = EL_ROWS.filter(x => !EL_VUS.has(x.id) && x.statut === "recu");
    if (nouvelles.length) notifier("Fileservice en ligne", `${nouvelles.length} nouveau(x) fichier(s) : ${nouvelles.map(x => x.numero).join(", ")}`);
  }
  EL_VUS = ids;
  const tri = [...EL_ROWS].sort((a, b) => (b.express - a.express) || (a.id - b.id));
  $("#elListe").innerHTML = tri.length ? tri.map(x => {
    const [cls, lbl] = FS_STATUT[x.statut] || ["", x.statut];
    return `<div class="job-row fs-row ${EL_SEL === x.id ? "sel" : ""}" data-elid="${x.id}"><div class="job-main">
      <div class="job-top"><b>${esc(x.numero)}</b> <span class="badge ${cls}">${esc(lbl)}</span>
        ${x.express ? '<span class="badge danger">⚡ express</span>' : ""}${x.livrables ? ` <span class="badge ok">v${x.livrables} livrée</span>` : ""}
        ${x.non_lus ? `<span class="badge warn">${x.non_lus} msg</span>` : ""}</div>
      <div class="job-sub"><b>${esc(fsVeh(x))}</b> · ${esc(fsEcu(x))}</div>
      <div class="job-sub muted">${esc(x.societe)} · ${esc(x.lignes.filter(l => l.credits > 0).map(l => l.nom).join(" + "))} · ${esc(fsDate(x.cree_le))}</div>
    </div></div>`;
  }).join("") : '<div class="empty">Aucune demande à traiter.</div>';
  if (EL_SEL && !silencieux) ouvrirEl(EL_SEL);
}
function ouvrirEl(id) {
  EL_SEL = id;
  document.querySelectorAll("#elListe [data-elid]").forEach(r => r.classList.toggle("sel", +r.dataset.elid === id));
  const x = EL_ROWS.find(r => r.id === id);
  if (!x) return;
  const v = x.vehicule || {}, l = x.lecture || {}, det = x.detection || {};
  const kv = (k, val) => val ? `<dt>${k}</dt><dd>${esc(val)}</dd>` : "";
  $("#elDetail").innerHTML = `
    <h3>${esc(x.numero)} · ${esc(fsVeh(x))}</h3>
    <div class="muted small">${esc(x.societe)} · reçu le ${esc(fsDate(x.cree_le))}</div>
    <div class="fs-sec" style="display:grid;grid-template-columns:1fr 1fr;gap:14px">
      <dl class="fs-kv">${kv("Moteur", v.moteur)}${kv("Année", v.annee)}${kv("Boîte", v.boite)}${kv("VIN", v.vin)}</dl>
      <dl class="fs-kv">${kv("Outil", l.outil)}${kv("Méthode", l.methode)}${kv("ECU saisi", l.ecu)}${kv("ECU détecté", [det.plateforme, det.fabricant].filter(Boolean).join(" / ") + (det.plateforme_source === "bibliothèque" ? " (d'après la bibliothèque)" : ""))}</dl>
    </div>
    <div class="fs-sec"><b>${esc(x.lignes.filter(z => z.credits > 0).map(z => z.nom).join(" + "))}</b>${x.siege ? " · <b>ouverture au siège</b>" : ""}
      ${x.commentaire ? `<div class="muted" style="white-space:pre-wrap;margin-top:4px">« ${esc(x.commentaire)} »</div>` : ""}</div>
    <div class="fs-sec fs-actions">
      <button class="patchbtn sm" data-elact="unclic" title="Bibliothèque de ce PC : solution même stock + patch propre + checksums prêts">⚡ Préparer et livrer</button>
      <a class="ghost sm btn-link" href="/enligne/demandes/${x.id}/original">Télécharger l'original</a>
      <button class="ghost sm" data-elact="damos" title="Télécharge l'original et l'ouvre dans l'onglet Damos de ce PC ; le fichier retouché se livre ensuite dans cette demande">Éditeur Damos</button>
      ${x.statut === "recu" ? '<button class="ghost sm" data-elact="traitement">Passer en traitement</button>' : ""}
    </div>
    <div class="fs-sec"><b>Livrer un fichier préparé à la main</b> <span class="muted small">(Auto-patch, Cartes 2D… sur ce PC)</span>
      <div class="fs-actions" style="margin-top:6px"><input type="file" id="elFichier">
        <input type="text" id="elNote" placeholder="note visible par le client (optionnel)" style="flex:1">
        <button class="patchbtn sm" data-elact="livrer">Livrer</button></div></div>
    <div class="el-out muted small" style="margin-top:8px;white-space:pre-wrap"></div>`;
}
if ($("#elListe")) {
  $("#elListe").addEventListener("click", e => { const r = e.target.closest("[data-elid]"); if (r) ouvrirEl(+r.dataset.elid); });
  $("#elRafraichir").onclick = () => loadEnLigne();
  $("#elTous").onchange = () => loadEnLigne();
  $("#elDetail").addEventListener("click", async e => {
    const act = e.target.dataset && e.target.dataset.elact;
    if (!act || !EL_SEL) return;
    const out = $("#elDetail .el-out");
    const btn = e.target; btn.disabled = true;
    try {
      if (act === "unclic") {
        out.innerHTML = '<span class="spin"></span> Téléchargement de l\'original et préparation avec la bibliothèque de ce PC…';
        const p = await postJSON(`/enligne/demandes/${EL_SEL}/preparer`, {});
        if (!p.ok) { out.innerHTML = `<span class="badge warn">à traiter à la main</span> ${esc(p.raison)}`; return; }
        const cr = p.compte_rendu;
        if (!confirm(`Fichier prêt : ${cr.types.join(" + ")} (fiches : ${cr.fiches.join(", ")}), checksum ${cr.checksum || "OK"}.\nLivrer au client ?`)) {
          out.textContent = "Préparation OK — livraison annulée."; return;
        }
        const r = await postJSON(`/enligne/demandes/${EL_SEL}/livrer-auto`, {});
        out.innerHTML = `<span class="badge ok">livré</span> ${esc(r.mail || "")}`;
      } else if (act === "damos") {
        out.innerHTML = '<span class="spin"></span> Téléchargement de l\'original…';
        const d = await postJSON(`/enligne/demandes/${EL_SEL}/damos`, {});
        out.textContent = "";
        await dmDepuisDemande(d);
        return;
      } else if (act === "traitement") {
        await postJSON(`/enligne/demandes/${EL_SEL}/traitement`, {});
        out.textContent = "Demande passée en traitement.";
      } else if (act === "livrer") {
        const f = $("#elFichier").files[0];
        if (!f) { out.textContent = "Choisis le fichier modifié."; return; }
        const fd = new FormData(); fd.append("file", f); fd.append("note", $("#elNote").value);
        out.innerHTML = '<span class="spin"></span> Envoi…';
        const r = await fetch(`/enligne/demandes/${EL_SEL}/livrer`, { method: "POST", body: fd });
        const d = await r.json();
        if (!r.ok || d.error) throw new Error(d.error || "Livraison impossible.");
        out.innerHTML = `<span class="badge ok">livré (v${d.version})</span> ${esc(d.mail || "")}`;
      }
      loadEnLigne(true);
    } catch (err) { out.textContent = err.message; }
    finally { btn.disabled = false; }
  });
  $("#elSauver").onclick = async () => {
    try {
      await postJSON("/enligne/reglages", { url: $("#elUrl").value, cle: $("#elCle").value, auto: $("#elAuto").checked,
                                            base: $("#elBase").checked, fichiers: $("#elFichiers").checked });
      const t = await postJSON("/enligne/test", {});
      $("#elOut").innerHTML = `<span class="badge ok">connecté</span> ${esc(t.atelier)} · poste « ${esc(t.poste)} » · serveur v${esc(t.version)} · ${t.a_traiter} demande(s) à traiter`;
      loadElReglages(); loadEnLigne();
    } catch (err) { $("#elOut").textContent = err.message; }
  };
  $("#elSynchro").onclick = async () => {
    const btn = $("#elSynchro"); btn.disabled = true;
    $("#elOut").innerHTML = '<span class="spin"></span> Envoi de la liste des solutions (sans les fichiers)…';
    try {
      const r = await postJSON("/enligne/synchroniser", {});
      $("#elOut").innerHTML = r.a_jour ? '<span class="badge ok">à jour</span> L\'outil en ligne a déjà cette liste.'
        : `<span class="badge ok">envoyée</span> ${r.fiches} fiche(s) visibles sur l'outil en ligne.`;
      loadElReglages();
    } catch (err) { $("#elOut").textContent = err.message; }
    finally { btn.disabled = false; }
  };
  setInterval(loadElReglages, 30000);
  // nouvelles demandes en ligne : vérification toutes les minutes (alerte sonore / notification)
  (async () => { try { const d = await (await fetch("/enligne/reglages")).json(); if (d.url && d.cle_set) { loadEnLigne(true); setInterval(() => loadEnLigne(true), 60000); } } catch (e) {} })();
}
