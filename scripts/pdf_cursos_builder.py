#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generador de PDFs Didácticos VIP para Cursos de TecnoCore Academia.
Produce:
  1. PDF de Apuntes por tema (portada editorial, índice, logo en todas las páginas, paginación X/Y y dibujitos SVG).
  2. PDF de Boletín de Actividades (portada, índice de retos, esquemas SVG y logo en todas las páginas).
  3. PDF de Solucionario Oficial aparte (portada propia, soluciones comentadas paso a paso y logo en todas las páginas).
"""

import html
import re
from pathlib import Path
from typing import Any, Callable, Dict, List


def esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _sanitizar_svg(svg_raw: str, titulo_fallback: str = "Esquema visual", variante: int = 1) -> str:
    """Garantiza un SVG nítido con marcadores de flecha; si el SVG de la IA no sirve, genera uno didáctico distinto."""
    txt = str(svg_raw or "").strip()
    if "<svg" in txt and "</svg>" in txt:
        txt = re.sub(r"<script[\s\S]*?</script>", "", txt, flags=re.IGNORECASE)
        start = txt.find("<svg")
        end = txt.rfind("</svg>") + 6
        candidate = txt[start:end]
        if len(candidate) > 90 and ("<rect" in candidate or "<circle" in candidate or "<path" in candidate):
            return candidate

    t = esc(titulo_fallback[:44])
    if variante % 2 == 1:
        return f"""<svg viewBox="0 0 680 190" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{t}">
          <defs>
            <marker id="tcArr{variante}" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto">
              <path d="M0,0 L0,6 L9,3 z" fill="#0284c7"/>
            </marker>
          </defs>
          <rect x="4" y="4" width="672" height="182" rx="16" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>
          <rect x="26" y="42" width="174" height="104" rx="12" fill="#e0f2fe" stroke="#0284c7" stroke-width="2"/>
          <text x="113" y="76" text-anchor="middle" font-family="Poppins,sans-serif" font-size="12" font-weight="700" fill="#0369a1">1. ENTRADA / BASE</text>
          <text x="113" y="98" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#334155">Concepto inicial</text>
          <text x="113" y="116" text-anchor="middle" font-family="monospace" font-size="10" fill="#0284c7">Estado inicial</text>
          <line x1="200" y1="94" x2="246" y2="94" stroke="#0284c7" stroke-width="2.5" marker-end="url(#tcArr{variante})"/>
          <rect x="253" y="42" width="174" height="104" rx="12" fill="#dcfce7" stroke="#059669" stroke-width="2"/>
          <text x="340" y="76" text-anchor="middle" font-family="Poppins,sans-serif" font-size="12" font-weight="700" fill="#047857">2. PROCESO / LAB</text>
          <text x="340" y="98" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#334155">Ejecución práctica</text>
          <text x="340" y="116" text-anchor="middle" font-family="monospace" font-size="10" fill="#059669">Comando / Regla</text>
          <line x1="427" y1="94" x2="473" y2="94" stroke="#059669" stroke-width="2.5" marker-end="url(#tcArr{variante})"/>
          <rect x="480" y="42" width="174" height="104" rx="12" fill="#fef3c7" stroke="#d97706" stroke-width="2"/>
          <text x="567" y="76" text-anchor="middle" font-family="Poppins,sans-serif" font-size="12" font-weight="700" fill="#b45309">3. RESULTADO</text>
          <text x="567" y="98" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#334155">{t[:22]}</text>
          <text x="567" y="116" text-anchor="middle" font-family="monospace" font-size="10" fill="#b45309">Verificado ✓</text>
        </svg>"""
    return f"""<svg viewBox="0 0 680 190" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{t}">
      <rect x="4" y="4" width="672" height="182" rx="16" fill="#0f172a" stroke="#334155" stroke-width="1.5"/>
      <circle cx="130" cy="95" r="52" fill="#1e293b" stroke="#06b6d4" stroke-width="2.5"/>
      <text x="130" y="90" text-anchor="middle" font-family="Poppins,sans-serif" font-size="12" font-weight="700" fill="#38bdf8">TEORÍA</text>
      <text x="130" y="109" text-anchor="middle" font-family="sans-serif" font-size="10" fill="#cbd5e1">Por qué funciona</text>
      <path d="M188 95 H278" stroke="#06b6d4" stroke-width="2.5" stroke-dasharray="6 4"/>
      <rect x="282" y="44" width="180" height="102" rx="14" fill="#1e293b" stroke="#10b981" stroke-width="2.5"/>
      <text x="372" y="84" text-anchor="middle" font-family="Poppins,sans-serif" font-size="12" font-weight="700" fill="#34d399">TERMINAL / PRÁCTICA</text>
      <text x="372" y="105" text-anchor="middle" font-family="monospace" font-size="10.5" fill="#e2e8f0">{t[:24]}</text>
      <path d="M466 95 H534" stroke="#10b981" stroke-width="2.5" stroke-dasharray="6 4"/>
      <circle cx="585" cy="95" r="46" fill="#1e293b" stroke="#eab308" stroke-width="2.5"/>
      <text x="585" y="91" text-anchor="middle" font-family="Poppins,sans-serif" font-size="12" font-weight="700" fill="#fde047">EXAMEN</text>
      <text x="585" y="109" text-anchor="middle" font-family="sans-serif" font-size="10" fill="#cbd5e1">10/10 FP</text>
    </svg>"""


def _base_css(accent: str = "#06b6d4", accent_dark: str = "#0284c7") -> str:
    return f"""
    @page {{
      size: A4;
      margin: 22mm 16mm 20mm 16mm;
    }}
    @page :first {{
      margin: 0;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: 'Plus Jakarta Sans', 'DejaVu Sans', Arial, sans-serif;
      color: #0f172a;
      font-size: 10.5pt;
      line-height: 1.65;
      margin: 0;
      padding: 0;
    }}
    .cover {{
      width: 210mm;
      height: 297mm;
      background: linear-gradient(155deg, #070b14 0%, #0f172a 52%, #131f38 100%);
      color: #f8fafc;
      padding: 24mm 20mm;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      page-break-after: always;
      position: relative;
      overflow: hidden;
    }}
    .cover-orb {{
      position: absolute; right: -55mm; top: -45mm; width: 145mm; height: 145mm;
      border-radius: 50%; background: radial-gradient(circle, rgba(6,182,212,0.22), transparent 68%);
      pointer-events: none;
    }}
    .cover-accent {{
      position: absolute; top: 0; left: 0; right: 0; height: 7px;
      background: linear-gradient(90deg, {accent}, #10b981, #eab308);
    }}
    .cover-logo-row {{ display: flex; align-items: center; gap: 14px; position: relative; z-index: 2; }}
    .cover-logo-row img {{ width: 70px; height: 70px; border-radius: 18px; border: 2px solid {accent}; background: #fff; object-fit: cover; box-shadow: 0 10px 26px rgba(0,0,0,0.45); }}
    .cover-badge {{
      display: inline-block; padding: 6px 14px; border-radius: 99px;
      background: rgba(6,182,212,0.16); border: 1px solid {accent};
      color: {accent}; font-weight: 800; font-size: 9pt; letter-spacing: 1px; text-transform: uppercase;
      margin-bottom: 14px;
    }}
    .cover h1 {{ font-family: 'Poppins', 'DejaVu Sans', sans-serif; font-size: 27pt; line-height: 1.16; margin: 0 0 14px; color: #fff; }}
    .cover-sub {{ font-size: 12pt; color: #cbd5e1; max-width: 92%; line-height: 1.55; }}
    .cover-box {{
      background: rgba(255,255,255,0.06); border: 1px solid rgba(148,163,184,0.26);
      border-radius: 16px; padding: 15px 18px; margin-top: 20px;
    }}
    .cover-meta-grid {{
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-top: 16px;
    }}
    .cover-meta-item {{
      background: rgba(15,23,42,0.7); border: 1px solid rgba(148,163,184,0.2);
      border-radius: 12px; padding: 10px 12px; font-size: 8.8pt;
    }}
    .cover-foot {{
      border-top: 1px solid rgba(148,163,184,0.25); padding-top: 14px;
      display: flex; justify-content: space-between; font-size: 9.2pt; color: #94a3b8;
    }}
    .toc-page {{ page-break-after: always; }}
    .toc-box {{
      background: #f8fafc; border: 1.5px solid #cbd5e1; border-radius: 16px;
      padding: 18px 20px; margin: 14px 0 18px;
    }}
    .toc-item {{
      display: flex; justify-content: space-between; align-items: center;
      padding: 9px 0; border-bottom: 1px dashed #cbd5e1; font-size: 10.5pt;
    }}
    .toc-item:last-child {{ border-bottom: 0; }}
    .toc-num {{
      display: inline-block; min-width: 26px; height: 22px; line-height: 22px; text-align: center;
      border-radius: 6px; background: {accent}; color: #fff; font-weight: 800; font-size: 9pt; margin-right: 10px;
    }}
    h2 {{
      font-family: 'Poppins', 'DejaVu Sans', sans-serif;
      color: #0f172a; font-size: 14.5pt; margin: 18px 0 10px;
      padding: 6px 12px; border-left: 5px solid {accent}; background: #f1f5f9; border-radius: 0 10px 10px 0;
      page-break-after: avoid;
    }}
    h3 {{ font-size: 11.5pt; color: {accent_dark}; margin: 12px 0 6px; page-break-after: avoid; }}
    p {{ margin: 0 0 9px; text-align: justify; }}
    .card {{
      background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 14px;
      padding: 13px 16px; margin: 10px 0 14px; break-inside: avoid;
    }}
    .tip {{
      background: #ecfeff; border: 1px solid #67e8f9; border-left: 5px solid #06b6d4;
      border-radius: 12px; padding: 12px 15px; margin: 12px 0; break-inside: avoid;
    }}
    .warn {{
      background: #fef2f2; border: 1px solid #fecaca; border-left: 5px solid #ef4444;
      border-radius: 12px; padding: 12px 15px; margin: 12px 0; break-inside: avoid;
    }}
    .sol-box {{
      background: #ecfdf5; border: 1px solid #6ee7b7; border-left: 5px solid #10b981;
      border-radius: 12px; padding: 12px 15px; margin: 10px 0; break-inside: avoid;
    }}
    .term-wrap {{
      border-radius: 12px; overflow: hidden; margin: 10px 0 14px; break-inside: avoid;
      border: 1px solid #1e293b; box-shadow: 0 6px 16px rgba(15,23,42,0.12);
    }}
    .term-bar {{
      background: #1e293b; padding: 6px 12px; display: flex; align-items: center; gap: 6px;
      font-family: 'JetBrains Mono', monospace; font-size: 8pt; color: #94a3b8;
    }}
    .dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; }}
    pre {{
      background: #0f172a; color: #e2e8f0; padding: 11px 13px; margin: 0;
      font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; font-size: 8.8pt;
      white-space: pre-wrap; word-break: break-word;
    }}
    .svg-wrap {{
      background: #ffffff; border: 1.5px solid #cbd5e1; border-radius: 14px;
      padding: 12px; margin: 12px 0 16px; text-align: center; break-inside: avoid;
      box-shadow: 0 4px 12px rgba(15,23,42,0.05);
    }}
    .svg-cap {{ font-size: 8.8pt; color: #475569; margin-top: 6px; font-weight: 700; }}
    table {{ width: 100%; border-collapse: collapse; margin: 10px 0 14px; font-size: 9.4pt; break-inside: avoid; }}
    th {{ background: #0f172a; color: #fff; padding: 8px 10px; text-align: left; }}
    td {{ padding: 7px 10px; border-bottom: 1px solid #e2e8f0; }}
    tr:nth-child(even) td {{ background: #f8fafc; }}
    ul, ol {{ margin: 6px 0 10px 18px; padding: 0; }}
    li {{ margin-bottom: 5px; }}
    """


def _compilar_html_a_pdf(
    html_str: str,
    destino_pdf: Path,
    uri_logo: str,
    header_titulo: str,
    footer_titulo: str,
) -> None:
    """Compila HTML a PDF con Playwright usando header_template y footer_template reales (logo + Página X de Y)."""
    from playwright.sync_api import sync_playwright

    logo_hdr = (
        f'<img src="{uri_logo}" style="width:18px;height:18px;border-radius:50%;border:1px solid #06b6d4;vertical-align:middle;margin-right:6px;">'
        if uri_logo
        else ""
    )
    header_tpl = f"""
    <div style="width:100%;font-family:Arial,sans-serif;font-size:8px;color:#475569;padding:0 14mm;display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #cbd5e1;padding-bottom:4px;">
      <div style="display:flex;align-items:center;font-weight:700;color:#0f172a;">{logo_hdr}TecnoCore Academia · {esc(header_titulo[:58])}</div>
      <div style="color:#0284c7;font-weight:700;">Campus Virtual FP</div>
    </div>"""
    footer_tpl = f"""
    <div style="width:100%;font-family:Arial,sans-serif;font-size:8px;color:#64748b;padding:0 14mm;display:flex;justify-content:space-between;align-items:center;border-top:1px solid #cbd5e1;padding-top:4px;">
      <div>© TecnoCore Academia · {esc(footer_titulo[:55])}</div>
      <div style="font-weight:700;color:#0f172a;">Página <span class="pageNumber"></span> de <span class="totalPages"></span></div>
    </div>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.set_content(html_str, wait_until="load")
        page.pdf(
            path=str(destino_pdf),
            format="A4",
            print_background=True,
            display_header_footer=True,
            header_template=header_tpl,
            footer_template=footer_tpl,
            margin={"top": "22mm", "bottom": "20mm", "left": "16mm", "right": "16mm"},
        )
        browser.close()


def _bloque_codigo(codigo: str, titulo: str = "terminal@tecnocore:~") -> str:
    if not codigo:
        return ""
    return f"""<div class="term-wrap">
      <div class="term-bar">
        <span class="dot" style="background:#ef4444"></span>
        <span class="dot" style="background:#eab308"></span>
        <span class="dot" style="background:#22c55e"></span>
        <span style="margin-left:6px">{esc(titulo)}</span>
      </div>
      <pre>{esc(codigo)}</pre>
    </div>"""


def generar_pdf_tema(
    llm_json_fn: Callable[[str, float], Dict[str, Any]],
    curso_titulo: str,
    bloque_titulo: str,
    tema: Dict[str, Any],
    uri_logo: str,
    destino_pdf: Path,
) -> str:
    """Genera un PDF editorial VIP: portada, página de índice, logo en todas las páginas, paginación y SVGs."""
    tit = tema.get("titulo") or "Tema del curso"
    prompt = f"""
Eres un profesor experto de TecnoCore Academia (Carlos José Prieto Delgado).
Redacta el MANUAL COMPLETO Y EXTENSO EN ESPAÑOL para el PDF de apuntes del tema "{tit}" dentro del bloque "{bloque_titulo}" del curso "{curso_titulo}".
Tiene que ser MUY didáctico, largo, claro para principiantes, con ejemplos paso a paso y dibujitos SVG ilustrativos.

Devuelve JSON estricto con esta estructura:
{{
  "subtitulo": "Subtítulo atractivo de 1 línea",
  "objetivos": ["Objetivo 1", "Objetivo 2", "Objetivo 3", "Objetivo 4"],
  "analogia_cotidiana": "Explicación cercana con una metáfora de la vida real (mínimo 2 párrafos)",
  "secciones": [
    {{
      "titulo": "1. Fundamentos explicados desde cero",
      "explicacion_extensa": "Explicación muy detallada de 3-4 párrafos claros y didácticos.",
      "puntos_clave": ["Punto 1 detallado", "Punto 2 detallado", "Punto 3 detallado"],
      "codigo_ejemplo": "# Comandos o código real comentado paso a paso\\necho 'ejemplo'",
      "dibujo_svg": "<svg viewBox='0 0 680 190' width='100%' xmlns='http://www.w3.org/2000/svg'>...diagrama vectorial claro con rect, circle, line, text...</svg>",
      "pie_dibujo": "Qué muestra este esquema"
    }},
    {{
      "titulo": "2. Cómo funciona por dentro paso a paso",
      "explicacion_extensa": "Explicación profunda de 3-4 párrafos.",
      "puntos_clave": ["Detalle A", "Detalle B"],
      "codigo_ejemplo": "# Caso práctico real en consola",
      "dibujo_svg": "<svg viewBox='0 0 680 190' width='100%' xmlns='http://www.w3.org/2000/svg'>...otro dibujo SVG distinto...</svg>",
      "pie_dibujo": "Flujo paso a paso"
    }},
    {{
      "titulo": "3. Casos reales de examen SMR / ASIR y laboratorio",
      "explicacion_extensa": "3 párrafos con escenario real resuelto.",
      "puntos_clave": ["Consejo práctico 1", "Consejo práctico 2"],
      "codigo_ejemplo": "# Comandos de verificación y diagnóstico"
    }}
  ],
  "tabla_resumen": [
    {{"elemento": "Comando o concepto", "para_que_sirve": "Descripción clara", "ejemplo": "uso real"}}
  ],
  "errores_tipicos": ["Error 1 y cómo evitarlo", "Error 2 y cómo solucionarlo", "Error 3"],
  "resumen_chuleta": "Resumen final en 6-8 líneas para repasar antes del examen."
}}
"""
    data = llm_json_fn(prompt, 0.55) or {}
    logo_img = f'<img src="{uri_logo}" alt="TecnoCore">' if uri_logo else ""
    secciones = data.get("secciones") or []
    tabla = data.get("tabla_resumen") or []

    toc_items: List[str] = ["Introducción y Analogía Visual"]
    for i, s in enumerate(secciones, 1):
        toc_items.append(str(s.get("titulo") or f"Sección {i}"))
    if tabla:
        toc_items.append("Tabla Chuleta de Referencia Rápida")
    toc_items.append("Errores Típicos en Exámenes y Resumen Final")
    toc_html = "".join(
        f'<div class="toc-item"><div><span class="toc-num">{idx:02d}</span><strong>{esc(item)}</strong></div><span style="color:#64748b;font-size:9pt">Apartado {idx}</span></div>'
        for idx, item in enumerate(toc_items, 1)
    )

    sec_html = ""
    for i, s in enumerate(secciones, 1):
        parrafos = "".join(f"<p>{esc(p.strip())}</p>" for p in str(s.get("explicacion_extensa") or "").split("\n") if p.strip())
        pts = "".join(f"<li>{esc(x)}</li>" for x in (s.get("puntos_clave") or []))
        cod = _bloque_codigo(str(s.get("codigo_ejemplo") or ""))
        svg_code = _sanitizar_svg(s.get("dibujo_svg") or "", s.get("titulo") or tit, variante=i)
        svg = f'<div class="svg-wrap">{svg_code}<div class="svg-cap">Figura {i}: {esc(s.get("pie_dibujo") or s.get("titulo"))}</div></div>'
        sec_html += f"""
        <h2>{esc(s.get("titulo") or f"Sección {i}")}</h2>
        {parrafos}
        {f'<div class="card"><strong>📌 Puntos clave de este apartado:</strong><ul>{pts}</ul></div>' if pts else ""}
        {svg}
        {cod}
        """

    tabla_html = ""
    if tabla:
        rows = "".join(
            f"<tr><td><strong>{esc(r.get('elemento'))}</strong></td><td>{esc(r.get('para_que_sirve'))}</td><td><code>{esc(r.get('ejemplo'))}</code></td></tr>"
            for r in tabla
        )
        tabla_html = f"<h2>Tabla Chuleta de Referencia Rápida</h2><table><thead><tr><th>Elemento</th><th>Para qué sirve</th><th>Ejemplo</th></tr></thead><tbody>{rows}</tbody></table>"

    err_html = "".join(f"<li>{esc(e)}</li>" for e in (data.get("errores_tipicos") or []))
    obj_html = "".join(f"<li>{esc(o)}</li>" for o in (data.get("objetivos") or []))

    full_html = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>{_base_css()}</style></head><body>
      <section class="cover">
        <div class="cover-orb"></div>
        <div class="cover-accent"></div>
        <div class="cover-logo-row">
          {logo_img}
          <div>
            <div style="font-weight:800;font-size:13.5pt;letter-spacing:.6px">TECNOCORE ACADEMIA</div>
            <div style="font-size:9.5pt;color:#94a3b8">Campus Virtual · Informática SMR, ASIR & Desarrollo</div>
          </div>
        </div>
        <div style="position:relative;z-index:2">
          <div class="cover-badge">📖 APUNTES OFICIALES · {esc(bloque_titulo)}</div>
          <h1>{esc(tit)}</h1>
          <div class="cover-sub">{esc(data.get("subtitulo") or tema.get("resumen") or "Manual didáctico completo paso a paso con diagramas visuales y ejemplos reales.")}</div>
          {f'<div class="cover-box"><strong style="color:#06b6d4">🎯 Qué dominarás al terminar este tema:</strong><ul>{obj_html}</ul></div>' if obj_html else ""}
          <div class="cover-meta-grid">
            <div class="cover-meta-item"><div style="color:#94a3b8">CURSO</div><strong>{esc(curso_titulo[:28])}</strong></div>
            <div class="cover-meta-item"><div style="color:#94a3b8">NIVEL</div><strong>Paso a paso FP</strong></div>
            <div class="cover-meta-item"><div style="color:#94a3b8">INCLUYE</div><strong>Esquemas SVG + Chuleta</strong></div>
          </div>
        </div>
        <div class="cover-foot">
          <span>Docente: <strong style="color:#fff">Carlos José Prieto Delgado</strong></span>
          <span>tecnocoreacademia.github.io/web</span>
        </div>
      </section>

      <section class="toc-page">
        <h2>📑 Índice de Contenidos del Tema</h2>
        <div class="toc-box">{toc_html}</div>
        <div class="tip">
          <strong>💡 Antes de empezar (Analogía visual):</strong>
          <p style="margin-top:6px">{esc(data.get("analogia_cotidiana") or "Imagina este concepto como un sistema organizado donde cada pieza cumple un papel exacto.")}</p>
        </div>
      </section>

      {sec_html}
      {tabla_html}
      {f'<div class="warn"><strong>⚠️ Errores típicos en prácticas y exámenes:</strong><ul>{err_html}</ul></div>' if err_html else ""}
      <div class="card"><strong>📌 Resumen Chuleta Final:</strong><p style="margin-top:6px">{esc(data.get("resumen_chuleta") or "")}</p></div>
    </body></html>"""

    _compilar_html_a_pdf(full_html, destino_pdf, uri_logo, f"{curso_titulo} · {tit}", "Apuntes Oficiales")
    return str(data.get("resumen_chuleta") or tema.get("resumen") or "")


def generar_pdfs_practica_y_solucionario(
    llm_json_fn: Callable[[str, float], Dict[str, Any]],
    curso_titulo: str,
    bloque_titulo: str,
    practica_titulo: str,
    uri_logo: str,
    destino_boletin: Path,
    destino_solucionario: Path,
) -> str:
    """Genera el Boletín de Actividades PDF y, en un PDF aparte, el Solucionario completo con índice, logo y paginación."""
    prompt = f"""
Eres profesor de TecnoCore Academia. Diseña un BOLETÍN DE ACTIVIDADES PRÁCTICAS EXTENSO y su SOLUCIONARIO APARTE para "{practica_titulo}" del bloque "{bloque_titulo}" (curso "{curso_titulo}").
Devuelve JSON estricto con 5 ejercicios prácticos progresivos:
{{
  "escenario_real": "Contexto realista de empresa o examen FP (2 párrafos).",
  "esquema_svg": "<svg viewBox='0 0 680 180' width='100%' xmlns='http://www.w3.org/2000/svg'>...esquema del escenario práctico...</svg>",
  "ejercicios": [
    {{
      "numero": 1,
      "titulo": "Título del ejercicio",
      "dificultad": "Básico / Medio / Reto",
      "enunciado_detallado": "Enunciado claro y extenso con requisitos exactos.",
      "pista_alumno": "Pista útil sin dar la solución",
      "criterio_evaluacion": "Qué se valora (2 puntos)",
      "solucion_comandos": "# Comandos o código exacto de la solución",
      "solucion_explicada": "Explicación paso a paso de por qué funciona así y qué salida debe obtener el alumno."
    }}
  ],
  "checklist_entrega": ["Paso 1 antes de entregar", "Paso 2", "Paso 3"]
}}
"""
    data = llm_json_fn(prompt, 0.55) or {}
    logo_img = f'<img src="{uri_logo}" alt="TecnoCore">' if uri_logo else ""
    ejercicios = data.get("ejercicios") or []
    svg_escenario = _sanitizar_svg(data.get("esquema_svg") or "", practica_titulo, variante=2)

    toc_ejs = "".join(
        f'<div class="toc-item"><div><span class="toc-num">{esc(ej.get("numero"))}</span><strong>{esc(ej.get("titulo"))}</strong></div><span style="color:#64748b;font-size:9pt">{esc(ej.get("dificultad") or "Práctico")}</span></div>'
        for ej in ejercicios
    )

    ej_html = ""
    for ej in ejercicios:
        ej_html += f"""
        <div class="card">
          <h3>Ejercicio {esc(ej.get('numero'))}: {esc(ej.get('titulo'))} <span style="font-size:8.5pt;color:#0284c7">({esc(ej.get('dificultad') or 'Práctico')})</span></h3>
          <p>{esc(ej.get('enunciado_detallado'))}</p>
          <div class="tip"><strong>💡 Pista del profesor:</strong> {esc(ej.get('pista_alumno'))}</div>
          <div style="font-size:9pt;color:#475569"><strong>📏 Criterio de evaluación:</strong> {esc(ej.get('criterio_evaluacion'))}</div>
        </div>
        """
    chk_html = "".join(f"<li>{esc(c)}</li>" for c in (data.get("checklist_entrega") or []))

    boletin_html = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>{_base_css('#eab308', '#b45309')}</style></head><body>
      <section class="cover">
        <div class="cover-orb"></div>
        <div class="cover-accent"></div>
        <div class="cover-logo-row">{logo_img}<div><div style="font-weight:800;font-size:13.5pt">TECNOCORE ACADEMIA</div><div style="font-size:9.5pt;color:#94a3b8">Laboratorio y Prácticas Guiadas</div></div></div>
        <div>
          <div class="cover-badge" style="color:#fde047;border-color:#eab308">🛠️ BOLETÍN DE ACTIVIDADES · {esc(bloque_titulo)}</div>
          <h1>{esc(practica_titulo)}</h1>
          <div class="cover-sub">Cuaderno de ejercicios paso a paso para practicar en entorno real y afianzar el bloque.</div>
        </div>
        <div class="cover-foot"><span>Curso: <strong style="color:#fff">{esc(curso_titulo)}</strong></span><span>Incluye {len(ejercicios)} ejercicios progresivos</span></div>
      </section>
      <h2>📑 Índice de Actividades</h2>
      <div class="toc-box">{toc_ejs}</div>
      <h2>🏢 Escenario Práctico</h2>
      <p>{esc(data.get("escenario_real") or "")}</p>
      <div class="svg-wrap">{svg_escenario}<div class="svg-cap">Esquema visual del entorno de prácticas</div></div>
      <h2>🛠️ Actividades a Resolver</h2>
      {ej_html}
      {f'<div class="card"><strong>✅ Checklist antes de entregar en el Campus:</strong><ul>{chk_html}</ul></div>' if chk_html else ""}
    </body></html>"""
    _compilar_html_a_pdf(boletin_html, destino_boletin, uri_logo, f"{curso_titulo} · Boletín", "Boletín de Actividades")

    sol_html = ""
    for ej in ejercicios:
        sol_html += f"""
        <div class="sol-box">
          <h3>Solución Ejercicio {esc(ej.get('numero'))}: {esc(ej.get('titulo'))}</h3>
          {_bloque_codigo(str(ej.get('solucion_comandos') or ''), "solucion@tecnocore:~")}
          <p><strong>Explicación paso a paso:</strong> {esc(ej.get('solucion_explicada'))}</p>
        </div>
        """

    solucionario_html = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>{_base_css('#10b981', '#047857')}</style></head><body>
      <section class="cover">
        <div class="cover-orb"></div>
        <div class="cover-accent"></div>
        <div class="cover-logo-row">{logo_img}<div><div style="font-weight:800;font-size:13.5pt">TECNOCORE ACADEMIA</div><div style="font-size:9.5pt;color:#94a3b8">Documento Oficial de Corrección</div></div></div>
        <div>
          <div class="cover-badge" style="color:#6ee7b7;border-color:#10b981">✅ SOLUCIONARIO OFICIAL APARTE</div>
          <h1>Soluciones: {esc(practica_titulo)}</h1>
          <div class="cover-sub">Resolución detallada comando a comando y explicación técnica de cada actividad del boletín.</div>
        </div>
        <div class="cover-foot"><span>Curso: <strong style="color:#fff">{esc(curso_titulo)}</strong></span><span>Autor: <strong style="color:#fff">Profe Carlos</strong></span></div>
      </section>
      <h2>📑 Índice del Solucionario</h2>
      <div class="toc-box">{toc_ejs}</div>
      <h2>✅ Soluciones Comentadas Paso a Paso</h2>
      {sol_html}
    </body></html>"""
    _compilar_html_a_pdf(solucionario_html, destino_solucionario, uri_logo, f"{curso_titulo} · Solucionario", "Solucionario Oficial")

    return str(data.get("escenario_real") or "")


def subir_pdf_storage(sb: Any, local_path: Path, bucket_preferido: str, remote_rel_path: str) -> str:
    """Sube un PDF al bucket indicado (creándolo público si falta); usa 'entregas' como fallback."""
    if not local_path.exists() or local_path.stat().st_size == 0:
        return ""
    data = local_path.read_bytes()
    try:
        sb.storage.create_bucket(bucket_preferido, options={"public": True, "allowed_mime_types": ["application/pdf"]})
    except Exception:
        pass
    for bucket in (bucket_preferido, "entregas"):
        for intento in range(2):
            try:
                sb.storage.from_(bucket).upload(remote_rel_path, data, {"content-type": "application/pdf", "upsert": "true"})
                return sb.storage.from_(bucket).get_public_url(remote_rel_path)
            except Exception as e:
                if intento == 1:
                    print(f"[PDF-STORAGE] Aviso subiendo a '{bucket}/{remote_rel_path}': {e}")
                continue
    return ""
