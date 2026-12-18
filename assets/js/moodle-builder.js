/**
 * Constructor Visual de Temario Estilo Moodle (Drag & Drop) - TecnoCore LMS
 * Compartido entre admin.html y profesor.html
 */
window.TCMoodleBuilder = (() => {
  const emptyBlocksByCourse = {};
  const collapsedBlocks = {};

  const tipoMeta = {
    leccion: { icon: "📖", label: "Lección", color: "#38bdf8" },
    practica_guiada: { icon: "🛠️", label: "Práctica", color: "#4ade80" },
    examen_bloque: { icon: "📝", label: "Examen", color: "#f59e0b" },
    proyecto_final: { icon: "🏆", label: "Proyecto", color: "#c084fc" }
  };

  function slugify(str) {
    return (str || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "leccion";
  }

  async function saveReorder(items, reloadFn) {
    try {
      const cfg = window.TC_CONFIG || {};
      const token = localStorage.getItem("tc_jwt_token") || "";
      const res = await fetch(`${cfg.FUNCTIONS_URL}/api/lecciones`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "apikey": cfg.SUPABASE_PUBLISHABLE_KEY || "",
          "Authorization": `Bearer ${cfg.SUPABASE_PUBLISHABLE_KEY || ""}`,
          "x-user-token": token
        },
        body: JSON.stringify({ reordenar: true, items })
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || "Error al reordenar");
      if (window.tcToast) window.tcToast("Orden guardado ✓", "success");
      if (reloadFn) reloadFn();
    } catch (err) {
      if (window.tcToast) window.tcToast("Error al reordenar: " + err.message, "error");
      if (reloadFn) reloadFn();
    }
  }

  function groupIntoBlocks(cursoId, lecciones) {
    const map = new Map();
    (lecciones || []).forEach((l) => {
      const num = parseInt(l.bloque_numero, 10) || 1;
      if (!map.has(num)) {
        map.set(num, {
          bloque_numero: num,
          bloque_titulo: l.bloque_titulo || `Bloque ${num}`,
          items: []
        });
      }
      map.get(num).items.push(l);
    });

    // Añadir bloques vacíos recién creados
    const empties = emptyBlocksByCourse[cursoId] || [];
    empties.forEach((eb) => {
      if (!map.has(eb.bloque_numero)) {
        map.set(eb.bloque_numero, {
          bloque_numero: eb.bloque_numero,
          bloque_titulo: eb.bloque_titulo,
          items: []
        });
      }
    });

    const blocks = Array.from(map.values()).sort((a, b) => a.bloque_numero - b.bloque_numero);
    blocks.forEach((b) => {
      b.items.sort((a, c) => (a.orden_leccion || 0) - (c.orden_leccion || 0));
    });
    return blocks;
  }

  function render(containerId, cursoId, lecciones, callbacks) {
    const host = document.getElementById(containerId);
    if (!host) return;

    // Guardar siempre callbacks y estado ANTES del return temprano cuando no hay bloques
    window.TCMoodleBuilder._callbacks = callbacks || window.TCMoodleBuilder._callbacks;
    window.TCMoodleBuilder._state = { containerId, cursoId, lecciones: lecciones || [] };

    const q = (callbacks?.searchQuery || "").trim().toLowerCase();
    const filtradas = q
      ? (lecciones || []).filter((l) =>
          (l.titulo || "").toLowerCase().includes(q) ||
          (l.bloque_titulo || "").toLowerCase().includes(q) ||
          (l.codigo_tema || "").toLowerCase().includes(q) ||
          (l.tipo_item || "").toLowerCase().includes(q)
        )
      : lecciones;

    const blocks = groupIntoBlocks(cursoId, filtradas);

    if (blocks.length === 0) {
      host.innerHTML = `
        <div class="tc-moodle-empty" style="padding:36px">
          <div style="font-size:32px;margin-bottom:8px">📚</div>
          <strong style="display:block;font-size:15px;color:var(--text);margin-bottom:6px">Este curso aún no tiene bloques ni contenido</strong>
          <p style="margin-bottom:14px">Crea tu primer bloque estilo Moodle y empieza a añadir lecciones, prácticas o exámenes.</p>
          <button type="button" class="btn btn-primary" onclick="window.TCMoodleBuilder.crearBloque('${containerId}', ${cursoId})">+ Crear Primer Bloque</button>
        </div>
      `;
      return;
    }

    host.innerHTML = `
      <div class="tc-moodle-blocks" id="${containerId}-blocks">
        ${blocks.map((b) => {
          const isCollapsed = !!collapsedBlocks[`${cursoId}-${b.bloque_numero}`];
          const nextOrden = b.items.length + 1;
          return `
            <div class="tc-moodle-block" draggable="true" data-bloque-num="${b.bloque_numero}" data-bloque-tit="${encodeURIComponent(b.bloque_titulo)}">
              <div class="tc-moodle-block-head">
                <div class="tc-moodle-block-title-wrap">
                  <span class="tc-drag-handle" title="Arrastrar bloque para reordenar">⋮⋮</span>
                  <button type="button" class="tc-mini-btn" onclick="window.TCMoodleBuilder.toggleCollapse('${containerId}', ${cursoId}, ${b.bloque_numero})" title="Contraer/Expandir">
                    ${isCollapsed ? "▸" : "▾"}
                  </button>
                  <span class="tc-moodle-block-badge">BLOQUE ${b.bloque_numero}</span>
                  <span class="tc-moodle-block-name" onclick="window.TCMoodleBuilder.renombrarBloque('${containerId}', ${cursoId}, ${b.bloque_numero})" title="Haz clic para renombrar este bloque">
                    ${b.bloque_titulo} ✏️
                  </span>
                </div>
                <div class="tc-moodle-block-actions">
                  <button type="button" class="tc-mini-btn" onclick="window.TCMoodleBuilder.quickAdd(${b.bloque_numero}, '${encodeURIComponent(b.bloque_titulo)}', 'leccion', ${nextOrden})">+ 📖 Lección</button>
                  <button type="button" class="tc-mini-btn" onclick="window.TCMoodleBuilder.quickAdd(${b.bloque_numero}, '${encodeURIComponent(b.bloque_titulo)}', 'practica_guiada', ${nextOrden})">+ 🛠️ Práctica</button>
                  <button type="button" class="tc-mini-btn" style="border-color:rgba(16,185,129,0.45);color:#34d399" onclick="window.TCMoodleBuilder.quickAdd(${b.bloque_numero}, '${encodeURIComponent(b.bloque_titulo)}', 'examen_bloque', ${nextOrden})">+ ✅ Test / Examen</button>
                  ${b.items.length === 0 ? `<button type="button" class="tc-mini-btn danger" onclick="window.TCMoodleBuilder.eliminarBloqueVacio('${containerId}', ${cursoId}, ${b.bloque_numero})" title="Eliminar bloque vacío">🗑️</button>` : ""}
                </div>
              </div>

              <div class="tc-moodle-items" data-bloque-num="${b.bloque_numero}" style="${isCollapsed ? "display:none" : ""}">
                ${b.items.length === 0 ? `
                  <div class="tc-moodle-empty">Bloque vacío · Arrastra aquí una lección o pulsa <strong>+ 📖 Lección</strong> arriba</div>
                ` : b.items.map((l) => {
                  const tm = tipoMeta[l.tipo_item] || tipoMeta.leccion;
                  const isPub = l.estado === "publicado";
                  return `
                    <div class="tc-moodle-item ${isPub ? "" : "is-hidden"}" draggable="true" data-lesson-id="${l.id}" data-bloque-num="${b.bloque_numero}">
                      <div class="tc-moodle-item-main">
                        <span class="tc-drag-handle" title="Arrastrar para reordenar o mover de bloque">⋮⋮</span>
                        <span style="font-size:18px">${tm.icon}</span>
                        <div style="min-width:0">
                          <div style="font-weight:800;font-size:13.5px;color:var(--text)">
                            ${l.titulo}
                            ${l.duracion_minutos ? `<span style="font:600 11px var(--mono);color:var(--muted);margin-left:6px">⏱️ ${l.duracion_minutos}m</span>` : ""}
                          </div>
                          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:3px;font-size:11px;color:var(--muted)">
                            <span style="color:${tm.color};font-weight:700">${tm.label}</span>
                            <span>${l.video_url ? "🎬 Vídeo ✓" : "🎬 Sin vídeo"}</span>
                            <span>${l.pdf_apuntes_url ? "📄 PDF ✓" : "📄 Sin PDF"}</span>
                            ${l.tiene_actividad || l.pdf_boletin_url ? `<span>📋 Actividad</span>` : ""}
                            ${l.es_gratis_preview ? `<span style="color:#4ade80">🔓 Preview</span>` : ""}
                          </div>
                        </div>
                      </div>
                      <div class="tc-moodle-item-actions">
                        <button type="button" class="tc-mini-btn" style="border-color:rgba(16,185,129,0.45);color:#34d399" onclick="window.TCMoodleBuilder.openExamEditor(${l.id}, '${encodeURIComponent(l.titulo)}')" title="Configurar Test Autocorregible">✅ Test Auto</button>
                        <button type="button" class="tc-mini-btn" onclick="window.TCMoodleBuilder.pedirACiudadIA(${l.id}, '${encodeURIComponent(l.titulo)}')" title="Pedir vídeo o test a Ciudad IA">🤖 Ciudad IA</button>
                        <a href="aula.html?curso=${encodeURIComponent(callbacks?.cursoSlug || l.curso_slug || '')}&leccion=${encodeURIComponent(l.slug || l.id)}" target="_blank" class="tc-mini-btn" title="Previsualizar en el Aula" style="${(callbacks?.cursoSlug || l.curso_slug) ? '' : 'display:none'}">🏫 Aula</a>
                        <button type="button" class="tc-mini-btn" onclick="window.TCMoodleBuilder.toggleProp(${l.id}, 'estado', '${isPub ? "oculto" : "publicado"}')" title="Mostrar u ocultar a los alumnos">
                          ${isPub ? "👁️ Visible" : "🙈 Oculto"}
                        </button>
                        <button type="button" class="tc-mini-btn" onclick="window.TCMoodleBuilder.toggleProp(${l.id}, 'es_gratis_preview', ${!l.es_gratis_preview})" title="Vista previa gratuita">
                          ${l.es_gratis_preview ? "🔓 Preview" : "🔒"}
                        </button>
                        <button type="button" class="tc-mini-btn" onclick="window.TCMoodleBuilder.edit(${l.id})" title="Editar contenido">✏️ Editar</button>
                        <button type="button" class="tc-mini-btn danger" onclick="window.TCMoodleBuilder.del(${l.id})" title="Eliminar">🗑️</button>
                      </div>
                    </div>
                  `;
                }).join("")}
              </div>
            </div>
          `;
        }).join("")}
      </div>
    `;

    // Guardar callbacks actuales (ya guardados arriba)
    attachDragAndDrop(containerId, cursoId, lecciones, callbacks);
  }

  function attachDragAndDrop(containerId, cursoId, lecciones, callbacks) {
    const blocksRoot = document.getElementById(`${containerId}-blocks`);
    if (!blocksRoot) return;

    let draggedType = null; // "item" | "block"
    let draggedId = null;
    let draggedBlockNum = null;

    // --- ITEMS DRAG ---
    blocksRoot.querySelectorAll(".tc-moodle-item").forEach((itemEl) => {
      itemEl.addEventListener("dragstart", (e) => {
        e.stopPropagation();
        draggedType = "item";
        draggedId = parseInt(itemEl.dataset.lessonId, 10);
        itemEl.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", String(draggedId));
      });

      itemEl.addEventListener("dragend", () => {
        itemEl.classList.remove("dragging");
        blocksRoot.querySelectorAll(".drag-over, .drag-over-list").forEach((el) => {
          el.classList.remove("drag-over", "drag-over-list");
        });
      });

      itemEl.addEventListener("dragover", (e) => {
        if (draggedType !== "item") return;
        e.preventDefault();
        e.stopPropagation();
        const draggingEl = blocksRoot.querySelector(".tc-moodle-item.dragging");
        if (!draggingEl || draggingEl === itemEl) return;
        const rect = itemEl.getBoundingClientRect();
        const after = (e.clientY - rect.top) > rect.height / 2;
        const list = itemEl.parentElement;
        if (after) {
          list.insertBefore(draggingEl, itemEl.nextSibling);
        } else {
          list.insertBefore(draggingEl, itemEl);
        }
      });
    });

    // --- ITEM LISTS DROP (incluyendo bloques vacíos) ---
    blocksRoot.querySelectorAll(".tc-moodle-items").forEach((listEl) => {
      listEl.addEventListener("dragover", (e) => {
        if (draggedType !== "item") return;
        e.preventDefault();
        listEl.classList.add("drag-over-list");
        const draggingEl = blocksRoot.querySelector(".tc-moodle-item.dragging");
        if (draggingEl && listEl.querySelectorAll(".tc-moodle-item").length === 0) {
          const emptyMsg = listEl.querySelector(".tc-moodle-empty");
          if (emptyMsg) emptyMsg.remove();
          listEl.appendChild(draggingEl);
        }
      });

      listEl.addEventListener("dragleave", () => {
        listEl.classList.remove("drag-over-list");
      });

      listEl.addEventListener("drop", async (e) => {
        if (draggedType !== "item") return;
        e.preventDefault();
        e.stopPropagation();
        listEl.classList.remove("drag-over-list");
        await persistDomOrder(blocksRoot, callbacks.reload);
      });
    });

    // --- BLOCKS DRAG ---
    blocksRoot.querySelectorAll(".tc-moodle-block").forEach((blockEl) => {
      blockEl.addEventListener("dragstart", (e) => {
        if (e.target.closest(".tc-moodle-item")) return;
        draggedType = "block";
        draggedBlockNum = parseInt(blockEl.dataset.bloqueNum, 10);
        blockEl.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
      });

      blockEl.addEventListener("dragend", () => {
        blockEl.classList.remove("dragging");
        blocksRoot.querySelectorAll(".drag-over").forEach((el) => el.classList.remove("drag-over"));
      });

      blockEl.addEventListener("dragover", (e) => {
        if (draggedType !== "block") return;
        e.preventDefault();
        const draggingBlock = blocksRoot.querySelector(".tc-moodle-block.dragging");
        if (!draggingBlock || draggingBlock === blockEl) return;
        const rect = blockEl.getBoundingClientRect();
        const after = (e.clientY - rect.top) > rect.height / 2;
        if (after) {
          blocksRoot.insertBefore(draggingBlock, blockEl.nextSibling);
        } else {
          blocksRoot.insertBefore(draggingBlock, blockEl);
        }
      });

      blockEl.addEventListener("drop", async (e) => {
        if (draggedType !== "block") return;
        e.preventDefault();
        await persistDomOrder(blocksRoot, callbacks.reload);
      });
    });
  }

  async function persistDomOrder(blocksRoot, reloadFn) {
    const items = [];
    const blockEls = blocksRoot.querySelectorAll(".tc-moodle-block");
    blockEls.forEach((bEl, bIdx) => {
      const nuevoBloqueNum = bIdx + 1;
      const bloqueTitulo = decodeURIComponent(bEl.dataset.bloqueTit || `Bloque ${nuevoBloqueNum}`);
      const itemEls = bEl.querySelectorAll(".tc-moodle-item");
      itemEls.forEach((itEl, iIdx) => {
        const id = parseInt(itEl.dataset.lessonId, 10);
        if (id) {
          items.push({
            id,
            bloque_numero: nuevoBloqueNum,
            bloque_titulo: bloqueTitulo,
            orden_leccion: iIdx + 1
          });
        }
      });
    });

    if (items.length > 0) {
      await saveReorder(items, reloadFn);
    }
  }

  return {
    slugify,
    render,
    crearBloque(containerId, cursoId) {
      if (!cursoId || isNaN(cursoId)) {
        if (window.tcToast) window.tcToast("Selecciona primero un curso", "error");
        return;
      }
      const state = this._state || {};
      const blocks = groupIntoBlocks(cursoId, state.lecciones || []);
      const nextNum = blocks.length > 0 ? Math.max(...blocks.map((b) => b.bloque_numero)) + 1 : 1;
      const titulo = prompt(`Nombre del nuevo Bloque ${nextNum}:`, `Bloque ${nextNum}: `);
      if (!titulo || !titulo.trim()) return;
      if (!emptyBlocksByCourse[cursoId]) emptyBlocksByCourse[cursoId] = [];
      emptyBlocksByCourse[cursoId].push({ bloque_numero: nextNum, bloque_titulo: titulo.trim() });
      render(containerId, cursoId, state.lecciones || [], this._callbacks);
    },
    eliminarBloqueVacio(containerId, cursoId, bloqueNum) {
      if (emptyBlocksByCourse[cursoId]) {
        emptyBlocksByCourse[cursoId] = emptyBlocksByCourse[cursoId].filter((b) => b.bloque_numero !== bloqueNum);
      }
      render(containerId, cursoId, this._state?.lecciones || [], this._callbacks);
    },
    toggleCollapse(containerId, cursoId, bloqueNum) {
      const k = `${cursoId}-${bloqueNum}`;
      collapsedBlocks[k] = !collapsedBlocks[k];
      render(containerId, cursoId, this._state?.lecciones || [], this._callbacks);
    },
    async renombrarBloque(containerId, cursoId, bloqueNum) {
      const state = this._state || {};
      const blocks = groupIntoBlocks(cursoId, state.lecciones || []);
      const blk = blocks.find((b) => b.bloque_numero === bloqueNum);
      if (!blk) return;
      const nuevoNombre = prompt(`Nuevo título para el Bloque ${bloqueNum}:`, blk.bloque_titulo);
      if (!nuevoNombre || !nuevoNombre.trim() || nuevoNombre.trim() === blk.bloque_titulo) return;

      const cleanTitle = nuevoNombre.trim();
      if (blk.items.length === 0 && emptyBlocksByCourse[cursoId]) {
        const eb = emptyBlocksByCourse[cursoId].find((x) => x.bloque_numero === bloqueNum);
        if (eb) eb.bloque_titulo = cleanTitle;
        render(containerId, cursoId, state.lecciones || [], this._callbacks);
        return;
      }

      const itemsToUpdate = blk.items.map((l, idx) => ({
        id: l.id,
        bloque_numero: bloqueNum,
        bloque_titulo: cleanTitle,
        orden_leccion: l.orden_leccion || idx + 1
      }));
      await saveReorder(itemsToUpdate, this._callbacks?.reload);
    },
    quickAdd(bloqueNum, encodedTitulo, tipoItem, nextOrden) {
      this._callbacks?.onQuickAdd?.({
        bloque_numero: bloqueNum,
        bloque_titulo: decodeURIComponent(encodedTitulo),
        tipo_item: tipoItem,
        orden_leccion: nextOrden
      });
    },
    edit(id) { this._callbacks?.onEdit?.(id); },
    del(id) { this._callbacks?.onDelete?.(id); },
    toggleProp(id, prop, val) { this._callbacks?.onToggleProp?.(id, prop, val); },

    async aplicarPlantillaBloque(containerId, cursoId, tipo = "estandar") {
      if (!cursoId || isNaN(cursoId)) {
        window.tcToast && window.tcToast("Selecciona primero un curso", "error");
        return;
      }
      const cfg = window.TC_CONFIG || {};
      const token = localStorage.getItem("tc_jwt_token") || "";
      const state = this._state || {};
      const blocks = groupIntoBlocks(cursoId, state.lecciones || []);
      const bNum = blocks.length > 0 ? Math.max(...blocks.map((b) => b.bloque_numero)) + 1 : 1;
      const bTit = tipo === "iman" ? `Bloque ${bNum}: Mini-Curso Imán Gratis` : `Bloque ${bNum}: Unidad Práctica`;
      const items = tipo === "iman"
        ? [
            { tipo_item: "leccion", titulo: "Clase 1: Concepto clave sin rodeos", es_gratis_preview: true, duracion_minutos: 10 },
            { tipo_item: "examen_bloque", titulo: "Mini-Test Autocorregible Gratis", es_gratis_preview: true, duracion_minutos: 8 }
          ]
        : [
            { tipo_item: "leccion", titulo: `Tema ${bNum}.1: Teoría y Comandos`, duracion_minutos: 15 },
            { tipo_item: "practica_guiada", titulo: `Práctica ${bNum}.2: Boletín Guiado`, tiene_actividad: true, duracion_minutos: 25 },
            { tipo_item: "examen_bloque", titulo: `Test ${bNum}.3: Evaluación Autocorregible`, duracion_minutos: 10 }
          ];
      try {
        for (let i = 0; i < items.length; i++) {
          const it = items[i];
          await fetch(`${cfg.FUNCTIONS_URL}/api/lecciones`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "apikey": cfg.SUPABASE_PUBLISHABLE_KEY || "",
              "Authorization": `Bearer ${cfg.SUPABASE_PUBLISHABLE_KEY || ""}`,
              "x-user-token": token
            },
            body: JSON.stringify({
              curso_id: cursoId,
              bloque_numero: bNum,
              bloque_titulo: bTit,
              orden_leccion: i + 1,
              slug: slugify(`${bNum}-${i + 1}-${it.titulo}`) + "-" + Date.now().toString().slice(-4),
              estado: "publicado",
              ...it
            })
          });
        }
        window.tcToast && window.tcToast("Plantilla creada ✓", "success");
        this._callbacks?.reload?.();
      } catch (e) {
        window.tcToast && window.tcToast("Error creando plantilla: " + e.message, "error");
      }
    },

    async pedirACiudadIA(leccionId, encodedTitulo) {
      const titulo = decodeURIComponent(encodedTitulo || "");
      const tema = prompt("¿Qué quieres pedir a Ciudad IA (Rodolfo/Paco) para esta lección?", `Crear vídeo corto + test autocorregible para: ${titulo}`);
      if (!tema || !tema.trim()) return;
      try {
        const cfg = window.TC_CONFIG || {};
        const supa = window.supabase?.createClient(cfg.SUPABASE_URL, cfg.SUPABASE_PUBLISHABLE_KEY);
        if (supa) {
          await supa.from("ia_buzon_junta").insert({ tema: `[Lección #${leccionId}] ${tema.trim()}`, estado: "pendiente" });
        }
        window.tcToast && window.tcToast("Petición enviada al Buzón de la Junta IA ✓", "success");
      } catch (e) {
        window.tcToast && window.tcToast("No se pudo enviar a Ciudad IA: " + e.message, "error");
      }
    },

    async openExamEditor(leccionId, encodedTitulo) {
      const titulo = decodeURIComponent(encodedTitulo || "Evaluación");
      const cfg = window.TC_CONFIG || {};
      const token = localStorage.getItem("tc_jwt_token") || "";
      const apiEx = async (path, method = "GET", body = null) => {
        const res = await fetch(`${cfg.FUNCTIONS_URL}/api/${path}`, {
          method,
          headers: {
            "Content-Type": "application/json",
            "apikey": cfg.SUPABASE_PUBLISHABLE_KEY || "",
            "Authorization": `Bearer ${cfg.SUPABASE_PUBLISHABLE_KEY || ""}`,
            "x-user-token": token
          },
          ...(body ? { body: JSON.stringify(body) } : {})
        });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "Error en API exámenes");
        return data;
      };

      let modal = document.getElementById("tc-exam-editor-modal");
      if (!modal) {
        modal = document.createElement("div");
        modal.id = "tc-exam-editor-modal";
        modal.className = "modal-bg";
        document.body.appendChild(modal);
      }
      modal.innerHTML = `<div class="modal-card" style="max-width:860px;width:96vw;max-height:90vh;overflow-y:auto"><div style="padding:30px;text-align:center;color:var(--muted)">Cargando editor de examen...</div></div>`;
      modal.classList.add("open");

      let currentCfg = { modo: "autocorregible", nota_minima: 5, tiempo_limite_min: "", max_intentos: 0, mezclar_preguntas: true, mezclar_opciones: true, mostrar_correccion: "siempre", es_publico_gancho: false };
      let preguntas = [];
      try {
        const d = await apiEx(`examenes/config?leccion_id=${leccionId}`);
        if (d.config) currentCfg = { ...currentCfg, ...d.config };
        preguntas = d.preguntas || [];
      } catch (e) {
        modal.querySelector(".modal-card").innerHTML = `<div style="padding:24px;color:var(--red)">Error: ${e.message}</div>`;
        return;
      }

      const renderEditor = () => {
        modal.querySelector(".modal-card").innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;padding-bottom:10px;border-bottom:1px solid var(--border)">
            <div>
              <h3 style="margin:0">✅ Editor de Test Autocorregible</h3>
              <div style="font-size:12.5px;color:var(--muted)">${titulo} (Lección #${leccionId})</div>
            </div>
            <button type="button" class="drawer-close" onclick="document.getElementById('tc-exam-editor-modal').classList.remove('open')">✕</button>
          </div>
          <div class="grid-3" style="gap:10px;margin-bottom:12px">
            <div class="field" style="margin:0"><label>Modo</label><select id="ex-ed-modo" class="tc-select"><option value="autocorregible" ${currentCfg.modo==='autocorregible'?'selected':''}>Autocorregible</option><option value="mixto" ${currentCfg.modo==='mixto'?'selected':''}>Mixto (Test + Manual)</option><option value="manual" ${currentCfg.modo==='manual'?'selected':''}>Solo Manual</option></select></div>
            <div class="field" style="margin:0"><label>Nota Mínima</label><input id="ex-ed-nota" type="number" step="0.5" min="0" max="10" class="tc-input" value="${currentCfg.nota_minima}"></div>
            <div class="field" style="margin:0"><label>Tiempo límite (min, vacío=sin)</label><input id="ex-ed-tiempo" type="number" min="1" class="tc-input" value="${currentCfg.tiempo_limite_min || ''}"></div>
            <div class="field" style="margin:0"><label>Máx. Intentos (0=ilimitados)</label><input id="ex-ed-int" type="number" min="0" class="tc-input" value="${currentCfg.max_intentos || 0}"></div>
            <div class="field" style="margin:0"><label>Mostrar corrección</label><select id="ex-ed-vis" class="tc-select"><option value="siempre" ${currentCfg.mostrar_correccion==='siempre'?'selected':''}>Siempre</option><option value="al_agotar" ${currentCfg.mostrar_correccion==='al_agotar'?'selected':''}>Al agotar intentos</option><option value="solo_nota" ${currentCfg.mostrar_correccion==='solo_nota'?'selected':''}>Solo nota</option></select></div>
            <div class="field" style="margin:0;display:flex;flex-direction:column;justify-content:center;gap:4px">
              <label><input type="checkbox" id="ex-ed-mixq" ${currentCfg.mezclar_preguntas?'checked':''}> Mezclar preguntas</label>
              <label><input type="checkbox" id="ex-ed-pub" ${currentCfg.es_publico_gancho?'checked':''}> 🧲 Test gancho público</label>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px">
            <button type="button" class="btn btn-primary" id="ex-save-cfg">💾 Guardar Configuración</button>
            <button type="button" class="btn btn-gold" id="ex-gen-ia">✨ Generar 5 Preguntas con IA</button>
            <button type="button" class="btn btn-ghost" id="ex-add-q">+ Añadir Pregunta Manual</button>
          </div>
          <div id="ex-q-list" style="display:grid;gap:10px">
            ${preguntas.length === 0 ? `<div style="padding:20px;text-align:center;color:var(--muted);border:1px dashed var(--border);border-radius:12px">Aún no hay preguntas. Pulsa <strong>✨ Generar 5 Preguntas con IA</strong> o añade una manual.</div>` : preguntas.map((q, idx) => `
              <div style="background:var(--bg-2);border:1px solid var(--border);border-radius:12px;padding:12px">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                  <strong>#${idx + 1} · [${q.tipo}] (${q.puntos} pts)</strong>
                  <button type="button" class="tc-mini-btn danger" data-del-q="${q.id}">🗑️</button>
                </div>
                <div style="font-size:13.5px;margin:6px 0">${q.enunciado}</div>
                ${q.codigo_opcional ? `<pre style="background:#050912;padding:8px;border-radius:8px;font:12px var(--mono);color:#7dd3fc">${q.codigo_opcional}</pre>` : ""}
                <div style="font-size:12px;color:#4ade80">Correcta: ${JSON.stringify(q.respuesta_correcta_json)}</div>
              </div>
            `).join("")}
          </div>
        `;

        document.getElementById("ex-save-cfg").onclick = async () => {
          const saved = await apiEx("examenes/config", "POST", {
            leccion_id: leccionId,
            modo: document.getElementById("ex-ed-modo").value,
            nota_minima: parseFloat(document.getElementById("ex-ed-nota").value || "5"),
            tiempo_limite_min: document.getElementById("ex-ed-tiempo").value ? parseInt(document.getElementById("ex-ed-tiempo").value, 10) : null,
            max_intentos: parseInt(document.getElementById("ex-ed-int").value || "0", 10),
            mezclar_preguntas: document.getElementById("ex-ed-mixq").checked,
            es_publico_gancho: document.getElementById("ex-ed-pub").checked,
            mostrar_correccion: document.getElementById("ex-ed-vis").value
          });
          currentCfg = saved.config;
          window.tcToast && window.tcToast("Configuración guardada ✓", "success");
        };

        document.getElementById("ex-gen-ia").onclick = async () => {
          if (!currentCfg.id) {
            const saved = await apiEx("examenes/config", "POST", { leccion_id: leccionId, modo: "autocorregible" });
            currentCfg = saved.config;
          }
          window.tcToast && window.tcToast("Generando preguntas con IA...", "info");
          const gen = await apiEx("examenes/generar-ia", "POST", { leccion_id: leccionId, tema: titulo, cantidad: 10 });
          const ins = await apiEx("examenes/preguntas", "POST", { examen_id: currentCfg.id, preguntas: gen.preguntas });
          preguntas = preguntas.concat(ins.preguntas || []);
          window.tcToast && window.tcToast("Preguntas añadidas ✓", "success");
          renderEditor();
        };

        document.getElementById("ex-add-q").onclick = async () => {
          if (!currentCfg.id) {
            const saved = await apiEx("examenes/config", "POST", { leccion_id: leccionId, modo: "autocorregible" });
            currentCfg = saved.config;
          }
          const en = prompt("Enunciado de la pregunta:");
          if (!en) return;
          const tipo = prompt("Tipo (opcion_unica | verdadero_falso | respuesta_corta):", "opcion_unica") || "opcion_unica";
          let opciones = [];
          let correcta = "";
          if (tipo === "opcion_unica") {
            const rawOps = prompt("4 opciones separadas por | :", "Opción A|Opción B|Opción C|Opción D") || "";
            opciones = rawOps.split("|").map(x => x.trim());
            correcta = parseInt(prompt("Índice correcto (0, 1, 2 o 3):", "0") || "0", 10);
          } else if (tipo === "verdadero_falso") {
            opciones = ["Verdadero", "Falso"];
            correcta = parseInt(prompt("0 para Verdadero, 1 para Falso:", "0") || "0", 10);
          } else {
            correcta = prompt("Respuesta exacta esperada:", "") || "";
          }
          const exp = prompt("Explicación didáctica:", "") || "";
          const resQ = await apiEx("examenes/preguntas", "POST", {
            examen_id: currentCfg.id,
            orden: preguntas.length + 1,
            tipo,
            enunciado: en,
            opciones_json: opciones,
            respuesta_correcta_json: correcta,
            explicacion: exp
          });
          preguntas.push(resQ.pregunta);
          renderEditor();
        };

        modal.querySelectorAll("[data-del-q]").forEach(b => {
          b.onclick = async () => {
            const qid = b.getAttribute("data-del-q");
            await apiEx(`examenes/preguntas?id=${qid}`, "DELETE");
            preguntas = preguntas.filter(x => String(x.id) !== String(qid));
            renderEditor();
          };
        });
      };

      renderEditor();
    },

    async renderExamAnalytics(containerId) {
      const box = document.getElementById(containerId);
      if (!box) return;
      const cfg = window.TC_CONFIG || {};
      const token = localStorage.getItem("tc_jwt_token") || "";
      try {
        const res = await fetch(`${cfg.FUNCTIONS_URL}/api/examenes/analiticas`, {
          headers: { "apikey": cfg.SUPABASE_PUBLISHABLE_KEY || "", "Authorization": `Bearer ${cfg.SUPABASE_PUBLISHABLE_KEY || ""}`, "x-user-token": token }
        });
        const d = await res.json();
        if (!d.ok) return;
        const r = d.resumen || {};
        box.innerHTML = `
          <div class="card" style="margin-top:18px;border-color:rgba(6,182,212,0.35)">
            <h3 style="font-size:16px;margin-bottom:10px">📊 Analíticas de Exámenes Autocorregibles</h3>
            <div class="grid-3" style="gap:10px;margin-bottom:10px">
              <div style="background:var(--bg-2);padding:10px;border-radius:10px"><div style="font-size:11px;color:var(--muted)">TESTS ACTIVOS</div><strong>${r.total_examenes || 0}</strong></div>
              <div style="background:var(--bg-2);padding:10px;border-radius:10px"><div style="font-size:11px;color:var(--muted)">INTENTOS / APROBADOS</div><strong>${r.total_intentos || 0} (${r.tasa_aprobado || 0}%)</strong></div>
              <div style="background:var(--bg-2);padding:10px;border-radius:10px"><div style="font-size:11px;color:var(--muted)">NOTA MEDIA</div><strong style="color:var(--sky)">${r.nota_media || 0} / 10</strong></div>
            </div>
            ${(d.top_falladas || []).length ? `<div style="font-size:12.5px;color:var(--muted)"><strong>Preguntas más falladas:</strong> ${(d.top_falladas || []).map(x => `${x.enunciado.slice(0, 60)} (${x.fallos} fallos)`).join(" · ")}</div>` : ""}
          </div>
        `;
      } catch (_) {}
    }
  };
})();
