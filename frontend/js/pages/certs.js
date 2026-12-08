/* 光伏层压台 · 出厂层压签（pv08 签章席：腔号哈希 + EL 口令抬证门闩） */
(function () {
  const api = "/api/certs";
  const title = "出厂层压签";
  let catalog = [];
  let focusId = null;
  let role = "dispatcher";

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (s) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[s]
    ));
  }
  function shortHash(h) { return h ? esc(h.slice(0, 16)) + "…" : '<span class="muted">空</span>'; }

  function focused() {
    return catalog.find((c) => String(c.id) === String(focusId)) || catalog[0] || null;
  }

  function renderBadge(view) {
    const badge = document.getElementById("seal-badge");
    const text = document.getElementById("seal-badge-text");
    if (!badge || !text) return;
    const state = view ? view.badge_state : "off";
    badge.className = "seal-badge " + state;
    text.textContent = view ? view.badge_text : "未选择证书";
  }

  function renderDetail(view, forcedError) {
    const box = document.getElementById("cert-detail");
    if (!box) return;
    if (forcedError) {
      box.className = "cert-detail err";
      box.textContent = forcedError;
      return;
    }
    if (!view) { box.className = "cert-detail"; box.textContent = "请选择待抬证草稿。"; return; }
    box.className = "cert-detail " + (view.sealed ? "ok" : "err");
    const slots =
      "腔号：" + (view.chamber_no || "（空）") + "\n" +
      "腔号哈希：" + (view.chamber_hash || "（槽空）") + "\n" +
      "EL 口令：" + (view.el_code ? "已记账（" + view.el_code + "）" : "（槽空）") + "\n" +
      "状态：" + view.status + " · 徽态：" + view.badge_text + "\n" +
      (view.read_ref ? "读引用：" + view.read_ref + "\n" : "") +
      "\n" + view.detail_text;
    box.textContent = slots;
  }

  function renderCatalog() {
    const el = document.getElementById("catalog-table");
    if (!el) return;
    if (!catalog.length) { el.innerHTML = '<p class="muted">暂无证书</p>'; return; }
    const rows = catalog.map((c) => {
      const chipCls = c.sealed ? "seal-on" : (c.badge_state === "broken" ? "edge-missing" : "seal-off");
      const miss = (c.missing_labels || []).length
        ? c.missing_labels.map(esc).join("、")
        : '<span style="color:#46d18a">双边齐套</span>';
      return "<tr>" +
        "<td>" + esc(c.cert_no) + "</td>" +
        "<td>" + esc(c.batch_no) + "</td>" +
        "<td>" + esc(c.status) + "</td>" +
        '<td><span class="chip ' + chipCls + '">' + esc(c.badge_text) + "</span></td>" +
        "<td>" + esc(c.chamber_no || "—") + "</td>" +
        '<td class="read-ref" title="' + esc(c.chamber_hash) + '">' + shortHash(c.chamber_hash) + "</td>" +
        "<td>" + (c.el_code ? esc(c.el_code) : '<span class="muted">空</span>') + "</td>" +
        "<td>" + miss + "</td>" +
        '<td class="read-ref">' + (c.read_ref ? esc(c.read_ref) : "—") + "</td>" +
        "</tr>";
    }).join("");
    el.innerHTML = "<table><thead><tr>" +
      "<th>证号</th><th>批号</th><th>状态</th><th>签章徽</th><th>腔号</th><th>腔号哈希摘要</th>" +
      "<th>EL口令</th><th>缺边</th><th>主边读引用</th></tr></thead><tbody>" + rows + "</tbody></table>";
  }

  function renderAppendix() {
    const el = document.getElementById("chamber-appendix");
    if (!el) return;
    if (!catalog.length) { el.innerHTML = '<p class="muted">暂无腔号附页</p>'; return; }
    el.innerHTML = "<table><thead><tr><th>证号</th><th>批号</th><th>层压腔编号</th><th>腔号哈希摘要(SHA-256)</th><th>附页核验</th></tr></thead><tbody>" +
      catalog.map((c) => {
        const ok = !!c.chamber_hash;
        return "<tr" + (c.cert_no === "DRAFT-CERT-H" && !ok ? ' style="background:#3a171255"' : "") + ">" +
          "<td>" + esc(c.cert_no) + "</td>" +
          "<td>" + esc(c.batch_no) + "</td>" +
          "<td>" + esc(c.chamber_no || "（未填腔号）") + "</td>" +
          '<td class="read-ref">' + (c.chamber_hash ? esc(c.chamber_hash) : '<span class="chip edge-missing">摘要未入库</span>') + "</td>" +
          "<td>" + (ok ? '<span class="chip ok">哈希在账</span>' : '<span class="chip warn">同拦：缺哈希</span>') + "</td>" +
          "</tr>";
      }).join("") + "</tbody></table>";
  }

  function renderCertSelect() {
    const sel = document.getElementById("promote-cert");
    if (!sel) return;
    const prev = focusId;
    sel.innerHTML = catalog.map((c) =>
      '<option value="' + esc(c.id) + '">' + esc(c.cert_no) + " · " + esc(c.batch_no) + " · " + esc(c.status) + "</option>"
    ).join("");
    const want = prev && catalog.some((c) => String(c.id) === String(prev)) ? String(prev)
      : (catalog[0] ? String(catalog[0].id) : "");
    sel.value = want;
    focusId = want ? Number(want) : null;
  }

  async function loadCatalog(keepFocus) {
    const data = await PV.get("/api/certs/catalog");
    catalog = data.items || [];
    if (!keepFocus) renderCertSelect();
    else {
      const sel = document.getElementById("promote-cert");
      if (sel && focusId != null) sel.value = String(focusId);
    }
    renderCatalog();
    renderAppendix();
    const view = focused();
    renderBadge(view);
    renderDetail(view);
    return view;
  }

  async function loadShadow() {
    const el = document.getElementById("shadow-boxes");
    if (!el) return;
    const data = await PV.get("/api/shadow/boxes");
    const boxes = data.items || [];
    if (!boxes.length) { el.innerHTML = '<p class="muted">尚无影子证匣；乙侧登记抬证意图后在此双轨留匣。</p>'; return; }
    el.innerHTML = "<table><thead><tr><th>匣号</th><th>证号</th><th>轨</th><th>腔号哈希</th><th>EL口令</th><th>状态</th></tr></thead><tbody>" +
      boxes.map((b) => {
        const archived = b.intent_status === "archived";
        return "<tr>" +
          '<td class="read-ref">' + esc(b.box_no) + "</td>" +
          "<td>" + esc(b.cert_no) + "</td>" +
          '<td><span class="track-tag ' + (archived ? "archived" : "") + '">' + esc(b.track) + "</span></td>" +
          '<td class="read-ref">' + (b.chamber_hash ? esc(b.chamber_hash.slice(0, 20)) + "…" : '<span class="muted">空匣</span>') + "</td>" +
          "<td>" + (b.el_code ? esc(b.el_code) : '<span class="muted">空</span>') + "</td>" +
          "<td>" + (archived ? '<span class="chip seal-off">只读归档</span>' : '<span class="chip warn">意图在匣</span>') + "</td>" +
          "</tr>";
      }).join("") + "</tbody></table>";
  }

  async function refreshRaw() {
    const rows = await PV.get(api);
    PV.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "cert_no", "batch_no", "status", "note"]);
    const sum = await PV.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  function currentPromoteBody() {
    const view = focused();
    return {
      cert_id: view ? view.id : null,
      cert_no: view ? view.cert_no : null,
      chamber_no: document.getElementById("chamber_no").value.trim(),
      chamber_hash: document.getElementById("chamber_hash").value.trim(),
      el_code: document.getElementById("el_code").value.trim(),
      qc_checked: document.getElementById("qc-checked").checked,
    };
  }

  function bind() {
    PV.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refreshAll().catch((e) => PV.flash(e, true));
    document.getElementById("btn-reload-catalog").onclick = () => refreshAll().catch((e) => PV.flash(e, true));

    const sel = document.getElementById("promote-cert");
    sel.onchange = () => {
      focusId = Number(sel.value);
      const view = focused();
      renderBadge(view);
      renderDetail(view);
      if (view && view.chamber_no) document.getElementById("chamber_no").value = view.chamber_no;
    };

    document.getElementById("btn-hash").onclick = async () => {
      const view = focused();
      const chamberNo = document.getElementById("chamber_no").value.trim();
      if (!view) { PV.flash("请先选择证书", true); return; }
      if (!chamberNo) { PV.flash("请先填写层压腔编号", true); return; }
      try {
        const out = await PV.post("/api/certs/chamber-hash", {
          batch_no: view.batch_no, chamber_no: chamberNo, cert_no: view.cert_no,
        });
        document.getElementById("chamber_hash").value = out.chamber_hash;
        PV.flash("腔号哈希摘要已按统一口径写入哈希槽", false);
      } catch (e) { PV.flash(e, true); }
    };

    document.getElementById("btn-promote").onclick = async () => {
      const body = currentPromoteBody();
      if (!body.qc_checked) {
        PV.flash("请先勾选质检确认（QC 勾选是抬证前置）", true);
        renderDetail(focused(), "质检未勾选：请核对腔号附页哈希与 EL 合格口令后勾选。");
        return;
      }
      try {
        const data = await PV.post("/api/certs/promote", body);
        const item = data.item || {};
        renderBadge(item);
        renderDetail(item);
        PV.flash("抬正成功：主册+腔号哈希边+EL口令边+批次账已同事务写入，正式证计数 +1", false);
        document.getElementById("qc-checked").checked = false;
        await Promise.all([loadCatalog(true), loadShadow(), refreshRaw()]);
      } catch (ex) {
        // 缺边文案必须写在签章详情，而不只是顶部闪条
        renderDetail(focused(), ex.message || String(ex));
        renderBadge(focused() ? Object.assign({}, focused(), { badge_state: "off", badge_text: "缺边拒抬" }) : null);
        PV.flash(ex, true);
        await loadCatalog(true).catch(() => {});
      }
    };

    document.getElementById("btn-shadow-intent").onclick = async () => {
      const body = currentPromoteBody();
      try {
        const data = await PV.post("/api/shadow/intent", {
          cert_id: body.cert_id, cert_no: body.cert_no,
          chamber_no: body.chamber_no, chamber_hash: body.chamber_hash, el_code: body.el_code,
          note: "签章页乙侧旁路登记",
        });
        PV.flash("乙侧意图已落旁路账册并双写两轨影子匣（主签章席未改）：" + (data.intent && data.intent.intent_no), false);
        await loadShadow();
      } catch (e) { PV.flash(e, true); }
    };

    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await PV.post(api, body);
        PV.flash(title + "草稿已写入", false);
        e.target.reset();
        document.querySelector('#action-form [name="status"]').value = "草稿";
        await refreshAll();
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

  async function refreshAll() {
    await Promise.all([refreshRaw(), loadCatalog(false), loadShadow()]);
  }

  async function start() {
    bind();
    setTimeout(async () => {
      try {
        await PV.boot(title);
        const me = await PV.get("/api/me").catch(() => null);
        if (me && me.user && me.user.role !== "dispatcher") {
          role = me.user.role;
          ["btn-promote", "btn-shadow-intent"].forEach((id) => {
            const b = document.getElementById(id);
            if (b) b.disabled = true;
          });
          const qc = document.getElementById("qc-checked");
          if (qc) qc.disabled = true;
        }
        await refreshAll();
      } catch (e) { PV.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
