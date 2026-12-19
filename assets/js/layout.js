/**
 * Gestor de Layout y Sesión Global - TecnoCore LMS & Web
 * - Zona Pública: Topbar comercial + Footer completo
 * - Zona Plataforma: Menú lateral izquierdo formato bocadillo con tema por rol:
 *   - Admin: Morado (tc-theme-admin)
 *   - Profesor: Naranja / Amarillo (tc-theme-profesor)
 *   - Alumno: Azul (tc-theme-alumno)
 */

document.addEventListener("DOMContentLoaded", async () => {
  const currentPage = document.body.dataset.page || "inicio";

  // =========================================================================
  // INYECTAR PRECONNECT, MANIFEST Y THEME-COLOR EN <head>
  // =========================================================================
  (function injectHeadMeta() {
    const head = document.head;
    // Preconnect to Supabase for faster API calls
    if (!head.querySelector('link[rel="preconnect"][href*="supabase"]')) {
      const pc = document.createElement("link");
      pc.rel = "preconnect";
      pc.href = (window.TC_CONFIG || {}).FUNCTIONS_URL ? new URL((window.TC_CONFIG || {}).FUNCTIONS_URL).origin : "";
      if (pc.href) head.appendChild(pc);
    }
    // Manifest for PWA
    if (!head.querySelector('link[rel="manifest"]')) {
      const m = document.createElement("link");
      m.rel = "manifest";
      m.href = "manifest.json";
      head.appendChild(m);
    }
    // Theme color for mobile status bar
    if (!head.querySelector('meta[name="theme-color"]')) {
      const tc = document.createElement("meta");
      tc.name = "theme-color";
      tc.content = "#050b18";
      head.appendChild(tc);
    }
  })();

  // =========================================================================
  // GESTOR GLOBAL DE TEMA (OSCURO / CLARO / TERMINAL HACKER)
  // =========================================================================
  const THEME_KEY = "tc_theme";
  const applyTheme = (theme) => {
    const t = ["light", "hacker"].includes(theme) ? theme : "dark";
    document.body.classList.remove("tc-mode-dark", "tc-mode-light", "tc-mode-hacker");
    if (t === "light") document.body.classList.add("tc-mode-light");
    else if (t === "hacker") document.body.classList.add("tc-mode-dark", "tc-mode-hacker");
    else document.body.classList.add("tc-mode-dark");

    localStorage.setItem(THEME_KEY, t);
    document.querySelectorAll("[data-tc-theme-toggle]").forEach((btn) => {
      const isLight = t === "light";
      const compact = btn.dataset.compact === "true";
      btn.innerHTML = isLight ? (compact ? "🌙" : "🌙 Modo Oscuro") : (compact ? "☀️" : "☀️ Modo Claro");
      btn.title = isLight ? "Cambiar a modo oscuro metálico" : "Cambiar a modo claro";
    });
    const tcMeta = document.querySelector('meta[name="theme-color"]');
    if (tcMeta) tcMeta.content = t === "light" ? "#ffffff" : t === "hacker" ? "#020804" : "#050b18";
  };
  applyTheme(localStorage.getItem(THEME_KEY) || "dark");

  window.setTcTheme = (theme) => applyTheme(theme);
  window.toggleTcTheme = () => {
    const cur = localStorage.getItem(THEME_KEY) || "dark";
    applyTheme(cur === "light" ? "dark" : "light");
  };

  // =========================================================================
  // ANIMACIONES DE APARICIÓN AL HACER SCROLL (INTERSECTION OBSERVER)
  // =========================================================================
  const initScrollAnimations = () => {
    if (window.innerWidth <= 768) return;
    const targets = document.querySelectorAll(
      ".card, .tc-timeline-step, .sobremi-block, .sobremi-kpi, .sobremi-exp-card, .tc-book-section"
    );
    if (!("IntersectionObserver" in window)) return;
    const obs = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("visible");
          obs.unobserve(entry.target);
        }
      });
    }, { threshold: 0.01, rootMargin: "0px 0px 40px 0px" });

    targets.forEach((el, idx) => {
      const rect = el.getBoundingClientRect();
      if (rect.top > window.innerHeight * 0.95) {
        el.classList.add("tc-reveal");
        el.style.transitionDelay = `${Math.min((idx % 4) * 50, 150)}ms`;
        obs.observe(el);
        // Seguridad: nunca dejar ningún bloque oculto más de 900ms
        setTimeout(() => el.classList.add("visible"), 900);
      }
    });
  };

  // Páginas sin layout (pantalla completa)
  const noLayoutPages = ["login", "registro", "cargando", "mantenimiento"];
  if (noLayoutPages.includes(currentPage)) {
    document.dispatchEvent(new CustomEvent("tc:ready", { detail: { user: null } }));
    return;
  }

  // =========================================================================
  // COMPROBACIÓN DE MODO MANTENIMIENTO (antes de renderizar nada)
  // =========================================================================
  try {
    const cfg = window.TC_CONFIG || { FUNCTIONS_URL: "" };
    const mantRes = await fetch(`${cfg.FUNCTIONS_URL}/api/config`, {
      headers: {
        "apikey": cfg.SUPABASE_PUBLISHABLE_KEY || "",
        "Authorization": `Bearer ${cfg.SUPABASE_PUBLISHABLE_KEY || ""}`
      }
    });
    const mantData = await mantRes.json();

    if (mantData.mantenimiento === true) {
      // Verificar si el usuario actual es admin antes de redirigir
      let esAdmin = false;
      try {
        if (window.TC_API) {
          const meCheck = await window.TC_API.auth.me();
          if (meCheck?.authenticated && meCheck.usuario?.rol === "admin") {
            esAdmin = true;
          }
        }
      } catch (_) {}

      if (!esAdmin) {
        window.location.href = "mantenimiento.html";
        return;
      }
    }
  } catch (mantErr) {
    console.warn("No se pudo verificar modo mantenimiento:", mantErr.message);
  }

  // Modo Navidad Automático (activo en diciembre y del 1 al 9 de enero; se desactiva solo el 10 de enero)
  const _xmasNow = new Date();
  const IS_XMAS = _xmasNow.getMonth() === 11 || (_xmasNow.getMonth() === 0 && _xmasNow.getDate() < 10);
  const SANTA_HAT_SVG = `<svg class="tc-santa-hat" viewBox="0 0 64 54" aria-hidden="true"><path d="M10 38 C14 14, 34 4, 52 16 C48 22, 46 30, 48 38 Z" fill="#dc2626" stroke="#991b1b" stroke-width="2"/><circle cx="53" cy="18" r="6.5" fill="#ffffff"/><rect x="6" y="34" width="44" height="11" rx="5.5" fill="#ffffff" stroke="#e2e8f0" stroke-width="1.5"/></svg>`;
  const SANTA_HAT_SM = SANTA_HAT_SVG.replace('class="tc-santa-hat"', 'class="tc-santa-hat sm"');

  if (IS_XMAS) {
    document.body.classList.add("tc-xmas");
    if (localStorage.getItem("tc_xmas_snow") !== "off" && !document.getElementById("tc-snow-layer")) {
      const snowLayer = document.createElement("div");
      snowLayer.id = "tc-snow-layer";
      const flakes = ["❄", "❅", "❆", "✦", "•"];
      let htmlFlakes = "";
      for (let i = 0; i < 32; i++) {
        const left = ((i * 3.15) % 98).toFixed(1);
        const dur = (7.5 + (i % 7) * 1.9).toFixed(1);
        const delay = (-1 * (i % 9) * 1.3).toFixed(1);
        const size = 11 + (i % 5) * 4;
        const opacity = (0.45 + (i % 4) * 0.15).toFixed(2);
        htmlFlakes += `<span class="tc-snowflake" style="left:${left}vw;font-size:${size}px;opacity:${opacity};animation-duration:${dur}s;animation-delay:${delay}s">${flakes[i % flakes.length]}</span>`;
      }
      snowLayer.innerHTML = htmlFlakes;
      document.body.appendChild(snowLayer);
    }
    // Regalo Navideño del Día (cambia cada día hasta el 9 de enero y desaparece el 10)
    if (!["aula", "admin", "profesor"].includes(currentPage) && !document.getElementById("tc-xmas-gift")) {
      const gifts = [
        { t: "Escape Room Linux (10 salas)", u: "escape-room.html" },
        { t: "Simulador RJ45 & Calculadora RAID", u: "laboratorio.html?tool=rj45" },
        { t: "Test de Nivel SMR/ASIR en 2 min", u: "test-nivel.html" },
        { t: "Comandos Windows vs Linux", u: "comandos-windows-linux.html" },
        { t: "Roadmap Oficial SMR & ASIR", u: "roadmap.html" },
        { t: "Glosario Técnico A–Z (+150 términos)", u: "glosario.html" },
        { t: "Curso Cero Python Gamificado", u: "python-desde-cero.html" }
      ];
      const g = gifts[_xmasNow.getDate() % gifts.length];
      const giftPill = document.createElement("a");
      giftPill.id = "tc-xmas-gift";
      giftPill.href = g.u;
      giftPill.innerHTML = `🎁 <span>Regalo de hoy: <strong>${g.t}</strong> →</span>`;
      document.body.appendChild(giftPill);
    }
  }

  // Logotipo oficial TecnoCore (con gorrito navideño automático hasta el 9 de enero)
  const svgLogo = IS_XMAS
    ? `<span class="tc-logo-xmas-wrap"><img src="logo.png" alt="TecnoCore Logo" class="brand-logo-img">${SANTA_HAT_SVG}</span>`
    : `<img src="logo.png" alt="TecnoCore Logo" class="brand-logo-img">`;

  // Iconos SVG limpios para el menú de plataforma
  const icons = {
    users: `<svg viewBox="0 0 24 24"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>`,
    courses: `<svg viewBox="0 0 24 24"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/></svg>`,
    lessons: `<svg viewBox="0 0 24 24"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>`,
    inbox: `<svg viewBox="0 0 24 24"><polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11L2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/></svg>`,
    diploma: `<svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="6"/><path d="M15.477 12.89L17 22l-5-3-5 3 1.523-9.11"/></svg>`,
    leads: `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/></svg>`,
    campus: `<svg viewBox="0 0 24 24"><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/></svg>`,
    admin: `<svg viewBox="0 0 24 24"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>`,
    profile: `<svg viewBox="0 0 24 24"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`,
    globe: `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>`,
    server: `<svg viewBox="0 0 24 24"><rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/></svg>`,
    logout: `<svg viewBox="0 0 24 24"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>`
  };

  // Consultar estado de sesión actual con API
  let sessionUser = null;
  try {
    if (window.TC_API) {
      const meData = await window.TC_API.auth.me();
      if (meData && meData.authenticated) {
        sessionUser = meData.usuario;
      }
    }
  } catch (e) {
    console.warn("Sesión no autenticada o modo offline:", e.message);
  }

  window.currentUser = sessionUser;

  const isLoggedIn = !!sessionUser;
  const isAdmin = isLoggedIn && sessionUser.rol === "admin";
  const isProfesor = isLoggedIn && sessionUser.rol === "profesor";
  const isAlumno = isLoggedIn && sessionUser.rol === "alumno";
  const platformPages = ["campus", "aula", "admin", "profesor", "perfil"];
  const isOnPlatform = platformPages.includes(currentPage);

  // Función global Toast
  window.tcToast = (msg, type = "info") => {
    let container = document.getElementById("tc-toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "tc-toast-container";
      container.style.cssText = "position:fixed;bottom:20px;right:20px;z-index:9999;display:flex;flex-direction:column;gap:10px";
      document.body.appendChild(container);
    }
    const toast = document.createElement("div");
    toast.className = `tc-toast tc-toast-${type}`;
    toast.innerHTML = msg;
    container.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(10px)";
      setTimeout(() => toast.remove(), 300);
    }, 4000);
  };

  // Función cerrar sesión
  window.cerrarSesion = async () => {
    try {
      await window.TC_API.auth.logout();
      window.tcToast("Sesión cerrada correctamente", "info");
      setTimeout(() => location.href = "login.html", 400);
    } catch {
      location.href = "login.html";
    }
  };

  // =========================================================================
  // HELPER GLOBAL DE TARJETA DE CURSO PRO 2.0 (USADO EN INDEX Y CURSOS)
  // =========================================================================
  window.tcRenderCourseCard = (c, yaMatriculado = false) => {
    const cat = (c.categoria || "").toLowerCase();
    let catClass = "cat-linux", catIcon = "🐧";
    if (cat.includes("red") || cat.includes("segur")) { catClass = "cat-redes"; catIcon = "🌐"; }
    else if (cat.includes("base") || cat.includes("sql")) { catClass = "cat-sql"; catIcon = "🗄️"; }
    else if (cat.includes("desarroll") || cat.includes("web") || cat.includes("python")) { catClass = "cat-dev"; catIcon = "💻"; }

    const nivelMap = { desde_cero: 1, basico: 2, intermedio: 3, avanzado: 4 };
    const barsOn = nivelMap[c.nivel] || 2;
    const barsHtml = [1, 2, 3, 4].map((n) => `<span class="${n <= barsOn ? "on" : ""}"></span>`).join("");

    const esGratis = parseFloat(c.precio) === 0 || c.tipo_acceso === "gratis";
    const ribbon = yaMatriculado
      ? `<span class="badge" style="background:rgba(234,179,8,0.2);color:#fde047;border:1px solid rgba(234,179,8,0.45)">✓ EN TU CAMPUS</span>`
      : c.precio_oferta
        ? `<span class="badge" style="background:rgba(239,68,68,0.2);color:#fca5a5;border:1px solid rgba(239,68,68,0.4)">🔥 OFERTA</span>`
        : esGratis
          ? `<span class="badge" style="background:rgba(34,197,94,0.2);color:#86efac;border:1px solid rgba(34,197,94,0.45)">✨ GRATIS</span>`
          : `<span class="badge badge-publicado">${(c.nivel || "curso").toUpperCase().replace("_", " ")}</span>`;

    const precioHTML = c.precio_oferta
      ? `<span style="text-decoration:line-through;color:var(--muted);font-size:13px;margin-right:6px">€${c.precio}</span><strong style="font-size:21px;color:var(--gold-light)">€${c.precio_oferta}</strong>`
      : esGratis
        ? `<strong style="font-size:20px;color:var(--green)">Gratis</strong>`
        : `<strong style="font-size:21px;color:var(--text)">€${c.precio}</strong>`;

    return `
      <article class="card tc-course-card">
        <div>
          <div class="tc-course-banner ${catClass}">
            <div class="tc-course-icon">${catIcon}</div>
            <div style="text-align:right">
              ${ribbon}
              <div style="font:700 11px var(--mono);color:var(--muted);margin-top:6px">⏱️ ${c.duracion_estimada_horas || 0}h</div>
            </div>
          </div>
          <div class="tc-course-body" style="padding-bottom:8px">
            <div style="display:flex;align-items:center;font-size:11px;color:var(--sky);font-family:var(--mono);margin-bottom:6px">
              <span>${(c.nivel || "general").toUpperCase().replace("_", " ")}</span>
              <span class="tc-level-bars" title="Nivel de dificultad">${barsHtml}</span>
            </div>
            <h3 style="margin-bottom:6px">${c.titulo}</h3>
            <p style="font-size:13.5px;color:var(--muted);margin-bottom:12px;line-height:1.55">${c.descripcion_corta || c.subtitulo || ""}</p>
            <div style="display:flex;flex-wrap:wrap;gap:5px">
              ${(c.etiquetas || []).slice(0, 3).map((t) => `<span style="font-size:10.5px;padding:2px 8px;border-radius:6px;background:rgba(56,189,248,0.1);color:var(--sky);font-family:var(--mono)">#${t}</span>`).join("")}
            </div>
          </div>
        </div>
        <div style="padding:12px 18px 18px;border-top:1px solid var(--border);margin-top:8px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
            <div>${precioHTML}</div>
            <span style="font-size:11.5px;color:var(--muted)">${c.categoria || "IT"}</span>
          </div>
          ${yaMatriculado
            ? `<a href="aula.html?curso=${c.slug}" class="btn btn-gold" style="font-size:13.5px;width:100%">Entrar al Aula Virtual →</a>`
            : `<a href="curso-detalle.html?slug=${c.slug}" class="btn btn-primary" style="font-size:13.5px;width:100%">Ver Temario y Acceso →</a>`}
        </div>
      </article>
    `;
  };

  // =========================================================================
  // PULIDO VISUAL GLOBAL (SPOTLIGHT, PROGRESO LECTURA, CTRL+K)
  // =========================================================================
  const initGlobalPolish = () => {
    // Barra de progreso de lectura
    if (!document.getElementById("tc-reading-progress")) {
      const rp = document.createElement("div");
      rp.id = "tc-reading-progress";
      document.body.appendChild(rp);
      window.addEventListener("scroll", () => {
        const docH = document.documentElement.scrollHeight - window.innerHeight;
        const pct = docH > 0 ? Math.min(100, Math.max(0, (window.scrollY / docH) * 100)) : 0;
        rp.style.width = `${pct}%`;
        const tb = document.querySelector(".topbar");
        if (tb) tb.classList.toggle("scrolled", window.scrollY > 24);
      }, { passive: true });
    }

    // Mouse spotlight en tarjetas
    document.addEventListener("pointermove", (e) => {
      const card = e.target.closest(".card, .tc-social-card, .ahora-post-card");
      if (!card) return;
      const r = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${e.clientX - r.left}px`);
      card.style.setProperty("--my", `${e.clientY - r.top}px`);
    }, { passive: true });

    // Paleta de comandos rápida (Ctrl+K)
    if (!document.getElementById("tc-cmd-palette")) {
      const cmdModal = document.createElement("div");
      cmdModal.className = "modal-bg";
      cmdModal.id = "tc-cmd-palette";
      cmdModal.innerHTML = `
        <div class="modal-card">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
            <span style="font:800 12px var(--mono);color:var(--sky)">⚡ ACCESO RÁPIDO TECNOCORE</span>
            <button type="button" class="drawer-close" aria-label="Cerrar" onclick="document.getElementById('tc-cmd-palette').classList.remove('open')">✕</button>
          </div>
          <input type="text" id="tc-cmd-input" class="tc-input" placeholder="Escribe para ir a cursos, redes, campus..." style="margin-bottom:12px">
          <div id="tc-cmd-list" style="display:grid;gap:4px"></div>
        </div>
      `;
      document.body.appendChild(cmdModal);

      const cmdItems = [
        { label: "🏠 Inicio", href: "index.html", hint: "Portada" },
        { label: "💻 Catálogo de Cursos y Libro", href: "cursos.html", hint: "Cursos" },
        { label: "🧪 Laboratorio Gratis (Subnetting, chmod, SQL, Test)", href: "laboratorio.html", hint: "Herramientas" },
        { label: "📖 Guías Técnicas SEO", href: "guias.html", hint: "Apuntes" },
        { label: "🔥 Ahora en TecnoCore (YouTube / TikTok)", href: "ahora-en-tecnocore.html", hint: "Redes" },
        { label: "🧑‍🏫 Clases Particulares SMR & ASIR", href: "clases-particulares.html", hint: "Tutorías" },
        { label: "👤 Sobre Mí (Carlos Prieto)", href: "sobre-mi.html", hint: "Historia" },
        { label: "🛡️ Verificar Diploma Oficial", href: "verificar-diploma.html", hint: "Diplomas" },
        { label: "🎓 Mi Campus Virtual", href: "campus.html", hint: "LMS" },
        { label: "☀️ / 🌙 Alternar Modo Claro / Oscuro", action: () => window.toggleTcTheme(), hint: "Tema" },
        { label: "🟢 Activar Modo Terminal Hacker", action: () => window.setTcTheme("hacker"), hint: "Easter Egg" }
      ];

      const renderCmd = (q = "") => {
        const list = document.getElementById("tc-cmd-list");
        const clean = q.trim().toLowerCase();
        const filtered = cmdItems.filter((it) => !clean || it.label.toLowerCase().includes(clean) || it.hint.toLowerCase().includes(clean));
        list.innerHTML = filtered.map((it, idx) =>
          it.href
            ? `<a href="${it.href}" class="tc-cmd-item"><span>${it.label}</span><span class="tc-kbd">${it.hint}</span></a>`
            : `<button type="button" class="tc-cmd-item" style="width:100%;border:none;background:transparent;text-align:left" onclick="window._tcCmdActions[${idx}]()"><span>${it.label}</span><span class="tc-kbd">${it.hint}</span></button>`
        ).join("") || `<div style="padding:12px;color:var(--muted);font-size:13px">Sin resultados</div>`;
        window._tcCmdActions = filtered.map((it) => it.action || (() => {}));
      };

      window.openTcPalette = () => {
        renderCmd("");
        cmdModal.classList.add("open");
        setTimeout(() => document.getElementById("tc-cmd-input")?.focus(), 40);
      };
      document.getElementById("tc-cmd-input").addEventListener("input", (e) => renderCmd(e.target.value));
      document.addEventListener("keydown", (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
          e.preventDefault();
          window.openTcPalette();
        }
      });
    }

    // 3D Tilt en tarjetas .tc-tilt (solo escritorio con puntero fino)
    if (window.matchMedia("(pointer: fine)").matches) {
      document.addEventListener("pointermove", (e) => {
        const el = e.target.closest(".tc-tilt");
        if (!el) return;
        const r = el.getBoundingClientRect();
        const rx = (((e.clientY - r.top) / r.height) - 0.5) * -7;
        const ry = (((e.clientX - r.left) / r.width) - 0.5) * 7;
        el.style.transform = `perspective(700px) rotateX(${rx}deg) rotateY(${ry}deg) translateY(-2px)`;
      }, { passive: true });
      document.addEventListener("pointerout", (e) => {
        const el = e.target.closest(".tc-tilt");
        if (el && !el.contains(e.relatedTarget)) el.style.transform = "";
      });
    }

    // Contadores numéricos animados [data-count]
    const countEls = document.querySelectorAll("[data-count]");
    if (countEls.length > 0 && "IntersectionObserver" in window) {
      const cObs = new IntersectionObserver((entries) => {
        entries.forEach((en) => {
          if (!en.isIntersecting) return;
          cObs.unobserve(en.target);
          const targetStr = en.target.dataset.count;
          const target = parseFloat(targetStr.replace(",", "."));
          if (isNaN(target)) return;
          const dec = (targetStr.split(/[.,]/)[1] || "").length;
          const useComma = targetStr.includes(",");
          const start = performance.now();
          const dur = 950;
          const tick = (now) => {
            const p = Math.min(1, (now - start) / dur);
            const eased = 1 - Math.pow(1 - p, 3);
            const val = (target * eased).toFixed(dec);
            en.target.textContent = useComma ? val.replace(".", ",") : val;
            if (p < 1) requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        });
      }, { threshold: 0.2 });
      countEls.forEach((el) => cObs.observe(el));
    }

    // Saludo dinámico según hora del día
    window.tcGreeting = () => {
      const h = new Date().getHours();
      if (h >= 6 && h < 13) return "¡Buenos días";
      if (h >= 13 && h < 21) return "¡Buenas tardes";
      return "¡Buenas noches";
    };

    // Celebración Confetti ligera en Canvas
    window.tcConfetti = () => {
      const cvs = document.createElement("canvas");
      cvs.style.cssText = "position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:9999";
      document.body.appendChild(cvs);
      const ctx = cvs.getContext("2d");
      cvs.width = window.innerWidth;
      cvs.height = window.innerHeight;
      const colors = ["#38bdf8", "#eab308", "#22c55e", "#f472b6", "#a855f7"];
      const parts = Array.from({ length: 85 }, () => ({
        x: Math.random() * cvs.width,
        y: -20 - Math.random() * 140,
        vx: (Math.random() - 0.5) * 6,
        vy: 3 + Math.random() * 5,
        sz: 5 + Math.random() * 6,
        col: colors[Math.floor(Math.random() * colors.length)],
        rot: Math.random() * 360
      }));
      let frame = 0;
      const draw = () => {
        ctx.clearRect(0, 0, cvs.width, cvs.height);
        parts.forEach((p) => {
          p.x += p.vx;
          p.y += p.vy;
          p.vy += 0.12;
          p.rot += 6;
          ctx.save();
          ctx.translate(p.x, p.y);
          ctx.rotate((p.rot * Math.PI) / 180);
          ctx.fillStyle = p.col;
          ctx.fillRect(-p.sz / 2, -p.sz / 2, p.sz, p.sz * 0.6);
          ctx.restore();
        });
        frame++;
        if (frame < 110) requestAnimationFrame(draw);
        else cvs.remove();
      };
      requestAnimationFrame(draw);
    };

    // Splash Screen Nativo SOLO EN MÓVILES (<= 768px, una vez por sesión)
    if (window.innerWidth <= 768 && !sessionStorage.getItem("tc_app_splashed")) {
      sessionStorage.setItem("tc_app_splashed", "1");
      const splash = document.createElement("div");
      splash.id = "tc-mobile-splash";
      splash.innerHTML = `
        <img src="logo.png" alt="TecnoCore" class="tc-splash-logo">
        <div class="tc-splash-name">TecnoCore</div>
        <div class="tc-splash-bar"><span></span></div>
      `;
      document.body.appendChild(splash);
      setTimeout(() => {
        splash.classList.add("hide");
        setTimeout(() => splash.remove(), 220);
      }, 360);
    }

    // Bottom Tab Bar móvil estilo app nativa (Inicio, Cursos, Juegos, Lab, Campus)
    const tabPages = ["inicio", "cursos", "laboratorio", "juegos", "simulacros", "estudio", "guias", "ahora", "clases", "sobre-mi", "verificar", "campus", "aula", "perfil", "404", "legal"];
    if (tabPages.includes(currentPage) && !document.getElementById("tc-mobile-tabbar")) {
      const campusHref = sessionUser
        ? (sessionUser.rol === "admin" ? "admin.html" : sessionUser.rol === "profesor" ? "profesor.html" : "campus.html")
        : "login.html";
      const bar = document.createElement("nav");
      bar.id = "tc-mobile-tabbar";
      bar.setAttribute("aria-label", "Navegación móvil");
      bar.innerHTML = `
        <a href="index.html" class="tc-mtab ${currentPage === "inicio" ? "active" : ""}">
          <svg viewBox="0 0 24 24"><path d="M3 9.5L12 3l9 6.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>
          <span>Inicio</span>
        </a>
        <a href="cursos.html" class="tc-mtab ${currentPage === "cursos" ? "active" : ""}">
          <svg viewBox="0 0 24 24"><rect x="2" y="4" width="20" height="14" rx="2"/><path d="M8 21h8"/><path d="M12 18v3"/></svg>
          <span>Cursos</span>
        </a>
        <a href="juegos.html" class="tc-mtab ${currentPage === "juegos" ? "active" : ""}" aria-label="Juegos TecnoCore">
          <span class="tc-mtab-center-icon">
            <svg viewBox="0 0 24 24"><polygon points="6 4 20 12 6 20 6 4"/></svg>
          </span>
          <span>Juegos</span>
        </a>
        <a href="laboratorio.html" class="tc-mtab ${currentPage === "laboratorio" ? "active" : ""}">
          <svg viewBox="0 0 24 24"><path d="M9 3h6v5l4 8a3 3 0 0 1-2.7 4.3H7.7A3 3 0 0 1 5 16l4-8V3z"/></svg>
          <span>Lab</span>
        </a>
        <a href="${campusHref}" class="tc-mtab ${["campus", "aula", "perfil"].includes(currentPage) ? "active" : ""}">
          <svg viewBox="0 0 24 24"><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/></svg>
          <span>Campus</span>
        </a>
      `;
      document.body.appendChild(bar);
    }

    // Bot oficial TECNITO Contextual (Chat visible 24/7 en voz de TecnoCore)
    const tutorPages = ["inicio", "cursos", "laboratorio", "juegos", "simulacros", "estudio", "guias", "ahora", "clases", "sobre-mi", "campus", "aula"];
    if (tutorPages.includes(currentPage) && !document.getElementById("tc-tutor-fab")) {
      const fab = document.createElement("button");
      fab.id = "tc-tutor-fab";
      fab.type = "button";
      fab.title = "Chatear con TECNITO (Asistente de TecnoCore)";
      fab.setAttribute("aria-label", "Abrir chat con TECNITO");
      fab.innerHTML = IS_XMAS
        ? `<span class="tc-logo-xmas-wrap">${SANTA_HAT_SM}<span class="tc-pulse-dot"></span><span>🎅 <strong>TECNITO</strong> · ¡Felices Fiestas!</span></span>`
        : `<span class="tc-pulse-dot"></span><span>🤖 <strong>TECNITO</strong> · ¿Dudas?</span>`;
      fab.style.cssText = window.innerWidth <= 768
        ? "position:fixed;left:12px;bottom:calc(72px + env(safe-area-inset-bottom));z-index:800;padding:9px 14px;border-radius:99px;border:1.5px solid var(--sky);background:linear-gradient(135deg,#071329,#0c2247);color:#f8fafc;font:600 12px var(--sans);cursor:pointer;box-shadow:0 8px 24px rgba(2,132,199,0.42);display:inline-flex;align-items:center;gap:7px;"
        : "position:fixed;left:20px;bottom:22px;z-index:800;padding:11px 18px;border-radius:99px;border:1.5px solid var(--sky);background:linear-gradient(135deg,#071329,#0c2247);color:#f8fafc;font:600 13px var(--sans);cursor:pointer;box-shadow:0 10px 28px rgba(2,132,199,0.45);display:inline-flex;align-items:center;gap:8px;";
      document.body.appendChild(fab);

      const chipPresets = {
        laboratorio: [
          "Explícame el Subnetting paso a paso",
          "¿Cómo funciona chmod 755?",
          "¿Qué es una regla UFW segura?"
        ],
        guias: [
          "¿Qué comandos Linux caen en examen?",
          "Diferencia entre WHERE y HAVING en SQL",
          "¿Cómo hacer un script Bash básico?"
        ],
        aula: [
          "Explícame esta lección de forma sencilla",
          "Dame un ejemplo práctico paso a paso",
          "¿Qué suele caer en el examen de este tema?"
        ],
        estudio: [
          "¿Cómo calculo mi nota media de FP?",
          "Consejos para aprobar Redes en ASIR",
          "Explícame este error de consola"
        ],
        simulacros: [
          "Explícame esta pregunta de examen",
          "¿Cómo calcular subredes IPv4 rápido?",
          "Dame 3 ideas de TFC para SMR/ASIR"
        ]
      };
      const activeChips = chipPresets[currentPage] || [
        "¿Qué cursos tenéis en TecnoCore?",
        "Explícame chmod 755",
        "¿Cómo calculo subredes IPv4?"
      ];

      const tModal = document.createElement("div");
      tModal.className = "modal-bg";
      tModal.id = "tc-tutor-modal";
      tModal.innerHTML = `
        <div class="modal-card" style="max-width:820px;width:95vw;height:min(82dvh,720px);display:flex;flex-direction:column;overflow:hidden;padding:16px 18px;border-radius:22px">
          <div style="flex-shrink:0;display:flex;justify-content:space-between;align-items:center;padding-bottom:10px;margin-bottom:10px;border-bottom:1px solid var(--border)">
            <div style="display:flex;align-items:center;gap:10px;min-width:0">
              <div class="tc-logo-xmas-wrap" style="width:38px;height:38px;border-radius:12px;background:rgba(6,182,212,0.16);border:1.5px solid var(--sky);display:grid;place-items:center;font-size:20px;flex-shrink:0">${IS_XMAS ? `${SANTA_HAT_SM}🎅` : "🤖"}</div>
              <div style="min-width:0">
                <div style="font:800 15px var(--display, var(--sans));color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${IS_XMAS ? "TECNITO Navideño · Asistente Oficial" : "TECNITO · Asistente Oficial"}</div>
                <div style="font:700 10.5px var(--mono);color:#4ade80;display:flex;align-items:center;gap:6px"><span class="tc-pulse-dot"></span> EN LÍNEA 24/7</div>
              </div>
            </div>
            <button type="button" class="drawer-close" aria-label="Cerrar" onclick="window.closeTecnito && window.closeTecnito()" style="flex-shrink:0">✕</button>
          </div>
          <div id="tc-tutor-chat" style="flex:1 1 0;min-height:0;overflow-y:auto;display:flex;flex-direction:column;gap:12px;padding:12px;border-radius:16px;background:var(--bg-2);border:1px solid var(--border);margin-bottom:10px;font-size:14px;line-height:1.6">
            <div style="align-self:flex-start;max-width:88%;background:var(--surface);border:1px solid var(--border);padding:11px 14px;border-radius:16px 16px 16px 4px;color:var(--text)">
              <div style="font:800 10.5px var(--mono);color:var(--sky);margin-bottom:4px">TECNITO</div>
              ${IS_XMAS
                ? "🎄 ¡Jo, jo, jo! Soy <strong>Tecnito Navideño</strong>, el asistente de TecnoCore Academia. Estas fiestas te ayudo a dominar Linux, Bash, Redes, SQL, Python y a aprobar SMR/ASIR sin rodeos. ¿En qué te echo una mano hoy?"
                : "¡Hola! Soy <strong>Tecnito</strong>, el asistente de TecnoCore Academia. Aquí te ayudamos a dominar Linux, Bash, Redes, SQL, Python y a aprobar SMR/ASIR sin rodeos. ¿En qué te echo una mano hoy?"}
            </div>
          </div>
          <div style="flex-shrink:0;display:flex;gap:7px;flex-wrap:nowrap;overflow-x:auto;padding-bottom:4px;margin-bottom:8px;scrollbar-width:none">
            ${activeChips.map(c => `<button type="button" class="tc-term-chip" style="flex-shrink:0;white-space:nowrap" onclick="window.askTecnito('${c.replace(/'/g, "\\'")}')">${c}</button>`).join("")}
          </div>
          <form id="tc-tutor-form" style="flex-shrink:0;display:flex;gap:8px;align-items:center;width:100%">
            <input type="text" id="tc-tutor-in" class="tc-input" placeholder="Escribe aquí tu duda a Tecnito..." required style="flex:1 1 auto;min-width:0;min-height:46px;font-size:16px;background:var(--bg);border:1.5px solid var(--border-hi);color:var(--text)">
            <button type="submit" class="btn btn-primary" style="width:auto;flex:0 0 auto;padding:11px 18px;min-height:46px">Enviar →</button>
          </form>
        </div>
      `;
      document.body.appendChild(tModal);

      const localTecnitoFallback = (prompt) => {
        const p = prompt.toLowerCase();
        if (p.includes("permission denied")) return "Ese error (**Permission denied**) ocurre porque el script no tiene permiso de ejecución o requiere `sudo`. Ejecuta `chmod +x tu_script.sh` y vuelve a lanzarlo con `./tu_script.sh`.";
        if (p.includes("syntaxerror") || p.includes("indentationerror")) return "Tienes un fallo de sintaxis o sangría: revisa que no falten **dos puntos (`:`)**, **paréntesis/comillas sin cerrar** o los **4 espacios** tras un `if`/`for`/`def`.";
        if (p.includes("command not found")) return "El comando no está instalado o está mal escrito. En Debian/Ubuntu prueba `sudo apt update && sudo apt install <paquete>` o revisa si te falta `./` delante de un script local.";
        if (p.includes("chmod") || p.includes("permis")) return "`chmod` suma **r=4, w=2, x=1**. Por ejemplo `chmod 755 archivo` da rwx al dueño y r-x al resto. Pruébalo en `laboratorio.html#chmod`.";
        if (p.includes("subnet") || p.includes("cidr") || p.includes("vlsm") || p.includes("ip")) return "Para calcular hosts útiles en IPv4 usa **2^(32 - CIDR) - 2**. Puedes resolverlo paso a paso en `laboratorio.html#vlsm`.";
        if (p.includes("select") || p.includes("sql") || p.includes("where")) return "Revisa que las cadenas en SQL vayan con comillas simples `'texto'` y recuerda no lanzar `UPDATE` o `DELETE` sin `WHERE`.";
        return "Soy **Tecnito** 🤖. Revisa la sintaxis línea a línea, comprueba permisos (`chmod +x`) y si quieres practicar paso a paso entra en `laboratorio.html` o `juegos.html`.";
      };

      const sendTecnitoMsg = async (q) => {
        const chat = document.getElementById("tc-tutor-chat");
        if (!q || !chat) return;
        chat.innerHTML += `<div style="align-self:flex-end;max-width:84%;background:var(--sky-dark,#0284c7);color:#ffffff;padding:9px 13px;border-radius:14px 14px 4px 14px;font-weight:500">${q.replace(/</g, "&lt;").replace(/\n/g, "<br>")}</div>`;
        const waitId = "tw-" + Date.now();
        chat.innerHTML += `<div id="${waitId}" style="align-self:flex-start;max-width:88%;background:var(--surface);border:1px solid var(--border);padding:10px 13px;border-radius:14px 14px 14px 4px;color:var(--muted)">Tecnito está pensando...</div>`;
        chat.scrollTop = chat.scrollHeight;
        let reply = "";
        try {
          const cfg = window.TC_CONFIG || {};
          const ctxTitle = document.getElementById("lec-titulo")?.textContent || document.title || "";
          const ctxBody = (document.getElementById("lec-contenido-teoria")?.textContent || "").trim().slice(0, 450);
          const r = await fetch(`${cfg.FUNCTIONS_URL}/api/tutor-ia`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "apikey": cfg.SUPABASE_PUBLISHABLE_KEY || "",
              "Authorization": `Bearer ${cfg.SUPABASE_PUBLISHABLE_KEY || ""}`
            },
            body: JSON.stringify({
              pregunta: q,
              contexto: {
                pagina: currentPage,
                titulo: ctxTitle.slice(0, 140),
                contenido: ctxBody,
                url: location.pathname.split("/").pop() || "index.html"
              }
            })
          });
          const d = await r.json().catch(() => ({}));
          if (r.ok && d.respuesta) reply = d.respuesta;
        } catch (_) {}
        if (!reply) reply = localTecnitoFallback(q);
        const el = document.getElementById(waitId);
        if (el) {
          el.style.color = "var(--text)";
          el.innerHTML = `<div style="font:800 10px var(--mono);color:var(--sky);margin-bottom:3px">TECNITO</div>` +
            reply.replace(/</g, "&lt;").replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\n/g, "<br>");
        }
        chat.scrollTop = chat.scrollHeight;
      };

      window.closeTecnito = () => {
        tModal.classList.remove("open");
        document.body.classList.remove("modal-open", "tc-tutor-open");
        fab.style.setProperty("display", "inline-flex", "important");
      };
      tModal.addEventListener("click", (e) => {
        if (e.target === tModal) window.closeTecnito();
      });
      window.openTecnito = (prefill = "") => {
        tModal.classList.add("open");
        document.body.classList.add("modal-open", "tc-tutor-open");
        fab.style.setProperty("display", "none", "important");
        if (prefill) sendTecnitoMsg(prefill);
        else setTimeout(() => document.getElementById("tc-tutor-in")?.focus(), 50);
      };
      window.tcAskTecnito = (q) => window.openTecnito(q);
      window.askTecnito = (q) => sendTecnitoMsg(q);
      fab.onclick = () => window.openTecnito();

      document.getElementById("tc-tutor-form").addEventListener("submit", (e) => {
        e.preventDefault();
        const inp = document.getElementById("tc-tutor-in");
        const q = inp.value.trim();
        if (!q) return;
        inp.value = "";
        sendTecnitoMsg(q);
      });
    }
  };
  initGlobalPolish();

  // =========================================================================
  // MODO PLATAFORMA PRIVADA (ADMIN / PROFESOR / ALUMNO LOGEADO)
  // =========================================================================
  if (isLoggedIn && isOnPlatform) {
    document.body.classList.add("tc-platform-mode");

    // Aplicar tema visual por rol
    if (isAdmin) {
      document.body.classList.add("tc-theme-admin");
    } else if (isProfesor) {
      document.body.classList.add("tc-theme-profesor");
    } else {
      document.body.classList.add("tc-theme-alumno");
    }

    const iniciales = (sessionUser.nombre_completo || "TC")
      .split(" ")
      .filter(Boolean)
      .slice(0, 2)
      .map(w => w[0].toUpperCase())
      .join("");

    const rolLabel = isAdmin ? "Administrador" : isProfesor ? "Profesor" : "Alumno";
    const homeHref = isAdmin ? "admin.html" : isProfesor ? "profesor.html" : "campus.html";

    let navItemsHTML = "";

    if (currentPage === "admin" && isAdmin) {
      // Menú lateral exclusivo del Administrador (estética morada)
      navItemsHTML = `
        <div class="tc-sidebar-sec">Administración</div>
        <button class="tc-slink active" data-admin-tab="usuarios" onclick="window.tcAdminNav('usuarios')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.users}</span>
            <span>Usuarios y Claves</span>
          </span>
          <span id="badge-count-usuarios" class="counter-badge" style="display:none">0</span>
        </button>
        <button class="tc-slink" data-admin-tab="cursos" onclick="window.tcAdminNav('cursos')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.courses}</span>
            <span>Todos los Cursos</span>
          </span>
        </button>
        <button class="tc-slink" data-admin-tab="lecciones" onclick="window.tcAdminNav('lecciones')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.lessons}</span>
            <span>Temario Moodle</span>
          </span>
        </button>
        <button class="tc-slink" data-admin-tab="correcciones" onclick="window.tcAdminNav('correcciones')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.inbox}</span>
            <span>Correcciones</span>
          </span>
          <span id="badge-count-correcciones" class="counter-badge" style="display:none">0</span>
        </button>
        <button class="tc-slink" data-admin-tab="matriculas" onclick="window.tcAdminNav('matriculas')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.diploma}</span>
            <span>Matrículas y Diplomas</span>
          </span>
        </button>
        <button class="tc-slink" data-admin-tab="leads" onclick="window.tcAdminNav('leads')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.leads}</span>
            <span>CRM Leads Web</span>
          </span>
          <span id="badge-count-leads" class="counter-badge" style="display:none">0</span>
        </button>
        <button class="tc-slink" data-admin-tab="servidor" onclick="window.tcAdminNav('servidor')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.server}</span>
            <span>Servidor</span>
          </span>
        </button>

        <div class="tc-sidebar-sec">Mi Cuenta</div>
        <a href="perfil.html" class="tc-slink">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.profile}</span>
            <span>Mi Perfil</span>
          </span>
        </a>
      `;
    } else if (currentPage === "profesor" && isProfesor) {
      // Menú lateral exclusivo del Profesor (estética naranja/amarilla)
      navItemsHTML = `
        <div class="tc-sidebar-sec">Panel Docente</div>
        <button class="tc-slink active" data-prof-tab="cursos" onclick="window.tcProfNav('cursos')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.courses}</span>
            <span>Mis Cursos</span>
          </span>
        </button>
        <button class="tc-slink" data-prof-tab="lecciones" onclick="window.tcProfNav('lecciones')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.lessons}</span>
            <span>Temario Moodle</span>
          </span>
        </button>
        <button class="tc-slink" data-prof-tab="correcciones" onclick="window.tcProfNav('correcciones')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.inbox}</span>
            <span>Correcciones</span>
          </span>
          <span id="badge-count-correcciones" class="counter-badge" style="display:none">0</span>
        </button>
        <button class="tc-slink" data-prof-tab="matriculas" onclick="window.tcProfNav('matriculas')">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.diploma}</span>
            <span>Mis Alumnos y Diplomas</span>
          </span>
        </button>

        <div class="tc-sidebar-sec">Mi Cuenta</div>
        <a href="perfil.html" class="tc-slink">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.profile}</span>
            <span>Mi Perfil</span>
          </span>
        </a>
      `;
    } else {
      // Menú lateral para Alumno (azul) o Perfil según rol
      navItemsHTML = `
        <div class="tc-sidebar-sec">${isAlumno ? 'Mi Aprendizaje' : 'Navegación'}</div>
        ${isAlumno ? `
          <a href="campus.html" class="tc-slink ${currentPage === 'campus' || currentPage === 'aula' ? 'active' : ''}">
            <span class="tc-slink-left">
              <span class="tc-slink-icon">${icons.campus}</span>
              <span>Mi Campus LMS</span>
            </span>
          </a>
        ` : ''}
        ${isAdmin ? `
          <a href="admin.html" class="tc-slink">
            <span class="tc-slink-left">
              <span class="tc-slink-icon">${icons.admin}</span>
              <span>Panel Administrador</span>
            </span>
          </a>
        ` : ''}
        ${isProfesor ? `
          <a href="profesor.html" class="tc-slink">
            <span class="tc-slink-left">
              <span class="tc-slink-icon">${icons.admin}</span>
              <span>Panel Profesor</span>
            </span>
          </a>
        ` : ''}
        <a href="perfil.html" class="tc-slink ${currentPage === 'perfil' ? 'active' : ''}">
          <span class="tc-slink-left">
            <span class="tc-slink-icon">${icons.profile}</span>
            <span>Mi Perfil y Clave</span>
          </span>
        </a>
      `;
    }

    const mainEl = document.querySelector("main");
    const shell = document.createElement("div");
    shell.className = "tc-shell";

    shell.innerHTML = `
      <div class="drawer-backdrop" id="tc-sidebar-backdrop"></div>
      <aside class="tc-sidebar" id="tc-platform-sidebar" aria-label="Menú de plataforma">
        <div class="tc-sidebar-head">
          <a href="${homeHref}" class="brand">
            ${svgLogo}
            <div class="brand-txt">
              <b>TecnoCore</b>
              <span>${isAdmin ? 'Admin Suite' : isProfesor ? 'Área Docente' : 'Campus Virtual'}</span>
            </div>
          </a>
          <button class="drawer-close tc-sidebar-close" id="tc-sidebar-close" aria-label="Cerrar menú">✕</button>
        </div>

        <div class="tc-sidebar-user">
          <div class="tc-sidebar-avatar">${iniciales}</div>
          <div style="min-width:0">
            <div style="font-weight:800;font-size:13px;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${sessionUser.nombre_completo}</div>
            <div style="font-size:11px;color:var(--accent-text);font-family:var(--mono)">${rolLabel}</div>
          </div>
        </div>

        <nav class="tc-sidebar-nav">
          ${navItemsHTML}
        </nav>

        <div class="tc-sidebar-foot">
          <button type="button" class="tc-slink" data-tc-theme-toggle onclick="toggleTcTheme()" style="font-size:12.5px">
            ☀️ Modo Claro
          </button>
          <a href="index.html" class="tc-slink" style="font-size:12.5px;color:var(--muted)">
            <span class="tc-slink-left">
              <span class="tc-slink-icon" style="width:26px;height:26px">${icons.globe}</span>
              <span>Web Pública</span>
            </span>
          </a>
          <button class="tc-slink" onclick="cerrarSesion()" style="color:#dc2626">
            <span class="tc-slink-left">
              <span class="tc-slink-icon" style="background:rgba(220,38,38,0.1);color:#dc2626;width:26px;height:26px">${icons.logout}</span>
              <span>Cerrar Sesión</span>
            </span>
          </button>
        </div>
      </aside>

      <div class="tc-platform-main">
        <header class="tc-platform-topbar">
          <div style="display:flex;align-items:center;gap:10px">
            <button class="burger-btn" id="tc-sidebar-open" aria-label="Abrir menú">
              <div class="burger-lines"><span></span><span></span><span></span></div>
            </button>
            <div class="brand">
              ${svgLogo}
              <div class="brand-txt"><b>TecnoCore</b><span>${rolLabel}</span></div>
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:8px">
            <button type="button" class="tc-theme-btn" data-tc-theme-toggle data-compact="true" onclick="toggleTcTheme()" style="padding:6px 10px">☀️</button>
            <button onclick="cerrarSesion()" class="btn-ghost" style="padding:6px 12px;border-radius:99px;font-size:12px;font-weight:700;border:1px solid #fecaca;color:#dc2626;background:#fef2f2;cursor:pointer">Salir</button>
          </div>
        </header>
        <div class="tc-platform-content" id="tc-platform-content"></div>
      </div>
    `;

    document.body.insertBefore(shell, document.body.firstChild);
    const contentHost = document.getElementById("tc-platform-content");
    if (mainEl) {
      mainEl.classList.remove("wrap");
      mainEl.style.paddingTop = "0";
      mainEl.style.paddingBottom = "0";
      contentHost.appendChild(mainEl);
    }

    const sidebar = document.getElementById("tc-platform-sidebar");
    const backdrop = document.getElementById("tc-sidebar-backdrop");
    window.openPlatformSidebar = () => { sidebar.classList.add("open"); backdrop.classList.add("open"); };
    window.closePlatformSidebar = () => { sidebar.classList.remove("open"); backdrop.classList.remove("open"); };
    document.getElementById("tc-sidebar-open").onclick = window.openPlatformSidebar;
    document.getElementById("tc-sidebar-close").onclick = window.closePlatformSidebar;
    backdrop.onclick = window.closePlatformSidebar;

    window.tcAdminNav = (tabName) => {
      document.querySelectorAll(".tc-sidebar-nav .tc-slink[data-admin-tab]").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.adminTab === tabName);
      });
      if (typeof window.switchAdminTab === "function") {
        window.switchAdminTab(tabName);
      }
      window.closePlatformSidebar();
    };

    window.tcProfNav = (tabName) => {
      document.querySelectorAll(".tc-sidebar-nav .tc-slink[data-prof-tab]").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.profTab === tabName);
      });
      if (typeof window.switchProfTab === "function") {
        window.switchProfTab(tabName);
      }
      window.closePlatformSidebar();
    };

    applyTheme(localStorage.getItem(THEME_KEY) || "dark");
    initScrollAnimations();
    document.dispatchEvent(new CustomEvent("tc:ready", { detail: { user: sessionUser } }));
    return;
  }

  // =========================================================================
  // MODO ZONA PÚBLICA (NAVEGACIÓN ULTRA-MINIMALISTA + BOTÓN TEMA)
  // =========================================================================
  const panelHref = isAdmin ? "admin.html" : isProfesor ? "profesor.html" : "campus.html";
  const campusBtnHref = isLoggedIn ? panelHref : "login.html";

  const authButtonHTML = `
    <div style="display:flex;align-items:center;gap:8px">
      <button type="button" class="tc-theme-btn" onclick="window.openTcPalette && window.openTcPalette()" title="Acceso rápido (Ctrl+K)" aria-label="Búsqueda rápida" style="padding:6px 10px">🔍</button>
      <button type="button" class="tc-theme-btn" data-tc-theme-toggle data-compact="true" onclick="toggleTcTheme()">☀️</button>
      <a href="${campusBtnHref}" class="btn-login-top" style="padding:8px 18px">🎓 Entrar al Campus</a>
    </div>
  `;

  let drawerUserHTML = `
    <a href="login.html" class="btn btn-primary">🎓 Entrar al Campus</a>
    <a href="registro.html" class="btn btn-ghost" style="margin-top:6px">📝 Crear Cuenta de Alumno</a>
  `;

  if (isLoggedIn) {
    const panelText = isAdmin ? "🛡️ Entrar al Panel Admin" : isProfesor ? "👨‍🏫 Entrar al Panel Profesor" : "🎓 Entrar al Campus";
    drawerUserHTML = `
      <div style="background:rgba(12,26,48,0.9);padding:12px;border-radius:12px;margin-bottom:8px;border:1px solid var(--border)">
        <div style="font-weight:800;font-size:14px;color:#fff">${sessionUser.nombre_completo}</div>
        <div style="font-size:12px;color:var(--sky);font-family:var(--mono)">@${sessionUser.usuario} · ${sessionUser.rol.toUpperCase()}</div>
      </div>
      <a href="${panelHref}" class="btn btn-primary">${panelText}</a>
      <a href="perfil.html" class="btn btn-ghost" style="margin-top:6px">👤 Mi Perfil</a>
      <button class="btn btn-danger" style="margin-top:6px" onclick="cerrarSesion()">Cerrar Sesión</button>
    `;
  }

  const navShell = `
    <header class="topbar">
      <div class="wrap topbar-inner">
        <div class="left-cluster">
          <button class="burger-btn" id="open-drawer" aria-label="Abrir menú principal">
            <div class="burger-lines"><span></span><span></span><span></span></div>
          </button>
          <a href="index.html" class="brand">
            ${svgLogo}
            <div class="brand-txt">
              <b>TecnoCore Academia</b>
              <span>LMS &amp; Formación IT</span>
            </div>
          </a>
        </div>

        <nav class="tc-nav-desktop" style="display:none">
          <a href="index.html" class="${currentPage === 'inicio' ? 'active' : ''}">Inicio</a>
          <div class="tc-nav-dropdown">
            <a href="cursos.html" class="${currentPage === 'cursos' ? 'active' : ''}">Cursos ▾</a>
            <div class="tc-megamenu">
              <a href="cursos.html?q=Linux" class="tc-mega-item"><span>🐧</span><div>Linux y Terminal<span class="tc-mega-sub">Desde cero a administración</span></div></a>
              <a href="cursos.html?q=Bash" class="tc-mega-item"><span>💻</span><div>Bash Scripting<span class="tc-mega-sub">Automatización y scripts reales</span></div></a>
              <a href="cursos.html?q=Redes" class="tc-mega-item"><span>🌐</span><div>Redes y Seguridad<span class="tc-mega-sub">Subnetting, DNS, UFW e iptables</span></div></a>
              <a href="cursos.html?q=SQL" class="tc-mega-item"><span>🗄️</span><div>Bases de Datos SQL<span class="tc-mega-sub">MySQL, consultas y modelado</span></div></a>
              <a href="estudio.html" class="tc-mega-item"><span>⏱️</span><div>Centro de Estudio &amp; Duelos<span class="tc-mega-sub">Pomodoro, Flashcards, Misiones y Duelos</span></div></a>
              <a href="guias.html" class="tc-mega-item"><span>📖</span><div>Guías Técnicas SEO<span class="tc-mega-sub">Chuletas y tutoriales de SMR/ASIR</span></div></a>
              <a href="ahora-en-tecnocore.html" class="tc-mega-item"><span>🔥</span><div>Ahora en TecnoCore<span class="tc-mega-sub">YouTube, TikTok e Instagram</span></div></a>
              <a href="sobre-mi.html" class="tc-mega-item"><span>⭐</span><div>Sobre Mí (9,467 ASIR)<span class="tc-mega-sub">Historia y metodología de Carlos</span></div></a>
              <a href="https://www.amazon.es/dp/B0HNN3W7JZ" target="_blank" rel="noopener" class="tc-mega-item"><span>📘</span><div>Supervivencia Digital 2026<span class="tc-mega-sub">Libro en Amazon Kindle (4,99 €)</span></div></a>
            </div>
          </div>
          <a href="juegos.html" class="${currentPage === 'juegos' ? 'active' : ''}">Juegos</a>
          <a href="laboratorio.html" class="${currentPage === 'laboratorio' ? 'active' : ''}">Laboratorio</a>
          <a href="clases-particulares.html" class="${currentPage === 'clases' ? 'active' : ''}">Clases Particulares</a>
        </nav>

        <div style="display:flex;align-items:center;gap:8px">
          <div id="topbar-auth-cluster">
            ${authButtonHTML}
          </div>
        </div>
      </div>
      ${IS_XMAS ? `<div class="tc-xmas-garland" aria-hidden="true">${Array.from({length: 18}, (_, i) => `<span class="tc-bulb b${i%4}"></span>`).join("")}</div>` : ""}
    </header>

    ${!sessionStorage.getItem("tc_announce_2027_closed") && !["aula", "admin", "profesor"].includes(currentPage) ? `
      <div class="tc-announce-bar" id="tc-announce-bar">
        <span>${IS_XMAS ? "🎄 <strong>¡Felices Fiestas!</strong> Nuevo Campus TecnoCore 2.0 · Apertura en <strong>Febrero 2027</strong> — Disfruta gratis estas Navidades nuestro" : "✨ <strong>Nuevo Campus TecnoCore 2.0</strong> · Apertura Oficial en <strong>Febrero de 2027</strong> — Usa gratis desde hoy nuestro"}</span>
        <a href="laboratorio.html">Laboratorio, Juegos y Fichas de Estudio →</a>
        <button type="button" class="tc-announce-close" aria-label="Cerrar aviso" onclick="sessionStorage.setItem('tc_announce_2027_closed','1');document.getElementById('tc-announce-bar')?.remove()">✕</button>
      </div>
    ` : ""}

    <div class="drawer-backdrop" id="drawer-backdrop"></div>
    <aside class="drawer" id="left-drawer" aria-label="Menú principal">
      <div class="drawer-head">
        <div class="brand">
          ${svgLogo}
          <div class="brand-txt"><b>TecnoCore</b><span>Portal &amp; Campus</span></div>
        </div>
        <button class="drawer-close" id="close-drawer" aria-label="Cerrar">✕</button>
      </div>

      <nav class="drawer-nav">
        <div class="drawer-sec">Navegación</div>
        <a href="index.html" class="drawer-link ${currentPage === 'inicio' ? 'active' : ''}">🏠 Inicio</a>
        <a href="cursos.html" class="drawer-link ${currentPage === 'cursos' ? 'active' : ''}">💻 Cursos y Libro</a>
        <a href="juegos.html" class="drawer-link ${currentPage === 'juegos' ? 'active' : ''}">🎮 Juegos por Niveles</a>
        <a href="laboratorio.html" class="drawer-link ${currentPage === 'laboratorio' ? 'active' : ''}">🧪 Laboratorio Gratis</a>
        <a href="guias.html" class="drawer-link ${currentPage === 'guias' ? 'active' : ''}">📖 Guías Técnicas</a>
        <a href="ahora-en-tecnocore.html" class="drawer-link ${currentPage === 'ahora' ? 'active' : ''}">🔥 Ahora en TecnoCore</a>
        <a href="clases-particulares.html" class="drawer-link ${currentPage === 'clases' ? 'active' : ''}">🧑‍🏫 Clases Particulares</a>
        <a href="sobre-mi.html" class="drawer-link ${currentPage === 'sobre-mi' ? 'active' : ''}">👤 Sobre Mí</a>
        <a href="verificar-diploma.html" class="drawer-link ${currentPage === 'verificar' ? 'active' : ''}">🛡️ Verificar Diploma</a>
        <div class="drawer-sec">Redes Sociales</div>
        <a href="https://www.youtube.com/@tecnocore_academia" target="_blank" rel="noopener" class="drawer-link">▶️ YouTube (@tecnocore_academia)</a>
        <a href="https://www.tiktok.com/@tecnocore_academia" target="_blank" rel="noopener" class="drawer-link">🎵 TikTok (@tecnocore_academia)</a>
        <a href="https://www.instagram.com/tecnocore_academia" target="_blank" rel="noopener" class="drawer-link">📸 Instagram (@tecnocore_academia)</a>
        <div class="drawer-sec">Apariencia</div>
        <button type="button" class="drawer-link" data-tc-theme-toggle onclick="toggleTcTheme()" style="width:100%;text-align:left;background:transparent;border:none;cursor:pointer">☀️ Modo Claro</button>
        <button type="button" class="drawer-link" onclick="setTcTheme('hacker');if(window.closeDrawer)window.closeDrawer();" style="width:100%;text-align:left;background:transparent;border:none;cursor:pointer;color:#4ade80">🟢 Modo Terminal Hacker</button>
        <div class="drawer-sec">Legal</div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;padding:4px 12px 10px;font-size:11.5px">
          <a href="aviso-legal.html" style="color:var(--muted)">Aviso Legal</a>·
          <a href="privacidad.html" style="color:var(--muted)">Privacidad</a>·
          <a href="cookies.html" style="color:var(--muted)">Cookies</a>·
          <a href="terminos.html" style="color:var(--muted)">Términos</a>
        </div>
      </nav>

      <div class="drawer-foot" id="drawer-user-box">
        ${drawerUserHTML}
      </div>
    </aside>

    <div id="tc-toast-container" style="position:fixed;bottom:20px;right:20px;z-index:9999;display:flex;flex-direction:column;gap:10px"></div>
  `;

  document.body.insertAdjacentHTML("afterbegin", navShell);

  const socialPillsHTML = `
    <div class="tc-social-pills">
      <a href="https://www.youtube.com/@tecnocore_academia" target="_blank" rel="noopener noreferrer" class="tc-social-pill yt" aria-label="YouTube TecnoCore Academia">
        <svg viewBox="0 0 24 24"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.5 12 3.5 12 3.5s-7.5 0-9.4.6A3 3 0 0 0 .5 6.2 31.4 31.4 0 0 0 0 12a31.4 31.4 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.6 9.4.6 9.4.6s7.5 0 9.4-.6a3 3 0 0 0 2.1-2.1c.5-1.9.5-5.8.5-5.8s0-3.9-.5-5.8zM9.6 15.6V8.4l6.3 3.6-6.3 3.6z"/></svg>
        <span>YouTube</span>
      </a>
      <a href="https://www.tiktok.com/@tecnocore_academia" target="_blank" rel="noopener noreferrer" class="tc-social-pill tt" aria-label="TikTok TecnoCore Academia">
        <svg viewBox="0 0 24 24"><path d="M19.59 6.69a4.83 4.83 0 0 1-3.77-4.25V2h-3.45v13.67a2.89 2.89 0 0 1-2.88 2.5 2.89 2.89 0 0 1-2.89-2.89 2.89 2.89 0 0 1 2.89-2.89c.3 0 .59.04.86.12V9.01a6.3 6.3 0 0 0-.86-.06 6.34 6.34 0 0 0-6.34 6.34 6.34 6.34 0 0 0 6.34 6.34 6.34 6.34 0 0 0 6.33-6.34V8.8a8.18 8.18 0 0 0 4.78 1.52V6.87a4.85 4.85 0 0 1-1-.18z"/></svg>
        <span>TikTok</span>
      </a>
      <a href="https://www.instagram.com/tecnocore_academia" target="_blank" rel="noopener noreferrer" class="tc-social-pill ig" aria-label="Instagram TecnoCore Academia">
        <svg viewBox="0 0 24 24"><path d="M7.8 2h8.4C19.4 2 22 4.6 22 7.8v8.4a5.8 5.8 0 0 1-5.8 5.8H7.8C4.6 22 2 19.4 2 16.2V7.8A5.8 5.8 0 0 1 7.8 2m-.2 2A3.6 3.6 0 0 0 4 7.6v8.8C4 18.39 5.61 20 7.6 20h8.8a3.6 3.6 0 0 0 3.6-3.6V7.6C20 5.61 18.39 4 16.4 4H7.6m9.65 1.5a1.25 1.25 0 0 1 1.25 1.25A1.25 1.25 0 0 1 17.25 8 1.25 1.25 0 0 1 16 6.75a1.25 1.25 0 0 1 1.25-1.25M12 7a5 5 0 0 1 5 5 5 5 0 0 1-5 5 5 5 0 0 1-5-5 5 5 0 0 1 5-5m0 2a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3z"/></svg>
        <span>Instagram</span>
      </a>
    </div>
  `;

  const footerHTML = `
    <footer class="section" style="border-top:1px solid var(--border);margin-top:60px;padding:44px 0 32px;background:rgba(4,9,20,0.85)">
      <div class="wrap" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:30px">
        <div>
          <div class="brand" style="margin-bottom:12px">
            ${svgLogo}
            <div class="brand-txt"><b>TecnoCore Academia</b><span>Informática clara y sin rodeos</span></div>
          </div>
          <p style="font-size:13.5px;color:var(--muted);line-height:1.65">
            Formación práctica en Linux, Bash, Python, Redes, SQL y refuerzo personalizado para Grado Medio SMR y Grado Superior ASIR.
          </p>
          ${socialPillsHTML}
        </div>
        <div>
          <h4 style="font-size:15px;color:#fff;margin-bottom:12px;font-weight:800">Formación y Servicios</h4>
          <ul style="list-style:none;font-size:13.5px;line-height:2.1;color:var(--muted)">
            <li><a href="cursos.html" style="color:var(--sky)">→ Catálogo de Cursos Online</a></li>
            <li><a href="juegos.html" style="color:var(--sky)">→ Juegos por Niveles (Python, PHP, SQL...)</a></li>
            <li><a href="laboratorio.html" style="color:var(--sky)">→ Laboratorio Gratis (Subnetting, chmod, SQL)</a></li>
            <li><a href="guias.html" style="color:var(--sky)">→ Guías Técnicas SMR y ASIR</a></li>
            <li><a href="ahora-en-tecnocore.html" style="color:var(--sky)">→ Ahora en TecnoCore (Redes)</a></li>
            <li><a href="clases-particulares.html" style="color:var(--sky)">→ Tutorías y Clases Particulares</a></li>
            <li><a href="sobre-mi.html" style="color:var(--sky)">→ Sobre Mí (Carlos Prieto)</a></li>
            <li><a href="verificar-diploma.html" style="color:var(--sky)">→ Validador Oficial de Diplomas</a></li>
            <li><a href="mailto:tecnocoreacademia@gmail.com" style="color:var(--sky)">→ Soporte: tecnocoreacademia@gmail.com</a></li>
          </ul>
        </div>
        <div>
          <h4 style="font-size:15px;color:#fff;margin-bottom:12px;font-weight:800">Campus y Accesos</h4>
          <ul style="list-style:none;font-size:13.5px;line-height:2.1;color:var(--muted)">
            <li><a href="login.html" style="color:var(--sky)">→ Iniciar Sesión en el Campus</a></li>
            <li><a href="registro.html" style="color:var(--sky)">→ Solicitar Cuenta de Alumno</a></li>
            <li><a href="https://www.amazon.es/dp/B0HNN3W7JZ" target="_blank" rel="noopener" style="color:var(--gold-light)">→ Libro: Supervivencia Digital 2026</a></li>
          </ul>
        </div>
      </div>
      <div class="wrap" style="margin-top:30px;padding-top:20px;border-top:1px solid rgba(255,255,255,0.06);display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;font-size:12.5px;color:var(--muted)">
        <div>© ${new Date().getFullYear()} TecnoCore Academia · Carlos José Prieto Delgado · Todos los derechos reservados.</div>
        <div style="display:flex;gap:14px;flex-wrap:wrap;font-size:12px">
          <a href="aviso-legal.html" style="color:var(--muted)">Aviso Legal</a>
          <a href="privacidad.html" style="color:var(--muted)">Privacidad</a>
          <a href="cookies.html" style="color:var(--muted)">Cookies</a>
          <a href="terminos.html" style="color:var(--muted)">Términos y Condiciones</a>
        </div>
      </div>
    </footer>
  `;

  document.body.insertAdjacentHTML("beforeend", footerHTML);

  const drawer = document.getElementById("left-drawer");
  const backdrop = document.getElementById("drawer-backdrop");
  window.openDrawer = () => { drawer.classList.add("open"); backdrop.classList.add("open"); };
  window.closeDrawer = () => { drawer.classList.remove("open"); backdrop.classList.remove("open"); };
  document.getElementById("open-drawer").onclick = openDrawer;
  document.getElementById("close-drawer").onclick = closeDrawer;
  backdrop.onclick = closeDrawer;

  applyTheme(localStorage.getItem(THEME_KEY) || "dark");
  initScrollAnimations();
  document.dispatchEvent(new CustomEvent("tc:ready", { detail: { user: sessionUser } }));

  // =========================================================================
  // GESTOR DE MODALES: scroll del body bloqueado mientras haya modal abierto
  // =========================================================================
  const checkModalsOpen = () => {
    const anyOpen = document.querySelector(".modal-bg.open") !== null;
    document.body.classList.toggle("modal-open", anyOpen);
    const tFab = document.getElementById("tc-tutor-fab");
    if (tFab) tFab.style.setProperty("display", anyOpen ? "none" : "inline-flex", "important");
  };
  const modalObserver = new MutationObserver(checkModalsOpen);
  modalObserver.observe(document.body, { subtree: true, attributes: true, attributeFilter: ["class"] });

  // Click en el fondo del modal lo cierra
  document.addEventListener("click", (e) => {
    if (e.target.classList.contains("modal-bg") && e.target.classList.contains("open")) {
      e.target.classList.remove("open");
    }
  });

  // =========================================================================
  // ACCESIBILIDAD GLOBAL: TECLA ESCAPE, BOTÓN SUBIR ARRIBA Y OJO EN CLAVES
  // =========================================================================
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      document.querySelectorAll(".modal-bg.open").forEach((m) => m.classList.remove("open"));
      document.body.classList.remove("modal-open", "tc-tutor-open");
      if (typeof window.closeDrawer === "function") window.closeDrawer();
      if (typeof window.closePlatformSidebar === "function") window.closePlatformSidebar();
      const aulaSide = document.getElementById("sidebar-temario");
      if (aulaSide) aulaSide.classList.remove("mobile-open");
    }
  });

  // Botón flotante "↑ Subir"
  const scrollBtn = document.createElement("button");
  scrollBtn.id = "tc-scroll-top-btn";
  scrollBtn.type = "button";
  scrollBtn.title = "Volver arriba";
  scrollBtn.setAttribute("aria-label", "Volver arriba");
  scrollBtn.textContent = "↑";
  scrollBtn.onclick = () => window.scrollTo({ top: 0, behavior: "smooth" });
  document.body.appendChild(scrollBtn);
  window.addEventListener("scroll", () => {
    scrollBtn.classList.toggle("visible", window.scrollY > 360);
  }, { passive: true });

  // Botón "👁️ Ver contraseña" automático en inputs password
  document.querySelectorAll('input[type="password"]').forEach((inp) => {
    if (inp.parentElement && !inp.parentElement.classList.contains("tc-pass-wrap")) {
      const wrap = document.createElement("div");
      wrap.className = "tc-pass-wrap";
      inp.parentNode.insertBefore(wrap, inp);
      wrap.appendChild(inp);
      const eye = document.createElement("button");
      eye.type = "button";
      eye.className = "tc-eye-btn";
      eye.setAttribute("aria-label", "Mostrar u ocultar contraseña");
      eye.textContent = "👁️";
      eye.onclick = () => {
        inp.type = inp.type === "password" ? "text" : "password";
        eye.textContent = inp.type === "password" ? "👁️" : "🙈";
      };
      wrap.appendChild(eye);
    }
  });

  // =========================================================================
  // TOUCH SWIPE PARA CARRUSELES (.tc-hero-carousel)
  // =========================================================================
  document.querySelectorAll(".tc-hero-carousel").forEach((carousel) => {
    let startX = 0;
    let diff = 0;
    carousel.addEventListener("touchstart", (e) => { startX = e.touches[0].clientX; diff = 0; }, { passive: true });
    carousel.addEventListener("touchmove", (e) => { diff = e.touches[0].clientX - startX; }, { passive: true });
    carousel.addEventListener("touchend", () => {
      if (Math.abs(diff) > 50) {
        const btn = carousel.querySelector(diff < 0 ? ".tc-carousel-arrow.next" : ".tc-carousel-arrow.prev");
        if (btn) btn.click();
      }
    });
  });

  // =========================================================================
  // FAQ ACCORDION AUTO-INIT
  // =========================================================================
  document.querySelectorAll(".tc-accordion-item").forEach((item) => {
    const header = item.querySelector(".tc-accordion-header");
    if (header) {
      header.addEventListener("click", () => {
        const wasOpen = item.classList.contains("open");
        // Close siblings
        item.closest(".tc-accordion")?.querySelectorAll(".tc-accordion-item.open").forEach((s) => s.classList.remove("open"));
        if (!wasOpen) item.classList.add("open");
      });
    }
  });

  // =========================================================================
  // INLINE VALIDATION HELPER (blur validation on required inputs)
  // =========================================================================
  document.querySelectorAll("form .tc-input[required], form .tc-textarea[required]").forEach((inp) => {
    inp.addEventListener(
      "blur",
      () => {
        if (!inp.value.trim() || (inp.type === "email" && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(inp.value))) {
          inp.classList.add("tc-invalid");
        } else {
          inp.classList.remove("tc-invalid");
        }
      }
    );
    inp.addEventListener("input", () => inp.classList.remove("tc-invalid"));
  });

  // =========================================================================
  // ARIA-LABELS PARA BOTONES SIN LABEL
  // =========================================================================
  document.querySelectorAll("button.drawer-close:not([aria-label])").forEach((b) => b.setAttribute("aria-label", "Cerrar"));
  document.querySelectorAll(".modal-bg button.drawer-close:not([aria-label])").forEach((b) => b.setAttribute("aria-label", "Cerrar modal"));

  // Update theme-color meta on theme change
  const origToggle = window.toggleTcTheme;
  window.toggleTcTheme = () => {
    origToggle();
    const tcMeta = document.querySelector('meta[name="theme-color"]');
    if (tcMeta) tcMeta.content = document.body.classList.contains("tc-mode-light") ? "#ffffff" : "#050b18";
  };

  // =========================================================================
  // RADAR DE VISITAS WEB (1 POR SESIÓN + AVISO AL ADMINISTRADOR)
  // =========================================================================
  (function trackWebVisit() {
    if (currentPage === "admin" || sessionStorage.getItem("tc_visit_logged")) return;
    sessionStorage.setItem("tc_visit_logged", "1");
    const cfg = window.TC_CONFIG || {};
    if (!cfg.FUNCTIONS_URL) return;
    fetch(`${cfg.FUNCTIONS_URL}/api/visitas`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "apikey": cfg.SUPABASE_PUBLISHABLE_KEY || "",
        "Authorization": `Bearer ${cfg.SUPABASE_PUBLISHABLE_KEY || ""}`
      },
      body: JSON.stringify({
        pagina: location.pathname.split("/").pop() || "index.html",
        referrer: document.referrer || "Directo",
        pantalla: `${window.innerWidth}x${window.innerHeight}`,
      }),
    }).catch(() => {});
  })();

  // =========================================================================
  // BARRA DE PROGRESO DE LECTURA + BUSCADOR GLOBAL CTRL+K + TTS + SUGERENCIAS
  // =========================================================================
  (function initVipExtras() {
    // 1. Barra de progreso de lectura
    if (["guias", "aula", "sobre-mi", "curso-detalle"].includes(currentPage)) {
      const bar = document.createElement("div");
      bar.id = "tc-read-progress";
      document.body.appendChild(bar);
      window.addEventListener("scroll", () => {
        const h = document.documentElement.scrollHeight - window.innerHeight;
        bar.style.width = h > 0 ? `${Math.min(100, Math.round((window.scrollY / h) * 100))}%` : "0%";
      }, { passive: true });
    }

    // 2. Modo Dislexia / Lectura cómoda persistente
    if (localStorage.getItem("tc_dyslexia") === "1") document.body.classList.add("tc-dyslexia");
    window.toggleTcDyslexia = () => {
      const on = document.body.classList.toggle("tc-dyslexia");
      localStorage.setItem("tc_dyslexia", on ? "1" : "0");
      window.tcToast && window.tcToast(on ? "📖 Lectura cómoda activada" : "Lectura estándar restaurada", "info");
    };

    // 3. Lector de voz Web Speech API gratis (#91)
    window.tcSpeakText = (text) => {
      if (!("speechSynthesis" in window)) {
        window.tcToast && window.tcToast("Tu navegador no soporta lectura por voz.", "error");
        return;
      }
      if (window.speechSynthesis.speaking) {
        window.speechSynthesis.cancel();
        return;
      }
      const utt = new SpeechSynthesisUtterance(String(text || "").slice(0, 3500));
      utt.lang = "es-ES";
      utt.rate = 1.02;
      window.speechSynthesis.speak(utt);
    };

    // 4. Buscador Global Ctrl+K (#93)
    const CMDK_ITEMS = [
      { t: "Inicio TecnoCore", sub: "Portada y buscador Tecnito", url: "index.html", ico: "🏠" },
      { t: "Simulacros de Examen Gratis", sub: "Tests autocorregibles SMR/ASIR sin registro", url: "simulacros.html", ico: "📝" },
      { t: "Laboratorio Interactivo (30+ Tools)", sub: "Subnetting, VLSM, chmod, RAID, RJ45, SQL, Cron", url: "laboratorio.html", ico: "🧪" },
      { t: "Terminal Escape Room & Arcade", sub: "10 salas Linux, Caza el Bug, Puertos, Ahorcado", url: "escape-room.html", ico: "🕵️" },
      { t: "Juegos por Niveles (8 Lenguajes)", sub: "Python, Bash, SQL, HTML, CSS, JS, PHP, PowerShell", url: "juegos.html", ico: "🎮" },
      { t: "Roadmap Oficial SMR y ASIR", sub: "Checklist por asignaturas de 1º y 2º", url: "roadmap.html", ico: "🗺️" },
      { t: "Glosario Técnico A–Z FP", sub: "Diccionario rápido de comandos y redes", url: "glosario.html", ico: "📖" },
      { t: "Centro de Estudio & Flashcards", sub: "Pomodoro, Nota Media FP, Duelos 1vs1", url: "estudio.html", ico: "🎓" },
      { t: "Guías y Chuletas PDF", sub: "Manuales descargables SMR/ASIR", url: "guias.html", ico: "📚" },
      { t: "Catálogo de Cursos", sub: "Cursos por bloques con diploma verificable", url: "cursos.html", ico: "💻" },
      { t: "Clases Particulares 1 a 1", sub: "Refuerzo online y presencial con Carlos", url: "clases-particulares.html", ico: "🧑‍🏫" },
      { t: "Calculadora Subnetting & VLSM", sub: "Herramienta IPv4 directa", url: "calculadora-subnetting-vlsm.html", ico: "🌐" },
      { t: "Simulador Chmod Linux", sub: "Permisos octales 755 / 644 / 600", url: "simulador-chmod-linux.html", ico: "🐧" },
      { t: "Guía Oficial SMR Gratis", sub: "Módulos 1º y 2º Grado Medio", url: "curso-smr-gratis.html", ico: "📘" },
      { t: "Guía Oficial ASIR Gratis", sub: "Módulos 1º y 2º Grado Superior", url: "curso-asir-gratis.html", ico: "📙" },
      { t: "Test de Nivel SMR/ASIR", sub: "Diagnóstico en 2 minutos para saber por dónde empezar", url: "test-nivel.html", ico: "🎯" },
      { t: "Comandos Windows vs Linux", sub: "Equivalencias CMD/PowerShell frente a Bash", url: "comandos-windows-linux.html", ico: "⚖️" }
    ];

    const cmdModal = document.createElement("div");
    cmdModal.className = "modal-bg";
    cmdModal.id = "tc-cmdk-modal";
    cmdModal.innerHTML = `
      <div class="modal-card" style="max-width:600px;padding:16px">
        <div style="display:flex;gap:8px;align-items:center;margin-bottom:10px">
          <span style="font-size:18px">🔎</span>
          <input id="tc-cmdk-in" class="tc-input" placeholder="Buscar herramienta, juego, curso o guía (Ctrl+K)..." style="flex:1;min-height:42px">
          <button type="button" class="drawer-close" onclick="document.getElementById('tc-cmdk-modal').classList.remove('open')">✕</button>
        </div>
        <div id="tc-cmdk-list" style="display:grid;gap:6px;max-height:55vh;overflow-y:auto"></div>
        <div style="margin-top:10px;padding-top:10px;border-top:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;font-size:12px;color:var(--muted)">
          <span>Atajo: <code>Ctrl + K</code></span>
          <button type="button" class="btn btn-ghost" style="width:auto;min-height:34px;padding:5px 10px;font-size:12px" onclick="window.tcOpenSugerencia()">💡 Sugerir herramienta o reportar fallo</button>
        </div>
      </div>`;
    document.body.appendChild(cmdModal);

    const renderCmdK = (q = "") => {
      const k = q.trim().toLowerCase();
      const hits = CMDK_ITEMS.filter(x => !k || x.t.toLowerCase().includes(k) || x.sub.toLowerCase().includes(k));
      document.getElementById("tc-cmdk-list").innerHTML = hits.length
        ? hits.map(x => `<a class="tc-cmdk-item" href="${x.url}"><div><strong>${x.ico} ${x.t}</strong><div style="font-size:12px;color:var(--muted)">${x.sub}</div></div><span style="color:var(--sky);font-weight:700">→</span></a>`).join("")
        : `<div style="padding:18px;text-align:center;color:var(--muted)">Sin coincidencias. Prueba preguntar a Tecnito.</div>`;
    };
    window.openCmdK = () => {
      cmdModal.classList.add("open");
      renderCmdK("");
      setTimeout(() => document.getElementById("tc-cmdk-in")?.focus(), 40);
    };
    document.getElementById("tc-cmdk-in")?.addEventListener("input", (e) => renderCmdK(e.target.value));
    cmdModal.addEventListener("click", (e) => { if (e.target === cmdModal) cmdModal.classList.remove("open"); });
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        window.openCmdK();
      }
    });

    // 5. Sugerir herramienta / reportar fallo -> Ciudad IA Buzón (#128)
    window.tcOpenSugerencia = async () => {
      const txt = prompt("¿Qué herramienta nueva quieres o qué fallo has visto? (Se envía directo a TecnoCore):");
      if (!txt || !txt.trim()) return;
      try {
        const cfg = window.TC_CONFIG || {};
        await fetch(`${cfg.FUNCTIONS_URL}/api/sugerencia`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "apikey": cfg.SUPABASE_PUBLISHABLE_KEY || "", "Authorization": `Bearer ${cfg.SUPABASE_PUBLISHABLE_KEY || ""}` },
          body: JSON.stringify({ mensaje: txt.trim(), tipo: "sugerencia", pagina: location.pathname.split("/").pop() || "index.html" })
        });
        window.tcToast && window.tcToast("✅ ¡Gracias! Tu sugerencia ya está en el buzón de TecnoCore.", "success");
      } catch (_) {}
    };

    // 6. Racha diaria de práctica (localStorage)
    (function updateDailyStreak() {
      try {
        const today = new Date().toISOString().slice(0, 10);
        const last = localStorage.getItem("tc_streak_last");
        let streak = Number(localStorage.getItem("tc_daily_streak") || 0);
        if (last !== today) {
          const yesterday = new Date(Date.now() - 86400000).toISOString().slice(0, 10);
          streak = last === yesterday ? streak + 1 : 1;
          localStorage.setItem("tc_streak_last", today);
          localStorage.setItem("tc_daily_streak", String(streak));
        }
        window.tcDailyStreak = streak;
      } catch (_) {}
    })();

    // 7. Service Worker PWA + Prompt de instalación
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("./sw.js").catch(() => {});
    }
    let deferredInstallPrompt = null;
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      deferredInstallPrompt = e;
      window.tcInstallApp = async () => {
        if (!deferredInstallPrompt) return;
        deferredInstallPrompt.prompt();
        await deferredInstallPrompt.userChoice.catch(() => {});
        deferredInstallPrompt = null;
      };
    });

    // 8. Accesibilidad con teclado: Skip Link + cerrar modales/drawers con Escape
    if (!document.querySelector(".tc-skip-link")) {
      const mainEl = document.querySelector("main") || document.body;
      if (mainEl && !mainEl.id) mainEl.id = "tc-main-content";
      const skip = document.createElement("a");
      skip.className = "tc-skip-link";
      skip.href = "#" + (mainEl ? mainEl.id : "tc-main-content");
      skip.textContent = "Saltar al contenido principal";
      document.body.prepend(skip);
    }
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        document.querySelectorAll(".modal-bg.open").forEach((m) => m.classList.remove("open"));
        if (typeof window.closeTecnito === "function") window.closeTecnito();
        if (typeof window.closeDrawer === "function") window.closeDrawer();
      }
    });

    // 9. Aviso de Cookies bonito (RGPD / LSSI-CE: aceptar, rechazar opcionales o configurar)
    window.tcOpenCookieBanner = () => {
      if (document.getElementById("tc-cookie-banner")) return;
      const b = document.createElement("aside");
      b.id = "tc-cookie-banner";
      b.setAttribute("role", "dialog");
      b.setAttribute("aria-label", "Preferencias de cookies y privacidad");
      b.innerHTML = `
        <div style="flex:1;min-width:230px">
          <div style="font:800 13.5px var(--sans);margin-bottom:4px">🍪 Tu privacidad en TecnoCore</div>
          <div style="font-size:12.5px;opacity:0.85;line-height:1.45">
            Usamos almacenamiento local técnico necesario para sesión, tema y progreso de tus juegos (sin anuncios ni rastreadores de terceros).
            <a href="cookies.html" style="color:var(--sky);font-weight:700;text-decoration:underline">Política de Cookies</a> ·
            <a href="privacidad.html" style="color:var(--sky);font-weight:700;text-decoration:underline">Privacidad</a>
          </div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
          <button type="button" class="btn btn-ghost" style="padding:8px 12px;min-height:38px;font-size:12px" onclick="localStorage.setItem('tc_cookie_consent','necessary');document.getElementById('tc-cookie-banner')?.remove()">Solo necesarias</button>
          <button type="button" class="btn btn-primary" style="padding:8px 14px;min-height:38px;font-size:12px" onclick="localStorage.setItem('tc_cookie_consent','all');document.getElementById('tc-cookie-banner')?.remove()">Aceptar todas ✓</button>
        </div>
      `;
      document.body.appendChild(b);
    };
    if (!localStorage.getItem("tc_cookie_consent") && !["admin", "profesor", "aula"].includes(currentPage)) {
      setTimeout(window.tcOpenCookieBanner, 700);
    }
  })();
});