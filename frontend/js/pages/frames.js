/* 光伏层压台 · 边框封装（pv08：物流挂靠核验屏） */
(function () {
  const api = "/api/frames";
  const title = "边框封装";

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (s) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[s]
    ));
  }

  async function refresh() {
    const rows = await PV.get(api);
    PV.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "frame_no", "batch_no", "seal_mm", "status", "note"]);
    const sum = await PV.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  async function loadLogistics() {
    const board = await PV.get("/api/gate/logistics");
    const sumEl = document.getElementById("logistics-summary");
    if (sumEl) {
      sumEl.textContent = "灯态计数：绿灯 " + board.counts.green +
        " · 红灯 " + board.counts.red + " · 共 " + board.counts.total +
        "；读源：" + board.source + "（" + board.read_reference_policy + "）";
    }
    const box = document.getElementById("logistics-board");
    if (box) {
      box.innerHTML = (board.items || []).map((it) => {
        const lamp = it.lamp === "green" ? "green" : "red";
        const reasons = (it.reasons || []).length
          ? "<ul class='reasons'>" + it.reasons.map((r) => "<li>" + esc(r) + "</li>").join("") + "</ul>"
          : "<p class='muted' style='margin:4px 0'>双边齐套且边框已封，可挂靠挂车。</p>";
        return "<div class='logistics-item " + (it.attach_ok ? "verified" : "") + "'>" +
          "<div><span class='lamp " + lamp + "'></span>" +
          "<span class='lamp-text " + lamp + "'>" + (it.attach_ok ? "挂靠绿灯 · 可挂车" : "挂靠红灯 · 禁挂") + "</span>" +
          " &nbsp;<strong>" + esc(it.cert_no) + "</strong> · 批号 " + esc(it.batch_no) +
          " · 边框 " + esc(it.frame_no || "无") + "（" + esc(it.frame_status || "—") + "）" +
          " · 证态 " + esc(it.status) + "</div>" +
          (it.read_ref ? "<div class='read-ref' style='margin-top:4px'>" + esc(it.read_ref) + "</div>" : "") +
          reasons + "</div>";
      }).join("");
    }
    const vbox = document.getElementById("logistics-verified");
    if (vbox) {
      const verified = board.verified || [];
      if (!verified.length) {
        vbox.innerHTML = '<p class="muted">当前没有可挂车的齐套正式证（缺边证一律拉不到此列表）。</p>';
      } else {
        vbox.innerHTML = "<table><thead><tr><th>证号</th><th>批号</th><th>边框号</th><th>主边读引用</th></tr></thead><tbody>" +
          verified.map((v) => "<tr><td>" + esc(v.cert_no) + "</td><td>" + esc(v.batch_no) +
            "</td><td>" + esc(v.frame_no) + '</td><td class="read-ref">' + esc(v.read_ref) + "</td></tr>").join("") +
          "</tbody></table>";
      }
    }
  }

  function bind() {
    PV.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => PV.flash(e, true));
    const lb = document.getElementById("btn-logistics-refresh");
    if (lb) lb.onclick = () => loadLogistics().catch((e) => PV.flash(e, true));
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
      try { await PV.boot(title); await refresh(); await loadLogistics(); }
      catch (e) { PV.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
