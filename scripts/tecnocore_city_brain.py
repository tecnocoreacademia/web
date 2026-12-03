#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE CITY · CEREBRO AUTÓNOMO DE 20 AGENTES (scripts/tecnocore_city_brain.py)
  - Genera facturas PDF oficiales para matrículas activas
  - Revisa propuestas con cambios solicitados por Carlos
  - Organiza reuniones estratégicas con propuestas 100% inéditas (nunca repite
    ideas descartadas o ya existentes)
  - Ejecuta automáticamente los proyectos aprobados por Carlos (Admin)
================================================================================
"""

import base64
import html
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set

BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "logo.png"

ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.exists():
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_KEY = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY") or "").strip()

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] [CITY-BRAIN] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("TecnoCoreCity")


def normalizar_clave(texto: str) -> str:
    norm = unicodedata.normalize("NFKD", str(texto or ""))
    sin_acentos = "".join(c for c in norm if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", sin_acentos.lower()).strip()


def slugify(texto: str) -> str:
    norm = unicodedata.normalize("NFKD", str(texto or ""))
    limpio = "".join(c for c in norm if not unicodedata.combining(c))
    return re.sub(r"[^a-zA-Z0-9]+", "-", limpio.lower()).strip("-")[:55] or "curso-tecnocore"


def logo_base64() -> str:
    if LOGO_PATH.exists():
        return "data:image/png;base64," + base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    return ""


def llamar_gemini_json(prompt: str, temperature: float = 0.8) -> Dict[str, Any]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=GEMINI_API_KEY)
    for modelo in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest"):
        try:
            resp = client.models.generate_content(
                model=modelo,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                    response_mime_type="application/json",
                ),
            )
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", (resp.text or "").strip(), flags=re.IGNORECASE)
            return json.loads(txt)
        except Exception as e:
            log.warning(f"⚠️ Fallo con {modelo}: {e}")
    raise RuntimeError("No se pudo obtener respuesta de Gemini.")


def html_a_pdf(html_str: str, destino_pdf: Path) -> None:
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="tc_city_pdf_") as tmp:
        f_html = Path(tmp) / "doc.html"
        f_html.write_text(html_str, encoding="utf-8")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page()
            page.goto(f_html.as_uri(), wait_until="load", timeout=45000)
            page.pdf(path=str(destino_pdf), format="A4", print_background=True)
            browser.close()


# ==============================================================================
# 1. AGENTE 17 (CARMEN): FACTURACIÓN AUTOMÁTICA EN PDF
# ==============================================================================

def procesar_facturas_pendientes(sb: Any, logo_uri: str) -> None:
    log.info("🧾 Agente 17 (Carmen) revisando matrículas activas sin factura...")
    res_mat = (
        sb.table("matriculas")
        .select("id, usuario_id, curso_id, importe_pagado, estado_matricula, usuarios(nombre_completo, email), cursos(titulo)")
        .eq("estado_matricula", "activa")
        .gt("importe_pagado", 0)
        .execute()
    )
    matriculas = res_mat.data or []
    if not matriculas:
        return

    res_fact = sb.table("ia_facturas").select("matricula_id").execute()
    ya_facturadas = {r["matricula_id"] for r in (res_fact.data or []) if r.get("matricula_id")}

    anio = datetime.now().year
    correlativo = len(ya_facturadas) + 1

    for m in matriculas:
        if m["id"] in ya_facturadas:
            continue

        num_factura = f"TC-{anio}-{correlativo:04d}"
        correlativo += 1

        usuario = m.get("usuarios") or {}
        curso = m.get("cursos") or {}
        cliente_nombre = usuario.get("nombre_completo") or "Alumno TecnoCore"
        cliente_email = usuario.get("email") or "alumno@tecnocore.es"
        concepto = f"Matrícula curso: {curso.get('titulo', 'Formación TecnoCore Academia')}"
        total = float(m.get("importe_pagado") or 0)
        base_imp = round(total / 1.21, 2)
        iva_eur = round(total - base_imp, 2)

        html_factura = f"""<!DOCTYPE html>
        <html lang="es"><head><meta charset="UTF-8"><style>
        body {{ font-family: Arial, sans-serif; background:#FBF9F5; color:#141824; padding:36px; }}
        .box {{ background:#fff; border:2px solid #E6DFD3; border-radius:18px; padding:28px; }}
        .top {{ display:flex; justify-content:space-between; align-items:center; border-bottom:2px solid #F3EFE6; padding-bottom:16px; }}
        table {{ width:100%; border-collapse:collapse; margin-top:22px; }}
        th {{ background:#141824; color:#fff; padding:10px; text-align:left; }}
        td {{ padding:12px 10px; border-bottom:1px solid #E6DFD3; }}
        </style></head><body><div class="box">
          <div class="top">
            <div><img src="{logo_uri}" style="height:52px;"><h2 style="margin:6px 0 0;">TECNOCORE ACADEMIA</h2></div>
            <div style="text-align:right;"><strong>FACTURA OFICIAL</strong><br>{html.escape(num_factura)}<br>Fecha: {datetime.now().strftime('%d/%m/%Y')}</div>
          </div>
          <p style="margin-top:18px;"><strong>Cliente:</strong> {html.escape(cliente_nombre)} ({html.escape(cliente_email)})</p>
          <table>
            <thead><tr><th>Concepto</th><th>Base</th><th>IVA (21%)</th><th>Total</th></tr></thead>
            <tbody><tr><td>{html.escape(concepto)}</td><td>{base_imp:.2f} €</td><td>{iva_eur:.2f} €</td><td><strong>{total:.2f} €</strong></td></tr></tbody>
          </table>
          <p style="margin-top:26px;font-size:12px;color:#475569;">Documento generado automáticamente por el Departamento de Finanzas de TecnoCore City.</p>
        </div></body></html>"""

        with tempfile.TemporaryDirectory() as tmp:
            pdf_local = Path(tmp) / f"{num_factura}.pdf"
            html_a_pdf(html_factura, pdf_local)
            pdf_url = ""
            try:
                sb.storage.from_("facturas").upload(
                    path=f"{anio}/{num_factura}.pdf",
                    file=pdf_local.read_bytes(),
                    file_options={"content-type": "application/pdf", "upsert": "true"},
                )
                pdf_url = sb.storage.from_("facturas").get_public_url(f"{anio}/{num_factura}.pdf")
            except Exception as e:
                log.warning(f"⚠️ No se pudo subir factura a bucket 'facturas': {e}")

            sb.table("ia_facturas").insert({
                "numero_factura": num_factura,
                "matricula_id": m["id"],
                "usuario_id": m["usuario_id"],
                "cliente_nombre": cliente_nombre,
                "cliente_email": cliente_email,
                "concepto": concepto,
                "base_imponible": base_imp,
                "iva_porcentaje": 21.00,
                "total": total,
                "pdf_url": pdf_url,
            }).execute()
            log.info(f"✅ Factura {num_factura} emitida para {cliente_nombre} ({total:.2f} €).")


# ==============================================================================
# 2. REVISIÓN DE PROPUESTAS CON "CAMBIOS SOLICITADOS" POR CARLOS
# ==============================================================================

def revisar_propuestas_con_cambios(sb: Any) -> None:
    con_cambios = (
        sb.table("ia_propuestas")
        .select("*")
        .eq("estado", "cambios_solicitados")
        .execute()
        .data
        or []
    )
    for prop in con_cambios:
        nota = (prop.get("feedback_admin") or "").strip()
        if not nota:
            continue
        log.info(f"✏️ Reelaborando propuesta #{prop['id']} según feedback de Carlos: {nota}")
        prompt = f"""
Eres el equipo creativo y estratégico de TecnoCore Academia.
El administrador Carlos pidió cambios sobre esta propuesta:
- Título actual: {prop['titulo']}
- Tipo: {prop['tipo']}
- Resumen actual: {prop['resumen_ejecutivo']}
- Precio actual: {prop.get('precio_sugerido', 0)}
- Datos JSON actuales: {json.dumps(prop.get('datos_json') or {}, ensure_ascii=False)}
- Instrucción exacta de Carlos: "{nota}"

Devuelve EXCLUSIVAMENTE un JSON válido con la propuesta corregida y mejorada:
{{
  "titulo": "Nuevo título ajustado",
  "resumen_ejecutivo": "Nuevo resumen aplicando exactamente los cambios pedidos",
  "precio_sugerido": 29.00,
  "datos_json": {{}}
}}
"""
        try:
            mejorada = llamar_gemini_json(prompt, temperature=0.6)
            sb.table("ia_propuestas").update({
                "titulo": str(mejorada.get("titulo") or prop["titulo"])[:195],
                "resumen_ejecutivo": str(mejorada.get("resumen_ejecutivo") or prop["resumen_ejecutivo"]),
                "precio_sugerido": float(mejorada.get("precio_sugerido", prop.get("precio_sugerido") or 0)),
                "datos_json": mejorada.get("datos_json") or prop.get("datos_json") or {},
                "estado": "pendiente",
            }).eq("id", prop["id"]).execute()
            log.info(f"✅ Propuesta #{prop['id']} actualizada y devuelta a pendiente.")
        except Exception as e:
            log.warning(f"⚠️ No se pudo reelaborar propuesta #{prop['id']}: {e}")


# ==============================================================================
# 3. REUNIÓN DE ESTRATEGIA -> PROPUESTAS 100% NUEVAS (SIN REPETIR DESCARTADAS)
# ==============================================================================

def celebrar_reunion_estrategica(sb: Any) -> None:
    pendientes = sb.table("ia_propuestas").select("id").eq("estado", "pendiente").execute()
    if len(pendientes.data or []) >= 5:
        log.info("📋 Ya hay 5 propuestas pendientes de revisión por Carlos. Esperando decisiones.")
        return

    cursos_act = sb.table("cursos").select("titulo, categoria, precio, estado").execute().data or []
    leads_rec = sb.table("leads_web").select("tipo_solicitud, nivel_estudios, asignatura_o_tema").limit(15).execute().data or []
    historial_prop = (
        sb.table("ia_propuestas")
        .select("titulo, tipo, estado")
        .order("fecha_creacion", desc=True)
        .limit(80)
        .execute()
        .data
        or []
    )

    titulos_prohibidos: List[str] = [p["titulo"] for p in historial_prop if p.get("titulo")]
    titulos_prohibidos.append("Curso Práctico: Redes Locales y Subnetting sin Miedo")
    claves_prohibidas: Set[str] = {normalizar_clave(t) for t in titulos_prohibidos}
    claves_prohibidas.update({normalizar_clave(c["titulo"]) for c in cursos_act if c.get("titulo")})

    participantes = [1, 2, 5, 9, 20]
    for ag_id in participantes:
        sb.table("ia_agentes").update({
            "estado": "en_reunion",
            "tarea_actual": "En reunión estratégica para escalar TecnoCore Academia",
            "bocadillo": "Buscando ideas inéditas para Carlos...",
            "fecha_actualizacion": datetime.now(timezone.utc).isoformat(),
        }).eq("id", ag_id).execute()

    reunion_row = sb.table("ia_reuniones").insert({
        "titulo": "Comité de Crecimiento y Nuevos Lanzamientos TecnoCore",
        "agentes_ids": participantes,
        "estado": "activa",
    }).execute().data[0]

    prompt = f"""
Eres el comité directivo de TecnoCore City (20 agentes IA de TecnoCore Academia, fundada por Profe Carlos, especialista en Linux, Bash, MySQL, PHP, Python, JavaScript y Sistemas Operativos para alumnos de FP SMR/ASIR y principiantes).

Cursos actuales en catálogo:
{json.dumps(cursos_act, ensure_ascii=False)}

Últimas solicitudes de alumnos (leads_web):
{json.dumps(leads_rec, ensure_ascii=False)}

LISTA NEGRA DE PROPUESTAS YA EXISTENTES O DESCARTADAS POR EL ADMINISTRADOR (PROHIBIDO REPETIRLAS O PROPONER TEMAS IDÉNTICOS):
{json.dumps(titulos_prohibidos, ensure_ascii=False)}

Debatid en reunión y proponed 2 iniciativas COMPLETAMENTE NUEVAS, VARIADAS y REALISTAS para que Carlos las apruebe:
1) Un "nuevo_curso" inédito (varía temática entre Bash scripting, SQL/MySQL práctico, Python para automatización, PHP y APIs REST, JavaScript moderno, Administración Ubuntu Server, Git/GitHub, Virtualización, etc. Nunca repitas Redes Locales y Subnetting sin Miedo). Varía también el número de temas (entre 4 y 8) y el precio (por ejemplo 19.90, 27.50, 29.00 o 32.00).
2) Un "nuevo_servicio" o "campana_redes" original (por ejemplo: Pack Rescate Exámenes FP, Mentoría Proyecto Final TFC, Reto Gratuito 5 Días por Email, o Serie de Reels/Shorts prácticos).

Devuelve EXCLUSIVAMENTE un JSON válido:
{{
  "acta_reunion": "Resumen concreto de 3 líneas con lo acordado en esta sesión",
  "propuestas": [
    {{
      "tipo": "nuevo_curso",
      "titulo": "Título comercial atractivo y 100% nuevo",
      "resumen_ejecutivo": "Por qué este proyecto atraerá alumnos a TecnoCore y qué incluye exactamente",
      "precio_sugerido": 29.00,
      "agente_autor_id": 5,
      "datos_json": {{
        "categoria": "Sistemas y Linux",
        "nivel": "desde_cero",
        "total_temas": 7,
        "subtitulo": "Subtítulo gancho del curso",
        "descripcion_larga": "Descripción completa del curso para publicarlo en public.cursos"
      }}
    }}
  ]
}}
"""
    try:
        resultado = llamar_gemini_json(prompt, temperature=0.85)
        insertadas = 0
        for prop in resultado.get("propuestas", []):
            titulo_limpio = str(prop.get("titulo") or "").strip()[:195]
            clave = normalizar_clave(titulo_limpio)
            if not titulo_limpio or clave in claves_prohibidas or "redes locales y subnetting sin miedo" in clave:
                log.info(f"⏭️ Descartada automáticamente propuesta duplicada: {titulo_limpio}")
                continue

            claves_prohibidas.add(clave)
            sb.table("ia_propuestas").insert({
                "tipo": prop.get("tipo", "nuevo_servicio"),
                "titulo": titulo_limpio,
                "resumen_ejecutivo": prop.get("resumen_ejecutivo", ""),
                "precio_sugerido": float(prop.get("precio_sugerido") or 0),
                "agente_autor_id": int(prop.get("agente_autor_id") or 20),
                "reunion_id": reunion_row["id"],
                "datos_json": prop.get("datos_json") or {},
                "estado": "pendiente",
            }).execute()
            insertadas += 1

        sb.table("ia_reuniones").update({
            "acta_resumen": resultado.get("acta_reunion", f"Reunión completada con {insertadas} propuestas nuevas."),
            "estado": "finalizada",
            "fecha_fin": datetime.now(timezone.utc).isoformat(),
        }).eq("id", reunion_row["id"]).execute()
    finally:
        for ag_id in participantes:
            sb.table("ia_agentes").update({
                "estado": "trabajando",
                "tarea_actual": "Propuesta enviada a bandeja de Carlos",
                "bocadillo": "¡Ideas frescas listas!",
                "fecha_actualizacion": datetime.now(timezone.utc).isoformat(),
            }).eq("id", ag_id).execute()


# ==============================================================================
# 4. EJECUTOR AUTOMÁTICO DE PROYECTOS APROBADOS POR CARLOS
# ==============================================================================

def ejecutar_propuestas_aprobadas(sb: Any) -> None:
    aprobadas = sb.table("ia_propuestas").select("*").eq("estado", "aprobada").execute().data or []
    for prop in aprobadas:
        log.info(f"🚀 Ejecutando propuesta aprobada #{prop['id']}: {prop['titulo']}")
        datos = prop.get("datos_json") or {}

        if prop["tipo"] == "nuevo_curso":
            codigo = f"TC-{datetime.now().strftime('%y%m%d%H%M')}"
            nuevo_curso = {
                "codigo_curso": codigo,
                "titulo": prop["titulo"],
                "subtitulo": datos.get("subtitulo", "Formación práctica paso a paso en TecnoCore"),
                "slug": slugify(prop["titulo"]) + f"-{prop['id']}",
                "descripcion_corta": prop["resumen_ejecutivo"][:230],
                "descripcion_larga": datos.get("descripcion_larga", prop["resumen_ejecutivo"]),
                "categoria": datos.get("categoria", "Sistemas y Linux"),
                "nivel": datos.get("nivel", "desde_cero"),
                "total_temas": int(datos.get("total_temas") or 5),
                "total_bloques": max(1, (int(datos.get("total_temas") or 5) + 3) // 4),
                "tipo_acceso": "pago_unico" if float(prop["precio_sugerido"]) > 0 else "gratis",
                "precio": float(prop["precio_sugerido"]),
                "estado": "borrador",
            }
            res_c = sb.table("cursos").insert(nuevo_curso).execute()
            curso_id = res_c.data[0]["id"]
            log.info(f"🎬 Curso creado en BD (ID={curso_id}). Lanzando Estudio Profe Carlos...")

            script_generador = BASE_DIR / "generar_curso_ia.py"
            if script_generador.exists():
                subprocess.run([sys.executable, str(script_generador), "--curso-id", str(curso_id)], check=False)

        sb.table("ia_propuestas").update({"estado": "ejecutada"}).eq("id", prop["id"]).execute()
        log.info(f"✅ Propuesta #{prop['id']} marcada como EJECUTADA.")


def main() -> None:
    if not SUPABASE_URL or not SUPABASE_KEY or not GEMINI_API_KEY:
        log.error("❌ Faltan variables SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY o GEMINI_API_KEY.")
        sys.exit(1)

    from supabase import create_client
    sb = create_client(SUPABASE_URL, SUPABASE_KEY)
    uri_logo = logo_base64()

    procesar_facturas_pendientes(sb, uri_logo)
    revisar_propuestas_con_cambios(sb)
    ejecutar_propuestas_aprobadas(sb)
    celebrar_reunion_estrategica(sb)
    log.info("🏙️ Ciclo completo de TecnoCore City finalizado con éxito.")


if __name__ == "__main__":
    main()
