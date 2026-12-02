#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
================================================================================
  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v9.0 (BLINDADO + 2D NEO-EDITORIAL)
  Autor: Carlos José Prieto Delgado (TecnoCore Academia)
  Motor visual: HTML5 + CSS3 + GSAP + SVG Articulado + Playwright + FFmpeg
================================================================================
Características principales:
  1. Carga garantizada del logotipo oficial 'logo.png' desde la misma carpeta
     del script y lo estampa en:
       - El pecho de la camiseta de Alex (el presentador 2D articulado)
       - La cabecera y sello final de los vídeos Motion 2D
       - Los apuntes teóricos en PDF (con Alex señalando cuadros clave)
       - Los boletines de 10 retos en PDF (con Alex dando pistas)
       - Las miniaturas de cada lección (1280x720 PNG)
  2. Estética Neo-Editorial luminosa (Plus Jakarta Sans + Fraunces + JetBrains Mono)
     en escenario abierto sin pizarra, con 7 coreografías dinámicas para Alex
     (caminar por la tienda TecnoCore, arrastrar hardware con esfuerzo, saltar,
     activar flujos de datos, señalar tarjetas flotantes, terminal viva y cierre).
  3. Rotación blindada de modelos Gemini con cooldown inteligente ante 429/503/404.
  4. Consulta corregida a 'public.usuarios' (rol IN ('profesor', 'admin') y
     estado = 'aprobado') para asignar profesor_id automáticamente.
  5. Renderizado paralelo multi-hilo con Playwright + FFmpeg (aceleración AMD AMF
     con fallback automático a libx264).
"""

import argparse
import asyncio
import base64
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ==============================================================================
# 0. GESTIÓN DE DEPENDENCIAS Y CONFIGURACIÓN GLOBAL
# ==============================================================================

BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "logo.png"
OUTPUT_ROOT = BASE_DIR / "cursos_generados"

# Cargar variables de entorno desde .env si existe
ENV_FILE = BASE_DIR / ".env"
if ENV_FILE.exists():
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY", "")
TTS_VOICE = os.getenv("TECNOCORE_TTS_VOICE", "es-ES-AlvaroNeural")
VIDEO_FPS = int(os.getenv("TECNOCORE_FPS", "24"))
VIDEO_WIDTH = 1920
VIDEO_HEIGHT = 1080

# Pool blindado de modelos Gemini (ordenados por velocidad/disponibilidad)
MODELOS_GEMINI = [
    "gemini-3.5-flash",
    "gemini-flash-latest",
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
    "gemini-omni-1.1-flash",
    "gemini-omni-1.2-flash",
    "gemini-omni-flash-preview",
    "gemini-3.1-pro-preview",
    "gemini-pro-latest",
    "gemini-4-carbon",
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gemini-3.5-flash-lite",
]

# Configuración de logging estilo telemetría TecnoCore
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)-8s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("TecnoCore")


def telemetria(pct: int, mensaje: str) -> None:
    log.info(f"[TELEMETRÍA {pct:3d}%] {mensaje}")


# ==============================================================================
# 1. CARGA DEL LOGO OFICIAL (logo.png)
# ==============================================================================

def cargar_logo_base64() -> str:
    """
    Carga 'logo.png' desde la misma carpeta que generar_curso_ia.py y lo devuelve
    como Data URI base64 listo para incrustar en HTML/SVG/PDF/Miniaturas.
    """
    if LOGO_PATH.exists() and LOGO_PATH.stat().st_size > 0:
        raw = LOGO_PATH.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        log.info(f"✅ Logo oficial cargado correctamente desde: {LOGO_PATH}")
        return f"data:image/png;base64,{b64}"

    log.warning(
        f"⚠️ No se encontró '{LOGO_PATH}'. Se usará un emblema vectorial de respaldo "
        "hasta que coloques tu 'logo.png' oficial en la carpeta."
    )
    svg_fallback = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
        '<rect width="120" height="120" rx="28" fill="#141824"/>'
        '<path d="M32 38h56v12H66v36H54V50H32z" fill="#38BDF8"/>'
        '<circle cx="84" cy="78" r="8" fill="#F59E0B"/>'
        "</svg>"
    )
    b64_svg = base64.b64encode(svg_fallback.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64_svg}"


# ==============================================================================
# 2. ROTADOR BLINDADO DE MODELOS GEMINI (ANTI 429 / 503 / 404)
# ==============================================================================

class GeminiRotatorBlindado:
    def __init__(self, api_key: str, modelos: List[str]):
        self.api_key = api_key
        self.modelos = list(modelos)
        self.cooldowns: Dict[str, float] = {}
        self.deshabilitados: set = set()
        self.modelo_actual: Optional[str] = None

        try:
            from google import genai
            self.client = genai.Client(api_key=api_key) if api_key else None
            self.sdk_nuevo = True
        except ImportError:
            self.client = None
            self.sdk_nuevo = False
            try:
                import google.generativeai as genai_legacy
                if api_key:
                    genai_legacy.configure(api_key=api_key)
                self.genai_legacy = genai_legacy
            except ImportError:
                self.genai_legacy = None

    def _siguiente_modelo(self) -> str:
        ahora = time.time()
        # Si el modelo activo sigue disponible y sin cooldown, mantenerlo
        if (
            self.modelo_actual
            and self.modelo_actual not in self.deshabilitados
            and self.cooldowns.get(self.modelo_actual, 0) <= ahora
        ):
            return self.modelo_actual

        for m in self.modelos:
            if m in self.deshabilitados:
                continue
            if self.cooldowns.get(m, 0) <= ahora:
                self.modelo_actual = m
                log.info(f"✅ Modelo activo enganchado sin saturación: {m}")
                return m

        # Si todos están en cooldown, esperar el mínimo necesario
        disponibles = [m for m in self.modelos if m not in self.deshabilitados]
        if not disponibles:
            raise RuntimeError("Todos los modelos Gemini devolvieron 404 o fueron deshabilitados.")
        proximo = min(disponibles, key=lambda m: self.cooldowns.get(m, 0))
        espera = max(1.0, self.cooldowns.get(proximo, ahora) - ahora)
        log.warning(f"⏳ Todos los modelos en cooldown. Esperando {espera:.1f}s para {proximo}...")
        time.sleep(espera)
        self.modelo_actual = proximo
        return proximo

    def generar_json(self, prompt: str, temperatura: float = 0.7, max_reintentos: int = 20) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("Falta GEMINI_API_KEY en el entorno o archivo .env.")

        ultimo_error = None
        for intento in range(1, max_reintentos + 1):
            modelo = self._siguiente_modelo()
            try:
                if self.sdk_nuevo and self.client is not None:
                    from google.genai import types
                    resp = self.client.models.generate_content(
                        model=modelo,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            temperature=temperatura,
                            response_mime_type="application/json",
                        ),
                    )
                    texto = resp.text or ""
                elif self.genai_legacy is not None:
                    m_obj = self.genai_legacy.GenerativeModel(
                        modelo,
                        generation_config={
                            "temperature": temperatura,
                            "response_mime_type": "application/json",
                        },
                    )
                    resp = m_obj.generate_content(prompt)
                    texto = resp.text or ""
                else:
                    raise RuntimeError(
                        "No está instalado 'google-genai'. Ejecuta: pip install google-genai"
                    )

                texto_limpio = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())
                return json.loads(texto_limpio)

            except Exception as e:
                ultimo_error = e
                msg = str(e)
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower():
                    log.warning(f"⚠️ HTTP 429 en {modelo} -> rotación inmediata (cooldown 180s).")
                    self.cooldowns[modelo] = time.time() + 180
                    self.modelo_actual = None
                elif "503" in msg or "UNAVAILABLE" in msg or "overloaded" in msg.lower():
                    log.warning(f"⚠️ HTTP 503 en {modelo} -> rotación inmediata (cooldown 75s).")
                    self.cooldowns[modelo] = time.time() + 75
                    self.modelo_actual = None
                elif "404" in msg or "NOT_FOUND" in msg:
                    log.warning(f"Modelo {modelo} no disponible (HTTP 404); pasando al siguiente...")
                    self.deshabilitados.add(modelo)
                    self.modelo_actual = None
                else:
                    log.warning(f"⚠️ Error transitorio en {modelo} (intento {intento}): {msg[:140]}")
                    self.cooldowns[modelo] = time.time() + 15
                    self.modelo_actual = None
                    time.sleep(2)

        raise RuntimeError(f"No se pudo obtener respuesta JSON válida tras {max_reintentos} intentos: {ultimo_error}")


# ==============================================================================
# 3. CONEXIÓN A SUPABASE (CORREGIDA A public.usuarios)
# ==============================================================================

class SupabaseTecnoCore:
    def __init__(self, url: str, key: str):
        self.enabled = bool(url and key)
        self.client = None
        if self.enabled:
            try:
                from supabase import create_client
                self.client = create_client(url, key)
            except ImportError:
                log.warning("⚠️ Librería 'supabase' no instalada. Se trabajará en modo local.")
                self.enabled = False

    def obtener_profesor_id(self) -> Optional[int]:
        """
        Consulta public.usuarios buscando usuarios aprobados con rol 'profesor' o 'admin'.
        Soluciona el antiguo warning de 'public.profesores'.
        """
        if not self.enabled or not self.client:
            return None
        try:
            res = (
                self.client.table("usuarios")
                .select("id, nombre_completo, rol")
                .in_("rol", ["profesor", "admin"])
                .eq("estado", "aprobado")
                .order("id", desc=False)
                .limit(1)
                .execute()
            )
            if res.data:
                prof = res.data[0]
                log.info(
                    f"👨‍🏫 Docente asignado desde public.usuarios: {prof['nombre_completo']} "
                    f"(ID: {prof['id']} · Rol: {prof['rol']})"
                )
                return prof["id"]
            log.warning("⚠️ No se encontraron usuarios aprobados con rol profesor/admin en public.usuarios.")
        except Exception as e:
            log.warning(f"⚠️ No se pudo consultar public.usuarios: {e}")
        return None

    def obtener_curso(self, curso_id: int) -> Dict[str, Any]:
        if not self.enabled or not self.client:
            return {
                "id": curso_id,
                "titulo": "Informática Básica desde Cero: Domina tu Ordenador",
                "descripcion": "Curso práctico y visual para entender cómo funciona un ordenador por dentro y por fuera.",
                "nivel": "Iniciación",
                "num_temas": 4,
            }
        res = self.client.table("cursos").select("*").eq("id", curso_id).limit(1).execute()
        if not res.data:
            raise ValueError(f"No existe ningún curso con id={curso_id} en Supabase.")
        return res.data[0]

    def actualizar_profesor_curso(self, curso_id: int, profesor_id: Optional[int]) -> None:
        if not self.enabled or not self.client or profesor_id is None:
            return
        try:
            self.client.table("cursos").update({"profesor_id": profesor_id}).eq("id", curso_id).execute()
        except Exception as e:
            log.warning(f"⚠️ No se pudo actualizar profesor_id en cursos: {e}")

    def guardar_tema_bd(
        self,
        curso_id: int,
        numero_tema: int,
        titulo: str,
        resumen: str,
        rutas: Dict[str, str],
    ) -> None:
        if not self.enabled or not self.client:
            return
        try:
            payload = {
                "curso_id": curso_id,
                "orden": numero_tema,
                "titulo": titulo,
                "descripcion": resumen,
                "url_video": rutas.get("video", ""),
                "url_apuntes_pdf": rutas.get("apuntes_pdf", ""),
                "url_boletin_pdf": rutas.get("boletin_pdf", ""),
                "url_miniatura": rutas.get("miniatura", ""),
            }
            self.client.table("temas").upsert(payload, on_conflict="curso_id,orden").execute()
        except Exception as e:
            log.warning(f"⚠️ Aviso al sincronizar tema {numero_tema} en Supabase: {e}")


# ==============================================================================
# 4. SVG DE ALEX (EL PRESENTADOR 2D ARTICULADO CON LOGO OFICIAL EN EL PECHO)
# ==============================================================================

def svg_alex_estatico(
    logo_data_uri: str,
    pose: str = "senalando_derecha",
    expresion: str = "sonrisa",
    uid: str = "a1",
) -> str:
    """
    Genera el SVG vectorial nítido de Alex (estilo Neo-Editorial limpio, ojos en
    un bloque expresivo sin bizquera y el logo oficial 'logo.png' estampado en
    el pecho de su camiseta oscura) para PDFs, Boletines y Miniaturas.
    """
    # Ángulos de brazos según pose
    if pose == "senalando_izquierda":
        brazo_izq = "rotate(58 78 134)"
        antebrazo_izq = "rotate(22 52 162)"
        brazo_der = "rotate(-14 142 134)"
        antebrazo_der = "rotate(-18 158 168)"
        pupila_dx = -3
    elif pose == "celebrando":
        brazo_izq = "rotate(128 78 134)"
        antebrazo_izq = "rotate(-18 52 162)"
        brazo_der = "rotate(-128 142 134)"
        antebrazo_der = "rotate(18 168 162)"
        pupila_dx = 0
    elif pose == "pensando":
        brazo_izq = "rotate(16 78 134)"
        antebrazo_izq = "rotate(-10 62 168)"
        brazo_der = "rotate(-105 142 134)"
        antebrazo_der = "rotate(-55 168 162)"
        pupila_dx = 2
    else:  # senalando_derecha (por defecto)
        brazo_izq = "rotate(14 78 134)"
        antebrazo_izq = "rotate(16 62 168)"
        brazo_der = "rotate(-62 142 134)"
        antebrazo_der = "rotate(-20 168 162)"
        pupila_dx = 3

    if expresion == "sorpresa":
        boca = '<ellipse cx="110" cy="96" rx="6" ry="7.5" fill="#7F1D1D"/>'
        cejas = (
            '<path d="M91 66 Q98 61 104 65" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
            '<path d="M116 65 Q122 61 129 66" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
        )
    elif expresion == "entusiasta":
        boca = (
            '<path d="M99 91 Q110 105 121 91 Z" fill="#7F1D1D"/>'
            '<path d="M102 92 Q110 95 118 92" stroke="#FFFFFF" stroke-width="2.2" fill="none" stroke-linecap="round"/>'
        )
        cejas = (
            '<path d="M91 67 Q98 63 104 67" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
            '<path d="M116 67 Q122 63 129 67" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
        )
    else:  # sonrisa
        boca = '<path d="M101 92 Q110 100 119 92" stroke="#7F1D1D" stroke-width="3.2" fill="none" stroke-linecap="round"/>'
        cejas = (
            '<path d="M91 69 Q98 66 104 69" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
            '<path d="M116 69 Q122 66 129 69" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>'
        )

    return f"""
    <svg viewBox="0 0 220 290" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <clipPath id="clip-logo-pecho-{uid}">
          <rect x="97" y="143" width="26" height="26" rx="6"/>
        </clipPath>
      </defs>
      <!-- Sombra en suelo -->
      <ellipse cx="110" cy="276" rx="48" ry="8" fill="rgba(20,24,36,0.12)"/>

      <!-- Piernas y zapatillas -->
      <g>
        <rect x="88" y="198" width="17" height="58" rx="8.5" fill="#1E293B"/>
        <rect x="115" y="198" width="17" height="58" rx="8.5" fill="#1E293B"/>
        <!-- Zapatillas blancas con detalle azul -->
        <path d="M82 254 h25 a7 7 0 0 1 7 7 v7 H77 a5 5 0 0 1 -5 -5 a9 9 0 0 1 10 -9 z" fill="#FFFFFF" stroke="#141824" stroke-width="2.5"/>
        <path d="M113 254 h25 a9 9 0 0 1 10 9 a5 5 0 0 1 -5 5 h-37 v-7 a7 7 0 0 1 7 -7 z" fill="#FFFFFF" stroke="#141824" stroke-width="2.5"/>
        <line x1="77" y1="264" x2="112" y2="264" stroke="#2563EB" stroke-width="2.5"/>
        <line x1="114" y1="264" x2="147" y2="264" stroke="#2563EB" stroke-width="2.5"/>
      </g>

      <!-- Brazo izquierdo -->
      <g transform="{brazo_izq}">
        <rect x="65" y="128" width="18" height="40" rx="9" fill="#141824"/>
        <g transform="{antebrazo_izq}">
          <rect x="67" y="160" width="14" height="34" rx="7" fill="#F4C29F"/>
          <circle cx="74" cy="196" r="8" fill="#F4C29F"/>
        </g>
      </g>

      <!-- Torso (Camiseta negra TecnoCore) -->
      <path d="M76 126 C76 118, 144 118, 144 126 L140 204 C140 209, 80 209, 80 204 Z" fill="#141824"/>
      <!-- Cuello camiseta -->
      <path d="M98 120 Q110 131 122 120" stroke="#334155" stroke-width="2.5" fill="none"/>

      <!-- LOGO OFICIAL TECNOCORE ESTAMPADO EN EL PECHO -->
      <rect x="95" y="141" width="30" height="30" rx="7" fill="#FFFFFF" fill-opacity="0.96"/>
      <image href="{logo_data_uri}" x="97" y="143" width="26" height="26" preserveAspectRatio="xMidYMid meet" clip-path="url(#clip-logo-pecho-{uid})"/>

      <!-- Brazo derecho (señalando) -->
      <g transform="{brazo_der}">
        <rect x="137" y="128" width="18" height="40" rx="9" fill="#141824"/>
        <g transform="{antebrazo_der}">
          <rect x="139" y="160" width="14" height="34" rx="7" fill="#F4C29F"/>
          <!-- Mano con dedo índice extendido -->
          <circle cx="146" cy="195" r="7.5" fill="#F4C29F"/>
          <rect x="143" y="197" width="6" height="14" rx="3" fill="#F4C29F"/>
        </g>
      </g>

      <!-- Cuello y Cabeza -->
      <rect x="102" y="104" width="16" height="18" rx="7" fill="#E5AE86"/>
      <!-- Orejas -->
      <circle cx="81" cy="82" r="7" fill="#E5AE86"/>
      <circle cx="139" cy="82" r="7" fill="#E5AE86"/>
      <!-- Rostro -->
      <rect x="83" y="46" width="54" height="62" rx="26" fill="#F4C29F"/>
      <!-- Rubor sutil -->
      <ellipse cx="92" cy="86" rx="5" ry="3" fill="#FB7185" fill-opacity="0.35"/>
      <ellipse cx="128" cy="86" rx="5" ry="3" fill="#FB7185" fill-opacity="0.35"/>

      <!-- Pelo moderno con tupé suave -->
      <path d="M81 70 C79 42, 102 32, 124 38 C139 42, 143 56, 139 70 C137 56, 128 50, 114 51 C99 52, 87 57, 81 70 Z" fill="#1E1B18"/>
      <path d="M96 39 C106 29, 126 31, 133 43 C121 40, 107 41, 96 39 Z" fill="#292524"/>

      <!-- Cejas y Ojos en bloque (cero bizquera) -->
      {cejas}
      <g transform="translate({pupila_dx}, 0)">
        <rect x="94" y="73" width="7" height="10" rx="3.5" fill="#141824"/>
        <circle cx="96" cy="75.5" r="1.6" fill="#FFFFFF"/>
        <rect x="119" y="73" width="7" height="10" rx="3.5" fill="#141824"/>
        <circle cx="121" cy="75.5" r="1.6" fill="#FFFFFF"/>
      </g>
      <!-- Boca -->
      {boca}
    </svg>
    """


# ==============================================================================
# 5. GENERACIÓN DE CONTENIDO PEDAGÓGICO CON GEMINI (GUION + APUNTES + 10 RETOS)
# ==============================================================================

def planificar_temario_curso(rotator: GeminiRotatorBlindado, curso: Dict[str, Any]) -> List[Dict[str, Any]]:
    num_temas = int(curso.get("num_temas") or 4)
    prompt = f"""
Eres el director pedagógico de TecnoCore Academia (fundada por Carlos Prieto).
Diseña una hoja de ruta de {num_temas} temas progresivos, divertidos, claros y muy visuales para el curso:
- Título: {curso.get('titulo')}
- Descripción: {curso.get('descripcion', '')}
- Nivel: {curso.get('nivel', 'Iniciación')}

Devuelve EXCLUSIVAMENTE un JSON con esta estructura:
{{
  "temas": [
    {{
      "numero": 1,
      "titulo": "Título llamativo y claro del tema",
      "subtitulo": "Frase gancho corta de 6-10 palabras",
      "resumen": "Resumen de 2 frases de lo que aprenderá el alumno",
      "apartados_clave": ["Apartado 1", "Apartado 2", "Apartado 3", "Apartado 4"]
    }}
  ]
}}
"""
    data = rotator.generar_json(prompt, temperatura=0.6)
    return data.get("temas", [])[:num_temas]


def generar_paquete_leccion(
    rotator: GeminiRotatorBlindado,
    curso: Dict[str, Any],
    tema: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Genera en una sola estructura coherente:
      1. Apuntes teóricos completos (secciones, analogías, tablas comparativas, ejemplos y consejos de Alex).
      2. Boletín de 10 retos prácticos graduados con soluciones comentadas.
      3. Guion de 7 escenas animadas para el Estudio Motion 2D (sincronizado con los apuntes).
    """
    prompt = f"""
Eres Profe Alex, el presentador 2D de TecnoCore Academia. Tu estilo es cercano, claro, visual, con analogías cotidianas inolvidables y rigor técnico impecable.

Genera el material completo para esta lección:
- Curso: {curso.get('titulo')}
- Tema {tema['numero']}: {tema['titulo']}
- Subtítulo: {tema.get('subtitulo', '')}
- Apartados obligatorios a cubrir tanto en los apuntes como en las 7 escenas del vídeo: {json.dumps(tema.get('apartados_clave', []), ensure_ascii=False)}

REGLAS ESTRICTAS PARA LAS 7 ESCENAS DEL VÍDEO MOTION 2D:
- Debe haber exactamente 7 escenas.
- Cada escena tiene una coreografía única de 'tipo_escena' (usa variedad, por ejemplo en este orden):
  1. "tienda_intro" (Alex entra caminando por la calle hasta la Tienda TecnoCore, saluda y salta al taller abierto)
  2. "arrastre_componente" (Alex arrastra con esfuerzo una pieza gigante hasta encajarla en su sitio)
  3. "comparativa_abierta" (Dos conceptos flotando en el estudio abierto, SIN etiquetas negativas tipo 'Evita esto', usa etiquetas neutras/positivas como 'LO FÍSICO' vs 'LO LÓGICO')
  4. "analogia_visual" (Tres bloques de una analogía visual cotidiana iluminándose en el aire)
  5. "flujo_conectado" (Alex pulsa un interruptor y activa un flujo de 3 pasos conectados: Entrada -> Proceso -> Salida)
  6. "terminal_viva" (Ventana de código/comandos limpia flotando mientras Alex señala cada línea)
  7. "cierre_epico" (Salto triunfal de Alex con el sello oficial de TecnoCore Academia y resumen final)
- La locución ('narracion') de cada escena debe tener entre 48 y 62 palabras naturales en español de España (sin emojis ni asteriscos en 'narracion', porque lo lee un sintetizador de voz).

Devuelve EXCLUSIVAMENTE este JSON válido:
{{
  "titulo_corto_miniatura": "Máximo 5 palabras con gancho para la portada",
  "etiqueta_miniatura": "TEMA {tema['numero']} · TECNOCORE",
  "apuntes": {{
    "introduccion": "Párrafo claro y motivador de bienvenida al tema.",
    "analogia_maestra": {{
      "titulo": "Título de la analogía visual",
      "explicacion": "Explicación clara conectando lo cotidiano con la informática",
      "consejo_alex": "Frase corta que dice Alex señalando este cuadro"
    }},
    "secciones": [
      {{
        "titulo": "Título de la sección",
        "contenido": "Explicación clara paso a paso en 2-3 párrafos cortos.",
        "puntos_clave": ["Punto 1", "Punto 2", "Punto 3"],
        "ejemplo_codigo_o_caso": "Ejemplo práctico o pseudocódigo limpio (opcional, string vacío si no aplica)"
      }}
    ],
    "tabla_resumen": {{
      "columnas": ["Concepto", "Qué hace", "Ejemplo real"],
      "filas": [
        ["Fila 1 col 1", "Fila 1 col 2", "Fila 1 col 3"],
        ["Fila 2 col 1", "Fila 2 col 2", "Fila 2 col 3"],
        ["Fila 3 col 1", "Fila 3 col 2", "Fila 3 col 3"]
      ]
    }},
    "chuleta_final": ["Idea clave 1", "Idea clave 2", "Idea clave 3", "Idea clave 4"]
  }},
  "boletin_retos": {{
    "introduccion": "Mensaje motivador de Alex antes de empezar los 10 retos.",
    "retos": [
      {{
        "numero": 1,
        "nivel": "Iniciación",
        "titulo": "Título del reto 1",
        "enunciado": "Descripción clara de lo que debe resolver el alumno.",
        "pista_alex": "Pista breve y simpática de Alex",
        "solucion": "Solución explicada paso a paso"
      }}
    ]
  }},
  "escenas_video": [
    {{
      "numero": 1,
      "tipo_escena": "tienda_intro",
      "titulo_escena": "Título corto (máx 32 caracteres)",
      "subtitulo_escena": "Subtítulo breve de apoyo",
      "narracion": "Texto natural de 50-60 palabras que locutará Alex en esta escena.",
      "pieza_arrastre": "RAM 16GB DDR5",
      "etiqueta_izq": "CONCEPTO A",
      "detalle_izq": "Explicación corta A",
      "etiqueta_der": "CONCEPTO B",
      "detalle_der": "Explicación corta B",
      "nodos": [
        {{"titulo": "Paso 1", "desc": "Detalle breve"}},
        {{"titulo": "Paso 2", "desc": "Detalle breve"}},
        {{"titulo": "Paso 3", "desc": "Detalle breve"}}
      ],
      "lineas_codigo": [
        "# Ejemplo práctico",
        "si entrada == activa:",
        "    ejecutar_accion()"
      ]
    }}
  ]
}}
"""
    data = rotator.generar_json(prompt, temperatura=0.65)
    # Garantizar que haya exactamente 10 retos y 7 escenas aunque el modelo varíe
    retos = data.get("boletin_retos", {}).get("retos", [])
    while len(retos) < 10:
        idx = len(retos) + 1
        retos.append({
            "numero": idx,
            "nivel": "Práctica" if idx < 8 else "Jefe Final",
            "titulo": f"Reto práctico #{idx}: Aplica lo aprendido",
            "enunciado": f"Explica con tus propias palabras y un ejemplo real el apartado clave #{(idx % 4) + 1} de este tema.",
            "pista_alex": "Repasa la tabla resumen de tus apuntes, ¡lo tienes chupado!",
            "solucion": "Respuesta abierta guiada basada en los conceptos principales de la lección.",
        })
    data["boletin_retos"]["retos"] = retos[:10]

    escenas = data.get("escenas_video", [])
    tipos_default = [
        "tienda_intro",
        "arrastre_componente",
        "comparativa_abierta",
        "analogia_visual",
        "flujo_conectado",
        "terminal_viva",
        "cierre_epico",
    ]
    while len(escenas) < 7:
        idx = len(escenas)
        escenas.append({
            "numero": idx + 1,
            "tipo_escena": tipos_default[idx % len(tipos_default)],
            "titulo_escena": f"Clave {idx + 1} del tema",
            "subtitulo_escena": tema["titulo"][:42],
            "narracion": f"Seguimos avanzando en {tema['titulo']}. Fíjate bien en cómo cada pieza encaja dentro del sistema para que todo funcione con rapidez y precisión.",
            "pieza_arrastre": "MÓDULO CLAVE",
            "etiqueta_izq": "ENTRADA",
            "detalle_izq": "Datos iniciales",
            "etiqueta_der": "RESULTADO",
            "detalle_der": "Salida procesada",
            "nodos": [
                {"titulo": "1. Inicio", "desc": "Recepción"},
                {"titulo": "2. Proceso", "desc": "Transformación"},
                {"titulo": "3. Salida", "desc": "Resultado final"},
            ],
            "lineas_codigo": ["# TecnoCore Demo", "estado = 'LISTO'", "print(estado)"],
        })
    data["escenas_video"] = escenas[:7]
    return data


# ==============================================================================
# 6. PLANTILLAS HTML NEO-EDITORIAL (APUNTES PDF, BOLETÍN 10 RETOS, MINIATURA)
# ==============================================================================

CSS_NEO_EDITORIAL_BASE = """
@import url('https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,600;0,9..144,700;1,9..144,600&family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

:root {
  --bg-cream: #FBF9F5;
  --bg-card: #FFFFFF;
  --bg-sand: #F3EFE6;
  --ink: #141824;
  --ink-soft: #475569;
  --border: #E6DFD3;
  --blue: #2563EB;
  --blue-soft: #EFF6FF;
  --emerald: #059669;
  --emerald-soft: #ECFDF5;
  --amber: #D97706;
  --amber-soft: #FFFBEB;
}

* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 0;
  font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
  background: var(--bg-cream);
  color: var(--ink);
  line-height: 1.55;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.mono { font-family: 'JetBrains Mono', monospace; }
.editorial { font-family: 'Fraunces', Georgia, serif; }
"""


def html_apuntes_pdf(
    curso: Dict[str, Any],
    tema: Dict[str, Any],
    paquete: Dict[str, Any],
    logo_uri: str,
) -> str:
    ap = paquete["apuntes"]
    alex_header = svg_alex_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="ap-head")
    alex_analogia = svg_alex_estatico(logo_uri, pose="senalando_derecha", expresion="sonrisa", uid="ap-ana")
    alex_cierre = svg_alex_estatico(logo_uri, pose="celebrando", expresion="entusiasta", uid="ap-end")

    secciones_html = ""
    for i, sec in enumerate(ap.get("secciones", []), start=1):
        puntos = "".join(f"<li>{p}</li>" for p in sec.get("puntos_clave", []))
        codigo = sec.get("ejemplo_codigo_o_caso", "").strip()
        bloque_cod = (
            f'<pre class="code-box mono">{codigo}</pre>' if codigo else ""
        )
        secciones_html += f"""
        <section class="card section-card">
          <div class="sec-badge mono">APARTADO 0{i}</div>
          <h2>{sec.get('titulo', '')}</h2>
          <p>{sec.get('contenido', '')}</p>
          <ul class="key-list">{puntos}</ul>
          {bloque_cod}
        </section>
        """

    tabla = ap.get("tabla_resumen", {})
    ths = "".join(f"<th>{c}</th>" for c in tabla.get("columnas", []))
    trs = ""
    for fila in tabla.get("filas", []):
        tds = "".join(f"<td>{celda}</td>" for celda in fila)
        trs += f"<tr>{tds}</tr>"

    chuleta = "".join(
        f'<div class="chuleta-item"><span class="check">✓</span><span>{item}</span></div>'
        for item in ap.get("chuleta_final", [])
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
@page {{ size: A4; margin: 14mm 14mm 16mm 14mm; }}
.header-banner {{
  background: var(--bg-card);
  border: 2px solid var(--border);
  border-radius: 22px;
  padding: 20px 24px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 18px;
  box-shadow: 0 8px 24px rgba(20,24,36,0.05);
}}
.brand-row {{
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}}
.brand-row img {{
  width: 44px;
  height: 44px;
  border-radius: 10px;
  object-fit: contain;
  background: #fff;
  border: 1.5px solid var(--border);
  padding: 3px;
}}
.pill {{
  display: inline-block;
  background: var(--blue-soft);
  color: var(--blue);
  font-weight: 700;
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 999px;
  letter-spacing: 0.04em;
}}
h1 {{
  margin: 4px 0 6px;
  font-size: 24px;
  line-height: 1.2;
  font-weight: 800;
}}
.subtitle {{ color: var(--ink-soft); font-size: 13.5px; margin: 0; }}
.alex-box {{ width: 118px; height: 148px; flex-shrink: 0; }}
.analogia-box {{
  background: var(--amber-soft);
  border: 2px solid #FDE68A;
  border-radius: 20px;
  padding: 16px 20px;
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 18px;
  page-break-inside: avoid;
}}
.alex-mini {{ width: 96px; height: 124px; flex-shrink: 0; }}
.analogia-tag {{
  font-size: 11px;
  font-weight: 700;
  color: var(--amber);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}}
.analogia-box h3 {{ margin: 2px 0 6px; font-size: 17px; }}
.speech-bubble {{
  margin-top: 8px;
  background: #FFFFFF;
  border: 1.5px solid #FCD34D;
  border-radius: 12px;
  padding: 8px 12px;
  font-size: 12.5px;
  font-weight: 600;
}}
.card {{
  background: var(--bg-card);
  border: 1.8px solid var(--border);
  border-radius: 18px;
  padding: 16px 20px;
  margin-bottom: 14px;
  page-break-inside: avoid;
}}
.sec-badge {{
  font-size: 10.5px;
  font-weight: 700;
  color: var(--blue);
  margin-bottom: 4px;
}}
.card h2 {{ margin: 0 0 8px; font-size: 17.5px; }}
.card p {{ margin: 0 0 10px; font-size: 13.2px; color: #1E293B; }}
.key-list {{ margin: 0; padding-left: 18px; font-size: 13px; }}
.key-list li {{ margin-bottom: 4px; }}
.code-box {{
  background: #141824;
  color: #E2E8F0;
  padding: 12px 14px;
  border-radius: 12px;
  font-size: 12px;
  margin-top: 10px;
  white-space: pre-wrap;
}}
table {{
  width: 100%;
  border-collapse: collapse;
  margin-top: 8px;
  font-size: 12.8px;
}}
th {{
  background: var(--ink);
  color: #FFFFFF;
  text-align: left;
  padding: 9px 12px;
}}
th:first-child {{ border-radius: 10px 0 0 0; }}
th:last-child {{ border-radius: 0 10px 0 0; }}
td {{
  padding: 9px 12px;
  border-bottom: 1px solid var(--border);
}}
tr:nth-child(even) td {{ background: var(--bg-cream); }}
.chuleta-wrap {{
  background: var(--emerald-soft);
  border: 2px solid #A7F3D0;
  border-radius: 20px;
  padding: 16px 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  page-break-inside: avoid;
}}
.chuleta-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 8px;
}}
.chuleta-item {{
  background: #FFFFFF;
  border: 1px solid #A7F3D0;
  border-radius: 10px;
  padding: 7px 10px;
  font-size: 12.2px;
  font-weight: 600;
  display: flex;
  gap: 7px;
}}
.check {{ color: var(--emerald); font-weight: 800; }}
</style>
</head>
<body>
  <header class="header-banner">
    <div>
      <div class="brand-row">
        <img src="{logo_uri}" alt="TecnoCore Logo">
        <span class="pill mono">TECNOCORE ACADEMIA · TEMA {tema['numero']}</span>
      </div>
      <h1>{tema['titulo']}</h1>
      <p class="subtitle">{ap.get('introduccion', '')}</p>
    </div>
    <div class="alex-box">{alex_header}</div>
  </header>

  <div class="analogia-box">
    <div class="alex-mini">{alex_analogia}</div>
    <div>
      <div class="analogia-tag mono">💡 ANALOGÍA VISUAL DE PROFE ALEX</div>
      <h3 class="editorial">{ap.get('analogia_maestra', {}).get('titulo', '')}</h3>
      <p style="margin:0;font-size:13px;">{ap.get('analogia_maestra', {}).get('explicacion', '')}</p>
      <div class="speech-bubble">💬 “{ap.get('analogia_maestra', {}).get('consejo_alex', '')}”</div>
    </div>
  </div>

  {secciones_html}

  <div class="card">
    <div class="sec-badge mono">ESQUEMA RÁPIDO DE REPASO</div>
    <h2>Tabla Comparativa Clave</h2>
    <table>
      <thead><tr>{ths}</tr></thead>
      <tbody>{trs}</tbody>
    </table>
  </div>

  <div class="chuleta-wrap">
    <div style="flex:1;">
      <div class="mono" style="font-size:11px;font-weight:700;color:var(--emerald);">🏆 CHULETA EXPRESS DE EXAMEN</div>
      <h3 style="margin:2px 0 4px;font-size:17px;">Lo que nunca se te puede olvidar</h3>
      <div class="chuleta-grid">{chuleta}</div>
    </div>
    <div class="alex-mini">{alex_cierre}</div>
  </div>
</body>
</html>"""


def html_boletin_retos_pdf(
    curso: Dict[str, Any],
    tema: Dict[str, Any],
    paquete: Dict[str, Any],
    logo_uri: str,
) -> str:
    bol = paquete["boletin_retos"]
    alex_intro = svg_alex_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="bol-head")
    alex_tip = svg_alex_estatico(logo_uri, pose="pensando", expresion="sonrisa", uid="bol-tip")

    retos_html = ""
    soluciones_html = ""
    for r in bol.get("retos", []):
        num = r.get("numero", 1)
        nivel = r.get("nivel", "Práctica")
        color_lvl = "#059669" if num <= 3 else ("#2563EB" if num <= 7 else "#D97706")
        retos_html += f"""
        <div class="reto-card">
          <div class="reto-top">
            <span class="reto-num mono">RETO #{num:02d}</span>
            <span class="reto-lvl mono" style="color:{color_lvl};border-color:{color_lvl};">{nivel.upper()}</span>
          </div>
          <h3>{r.get('titulo', '')}</h3>
          <p>{r.get('enunciado', '')}</p>
          <div class="pista-row">
            <span class="mono" style="font-weight:700;color:#D97706;">💡 Pista de Alex:</span>
            <span>{r.get('pista_alex', '')}</span>
          </div>
        </div>
        """
        soluciones_html += f"""
        <div class="sol-item">
          <strong class="mono" style="color:#2563EB;">#{num:02d} · {r.get('titulo', '')}:</strong>
          <span>{r.get('solucion', '')}</span>
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
@page {{ size: A4; margin: 14mm; }}
.top-box {{
  background: var(--bg-card);
  border: 2px solid var(--border);
  border-radius: 22px;
  padding: 18px 22px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}}
.brand {{
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}}
.brand img {{
  width: 42px;
  height: 42px;
  border-radius: 10px;
  object-fit: contain;
  border: 1.5px solid var(--border);
  padding: 3px;
  background: #fff;
}}
.badge {{
  background: var(--amber-soft);
  color: var(--amber);
  font-weight: 700;
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 999px;
}}
h1 {{ margin: 4px 0; font-size: 22px; }}
.reto-card {{
  background: var(--bg-card);
  border: 1.6px solid var(--border);
  border-radius: 16px;
  padding: 13px 16px;
  margin-bottom: 11px;
  page-break-inside: avoid;
}}
.reto-top {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
}}
.reto-num {{ font-weight: 800; font-size: 12px; color: var(--ink); }}
.reto-lvl {{
  font-size: 10px;
  font-weight: 700;
  border: 1.5px solid;
  padding: 2px 8px;
  border-radius: 999px;
}}
.reto-card h3 {{ margin: 2px 0 5px; font-size: 15px; }}
.reto-card p {{ margin: 0 0 8px; font-size: 12.8px; color: #334155; }}
.pista-row {{
  background: var(--bg-sand);
  border-radius: 10px;
  padding: 6px 10px;
  font-size: 12px;
}}
.sol-section {{
  page-break-before: always;
  background: var(--bg-card);
  border: 2px solid var(--border);
  border-radius: 20px;
  padding: 18px 20px;
}}
.sol-header {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 2px solid var(--bg-sand);
  padding-bottom: 10px;
  margin-bottom: 12px;
}}
.sol-item {{
  font-size: 12.4px;
  padding: 7px 0;
  border-bottom: 1px dashed var(--border);
}}
</style>
</head>
<body>
  <div class="top-box">
    <div>
      <div class="brand">
        <img src="{logo_uri}" alt="TecnoCore">
        <span class="badge mono">BOLETÍN DE 10 RETOS PRÁCTICOS · TEMA {tema['numero']}</span>
      </div>
      <h1>{tema['titulo']}</h1>
      <p style="margin:0;font-size:13px;color:var(--ink-soft);">{bol.get('introduccion', '')}</p>
    </div>
    <div style="width:112px;height:142px;flex-shrink:0;">{alex_intro}</div>
  </div>

  {retos_html}

  <div class="sol-section">
    <div class="sol-header">
      <div>
        <div class="mono" style="font-size:11px;font-weight:700;color:var(--emerald);">SOLUCIONARIO OFICIAL TECNOCORE</div>
        <h2 style="margin:2px 0 0;font-size:19px;">Soluciones comentadas por Profe Alex</h2>
      </div>
      <div style="width:86px;height:110px;">{alex_tip}</div>
    </div>
    {soluciones_html}
  </div>
</body>
</html>"""


def html_miniatura_png(
    curso: Dict[str, Any],
    tema: Dict[str, Any],
    paquete: Dict[str, Any],
    logo_uri: str,
) -> str:
    """
    Miniatura 1280x720 estilo Neo-Editorial luminoso con el logo oficial de TecnoCore
    arriba y estampado en el pecho de Alex mientras señala el título principal.
    """
    alex_thumb = svg_alex_estatico(logo_uri, pose="senalando_izquierda", expresion="entusiasta", uid="thumb")
    titulo_corto = paquete.get("titulo_corto_miniatura") or tema["titulo"]
    etiqueta = paquete.get("etiqueta_miniatura") or f"TEMA {tema['numero']} · TECNOCORE"
    apartados = tema.get("apartados_clave", [])[:3]
    pills = "".join(f'<span class="topic-pill">{a}</span>' for a in apartados)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
body {{
  width: 1280px;
  height: 720px;
  overflow: hidden;
  background: radial-gradient(circle at 78% 45%, #FFFDF9 0%, #FBF9F5 48%, #EFE9DC 100%);
  position: relative;
  display: flex;
  align-items: center;
  padding: 54px 64px;
}}
.grid-bg {{
  position: absolute;
  inset: 0;
  background-image: linear-gradient(to right, rgba(20,24,36,0.04) 1px, transparent 1px),
                    linear-gradient(to bottom, rgba(20,24,36,0.04) 1px, transparent 1px);
  background-size: 48px 48px;
}}
.left-col {{
  position: relative;
  z-index: 2;
  width: 740px;
}}
.brand-chip {{
  display: inline-flex;
  align-items: center;
  gap: 14px;
  background: #FFFFFF;
  border: 2.5px solid var(--border);
  border-radius: 18px;
  padding: 10px 20px;
  box-shadow: 0 10px 25px rgba(20,24,36,0.07);
  margin-bottom: 24px;
}}
.brand-chip img {{
  width: 48px;
  height: 48px;
  object-fit: contain;
}}
.brand-chip span {{
  font-weight: 800;
  font-size: 18px;
  letter-spacing: 0.04em;
  color: var(--blue);
}}
h1 {{
  font-size: 66px;
  line-height: 1.06;
  font-weight: 800;
  margin: 0 0 18px;
  letter-spacing: -0.02em;
}}
.editorial-accent {{
  font-family: 'Fraunces', serif;
  font-style: italic;
  color: var(--blue);
}}
.sub {{
  font-size: 24px;
  color: var(--ink-soft);
  font-weight: 600;
  margin: 0 0 26px;
}}
.pills-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}}
.topic-pill {{
  background: var(--ink);
  color: #FFFFFF;
  font-size: 17px;
  font-weight: 700;
  padding: 10px 18px;
  border-radius: 12px;
}}
.right-alex {{
  position: absolute;
  right: 36px;
  bottom: -18px;
  width: 460px;
  height: 600px;
  z-index: 3;
  filter: drop-shadow(0 20px 32px rgba(20,24,36,0.14));
}}
</style>
</head>
<body>
  <div class="grid-bg"></div>
  <div class="left-col">
    <div class="brand-chip">
      <img src="{logo_uri}" alt="TecnoCore">
      <span class="mono">{etiqueta}</span>
    </div>
    <h1>{titulo_corto}</h1>
    <p class="sub">{tema.get('subtitulo', curso.get('titulo', ''))}</p>
    <div class="pills-row">{pills}</div>
  </div>
  <div class="right-alex">{alex_thumb}</div>
</body>
</html>"""


# ==============================================================================
# 7. ESTUDIO MOTION GRAPHICS 2D (HTML5 + CSS3 + GSAP + RIG ARTICULADO ALEX)
# ==============================================================================

def html_escena_video_2d(
    tema: Dict[str, Any],
    escena: Dict[str, Any],
    total_escenas: int,
    duracion_seg: float,
    fps: int,
    logo_uri: str,
) -> str:
    """
    Construye el HTML5 + CSS3 + GSAP determinista (controlado por window.seekToFrame)
    con estética Neo-Editorial luminosa, escenario abierto sin pizarra, Alex
    articulado moviéndose por la pantalla con el logo oficial de TecnoCore en su
    pecho, expresiones dinámicas y subtítulos karaoke sincronizados.
    """
    num_escena = int(escena.get("numero", 1))
    tipo = escena.get("tipo_escena", "tienda_intro")
    titulo_tema_corto = tema["titulo"]
    if len(titulo_tema_corto) > 46:
        titulo_tema_corto = titulo_tema_corto[:45].rstrip() + "…"

    escena_json = json.dumps(escena, ensure_ascii=False)
    total_frames = max(1, int(math.ceil(duracion_seg * fps)))

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<style>
{CSS_NEO_EDITORIAL_BASE}
html, body {{
  width: 1920px;
  height: 1080px;
  overflow: hidden;
  background: radial-gradient(circle at 50% 35%, #FFFDF9 0%, #FBF9F5 55%, #EFE9DC 100%);
}}
#stage {{
  position: relative;
  width: 1920px;
  height: 1080px;
  overflow: hidden;
}}
/* Cuadrícula arquitectónica sutil */
.studio-grid {{
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(to right, rgba(20,24,36,0.035) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(20,24,36,0.035) 1px, transparent 1px);
  background-size: 64px 64px;
}}
/* Suelo cálido minimalista */
.studio-floor {{
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 195px;
  background: linear-gradient(180deg, #F2ECE0 0%, #E7DFCE 100%);
  border-top: 2px solid #DFD6C5;
}}
/* Cabecera limpia sin recortar títulos */
.hud-top {{
  position: absolute;
  top: 34px;
  left: 48px;
  right: 48px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  z-index: 30;
}}
.brand-pill {{
  display: flex;
  align-items: center;
  gap: 16px;
  background: rgba(255,255,255,0.92);
  border: 2px solid var(--border);
  border-radius: 20px;
  padding: 10px 22px;
  box-shadow: 0 8px 24px rgba(20,24,36,0.06);
}}
.brand-pill img {{
  width: 46px;
  height: 46px;
  object-fit: contain;
}}
.hud-title {{
  font-size: 21px;
  font-weight: 800;
  color: var(--ink);
}}
.hud-sub {{
  font-size: 13px;
  font-weight: 700;
  color: var(--blue);
}}
.scene-counter {{
  background: var(--ink);
  color: #FFFFFF;
  font-size: 18px;
  font-weight: 700;
  padding: 12px 22px;
  border-radius: 16px;
}}

/* Titular cinético abierto */
.kinetic-header {{
  position: absolute;
  top: 136px;
  left: 84px;
  max-width: 1120px;
  z-index: 15;
}}
.kinetic-kicker {{
  display: inline-block;
  background: var(--blue-soft);
  color: var(--blue);
  border: 1.5px solid #BFDBFE;
  font-size: 16px;
  font-weight: 800;
  padding: 6px 16px;
  border-radius: 999px;
  margin-bottom: 12px;
}}
.kinetic-h1 {{
  margin: 0;
  font-size: 56px;
  line-height: 1.08;
  font-weight: 800;
  letter-spacing: -0.02em;
}}

/* Zona de utilería / elementos abiertos en el estudio */
#props-layer {{
  position: absolute;
  inset: 0;
  z-index: 12;
}}
.open-card {{
  position: absolute;
  background: #FFFFFF;
  border: 2.5px solid var(--border);
  border-radius: 26px;
  padding: 28px 32px;
  box-shadow: 0 18px 40px rgba(20,24,36,0.08);
}}
.storefront {{
  position: absolute;
  left: 90px;
  bottom: 195px;
  width: 560px;
  height: 430px;
  background: #FFFFFF;
  border: 3px solid var(--ink);
  border-radius: 28px 28px 0 0;
  box-shadow: 0 20px 45px rgba(20,24,36,0.1);
  overflow: hidden;
}}
.store-awning {{
  height: 76px;
  background: repeating-linear-gradient(90deg, #2563EB 0 56px, #1D4ED8 56px 112px);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  color: #FFFFFF;
  font-weight: 800;
  font-size: 24px;
  letter-spacing: 0.06em;
}}
.store-window {{
  margin: 28px;
  height: 285px;
  background: linear-gradient(135deg, #EFF6FF 0%, #DBEAFE 100%);
  border: 2.5px solid #93C5FD;
  border-radius: 18px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
}}
.ram-prop {{
  position: absolute;
  left: 260px;
  bottom: 215px;
  width: 340px;
  height: 118px;
  background: linear-gradient(135deg, #059669 0%, #047857 100%);
  border: 3px solid #064E3B;
  border-radius: 18px;
  color: #FFFFFF;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  box-shadow: 0 16px 32px rgba(5,150,105,0.25);
}}
.ram-pins {{
  position: absolute;
  bottom: -10px;
  left: 24px;
  right: 24px;
  height: 12px;
  background: repeating-linear-gradient(90deg, #FBBF24 0 14px, transparent 14px 20px);
}}
.slot-target {{
  position: absolute;
  left: 980px;
  bottom: 205px;
  width: 390px;
  height: 145px;
  border: 3.5px dashed #2563EB;
  background: rgba(37,99,235,0.06);
  border-radius: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 800;
  font-size: 22px;
  color: var(--blue);
}}
.terminal-float {{
  position: absolute;
  left: 110px;
  top: 320px;
  width: 960px;
  background: #141824;
  color: #F8FAFC;
  border-radius: 24px;
  padding: 28px 34px;
  box-shadow: 0 24px 50px rgba(20,24,36,0.22);
}}
.term-dots {{
  display: flex;
  gap: 10px;
  margin-bottom: 18px;
}}
.term-dots span {{
  width: 14px;
  height: 14px;
  border-radius: 50%;
}}
.code-line {{
  font-size: 27px;
  line-height: 1.65;
  padding: 4px 12px;
  border-radius: 10px;
}}
.code-line.active {{
  background: rgba(56,189,248,0.18);
  color: #38BDF8;
}}

/* Capa de Alex (personaje 2D articulado móvil) */
#alex-actor {{
  position: absolute;
  left: 1280px;
  bottom: 175px;
  width: 340px;
  height: 450px;
  z-index: 20;
  transform-origin: 50% 95%;
}}

/* Subtítulos karaoke limpios abajo */
.caption-bar {{
  position: absolute;
  left: 160px;
  right: 160px;
  bottom: 42px;
  background: rgba(20,24,36,0.94);
  color: #FFFFFF;
  border-radius: 22px;
  padding: 20px 36px;
  text-align: center;
  font-size: 30px;
  font-weight: 700;
  line-height: 1.35;
  z-index: 40;
  box-shadow: 0 14px 34px rgba(20,24,36,0.22);
}}
.caption-highlight {{
  color: #FBBF24;
}}
</style>
</head>
<body>
<div id="stage">
  <div class="studio-grid"></div>
  <div class="studio-floor"></div>

  <!-- HUD Superior -->
  <div class="hud-top">
    <div class="brand-pill">
      <img src="{logo_uri}" alt="TecnoCore Logo">
      <div>
        <div class="hud-sub mono">TECNOCORE ACADEMIA · TEMA {tema['numero']}</div>
        <div class="hud-title">{titulo_tema_corto}</div>
      </div>
    </div>
    <div class="scene-counter mono">ESCENA {num_escena:02d} / {total_escenas:02d}</div>
  </div>

  <!-- Titular cinético abierto -->
  <div class="kinetic-header" id="kinetic-header">
    <div class="kinetic-kicker mono">{escena.get('subtitulo_escena', '').upper()}</div>
    <h1 class="kinetic-h1">{escena.get('titulo_escena', '')}</h1>
  </div>

  <!-- Escenario abierto donde aparecen los elementos -->
  <div id="props-layer"></div>

  <!-- Personaje 2D Articulado: Alex con Logo Oficial TecnoCore en el pecho -->
  <div id="alex-actor">
    <svg id="alex-svg" viewBox="0 0 220 290" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <clipPath id="clip-alex-chest">
          <rect x="97" y="143" width="26" height="26" rx="6"/>
        </clipPath>
      </defs>
      <ellipse id="alex-shadow" cx="110" cy="276" rx="52" ry="9" fill="rgba(20,24,36,0.16)"/>

      <!-- Pierna Izquierda -->
      <g id="leg-l">
        <rect x="88" y="196" width="17" height="58" rx="8.5" fill="#1E293B"/>
        <path d="M82 252 h25 a7 7 0 0 1 7 7 v7 H77 a5 5 0 0 1 -5 -5 a9 9 0 0 1 10 -9 z" fill="#FFFFFF" stroke="#141824" stroke-width="2.5"/>
        <line x1="77" y1="262" x2="112" y2="262" stroke="#2563EB" stroke-width="2.5"/>
      </g>

      <!-- Pierna Derecha -->
      <g id="leg-r">
        <rect x="115" y="196" width="17" height="58" rx="8.5" fill="#1E293B"/>
        <path d="M113 252 h25 a9 9 0 0 1 10 9 a5 5 0 0 1 -5 5 h-37 v-7 a7 7 0 0 1 7 -7 z" fill="#FFFFFF" stroke="#141824" stroke-width="2.5"/>
        <line x1="114" y1="262" x2="147" y2="262" stroke="#2563EB" stroke-width="2.5"/>
      </g>

      <!-- Torso y Brazos -->
      <g id="alex-torso">
        <!-- Brazo Izquierdo -->
        <g id="arm-l">
          <rect x="65" y="128" width="18" height="40" rx="9" fill="#141824"/>
          <g id="forearm-l">
            <rect x="67" y="160" width="14" height="34" rx="7" fill="#F4C29F"/>
            <circle cx="74" cy="196" r="8" fill="#F4C29F"/>
          </g>
        </g>

        <!-- Camiseta negra -->
        <path d="M76 126 C76 118, 144 118, 144 126 L140 204 C140 209, 80 209, 80 204 Z" fill="#141824"/>
        <path d="M98 120 Q110 131 122 120" stroke="#334155" stroke-width="2.5" fill="none"/>

        <!-- LOGO OFICIAL TECNOCORE EN EL PECHO DE ALEX -->
        <rect x="95" y="141" width="30" height="30" rx="7" fill="#FFFFFF" fill-opacity="0.96"/>
        <image href="{logo_uri}" x="97" y="143" width="26" height="26" preserveAspectRatio="xMidYMid meet" clip-path="url(#clip-alex-chest)"/>

        <!-- Brazo Derecho -->
        <g id="arm-r">
          <rect x="137" y="128" width="18" height="40" rx="9" fill="#141824"/>
          <g id="forearm-r">
            <rect x="139" y="160" width="14" height="34" rx="7" fill="#F4C29F"/>
            <circle cx="146" cy="195" r="7.5" fill="#F4C29F"/>
            <rect x="143" y="197" width="6" height="14" rx="3" fill="#F4C29F"/>
          </g>
        </g>

        <!-- Cabeza -->
        <g id="alex-head">
          <rect x="102" y="104" width="16" height="18" rx="7" fill="#E5AE86"/>
          <circle cx="81" cy="82" r="7" fill="#E5AE86"/>
          <circle cx="139" cy="82" r="7" fill="#E5AE86"/>
          <rect x="83" y="46" width="54" height="62" rx="26" fill="#F4C29F"/>
          <ellipse cx="92" cy="86" rx="5" ry="3" fill="#FB7185" fill-opacity="0.35"/>
          <ellipse cx="128" cy="86" rx="5" ry="3" fill="#FB7185" fill-opacity="0.35"/>
          <!-- Pelo -->
          <path d="M81 70 C79 42, 102 32, 124 38 C139 42, 143 56, 139 70 C137 56, 128 50, 114 51 C99 52, 87 57, 81 70 Z" fill="#1E1B18"/>
          <path d="M96 39 C106 29, 126 31, 133 43 C121 40, 107 41, 96 39 Z" fill="#292524"/>
          <!-- Cejas -->
          <path id="brow-l" d="M91 69 Q98 66 104 69" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>
          <path id="brow-r" d="M116 69 Q122 66 129 69" stroke="#1E1B18" stroke-width="3" fill="none" stroke-linecap="round"/>
          <!-- Ojos -->
          <g id="alex-eyes">
            <rect x="94" y="73" width="7" height="10" rx="3.5" fill="#141824"/>
            <circle cx="96" cy="75.5" r="1.6" fill="#FFFFFF"/>
            <rect x="119" y="73" width="7" height="10" rx="3.5" fill="#141824"/>
            <circle cx="121" cy="75.5" r="1.6" fill="#FFFFFF"/>
          </g>
          <!-- Boca lip-sync -->
          <ellipse id="alex-mouth" cx="110" cy="94" rx="7" ry="3" fill="#7F1D1D"/>
          <!-- Gotas de sudor (visibles al arrastrar peso) -->
          <path id="sweat-drop" d="M146 56 C146 56, 152 65, 146 69 C140 65, 146 56, 146 56 Z" fill="#38BDF8" opacity="0"/>
        </g>
      </g>
    </svg>
  </div>

  <!-- Subtítulos Karaoke -->
  <div class="caption-bar" id="caption-bar"></div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js"></script>
<script>
const ESCENA = {escena_json};
const LOGO_URI = "{logo_uri}";
const FPS = {fps};
const TOTAL_FRAMES = {total_frames};
const DURACION = {duracion_seg:.3f};

const propsLayer = document.getElementById("props-layer");
const captionBar = document.getElementById("caption-bar");
const palabras = ESCENA.narracion.split(/\\s+/).filter(Boolean);

// Construir escenario dinámico según el tipo de escena
function construirEscenario() {{
  const t = ESCENA.tipo_escena;
  if (t === "tienda_intro") {{
    propsLayer.innerHTML = `
      <div class="storefront" id="prop-store">
        <div class="store-awning">
          <img src="${{LOGO_URI}}" style="width:36px;height:36px;background:#fff;border-radius:8px;padding:2px;">
          <span>TIENDA TECNOCORE</span>
        </div>
        <div class="store-window">
          <div style="font-size:28px;font-weight:800;color:#1E3A8A;">¡BIENVENIDO AL TALLER!</div>
          <div style="font-size:19px;color:#3B82F6;font-weight:600;">Aprende viendo, tocando y creando</div>
        </div>
      </div>
    `;
  }} else if (t === "arrastre_componente") {{
    propsLayer.innerHTML = `
      <div class="slot-target" id="prop-slot">⚡ ENCAJA AQUÍ EL MÓDULO</div>
      <div class="ram-prop" id="prop-ram">
        <div style="font-size:28px;font-weight:800;">${{ESCENA.pieza_arrastre || 'MÓDULO CLAVE'}}</div>
        <div class="mono" style="font-size:15px;opacity:0.9;">ALTA VELOCIDAD · TECNOCORE</div>
        <div class="ram-pins"></div>
      </div>
    `;
  }} else if (t === "comparativa_abierta") {{
    propsLayer.innerHTML = `
      <div class="open-card" id="card-izq" style="left:110px;top:340px;width:500px;border-color:#2563EB;">
        <div class="mono" style="color:#2563EB;font-weight:800;font-size:16px;margin-bottom:8px;">BLOQUE A</div>
        <div style="font-size:34px;font-weight:800;margin-bottom:10px;">${{ESCENA.etiqueta_izq}}</div>
        <div style="font-size:22px;color:#475569;">${{ESCENA.detalle_izq}}</div>
      </div>
      <div class="open-card" id="card-der" style="left:660px;top:340px;width:500px;border-color:#059669;">
        <div class="mono" style="color:#059669;font-weight:800;font-size:16px;margin-bottom:8px;">BLOQUE B</div>
        <div style="font-size:34px;font-weight:800;margin-bottom:10px;">${{ESCENA.etiqueta_der}}</div>
        <div style="font-size:22px;color:#475569;">${{ESCENA.detalle_der}}</div>
      </div>
    `;
  }} else if (t === "terminal_viva") {{
    const lineas = (ESCENA.lineas_codigo || ["# TecnoCore", "listo = True"]).map(
      (l, i) => `<div class="code-line mono" id="cline-${{i}}">${{l}}</div>`
    ).join("");
    propsLayer.innerHTML = `
      <div class="terminal-float" id="prop-term">
        <div class="term-dots">
          <span style="background:#EF4444;"></span>
          <span style="background:#F59E0B;"></span>
          <span style="background:#10B981;"></span>
        </div>
        ${{lineas}}
      </div>
    `;
  }} else if (t === "cierre_epico") {{
    propsLayer.innerHTML = `
      <div class="open-card" id="prop-seal" style="left:180px;top:325px;width:940px;display:flex;align-items:center;gap:32px;border-color:#059669;background:#ECFDF5;">
        <img src="${{LOGO_URI}}" style="width:130px;height:130px;background:#fff;border-radius:24px;padding:12px;border:2px solid #A7F3D0;">
        <div>
          <div class="mono" style="color:#059669;font-weight:800;font-size:18px;">🏆 ¡LECCIÓN DOMINADA!</div>
          <div style="font-size:38px;font-weight:800;margin:6px 0;">Siguiente paso: Boletín de 10 Retos</div>
          <div style="font-size:21px;color:#065F46;">Pon a prueba lo que acabas de ver con Alex</div>
        </div>
      </div>
    `;
  }} else {{
    // analogia_visual o flujo_conectado: 3 nodos abiertos conectados
    const nodos = (ESCENA.nodos || []).slice(0, 3);
    const cards = nodos.map((n, idx) => `
      <div class="open-card" id="nodo-${{idx}}" style="left:${{100 + idx * 385}}px;top:365px;width:345px;">
        <div class="mono" style="color:#2563EB;font-weight:800;font-size:16px;margin-bottom:6px;">PASO 0${{idx + 1}}</div>
        <div style="font-size:28px;font-weight:800;margin-bottom:8px;">${{n.titulo}}</div>
        <div style="font-size:19px;color:#475569;">${{n.desc}}</div>
      </div>
    `).join("");
    propsLayer.innerHTML = cards;
  }}
}}

construirEscenario();

// Timeline maestro GSAP pausado para render determinista frame a frame
const tl = gsap.timeline({{ paused: true }});

// Entrada titular
tl.from("#kinetic-header", {{ y: -28, opacity: 0, duration: 0.7, ease: "power3.out" }}, 0);

// Movimiento y actuación de Alex según coreografía
if (ESCENA.tipo_escena === "tienda_intro") {{
  gsap.set("#alex-actor", {{ left: 1620 }});
  tl.to("#alex-actor", {{ left: 1180, duration: 2.2, ease: "power2.out" }}, 0.2)
    .to("#arm-l", {{ rotation: 115, svgOrigin: "74 134", duration: 0.45 }}, 2.4)
    .to("#arm-l", {{ rotation: 85, svgOrigin: "74 134", duration: 0.35, yoyo: true, repeat: 3 }}, 2.85)
    .to("#alex-actor", {{ y: -65, duration: 0.35, yoyo: true, repeat: 1, ease: "power2.out" }}, 4.5);
}} else if (ESCENA.tipo_escena === "arrastre_componente") {{
  gsap.set("#alex-actor", {{ left: 580 }});
  tl.to("#arm-l", {{ rotation: 58, svgOrigin: "74 134", duration: 0.4 }}, 0.4)
    .to("#sweat-drop", {{ opacity: 1, y: 12, duration: 0.6, repeat: 5, yoyo: true }}, 1.0)
    .to(["#prop-ram", "#alex-actor"], {{ x: 720, duration: 3.4, ease: "power1.inOut" }}, 1.0)
    .to("#sweat-drop", {{ opacity: 0, duration: 0.2 }}, 4.5)
    .to("#prop-slot", {{ borderColor: "#059669", backgroundColor: "#ECFDF5", color: "#059669", duration: 0.3 }}, 4.5)
    .to("#alex-actor", {{ y: -70, duration: 0.35, yoyo: true, repeat: 1 }}, 4.8);
}} else if (ESCENA.tipo_escena === "cierre_epico") {{
  gsap.set("#alex-actor", {{ left: 1260 }});
  tl.from("#prop-seal", {{ scale: 0.88, opacity: 0, duration: 0.7, ease: "back.out(1.6)" }}, 0.4)
    .to("#arm-l", {{ rotation: 125, svgOrigin: "74 134", duration: 0.5 }}, 0.8)
    .to("#arm-r", {{ rotation: -125, svgOrigin: "146 134", duration: 0.5 }}, 0.8)
    .to("#alex-actor", {{ y: -80, duration: 0.4, yoyo: true, repeat: 3, ease: "power2.out" }}, 1.2);
}} else {{
  // Alex señalando dinámicamente los elementos en el estudio abierto
  gsap.set("#alex-actor", {{ left: 1290 }});
  tl.to("#arm-l", {{ rotation: 62, svgOrigin: "74 134", duration: 0.5 }}, 0.5)
    .to("#alex-eyes", {{ x: -4, duration: 0.3 }}, 0.5)
    .to("#alex-actor", {{ left: 1220, duration: 1.5, ease: "sine.inOut" }}, DURACION * 0.45)
    .to("#alex-actor", {{ y: -38, duration: 0.3, yoyo: true, repeat: 1 }}, DURACION * 0.72);
}}

// Animación de tarjetas/nodos presentes
["#card-izq", "#card-der", "#nodo-0", "#nodo-1", "#nodo-2", "#prop-term", "#prop-store"].forEach((sel, idx) => {{
  if (document.querySelector(sel)) {{
    tl.from(sel, {{ y: 36, opacity: 0, duration: 0.65, ease: "back.out(1.4)" }}, 0.35 + idx * 0.45);
  }}
}});

// Función llamada por Playwright para cada fotograma exacto
window.seekToFrame = function(frameIdx) {{
  const t = Math.min(DURACION, Math.max(0, frameIdx / FPS));
  tl.seek(t, false);

  // Sincronización labial orgánica con el ritmo de locución
  const boca = document.getElementById("alex-mouth");
  if (boca) {{
    const apertura = 2.5 + Math.abs(Math.sin(t * 14.5)) * 5.2;
    boca.setAttribute("ry", apertura.toFixed(2));
  }}

  // Respiración y balanceo sutil
  const torso = document.getElementById("alex-torso");
  if (torso) {{
    const dy = Math.sin(t * 3.2) * 2.2;
    torso.setAttribute("transform", `translate(0, ${{dy.toFixed(2)}})`);
  }}

  // Subtítulos tipo karaoke sincronizados por progreso de palabra
  if (palabras.length > 0) {{
    const prog = Math.min(0.999, t / Math.max(0.1, DURACION));
    const idxPalabra = Math.floor(prog * palabras.length);
    const ventana = 11;
    const bloqueInicio = Math.floor(idxPalabra / ventana) * ventana;
    const trozo = palabras.slice(bloqueInicio, bloqueInicio + ventana);
    const htmlCaps = trozo.map((w, i) => {{
      const globalIdx = bloqueInicio + i;
      return globalIdx === idxPalabra
        ? `<span class="caption-highlight">${{w}}</span>`
        : w;
    }}).join(" ");
    captionBar.innerHTML = htmlCaps;
  }}

  // Resaltado progresivo en terminal viva si existe
  const codeLines = document.querySelectorAll(".code-line");
  if (codeLines.length > 0) {{
    const activeLine = Math.min(codeLines.length - 1, Math.floor((t / DURACION) * codeLines.length));
    codeLines.forEach((el, i) => el.classList.toggle("active", i === activeLine));
  }}
}};

window.seekToFrame(0);
</script>
</body>
</html>"""


# ==============================================================================
# 8. MOTOR DE AUDIO (EDGE-TTS) Y RENDERIZADO PLAYWRIGHT + FFMPEG
# ==============================================================================

async def _sintetizar_audio_async(texto: str, ruta_mp3: Path, voz: str) -> None:
    import edge_tts
    communicate = edge_tts.Communicate(texto, voz)
    await communicate.save(str(ruta_mp3))


def generar_audio_escena(texto: str, ruta_mp3: Path, voz: str = TTS_VOICE) -> float:
    asyncio.run(_sintetizar_audio_async(texto, ruta_mp3, voz))
    # Obtener duración exacta con ffprobe
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(ruta_mp3),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(res.stdout.strip())


def detectar_codec_video() -> str:
    """Detecta si FFmpeg soporta aceleración AMD AMF (h264_amf) o usa libx264."""
    try:
        res = subprocess.run(["ffmpeg", "-encoders"], capture_output=True, text=True)
        if "h264_amf" in res.stdout:
            return "h264_amf"
    except Exception:
        pass
    return "libx264"


def renderizar_escena_worker(args: Tuple[int, str, str, str, float, int]) -> Tuple[int, str]:
    """
    Worker aislado (ejecutable en paralelo en los núcleos del Ryzen) que abre
    Chromium headless con Playwright, captura los fotogramas de la escena a FPS
    constante y los une con su audio MP3 mediante FFmpeg.
    """
    idx, html_str, ruta_mp3_str, ruta_mp4_escena_str, duracion, fps = args
    from playwright.sync_api import sync_playwright

    total_frames = max(1, int(math.ceil(duracion * fps)))
    codec = detectar_codec_video()

    with tempfile.TemporaryDirectory(prefix=f"tc_escena_{idx}_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        html_file = tmp_path / "escena.html"
        html_file.write_text(html_str, encoding="utf-8")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": VIDEO_WIDTH, "height": VIDEO_HEIGHT})
            page.goto(html_file.as_uri(), wait_until="networkidle")

            for f in range(total_frames):
                page.evaluate(f"window.seekToFrame({f})")
                frame_file = tmp_path / f"frame_{f:05d}.jpg"
                page.screenshot(path=str(frame_file), type="jpeg", quality=92)

            browser.close()

        cmd_ffmpeg = [
            "ffmpeg",
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(tmp_path / "frame_%05d.jpg"),
            "-i",
            ruta_mp3_str,
            "-c:v",
            codec,
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            ruta_mp4_escena_str,
        ]
        subprocess.run(cmd_ffmpeg, capture_output=True, check=True)

    return idx, ruta_mp4_escena_str


def renderizar_html_a_pdf_y_png(
    html_apuntes: str,
    ruta_apuntes_pdf: Path,
    html_boletin: str,
    ruta_boletin_pdf: Path,
    html_miniatura: str,
    ruta_miniatura_png: Path,
) -> None:
    """Renderiza los dos PDFs vectoriales y la miniatura 1280x720 en una sola sesión Chromium."""
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="tc_docs_") as tmp_dir:
        tmp = Path(tmp_dir)
        f_ap = tmp / "apuntes.html"
        f_bol = tmp / "boletin.html"
        f_min = tmp / "miniatura.html"
        f_ap.write_text(html_apuntes, encoding="utf-8")
        f_bol.write_text(html_boletin, encoding="utf-8")
        f_min.write_text(html_miniatura, encoding="utf-8")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            # 1. Apuntes PDF
            page = browser.new_page()
            page.goto(f_ap.as_uri(), wait_until="networkidle")
            page.pdf(path=str(ruta_apuntes_pdf), format="A4", print_background=True)

            # 2. Boletín de 10 retos PDF
            page.goto(f_bol.as_uri(), wait_until="networkidle")
            page.pdf(path=str(ruta_boletin_pdf), format="A4", print_background=True)

            # 3. Miniatura PNG 1280x720
            page.set_viewport_size({"width": 1280, "height": 720})
            page.goto(f_min.as_uri(), wait_until="networkidle")
            page.screenshot(path=str(ruta_miniatura_png), type="png")

            browser.close()


def concatenar_escenas_mp4(rutas_escenas: List[str], ruta_final_mp4: Path) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f_list:
        for r in rutas_escenas:
            ruta_escapada = str(Path(r).resolve()).replace("\\", "/")
            f_list.write(f"file '{ruta_escapada}'\n")
        list_path = f_list.name

    try:
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            list_path,
            "-c",
            "copy",
            str(ruta_final_mp4),
        ]
        subprocess.run(cmd, capture_output=True, check=True)
    finally:
        if os.path.exists(list_path):
            os.remove(list_path)


# ==============================================================================
# 9. PIPELINE PRINCIPAL DE GENERACIÓN DEL CURSO
# ==============================================================================

def procesar_curso(
    curso_id: int,
    solo_tema: Optional[int] = None,
    solo_pdf: bool = False,
    fps: int = VIDEO_FPS,
    workers: Optional[int] = None,
) -> None:
    log.info("====================================================================")
    log.info("  TECNOCORE ACADEMIA · GENERADOR DE CURSOS v9.0 (BLINDADO + 2D PRO)")
    log.info(f"  Curso ID: {curso_id}")
    log.info("====================================================================")

    logo_uri = cargar_logo_base64()
    max_workers = workers or min(4, max(1, (os.cpu_count() or 4) // 2))
    log.info(
        f"Preflight OK · Modelos pool: {len(MODELOS_GEMINI)} | Estudio 2D Neo-Editorial: ON | "
        f"FPS: {fps} | Workers paralelos: {max_workers}"
    )

    db = SupabaseTecnoCore(SUPABASE_URL, SUPABASE_KEY)
    rotator = GeminiRotatorBlindado(GEMINI_API_KEY, MODELOS_GEMINI)

    profesor_id = db.obtener_profesor_id()
    curso = db.obtener_curso(curso_id)
    db.actualizar_profesor_curso(curso_id, profesor_id)

    carpeta_curso = OUTPUT_ROOT / f"curso_{curso_id}"
    carpeta_curso.mkdir(parents=True, exist_ok=True)

    telemetria(5, "Preparando la hoja de ruta del curso con mucho cariño...")
    temas = planificar_temario_curso(rotator, curso)
    (carpeta_curso / "hoja_de_ruta.json").write_text(
        json.dumps(temas, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    telemetria(10, f"Hoja de ruta lista ({len(temas)} temas). ¡Empezamos!")

    if solo_tema is not None:
        temas = [t for t in temas if int(t["numero"]) == solo_tema]

    total_temas = len(temas)
    for idx_t, tema in enumerate(temas, start=1):
        num_t = int(tema["numero"])
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", tema["titulo"]).strip("_")[:45]
        carpeta_tema = carpeta_curso / f"Tema_{num_t}_{slug}"
        carpeta_tema.mkdir(parents=True, exist_ok=True)

        base_pct = 10 + int(((idx_t - 1) / max(1, total_temas)) * 85)
        telemetria(base_pct + 2, f"[{idx_t}/{total_temas}] Diseñando apuntes, 10 retos y guion 2D de '{tema['titulo']}'...")
        paquete = generar_paquete_leccion(rotator, curso, tema)
        (carpeta_tema / "contenido_generado.json").write_text(
            json.dumps(paquete, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        ruta_apuntes = carpeta_tema / f"Tema_{num_t}_Apuntes_TecnoCore.pdf"
        ruta_boletin = carpeta_tema / f"Tema_{num_t}_Boletin_10_Retos.pdf"
        ruta_miniatura = carpeta_tema / f"Tema_{num_t}_Miniatura.png"
        ruta_video = carpeta_tema / f"Tema_{num_t}_{slug}.mp4"

        telemetria(base_pct + 6, f"[{idx_t}/{total_temas}] Generando Apuntes PDF, Boletín 10 Retos y Miniatura con Alex y logo oficial...")
        html_ap = html_apuntes_pdf(curso, tema, paquete, logo_uri)
        html_bol = html_boletin_retos_pdf(curso, tema, paquete, logo_uri)
        html_min = html_miniatura_png(curso, tema, paquete, logo_uri)
        renderizar_html_a_pdf_y_png(
            html_ap, ruta_apuntes, html_bol, ruta_boletin, html_min, ruta_miniatura
        )

        if not solo_pdf:
            telemetria(base_pct + 10, f"[{idx_t}/{total_temas}] Grabando clase Motion 2D con Alex TecnoCore...")
            escenas = paquete["escenas_video"]
            tareas_render = []

            with tempfile.TemporaryDirectory(prefix=f"tc_audio_t{num_t}_") as tmp_audio_dir:
                tmp_aud = Path(tmp_audio_dir)
                for esc in escenas:
                    n_esc = int(esc["numero"])
                    mp3_file = tmp_aud / f"escena_{n_esc:02d}.mp3"
                    mp4_esc_file = tmp_aud / f"escena_{n_esc:02d}.mp4"
                    dur_audio = generar_audio_escena(esc["narracion"], mp3_file)
                    dur_video = dur_audio + 0.8
                    log.info(
                        f"   🎙️ [Escena {n_esc}/{len(escenas)}] '{esc['titulo_escena']}' -> "
                        f"Audio listo ({dur_audio:.1f}s)"
                    )
                    html_esc = html_escena_video_2d(
                        tema=tema,
                        escena=esc,
                        total_escenas=len(escenas),
                        duracion_seg=dur_video,
                        fps=fps,
                        logo_uri=logo_uri,
                    )
                    tareas_render.append(
                        (n_esc, html_esc, str(mp3_file), str(mp4_esc_file), dur_video, fps)
                    )

                log.info(f"   🎞️ Renderizando {len(tareas_render)} escenas en paralelo ({max_workers} workers)...")
                escenas_listas: Dict[int, str] = {}
                with ProcessPoolExecutor(max_workers=max_workers) as pool:
                    futuros = {pool.submit(renderizar_escena_worker, t): t[0] for t in tareas_render}
                    for fut in as_completed(futuros):
                        n_ok, path_ok = fut.result()
                        escenas_listas[n_ok] = path_ok
                        log.info(f"   ✅ [Escena {n_ok}/{len(tareas_render)}] Renderizada y sincronizada.")

                rutas_ordenadas = [escenas_listas[i] for i in sorted(escenas_listas.keys())]
                concatenar_escenas_mp4(rutas_ordenadas, ruta_video)

        db.guardar_tema_bd(
            curso_id=curso_id,
            numero_tema=num_t,
            titulo=tema["titulo"],
            resumen=tema.get("resumen", ""),
            rutas={
                "video": str(ruta_video) if not solo_pdf else "",
                "apuntes_pdf": str(ruta_apuntes),
                "boletin_pdf": str(ruta_boletin),
                "miniatura": str(ruta_miniatura),
            },
        )
        log.info(f"🎉 Tema {num_t} completado en: {carpeta_tema}")

    telemetria(100, f"¡Curso ID {curso_id} generado al 100% con el estilo oficial TecnoCore!")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="TecnoCore Academia · Generador de Cursos v9.0 (Neo-Editorial 2D)"
    )
    parser.add_argument("--curso-id", type=int, help="ID del curso en Supabase (o modo local)")
    parser.add_argument("--tema", type=int, default=None, help="Generar solo un número de tema concreto")
    parser.add_argument("--solo-pdf", action="store_true", help="Generar solo Apuntes PDF, Boletín y Miniatura")
    parser.add_argument("--fps", type=int, default=VIDEO_FPS, help="Fotogramas por segundo del vídeo (24 o 30)")
    parser.add_argument("--workers", type=int, default=None, help="Número de procesos paralelos de render")
    args = parser.parse_args()

    curso_id = args.curso_id
    if curso_id is None:
        raw = input("Introduce el ID del curso a generar: ").strip()
        curso_id = int(raw)

    procesar_curso(
        curso_id=curso_id,
        solo_tema=args.tema,
        solo_pdf=args.solo_pdf,
        fps=args.fps,
        workers=args.workers,
    )


if __name__ == "__main__":
    main()
