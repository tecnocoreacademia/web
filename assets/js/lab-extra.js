/**
 * TecnoCore Lab Extra Pack (#36-#70 + #127)
 * Añade 20+ herramientas técnicas SMR/ASIR al workspace de laboratorio.html sin regresiones.
 */
(() => {
  const EXTRA_TOOLS = [
    { id: "rj45", cat: "Redes", label: "🔌 Cable RJ45 T568A/B", tip: "Orden de hilos directo/cruzado para 1º SMR." },
    { id: "raid", cat: "Sistemas & Linux", label: "💽 Calculadora RAID", tip: "Capacidad útil, paridad y tolerancia a fallos (RAID 0/1/5/6/10)." },
    { id: "route", cat: "Redes", label: "🧭 Enrutamiento & Wildcard", tip: "Simulador ip route + Máscara Wildcard Cisco ACL." },
    { id: "vhost", cat: "Desarrollo & Datos", label: "🌐 VirtualHost Apache/Nginx", tip: "Generador listo de server blocks, a2ensite y SSL Certbot." },
    { id: "docker", cat: "Desarrollo & Datos", label: "🐳 Dockerfile & Compose", tip: "Genera stacks Docker (PHP+MySQL, Python, Node) en 1 clic." },
    { id: "systemd", cat: "Sistemas & Linux", label: "⚙️ systemd .service & fstab", tip: "Convierte scripts en servicios Linux y genera líneas /etc/fstab." },
    { id: "regex", cat: "Desarrollo & Datos", label: "🔎 Regex & find/grep", tip: "Tester de expresiones regulares + constructor find/grep." },
    { id: "logic", cat: "Sistemas & Linux", label: "⚡ Puertas Lógicas, CPU & PC", tip: "Tablas AND/OR/XOR, Wattage PC y planificación CPU." },
    { id: "osi", cat: "Redes", label: "📡 Modelo OSI, DNS & HTTP", tip: "Capas OSI/TCP-IP, registros DNS y códigos HTTP." },
    { id: "norm", cat: "Desarrollo & Datos", label: "🗂️ Normalización 1-3FN & ER", tip: "Checklist 1FN/2FN/3FN, diagramas ER Mermaid y YAML/CSV." },
    { id: "bw", cat: "Redes", label: "⏱️ Ancho Banda, Energía & Tar", tip: "Tiempos de descarga, coste servidor 24/7 y comandos tar/rsync/git." }
  ];

  const COLORS_568B = [
    { name: "Blanco / Naranja", solid: "#f97316", striped: true, role: "TX+ (Datos +)" },
    { name: "Naranja", solid: "#f97316", striped: false, role: "TX- (Datos -)" },
    { name: "Blanco / Verde", solid: "#16a34a", striped: true, role: "RX+ (Recibe +)" },
    { name: "Azul", solid: "#2563eb", striped: false, role: "Par 1 (Voz / PoE)" },
    { name: "Blanco / Azul", solid: "#2563eb", striped: true, role: "Par 1 (Voz / PoE)" },
    { name: "Verde", solid: "#16a34a", striped: false, role: "RX- (Recibe -)" },
    { name: "Blanco / Marrón", solid: "#78350f", striped: true, role: "Par 4 (Gigabit / PoE)" },
    { name: "Marrón", solid: "#78350f", striped: false, role: "Par 4 (Gigabit / PoE)" }
  ];
  const COLORS_568A = [
    { name: "Blanco / Verde", solid: "#16a34a", striped: true, role: "RX+ / TX+" },
    { name: "Verde", solid: "#16a34a", striped: false, role: "RX- / TX-" },
    { name: "Blanco / Naranja", solid: "#f97316", striped: true, role: "TX+ / RX+" },
    { name: "Azul", solid: "#2563eb", striped: false, role: "Par 1 (Voz / PoE)" },
    { name: "Blanco / Azul", solid: "#2563eb", striped: true, role: "Par 1 (Voz / PoE)" },
    { name: "Naranja", solid: "#f97316", striped: false, role: "TX- / RX-" },
    { name: "Blanco / Marrón", solid: "#78350f", striped: true, role: "Par 4 (Gigabit / PoE)" },
    { name: "Marrón", solid: "#78350f", striped: false, role: "Par 4 (Gigabit / PoE)" }
  ];

  function copyTxt(txt) {
    navigator.clipboard?.writeText(txt).then(() => window.tcToast && window.tcToast("📋 Copiado al portapapeles", "success"));
  }
  window.tcLabCopy = copyTxt;

  function saveVault(titulo, txt) {
    const prev = localStorage.getItem("tc_est_vault") || "";
    const next = `${prev}\n\n[${new Date().toLocaleDateString("es-ES")} · ${titulo}]\n${txt}`.trim();
    localStorage.setItem("tc_est_vault", next);
    window.tcToast && window.tcToast("💾 Guardado en tu Baúl de Apuntes (estudio.html)", "success");
  }
  window.tcLabSaveVault = saveVault;

  document.addEventListener("DOMContentLoaded", () => {
    const sidebar = document.getElementById("lab-tabs");
    const mobileSel = document.getElementById("lab-mobile-select");
    const ws = document.querySelector(".lab-workspace");
    if (!sidebar || !ws) return;

    // 1. Inyectar barra rápida de historial + guardar en baúl + link compartible
    const topCard = ws.querySelector(".card");
    if (topCard && !document.getElementById("lab-deep-link-btn")) {
      const actions = document.createElement("div");
      actions.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;align-items:center";
      actions.innerHTML = `
        <button type="button" id="lab-deep-link-btn" class="btn btn-ghost" style="padding:6px 12px;min-height:auto;font-size:12px" onclick="window.tcShareLabLink()">🔗 Copiar enlace herramienta</button>
        <button type="button" class="btn btn-ghost" style="padding:6px 12px;min-height:auto;font-size:12px" onclick="window.tcSaveActivePanel()">💾 Guardar en Baúl</button>
      `;
      topCard.appendChild(actions);
    }

    window.tcShareLabLink = () => {
      const activeTab = document.querySelector(".lab-tab.active")?.dataset.tab || "subnet";
      const u = `${location.origin}${location.pathname}?tool=${encodeURIComponent(activeTab)}`;
      copyTxt(u);
    };
    window.tcSaveActivePanel = () => {
      const panel = document.querySelector(".lab-panel.active");
      if (!panel) return;
      const title = panel.querySelector("h2,h3")?.textContent || "Cálculo Laboratorio";
      const text = (panel.innerText || "").slice(0, 1200);
      saveVault(title, text);
    };

    // 2. Añadir botones al sidebar y mobile select
    const sep = document.createElement("div");
    sep.className = "lab-cat";
    sep.textContent = "Suite Extra SMR/ASIR";
    sidebar.appendChild(sep);

    EXTRA_TOOLS.forEach(t => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lab-tab";
      btn.dataset.tab = t.id;
      btn.textContent = t.label;
      btn.onclick = () => window.switchLab && window.switchLab(t.id);
      sidebar.appendChild(btn);

      if (mobileSel) {
        const opt = document.createElement("option");
        opt.value = t.id;
        opt.textContent = `${t.cat} · ${t.label}`;
        mobileSel.appendChild(opt);
      }
    });

    // 3. Crear los paneles HTML de las nuevas herramientas
    const wrap = document.createElement("div");
    wrap.innerHTML = `
      <!-- RJ45 T568A/B -->
      <section id="lab-rj45" class="lab-panel card">
        <h2>🔌 Simulador de Cableado RJ45 (T568A vs T568B)</h2>
        <p style="font-size:13.5px;color:var(--muted);margin-bottom:12px">Vista frontal del conector RJ45 (pines dorados hacia ti, pestaña detrás). Compara cable directo y cruzado pin a pin.</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px">
          <button type="button" class="btn btn-primary" onclick="tcRenderRJ45('directo')">Cable Directo (T568B – T568B)</button>
          <button type="button" class="btn btn-ghost" onclick="tcRenderRJ45('directo_a')">Cable Directo (T568A – T568A)</button>
          <button type="button" class="btn btn-gold" onclick="tcRenderRJ45('cruzado')">Cable Cruzado (T568A – T568B)</button>
        </div>
        <div id="rj45-view" class="grid-2" style="gap:16px"></div>
        <div id="rj45-tip" class="tc-alert tip" style="margin-top:14px"></div>
      </section>

      <!-- RAID -->
      <section id="lab-raid" class="lab-panel card">
        <h2>💽 Calculadora de RAID (0, 1, 5, 6, 10)</h2>
        <div class="grid-3" style="gap:10px;margin:12px 0">
          <div><label>Nivel RAID</label><select id="raid-lvl" class="tc-select" onchange="tcCalcRaid()"><option value="0">RAID 0 (Striping)</option><option value="1">RAID 1 (Espejo)</option><option value="5" selected>RAID 5 (1 paridad)</option><option value="6">RAID 6 (2 paridades)</option><option value="10">RAID 10 (1+0)</option></select></div>
          <div><label>Nº Discos</label><input id="raid-n" type="number" min="2" max="24" value="4" class="tc-input" oninput="tcCalcRaid()"></div>
          <div><label>Capacidad/Disco (TB)</label><input id="raid-gb" type="number" min="0.5" step="0.5" value="2" class="tc-input" oninput="tcCalcRaid()"></div>
        </div>
        <div id="raid-out" class="sub-grid"></div>
      </section>

      <!-- ROUTE + WILDCARD -->
      <section id="lab-route" class="lab-panel card">
        <h2>🧭 Calculadora Wildcard (Cisco ACL/OSPF) &amp; Tabla ip route</h2>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin:12px 0">
          <input id="wc-mask" class="tc-input" value="255.255.255.192" placeholder="Máscara o /26" style="flex:1;min-width:180px;font-family:var(--mono)" oninput="tcCalcWc()">
          <button type="button" class="btn btn-primary" onclick="tcCalcWc()">Calcular Wildcard</button>
        </div>
        <div id="wc-out" class="sub-box" style="margin-bottom:16px"></div>
        <h3>Simulador Longest Prefix Match (<code>ip route</code>)</h3>
        <input id="rt-ip" class="tc-input" value="192.168.10.75" placeholder="IP destino" style="margin:8px 0;font-family:var(--mono)" oninput="tcSimRoute()">
        <div id="rt-out" class="sub-box"></div>
      </section>

      <!-- VIRTUALHOST + SSL -->
      <section id="lab-vhost" class="lab-panel card">
        <h2>🌐 Generador VirtualHost Apache / Nginx + Certbot SSL</h2>
        <div class="grid-3" style="gap:10px;margin:12px 0">
          <div><label>Servidor</label><select id="vh-srv" class="tc-select" onchange="tcGenVhost()"><option value="nginx">Nginx</option><option value="apache">Apache2</option></select></div>
          <div><label>Dominio</label><input id="vh-dom" class="tc-input" value="aula.tecnocore.es" oninput="tcGenVhost()"></div>
          <div><label>Puerto / Carpeta</label><input id="vh-root" class="tc-input" value="/var/www/tecnocore" oninput="tcGenVhost()"></div>
        </div>
        <pre id="vh-out" style="background:#050912;padding:14px;border-radius:12px;color:#7dd3fc;overflow:auto"></pre>
        <button type="button" class="btn btn-primary" style="margin-top:10px" onclick="tcLabCopy(document.getElementById('vh-out').textContent)">📋 Copiar Configuración</button>
      </section>

      <!-- DOCKER -->
      <section id="lab-docker" class="lab-panel card">
        <h2>🐳 Generador Rápido Dockerfile &amp; docker-compose.yml</h2>
        <select id="dk-stack" class="tc-select" style="margin:10px 0" onchange="tcGenDocker()">
          <option value="php">LAMP / PHP 8.2 + MySQL 8</option>
          <option value="py">Python FastAPI / Flask + PostgreSQL</option>
          <option value="node">Node.js + Redis</option>
        </select>
        <pre id="dk-out" style="background:#050912;padding:14px;border-radius:12px;color:#34d399;overflow:auto"></pre>
        <button type="button" class="btn btn-primary" style="margin-top:10px" onclick="tcLabCopy(document.getElementById('dk-out').textContent)">📋 Copiar docker-compose.yml</button>
      </section>

      <!-- SYSTEMD + FSTAB -->
      <section id="lab-systemd" class="lab-panel card">
        <h2>⚙️ Constructor systemd (.service) &amp; /etc/fstab</h2>
        <div class="grid-2" style="gap:10px;margin:10px 0">
          <div><label>Nombre Servicio</label><input id="sd-name" class="tc-input" value="mibot" oninput="tcGenSystemd()"></div>
          <div><label>Comando ExecStart</label><input id="sd-cmd" class="tc-input" value="/usr/bin/python3 /opt/mibot/app.py" oninput="tcGenSystemd()"></div>
        </div>
        <pre id="sd-out" style="background:#050912;padding:14px;border-radius:12px;color:#fde047;overflow:auto"></pre>
        <h3 style="margin-top:14px">Ejemplo seguro /etc/fstab (UUID + ext4)</h3>
        <pre style="background:#050912;padding:12px;border-radius:12px;color:#cbd5e1;overflow:auto">UUID=a1b2c3d4-e5f6-7890-abcd-ef1234567890  /mnt/datos  ext4  defaults,nofail  0  2</pre>
      </section>

      <!-- REGEX + FIND/GREP -->
      <section id="lab-regex" class="lab-panel card">
        <h2>🔎 Tester Regex &amp; Constructor find / grep</h2>
        <div class="grid-2" style="gap:10px;margin:10px 0">
          <div><label>Patrón Regex</label><input id="rx-pat" class="tc-input" value="\\b(?:\\d{1,3}\\.){3}\\d{1,3}\\b" oninput="tcTestRegex()" style="font-family:var(--mono)"></div>
          <div><label>Texto de prueba</label><input id="rx-txt" class="tc-input" value="Server 192.168.1.10 y DNS 8.8.8.8 activos" oninput="tcTestRegex()"></div>
        </div>
        <div id="rx-out" class="sub-box" style="margin-bottom:14px"></div>
        <h3>Constructor rápido <code>find</code></h3>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin:8px 0">
          <input id="fn-dir" class="tc-input" value="/var/log" style="width:140px">
          <input id="fn-ext" class="tc-input" value="*.log" style="width:120px">
          <input id="fn-sz" class="tc-input" value="+10M" style="width:110px">
          <button type="button" class="btn btn-primary" onclick="tcGenFind()">Generar</button>
        </div>
        <pre id="fn-out" style="background:#050912;padding:12px;border-radius:12px;color:#34d399"></pre>
      </section>

      <!-- LOGIC GATES + PC WATTAGE + CPU -->
      <section id="lab-logic" class="lab-panel card">
        <h2>⚡ Puertas Lógicas, Wattage PC y Planificación CPU</h2>
        <div class="grid-2" style="gap:10px;margin:10px 0">
          <div><label>Entrada A (0/1)</label><select id="lg-a" class="tc-select" onchange="tcCalcLogic()"><option value="1">1 (TRUE)</option><option value="0">0 (FALSE)</option></select></div>
          <div><label>Entrada B (0/1)</label><select id="lg-b" class="tc-select" onchange="tcCalcLogic()"><option value="0">0 (FALSE)</option><option value="1">1 (TRUE)</option></select></div>
        </div>
        <div id="lg-out" class="sub-grid" style="margin-bottom:14px"></div>
        <h3>Calculadora rápida Fuente PC (SMR)</h3>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          <input id="pc-cpu" type="number" value="65" class="tc-input" style="width:110px" oninput="tcCalcPC()">
          <input id="pc-gpu" type="number" value="180" class="tc-input" style="width:110px" oninput="tcCalcPC()">
          <div id="pc-out" class="sub-box" style="flex:1"></div>
        </div>
      </section>

      <!-- OSI + DNS + HTTP -->
      <section id="lab-osi" class="lab-panel card">
        <h2>📡 Simulador Modelo OSI, Registros DNS &amp; Códigos HTTP</h2>
        <div class="sub-grid">
          <div class="sub-box"><div class="sub-lbl">Capa 7-5 OSI</div><div style="font-size:13px;margin-top:4px">Aplicación/Presentación/Sesión · HTTP, DNS, SSH, SMTP (Datos)</div></div>
          <div class="sub-box"><div class="sub-lbl">Capa 4 Transporte</div><div style="font-size:13px;margin-top:4px">TCP / UDP · Puertos (Segmentos / Datagramas)</div></div>
          <div class="sub-box"><div class="sub-lbl">Capa 3 Red</div><div style="font-size:13px;margin-top:4px">IP, ICMP, Routers (Paquetes)</div></div>
          <div class="sub-box"><div class="sub-lbl">Capa 2-1 Enlace/Física</div><div style="font-size:13px;margin-top:4px">MAC, Switches, Ethernet RJ45 (Tramas / Bits)</div></div>
        </div>
        <h3 style="margin-top:14px">Códigos HTTP clave (Implantación Web)</h3>
        <p style="font-size:13px;color:var(--muted)"><strong>200 OK</strong> · <strong>301</strong> Redirect · <strong>401</strong> Sin login · <strong>403</strong> Prohibido · <strong>404</strong> No encontrado · <strong>502</strong> Bad Gateway (PHP-FPM/backend caído).</p>
      </section>

      <!-- NORMALIZACION + ER -->
      <section id="lab-norm" class="lab-panel card">
        <h2>🗂️ Normalización Bases de Datos (1FN, 2FN, 3FN) &amp; Mermaid ER</h2>
        <ul>
          <li><strong>1FN:</strong> Valores atómicos (sin listas separadas por comas en una celda) y clave primaria definida.</li>
          <li><strong>2FN:</strong> Cumple 1FN y ningún atributo no clave depende solo de parte de una clave compuesta.</li>
          <li><strong>3FN:</strong> Cumple 2FN y no hay dependencias transitivas entre columnas no clave.</li>
        </ul>
        <pre style="background:#050912;padding:12px;border-radius:12px;color:#7dd3fc;margin-top:10px">erDiagram
  ALUMNO ||--o{ MATRICULA : realiza
  CURSO  ||--o{ MATRICULA : tiene</pre>
      </section>

      <!-- ANCHO DE BANDA + TAR/RSYNC/GIT -->
      <section id="lab-bw" class="lab-panel card">
        <h2>⏱️ Ancho de Banda, Coste Servidor 24/7 y Chuleta tar/rsync/git</h2>
        <div class="grid-2" style="gap:10px;margin:10px 0">
          <div><label>Tamaño Archivo (GB)</label><input id="bw-gb" type="number" value="4.7" step="0.1" class="tc-input" oninput="tcCalcBw()"></div>
          <div><label>Velocidad (Mbps)</label><input id="bw-mbps" type="number" value="100" class="tc-input" oninput="tcCalcBw()"></div>
        </div>
        <div id="bw-out" class="sub-box" style="margin-bottom:14px"></div>
        <pre style="background:#050912;padding:12px;border-radius:12px;color:#34d399;overflow:auto"># Comprimir .tar.gz | Sincronizar por SSH | Git rápido
tar -czvf backup.tar.gz /etc/nginx
rsync -avz -e "ssh -p 22" ./web/ user@ip:/var/www/
git switch -c feat/nueva && git add -A && git commit -m "ok"</pre>
      </section>
    `;
    ws.appendChild(wrap);

    // 4. Funciones de cálculo
    window.tcRenderRJ45 = (modo) => {
      const sideA = (modo === "cruzado" || modo === "directo_a") ? COLORS_568A : COLORS_568B;
      const sideB = modo === "directo_a" ? COLORS_568A : COLORS_568B;
      const uid = modo + "_" + Math.floor(Math.random() * 1000);

      const drawConnectorSvg = (arr, label) => {
        const defs = arr.map((w, i) => w.striped
          ? `<pattern id="pat_${uid}_${label}_${i}" width="8" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><rect width="8" height="10" fill="#f8fafc"/><rect width="4" height="10" fill="${w.solid}"/></pattern>`
          : ""
        ).join("");

        const wires = arr.map((w, i) => {
          const x = 44 + i * 32;
          const fill = w.striped ? `url(#pat_${uid}_${label}_${i})` : w.solid;
          return `
            <rect x="${x}" y="28" width="16" height="32" rx="3" fill="#fbbf24" stroke="#b45309" stroke-width="1.5"/>
            <text x="${x + 8}" y="20" text-anchor="middle" fill="#94a3b8" font-size="12" font-weight="800" font-family="JetBrains Mono,monospace">${i + 1}</text>
            <path d="M ${x + 8} 60 L ${x + 8} 195 Q ${x + 8} 218 ${132 + (i - 3.5) * 11} 232 L ${132 + (i - 3.5) * 11} 275" fill="none" stroke="${fill}" stroke-width="13" stroke-linecap="round"/>
            <path d="M ${x + 8} 60 L ${x + 8} 195" fill="none" stroke="rgba(15,23,42,0.35)" stroke-width="1"/>
          `;
        }).join("");

        return `
          <svg viewBox="0 0 328 295" style="width:100%;max-width:340px;display:block;margin:0 auto 12px" role="img" aria-label="Diagrama conector RJ45 ${label}">
            <defs>${defs}</defs>
            <!-- Pestaña trasera sombreada -->
            <rect x="114" y="6" width="100" height="20" rx="6" fill="rgba(56,189,248,0.12)" stroke="rgba(56,189,248,0.35)" stroke-dasharray="4 3"/>
            <!-- Carcasa transparente RJ45 -->
            <rect x="26" y="24" width="276" height="175" rx="16" fill="rgba(148,163,184,0.12)" stroke="#38bdf8" stroke-width="2.5"/>
            <!-- Presilla de crimpado -->
            <rect x="64" y="168" width="200" height="22" rx="6" fill="rgba(15,23,42,0.75)" stroke="rgba(148,163,184,0.4)"/>
            ${wires}
            <!-- Funda exterior del cable UTP -->
            <path d="M 102 225 L 226 225 L 218 292 L 110 292 Z" fill="#1e293b" stroke="#475569" stroke-width="2"/>
            <text x="164" y="264" text-anchor="middle" fill="#e2e8f0" font-size="12" font-weight="800" font-family="JetBrains Mono,monospace">CAT6 UTP</text>
          </svg>
        `;
      };

      const renderSide = (arr, tit, sideTag) => `
        <div class="sub-box" style="padding:16px">
          <div class="sub-lbl" style="margin-bottom:10px;text-align:center;font-size:14px">${tit}</div>
          ${drawConnectorSvg(arr, sideTag)}
          <div style="display:grid;gap:6px">
            ${arr.map((w, i) => `
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 10px;border-radius:8px;background:rgba(15,23,42,0.55);border:1px solid rgba(148,163,184,0.15);font-size:12.5px">
                <span style="display:flex;align-items:center;gap:8px">
                  <span style="width:18px;height:18px;border-radius:5px;border:1px solid #475569;display:inline-block;background:${w.striped ? `repeating-linear-gradient(45deg,#f8fafc 0 4px,${w.solid} 4px 8px)` : w.solid}"></span>
                  <strong>Pin ${i + 1}:</strong> ${w.name}
                </span>
                <span style="color:var(--sky);font-family:var(--mono);font-size:11px">${w.role}</span>
              </div>`).join("")}
          </div>
        </div>`;

      document.getElementById("rj45-view").innerHTML =
        renderSide(sideA, modo === "directo" ? "Extremo A · T568B" : "Extremo A · T568A", "A") +
        renderSide(sideB, modo === "directo_a" ? "Extremo B · T568A" : "Extremo B · T568B", "B");

      const tip = document.getElementById("rj45-tip");
      if (tip) {
        tip.innerHTML = modo === "cruzado"
          ? "🔀 <strong>Cable Cruzado (Crossover):</strong> cruza los pares de transmisión y recepción (<strong>Pin 1↔3</strong> y <strong>Pin 2↔6</strong>). Antes se usaba para unir PC-PC o Switch-Switch; hoy casi todos los puertos Gigabit tienen <em>Auto-MDI/MDIX</em>."
          : "🔌 <strong>Cable Directo:</strong> ambos extremos usan el mismo estándar (<strong>T568B</strong> es el estándar más extendido en España). Se usa para conectar <strong>PC ↔ Switch</strong> o <strong>Switch ↔ Router</strong>.";
      }
    };

    window.tcCalcRaid = () => {
      const lvl = document.getElementById("raid-lvl").value;
      const n = Math.max(2, parseInt(document.getElementById("raid-n").value || "4", 10));
      const sz = Math.max(0.5, parseFloat(document.getElementById("raid-gb").value || "2"));
      let util = 0, tol = "";
      if (lvl === "0") { util = n * sz; tol = "0 discos (máximo riesgo)"; }
      else if (lvl === "1") { util = sz; tol = `${n - 1} discos`; }
      else if (lvl === "5") { util = Math.max(1, n - 1) * sz; tol = "1 disco"; }
      else if (lvl === "6") { util = Math.max(1, n - 2) * sz; tol = "2 discos"; }
      else { util = Math.floor(n / 2) * sz; tol = "1 disco por espejo"; }
      document.getElementById("raid-out").innerHTML = `
        <div class="sub-box"><div class="sub-lbl">Capacidad Bruta</div><div class="sub-val">${(n * sz).toFixed(1)} TB</div></div>
        <div class="sub-box"><div class="sub-lbl">Capacidad Útil</div><div class="sub-val">${util.toFixed(1)} TB</div></div>
        <div class="sub-box"><div class="sub-lbl">Tolerancia a Fallos</div><div class="sub-val">${tol}</div></div>`;
    };

    window.tcCalcWc = () => {
      let val = document.getElementById("wc-mask").value.trim();
      let parts = [];
      if (val.startsWith("/")) {
        const c = Math.min(32, Math.max(0, parseInt(val.slice(1), 10) || 24));
        const m = c === 0 ? 0 : (0xffffffff << (32 - c)) >>> 0;
        parts = [(m >>> 24) & 255, (m >>> 16) & 255, (m >>> 8) & 255, m & 255];
      } else {
        parts = val.split(".").map(Number);
      }
      if (parts.length !== 4 || parts.some(isNaN)) { document.getElementById("wc-out").textContent = "Máscara no válida"; return; }
      const wc = parts.map(x => 255 - x).join(".");
      document.getElementById("wc-out").innerHTML = `<strong>Wildcard Cisco:</strong> <code style="color:var(--sky);font-size:15px">${wc}</code> · Ej: <code>access-list 10 permit 192.168.10.0 ${wc}</code>`;
    };

    window.tcSimRoute = () => {
      const ip = document.getElementById("rt-ip").value.trim();
      let match = "0.0.0.0/0 via 10.0.0.1 (Puerta de enlace por defecto)";
      if (ip.startsWith("192.168.10.")) match = "192.168.10.0/25 dev eth0 (Gana por prefijo más largo /25)";
      else if (ip.startsWith("192.168.")) match = "192.168.0.0/16 via 172.16.0.2";
      document.getElementById("rt-out").innerHTML = `<strong>Ruta ganadora para ${ip}:</strong> <span style="color:#34d399">${match}</span>`;
    };

    window.tcGenVhost = () => {
      const srv = document.getElementById("vh-srv").value;
      const dom = document.getElementById("vh-dom").value || "ejemplo.es";
      const root = document.getElementById("vh-root").value || "/var/www/html";
      document.getElementById("vh-out").textContent = srv === "nginx"
        ? `server {\n  listen 80;\n  server_name ${dom};\n  root ${root};\n  index index.html index.php;\n  location / { try_files $uri $uri/ =404; }\n}\n# SSL gratis: sudo certbot --nginx -d ${dom}`
        : `<VirtualHost *:80>\n  ServerName ${dom}\n  DocumentRoot ${root}\n  <Directory ${root}>\n    AllowOverride All\n    Require all granted\n  </Directory>\n</VirtualHost>\n# Activar: sudo a2ensite ${dom}.conf && sudo systemctl reload apache2`;
    };

    window.tcGenDocker = () => {
      const s = document.getElementById("dk-stack").value;
      document.getElementById("dk-out").textContent = s === "php"
        ? `services:\n  web:\n    image: php:8.2-apache\n    ports: ["8080:80"]\n    volumes: ["./src:/var/www/html"]\n  db:\n    image: mysql:8.0\n    environment:\n      MYSQL_ROOT_PASSWORD: root\n      MYSQL_DATABASE: app`
        : s === "py"
        ? `services:\n  api:\n    image: python:3.11-slim\n    command: python app.py\n    ports: ["8000:8000"]\n  postgres:\n    image: postgres:16\n    environment:\n      POSTGRES_PASSWORD: secret`
        : `services:\n  app:\n    image: node:20-alpine\n    ports: ["3000:3000"]\n  redis:\n    image: redis:7-alpine`;
    };

    window.tcGenSystemd = () => {
      const name = document.getElementById("sd-name").value || "app";
      const cmd = document.getElementById("sd-cmd").value || "/usr/bin/python3 app.py";
      document.getElementById("sd-out").textContent = `[Unit]\nDescription=Servicio ${name}\nAfter=network.target\n\n[Service]\nExecStart=${cmd}\nRestart=always\nUser=www-data\n\n[Install]\nWantedBy=multi-user.target\n# sudo systemctl enable --now ${name}`;
    };

    window.tcTestRegex = () => {
      const pat = document.getElementById("rx-pat").value;
      const txt = document.getElementById("rx-txt").value;
      try {
        const m = txt.match(new RegExp(pat, "g")) || [];
        document.getElementById("rx-out").innerHTML = m.length ? `✅ Coincidencias (${m.length}): <code>${m.join(", ")}</code>` : "Sin coincidencias.";
      } catch (e) { document.getElementById("rx-out").textContent = "❌ Regex inválida: " + e.message; }
    };

    window.tcGenFind = () => {
      document.getElementById("fn-out").textContent = `find ${document.getElementById("fn-dir").value || "/"} -type f -name "${document.getElementById("fn-ext").value || "*"}" -size ${document.getElementById("fn-sz").value || "+1M"} -ls`;
    };

    window.tcCalcLogic = () => {
      const a = Number(document.getElementById("lg-a").value), b = Number(document.getElementById("lg-b").value);
      const gates = [["AND", a & b], ["OR", a | b], ["XOR", a ^ b], ["NAND", Number(!(a & b))], ["NOR", Number(!(a | b))]];
      document.getElementById("lg-out").innerHTML = gates.map(([g, v]) => `<div class="sub-box"><div class="sub-lbl">${g}</div><div class="sub-val">${v}</div></div>`).join("");
    };

    window.tcCalcPC = () => {
      const cpu = Number(document.getElementById("pc-cpu").value || 0), gpu = Number(document.getElementById("pc-gpu").value || 0);
      const total = cpu + gpu + 80;
      const rec = Math.ceil((total * 1.35) / 50) * 50;
      document.getElementById("pc-out").innerHTML = `Consumo estimado: <strong>${total} W</strong> · Fuente recomendada: <strong style="color:var(--emerald)">${rec} W (80+ Bronze/Gold)</strong>`;
    };

    window.tcCalcBw = () => {
      const gb = Math.max(0.1, parseFloat(document.getElementById("bw-gb").value || "4.7"));
      const mbps = Math.max(1, parseFloat(document.getElementById("bw-mbps").value || "100"));
      const seg = Math.round((gb * 1024 * 8) / mbps);
      const min = Math.floor(seg / 60), rem = seg % 60;
      document.getElementById("bw-out").innerHTML = `Velocidad real aprox: <strong>${(mbps / 8).toFixed(1)} MB/s</strong> · Tiempo descarga ${gb} GB: <strong style="color:var(--sky)">${min}m ${rem}s</strong>`;
    };

    // Inicializar todas
    tcRenderRJ45("directo"); tcCalcRaid(); tcCalcWc(); tcSimRoute(); tcGenVhost(); tcGenDocker(); tcGenSystemd(); tcTestRegex(); tcGenFind(); tcCalcLogic(); tcCalcPC(); tcCalcBw();

    // Aplicar Deep Link ?tool=...&ip=...
    const params = new URLSearchParams(location.search);
    const toolParam = params.get("tool");
    if (toolParam && document.getElementById("lab-" + toolParam) && window.switchLab) {
      window.switchLab(toolParam);
    }
  });
})();
