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
                  <button type="button" class="tc-mini-btn" onclick="window.TCMoodleBuilder.quickAdd(${b.bloque_numero}, '${encodeURIComponent(b.bloque_titulo)}', 'examen_bloque', ${nextOrden})">+ 📝 Examen</button>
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
                            ${l.pdf_apuntes_url ? `<span>📄 Apuntes</span>` : ""}
                            ${l.tiene_actividad || l.pdf_boletin_url ? `<span>📋 Actividad</span>` : ""}
                            ${l.video_url ? `<span>🎬 Vídeo</span>` : ""}
                            ${l.es_gratis_preview ? `<span style="color:#4ade80">🔓 Gratis</span>` : ""}
                          </div>
                        </div>
                      </div>
                      <div class="tc-moodle-item-actions">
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
    toggleProp(id, prop, val) { this._callbacks?.onToggleProp?.(id, prop, val); }
  };
})();
