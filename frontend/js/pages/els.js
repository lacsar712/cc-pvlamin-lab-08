/* 光伏层压台 · EL检测（pv08：EL 合格口令台账） */
(function () {
  const api = "/api/els";
  const title = "EL检测";

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (s) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[s]
    ));
  }

  async function refresh() {
    const rows = await PV.get(api);
    PV.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "el_no", "batch_no", "dark_pct", "status", "note"]);
    const sum = await PV.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  async function loadPasscodes() {
    const box = document.getElementById("passcode-table");
    if (!box) return;
    const data = await PV.get("/api/els/passcodes");
    const items = data.items || [];
    if (!items.length) { box.innerHTML = '<p class="muted">尚无 EL 合格口令。</p>'; return; }
    box.innerHTML = "<table><thead><tr><th>el_code</th><th>el_no</th><th>batch_no</th><th>签发人</th><th>时间</th></tr></thead><tbody>" +
      items.map((p) => "<tr><td class='read-ref'>" + esc(p.el_code) + "</td><td>" + esc(p.el_no || "—") +
        "</td><td>" + esc(p.batch_no) + "</td><td>" + esc(p.actor || "") + "</td><td>" + esc(p.created_at || "") + "</td></tr>").join("") +
      "</tbody></table>";
  }

  function bind() {
    PV.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => PV.flash(e, true));
    const pr = document.getElementById("btn-passcode-refresh");
    if (pr) pr.onclick = () => loadPasscodes().catch((e) => PV.flash(e, true));

    const pf = document.getElementById("passcode-form");
    if (pf) pf.onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(pf);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        const out = await PV.post("/api/els/passcode", body);
        PV.flash("EL 合格口令已签发记账：" + (out.item && out.item.el_code), false);
        pf.reset();
        await loadPasscodes();
      } catch (ex) { PV.flash(ex, true); }
    };

    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await PV.post(api, body);
        PV.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { PV.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await PV.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        PV.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { PV.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await PV.boot(title); await refresh(); await loadPasscodes(); }
      catch (e) { PV.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
