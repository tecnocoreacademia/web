#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generador de PDFs Didácticos VIP para Cursos de TecnoCore Academia.
Produce:
  1. PDF de Apuntes por tema (portada, logo en todas las páginas, teoría extensa y dibujitos SVG).
  2. PDF de Boletín de Actividades (portada, casos prácticos paso a paso y esquemas SVG).
  3. PDF de Solucionario aparte (portada propia, soluciones comentadas ejercicio a ejercicio).
"""

import html
import json
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


def esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _sanitizar_svg(svg_raw: str, titulo_fallback: str = "Esquema visual") -> str:
    """Garantiza un SVG seguro y bien cerrado; si la IA devuelve SVG inválido, crea un diagrama limpio."""
    txt = str(svg_raw or "").strip()
    if "<svg" in txt and "</svg>" in txt:
        txt = re.sub(r"<script[\s\S]*?</script>", "", txt, flags=re.IGNORECASE)
        start = txt.find("<svg")
        end = txt.rfind("</svg>") + 6
        candidate = txt[start:end]
        if len(candidate) > 60:
            return candidate

    t = esc(titulo_fallback[:48])
    return f"""<svg viewBox="0 0 680 180" width="100%" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{t}">
      <rect x="4" y="4" width="672" height="172" rx="14" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>
      <rect x="28" y="44" width="170" height="92" rx="12" fill="#e0f2fe" stroke="#0284c7" stroke-width="2"/>
      <text x="113" y="84" text-anchor="middle" font-family="Poppins,sans-serif" font-size="13" font-weight="700" fill="#0369a1">1. Concepto Clave</text>
      <text x="113" y="106" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#334155">Base teórica</text>
      <line x1="198" y1="90" x2="250" y2="90" stroke="#06b6d4" stroke-width="3" marker-end="url(#arr)"/>
      <rect x="255" y="44" width="170" height="92" rx="12" fill="#dcfce7" stroke="#059669" stroke-width="2"/>
      <text x="340" y="84" text-anchor="middle" font-family="Poppins,sans-serif" font-size="13" font-weight="700" fill="#047857">2. Práctica Real</text>
      <text x="340" y="106" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#334155">Comando / Lab</text>
      <line x1="425" y1="90" x2="477" y2="90" stroke="#10b981" stroke-width="3"/>
      <rect x="482" y="44" width="170" height="92" rx="12" fill="#fef9c3" stroke="#ca8a04" stroke-width="2"/>
      <text x="567" y="84" text-anchor="middle" font-family="Poppins,sans-serif" font-size="13" font-weight="700" fill="#a16207">3. Dominio SMR/ASIR</text>
      <text x="567" y="106" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#334155">{t[:24]}</text>
    </svg>"""


def _base_css(accent: str = "#06b6d4", accent_dark: str = "#0284c7") -> str:
    return f"""
    @page {{
      size: A4;
      margin: 22mm 16mm 20mm 16mm;
      @top-center {{ content: element(tcHeader); width: 100%; }}
      @bottom-center {{ content: element(tcFooter); width: 100%; }}
    }}
    @page :first {{
      margin: 0;
      @top-center {{ content: none; }}
      @bottom-center {{ content: none; }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: 'Plus Jakarta Sans', 'DejaVu Sans', Arial, sans-serif;
      color: #0f172a;
      font-size: 10.6pt;
      line-height: 1.62;
      margin: 0;
      padding: 0;
    }}
    .running-header {{
      position: running(tcHeader);
      width: 100%;
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1.5px solid #e2e8f0;
      padding-bottom: 6px;
      font-size: 8.5pt;
      color: #475569;
    }}
    .running-header .brand {{ display: flex; align-items: center; gap: 7px; font-weight: 700; color: #0f172a; }}
    .running-header img {{ width: 20px; height: 20px; border-radius: 50%; border: 1px solid {accent}; object-fit: cover; }}
    .running-footer {{
      position: running(tcFooter);
      width: 100%;
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-top: 1px solid #e2e8f0;
      padding-top: 6px;
      font-size: 8pt;
      color: #64748b;
    }}
    .cover {{
      width: 210mm;
      height: 297mm;
      background: linear-gradient(155deg, #090d16 0%, #0f172a 55%, #131c31 100%);
      color: #f8fafc;
      padding: 26mm 22mm;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      page-break-after: always;
      position: relative;
    }}
    .cover-accent {{
      position: absolute; top: 0; left: 0; right: 0; height: 8px;
      background: linear-gradient(90deg, {accent}, #10b981);
    }}
    .cover-logo-row {{ display: flex; align-items: center; gap: 14px; }}
    .cover-logo-row img {{ width: 68px; height: 68px; border-radius: 18px; border: 2px solid {accent}; background: #fff; object-fit: cover; }}
    .cover-badge {{
      display: inline-block; padding: 6px 14px; border-radius: 99px;
      background: rgba(6,182,212,0.16); border: 1px solid {accent};
      color: {accent}; font-weight: 800; font-size: 9.5pt; letter-spacing: 1px; text-transform: uppercase;
      margin-bottom: 14px;
    }}
    .cover h1 {{ font-family: 'Poppins', 'DejaVu Sans', sans-serif; font-size: 27pt; line-height: 1.18; margin: 0 0 14px; color: #fff; }}
    .cover-sub {{ font-size: 12.5pt; color: #cbd5e1; max-width: 90%; line-height: 1.55; }}
    .cover-box {{
      background: rgba(255,255,255,0.05); border: 1px solid rgba(148,163,184,0.24);
      border-radius: 16px; padding: 16px 20px; margin-top: 22px;
    }}
    .cover-foot {{
      border-top: 1px solid rgba(148,163,184,0.25); padding-top: 14px;
      display: flex; justify-content: space-between; font-size: 9.5pt; color: #94a3b8;
    }}
    h2 {{
      font-family: 'Poppins', 'DejaVu Sans', sans-serif;
      color: #0f172a; font-size: 14.5pt; margin: 18px 0 8px;
      padding-left: 10px; border-left: 4px solid {accent};
      page-break-after: avoid;
    }}
    h3 {{ font-size: 11.5pt; color: {accent_dark}; margin: 12px 0 6px; page-break-after: avoid; }}
    p {{ margin: 0 0 9px; text-align: justify; }}
    .card {{
      background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 12px;
      padding: 12px 14px; margin: 10px 0 14px; break-inside: avoid;
    }}
    .tip {{
      background: #ecfeff; border: 1px solid #67e8f9; border-left: 4px solid #06b6d4;
      border-radius: 10px; padding: 11px 14px; margin: 10px 0; break-inside: avoid;
    }}
    .warn {{
      background: #fef2f2; border: 1px solid #fecaca; border-left: 4px solid #ef4444;
      border-radius: 10px; padding: 11px 14px; margin: 10px 0; break-inside: avoid;
    }}
    .sol-box {{
      background: #ecfdf5; border: 1px solid #6ee7b7; border-left: 4px solid #10b981;
      border-radius: 10px; padding: 12px 14px; margin: 10px 0; break-inside: avoid;
    }}
    pre {{
      background: #0f172a; color: #e2e8f0; border-radius: 10px; padding: 11px 13px;
      font-family: 'JetBrains Mono', 'DejaVu Sans Mono', monospace; font-size: 8.8pt;
      white-space: pre-wrap; word-break: break-word; margin: 8px 0 12px; break-inside: avoid;
    }}
    .svg-wrap {{
      background: #ffffff; border: 1.5px solid #cbd5e1; border-radius: 14px;
      padding: 12px; margin: 12px 0 16px; text-align: center; break-inside: avoid;
    }}
    .svg-cap {{ font-size: 8.8pt; color: #475569; margin-top: 6px; font-weight: 600; }}
    table {{ width: 100%; border-collapse: collapse; margin: 10px 0 14px; font-size: 9.5pt; break-inside: avoid; }}
    th {{ background: #0f172a; color: #fff; padding: 8px 10px; text-align: left; }}
    td {{ padding: 7px 10px; border-bottom: 1px solid #e2e8f0; }}
    ul, ol {{ margin: 6px 0 10px 18px; padding: 0; }}
    li {{ margin-bottom: 5px; }}
    """


def _compilar_html_a_pdf(html_str: str, destino_pdf: Path) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.set_content(html_str, wait_until="load")
        page.pdf(path=str(destino_pdf), format="A4", print_background=True)
        browser.close()


def generar_pdf_tema(
    llm_json_fn: Callable[[str, float], Dict[str, Any]],
    curso_titulo: str,
    bloque_titulo: str,
    tema: Dict[str, Any],
    uri_logo: str,
    destino_pdf: Path,
) -> str:
    """Genera un PDF extenso y didáctico con portada, logo en todas las páginas y dibujitos SVG."""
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

    sec_html = ""
    for i, s in enumerate(secciones, 1):
        parrafos = "".join(f"<p>{esc(p.strip())}</p>" for p in str(s.get("explicacion_extensa") or "").split("\n") if p.strip())
        pts = "".join(f"<li>{esc(x)}</li>" for x in (s.get("puntos_clave") or []))
        cod = f"<pre>{esc(s.get('codigo_ejemplo'))}</pre>" if s.get("codigo_ejemplo") else ""
        svg = ""
        if s.get("dibujo_svg") or i <= 2:
            svg_code = _sanitizar_svg(s.get("dibujo_svg") or "", s.get("titulo") or tit)
            svg = f'<div class="svg-wrap">{svg_code}<div class="svg-cap">Figura {i}: {esc(s.get("pie_dibujo") or s.get("titulo"))}</div></div>'
        sec_html += f"""
        <h2>{esc(s.get("titulo") or f"Sección {i}")}</h2>
        {parrafos}
        {f'<div class="card"><strong>Puntos clave:</strong><ul>{pts}</ul></div>' if pts else ""}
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
      <div class="running-header">
        <div class="brand">{logo_img}<span>TecnoCore Academia · {esc(curso_titulo)}</span></div>
        <span>{esc(bloque_titulo)}</span>
      </div>
      <div class="running-footer">
        <span>© TecnoCore Academia · Carlos José Prieto Delgado · tecnocoreacademia.github.io/web</span>
        <span>Apuntes Oficiales · {esc(tit[:40])}</span>
      </div>

      <section class="cover">
        <div class="cover-accent"></div>
        <div class="cover-logo-row">
          {logo_img}
          <div>
            <div style="font-weight:800;font-size:13pt;letter-spacing:.5px">TECNOCORE ACADEMIA</div>
            <div style="font-size:9.5pt;color:#94a3b8">Campus Virtual · Informática SMR, ASIR & Desarrollo</div>
          </div>
        </div>
        <div>
          <div class="cover-badge">📖 APUNTES DEL TEMA · {esc(bloque_titulo)}</div>
          <h1>{esc(tit)}</h1>
          <div class="cover-sub">{esc(data.get("subtitulo") or tema.get("resumen") or "Guía didáctica completa paso a paso con esquemas visuales y ejemplos reales.")}</div>
          {f'<div class="cover-box"><strong style="color:#06b6d4">🎯 Qué dominarás al terminar este PDF:</strong><ul>{obj_html}</ul></div>' if obj_html else ""}
        </div>
        <div class="cover-foot">
          <span>Curso: <strong style="color:#fff">{esc(curso_titulo)}</strong></span>
          <span>Autor: <strong style="color:#fff">Profe Carlos</strong></span>
        </div>
      </section>

      <div class="tip">
        <strong>💡 Antes de empezar (Analogía visual):</strong>
        <p style="margin-top:6px">{esc(data.get("analogia_cotidiana") or "Imagina este concepto como un sistema organizado donde cada pieza cumple un papel exacto.")}</p>
      </div>

      {sec_html}
      {tabla_html}
      {f'<div class="warn"><strong>⚠️ Errores típicos en prácticas y exámenes:</strong><ul>{err_html}</ul></div>' if err_html else ""}
      <div class="card"><strong>📌 Resumen Chuleta Final:</strong><p style="margin-top:6px">{esc(data.get("resumen_chuleta") or "")}</p></div>
    </body></html>"""

    _compilar_html_a_pdf(full_html, destino_pdf)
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
    """Genera el Boletín de Actividades PDF y, en un PDF aparte, el Solucionario completo."""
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
    svg_escenario = _sanitizar_svg(data.get("esquema_svg") or "", practica_titulo)

    # 1. PDF BOLETÍN DE ACTIVIDADES
    ej_html = ""
    for ej in ejercicios:
        ej_html += f"""
        <div class="card">
          <h3>Ejercicio {esc(ej.get('numero'))}: {esc(ej.get('titulo'))} <span style="font-size:8.5pt;color:#0284c7">({esc(ej.get('dificultad') or 'Práctico')})</span></h3>
          <p>{esc(ej.get('enunciado_detallado'))}</p>
          <div class="tip"><strong>💡 Pista:</strong> {esc(ej.get('pista_alumno'))}</div>
          <div style="font-size:9pt;color:#475569"><strong>📏 Evaluación:</strong> {esc(ej.get('criterio_evaluacion'))}</div>
        </div>
        """
    chk_html = "".join(f"<li>{esc(c)}</li>" for c in (data.get("checklist_entrega") or []))

    boletin_html = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>{_base_css('#eab308', '#b45309')}</style></head><body>
      <div class="running-header"><div class="brand">{logo_img}<span>TecnoCore Academia · Boletín de Actividades</span></div><span>{esc(bloque_titulo)}</span></div>
      <div class="running-footer"><span>© TecnoCore Academia · Práctica Oficial</span><span>{esc(curso_titulo)}</span></div>
      <section class="cover">
        <div class="cover-accent"></div>
        <div class="cover-logo-row">{logo_img}<div><div style="font-weight:800;font-size:13pt">TECNOCORE ACADEMIA</div><div style="font-size:9.5pt;color:#94a3b8">Laboratorio y Prácticas Guiadas</div></div></div>
        <div>
          <div class="cover-badge" style="color:#fde047;border-color:#eab308">🛠️ BOLETÍN DE ACTIVIDADES · {esc(bloque_titulo)}</div>
          <h1>{esc(practica_titulo)}</h1>
          <div class="cover-sub">Cuaderno de ejercicios paso a paso para practicar en entorno real y afianzar el bloque.</div>
        </div>
        <div class="cover-foot"><span>Curso: <strong style="color:#fff">{esc(curso_titulo)}</strong></span><span>Incluye 5 ejercicios progresivos</span></div>
      </section>
      <h2>Escenario Práctico</h2>
      <p>{esc(data.get("escenario_real") or "")}</p>
      <div class="svg-wrap">{svg_escenario}<div class="svg-cap">Esquema visual del entorno de prácticas</div></div>
      <h2>Actividades a Resolver</h2>
      {ej_html}
      {f'<div class="card"><strong>✅ Checklist antes de entregar en el Campus:</strong><ul>{chk_html}</ul></div>' if chk_html else ""}
    </body></html>"""
    _compilar_html_a_pdf(boletin_html, destino_boletin)

    # 2. PDF SOLUCIONARIO APARTE
    sol_html = ""
    for ej in ejercicios:
        sol_html += f"""
        <div class="sol-box">
          <h3>Solución Ejercicio {esc(ej.get('numero'))}: {esc(ej.get('titulo'))}</h3>
          <pre>{esc(ej.get('solucion_comandos'))}</pre>
          <p><strong>Explicación del profesor:</strong> {esc(ej.get('solucion_explicada'))}</p>
        </div>
        """

    solucionario_html = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>{_base_css('#10b981', '#047857')}</style></head><body>
      <div class="running-header"><div class="brand">{logo_img}<span>TecnoCore Academia · SOLUCIONARIO OFICIAL</span></div><span>{esc(bloque_titulo)}</span></div>
      <div class="running-footer"><span>© TecnoCore Academia · Uso docente / autocorrección</span><span>{esc(curso_titulo)}</span></div>
      <section class="cover">
        <div class="cover-accent"></div>
        <div class="cover-logo-row">{logo_img}<div><div style="font-weight:800;font-size:13pt">TECNOCORE ACADEMIA</div><div style="font-size:9.5pt;color:#94a3b8">Documento Confidencial de Corrección</div></div></div>
        <div>
          <div class="cover-badge" style="color:#6ee7b7;border-color:#10b981">✅ SOLUCIONARIO OFICIAL APARTE</div>
          <h1>Soluciones: {esc(practica_titulo)}</h1>
          <div class="cover-sub">Resolución detallada comando a comando y explicación técnica de cada actividad del boletín.</div>
        </div>
        <div class="cover-foot"><span>Curso: <strong style="color:#fff">{esc(curso_titulo)}</strong></span><span>Autor: <strong style="color:#fff">Profe Carlos</strong></span></div>
      </section>
      <h2>Soluciones Comentadas Paso a Paso</h2>
      {sol_html}
    </body></html>"""
    _compilar_html_a_pdf(solucionario_html, destino_solucionario)

    return str(data.get("escenario_real") or "")


def subir_pdf_storage(sb: Any, local_path: Path, bucket_preferido: str, remote_rel_path: str) -> str:
    """Sube un PDF al bucket indicado; si no existe, usa 'entregas' como fallback."""
    data = local_path.read_bytes()
    for bucket in (bucket_preferido, "entregas"):
        try:
            sb.storage.from_(bucket).upload(remote_rel_path, data, {"content-type": "application/pdf", "upsert": "true"})
            return sb.storage.from_(bucket).get_public_url(remote_rel_path)
        except Exception:
            continue
    return ""
