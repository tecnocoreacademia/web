(function () {
  function toCsvAndDownload(filename, rows) {
    if (!Array.isArray(rows) || !rows.length) {
      window.tcToast ? window.tcToast("No hay registros para exportar.", "info") : alert("No hay registros para exportar.");
      return;
    }
    const keys = Object.keys(rows[0]);
    const esc = (v) => {
      const s = v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v);
      return '"' + s.replace(/"/g, '""') + '"';
    };
    const csv = [keys.join(","), ...rows.map((r) => keys.map((k) => esc(r[k])).join(","))].join("\r\n");
    const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    window.tcToast && window.tcToast(`Exportado ${filename} (${rows.length} filas) ✓`, "success");
  }

  window.tcExportarCsv = async function (tipo) {
    try {
      const dateTag = new Date().toISOString().slice(0, 10);
      if (tipo === "usuarios") {
        const res = await window.TC_API.request("admin-usuarios");
        toCsvAndDownload(`tecnocore-usuarios-${dateTag}.csv`, res.usuarios || res.data || []);
      } else if (tipo === "leads") {
        const res = await window.TC_API.request("leads");
        toCsvAndDownload(`tecnocore-leads-${dateTag}.csv`, res.leads || res.data || []);
      } else if (tipo === "visitas") {
        const res = await window.TC_API.request("admin-visitas");
        toCsvAndDownload(`tecnocore-visitas-${dateTag}.csv`, res.visitas || res.recientes || []);
      } else if (tipo === "cursos-json") {
        const res = await window.TC_API.request("cursos?all=1");
        const blob = new Blob([JSON.stringify(res.cursos || res, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `tecnocore-backup-cursos-${dateTag}.json`;
        a.click();
        window.tcToast && window.tcToast("Backup JSON de cursos descargado ✓", "success");
      }
    } catch (e) {
      alert("Error exportando: " + (e.message || e));
    }
  };

  window.tcAbrirBuzonAdmin = async function () {
    let modal = document.getElementById("tc-admin-buzon-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "tc-admin-buzon-modal";
      modal.className = "modal-bg";
      modal.innerHTML = `
        <div class="modal-card" style="max-width:740px;max-height:85vh;overflow-y:auto">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
            <h3 style="margin:0">📬 Buzón de Sugerencias, Dudas y Comentarios</h3>
            <button type="button" class="drawer-close" aria-label="Cerrar" onclick="document.getElementById('tc-admin-buzon-modal').classList.remove('open')">✕</button>
          </div>
          <div id="tc-admin-buzon-body" style="display:grid;gap:10px">Cargando...</div>
        </div>`;
      modal.addEventListener("click", (e) => { if (e.target === modal) modal.classList.remove("open"); });
      document.body.appendChild(modal);
    }
    modal.classList.add("open");
    const body = document.getElementById("tc-admin-buzon-body");
    try {
      const data = await window.TC_API.request("admin-buzon");
      const buzon = data.buzon || [];
      const dudas = data.dudas || [];
      body.innerHTML = `
        <h4 style="margin:6px 0 4px;color:var(--sky)">💡 Sugerencias y Reportes (${buzon.length})</h4>
        ${buzon.map(b => `<div style="padding:10px 12px;border-radius:10px;background:var(--bg-2);border:1px solid var(--border);font-size:13px"><strong>[${b.estado}]</strong> ${String(b.tema || "").replace(/</g,"&lt;")}<div style="font-size:11px;color:var(--muted);margin-top:4px">${(b.created_at || "").slice(0,16)}</div></div>`).join("") || `<div style="color:var(--muted);font-size:13px">Sin sugerencias pendientes.</div>`}
        <h4 style="margin:12px 0 4px;color:#34d399">💬 Últimas Dudas en Tecnito / Comentarios de Aula (${dudas.length})</h4>
        ${dudas.map(d => `<div style="padding:10px 12px;border-radius:10px;background:var(--bg-2);border:1px solid var(--border);font-size:13px"><strong>${String(d.tema || "").replace(/</g,"&lt;")}</strong> · <span style="color:var(--sky)">${String(d.pagina || "").replace(/</g,"&lt;")}</span><div style="margin-top:4px">${String(d.pregunta_resumida || "").replace(/</g,"&lt;")}</div></div>`).join("") || `<div style="color:var(--muted);font-size:13px">Sin registros aún.</div>`}
      `;
    } catch (e) {
      body.innerHTML = `<div style="color:#f87171">Error cargando buzón: ${e.message || e}</div>`;
    }
  };

  document.addEventListener("DOMContentLoaded", () => {
    const anchor = document.getElementById("btn-abrir-ia-contenido")?.parentElement;
    if (!anchor || document.getElementById("tc-admin-tools-bar")) return;
    const bar = document.createElement("div");
    bar.id = "tc-admin-tools-bar";
    bar.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;width:100%;margin-top:8px";
    bar.innerHTML = `
      <button type="button" class="btn btn-ghost" style="padding:6px 11px;min-height:auto;font-size:12px" onclick="tcExportarCsv('usuarios')">⬇ CSV Usuarios</button>
      <button type="button" class="btn btn-ghost" style="padding:6px 11px;min-height:auto;font-size:12px" onclick="tcExportarCsv('leads')">⬇ CSV Leads</button>
      <button type="button" class="btn btn-ghost" style="padding:6px 11px;min-height:auto;font-size:12px" onclick="tcExportarCsv('visitas')">⬇ CSV Visitas</button>
      <button type="button" class="btn btn-ghost" style="padding:6px 11px;min-height:auto;font-size:12px" onclick="tcExportarCsv('cursos-json')">💾 Backup Cursos JSON</button>
      <button type="button" class="btn btn-ghost" style="padding:6px 11px;min-height:auto;font-size:12px" onclick="tcAbrirBuzonAdmin()">📬 Ver Buzón &amp; Dudas</button>
    `;
    anchor.appendChild(bar);
  });
})();
