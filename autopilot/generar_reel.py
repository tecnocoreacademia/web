import asyncio
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont

# Rutas del proyecto (funciona tanto en Windows local como en GitHub Actions)
BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
SALIDA_DIR = BASE_DIR / "salida_reels"
SALIDA_DIR.mkdir(parents=True, exist_ok=True)

# Busca logo.png en la raíz del repositorio o dentro de autopilot/
LOGO_PATH = ROOT_DIR / "logo.png" if (ROOT_DIR / "logo.png").exists() else BASE_DIR / "logo.png"

WIDTH, HEIGHT = 1080, 1920
FPS = 24

# Voz viral natural en español (XimenaNeural suena súper humana y dinámica en TikTok/Shorts)
VOZ_IA = os.environ.get("TECNOCORE_VOZ_IA", "es-ES-XimenaNeural")


def cargar_fuente(tamano: int, mono: bool = False, negrita: bool = True):
    candidatas = (
        [
            r"C:\Windows\Fonts\consolab.ttf" if negrita else r"C:\Windows\Fonts\consola.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
        if mono
        else [
            r"C:\Windows\Fonts\segoeuib.ttf" if negrita else r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arialbd.ttf" if negrita else r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for ruta in candidatas:
        if os.path.exists(ruta):
            return ImageFont.truetype(ruta, tamano)
    return ImageFont.load_default()


def dividir_lineas(draw: ImageDraw.ImageDraw, texto: str, fuente, max_ancho: int) -> list[str]:
    palabras = str(texto or "").split()
    lineas, actual = [], ""
    for palabra in palabras:
        prueba = f"{actual} {palabra}".strip()
        bbox = draw.textbbox((0, 0), prueba, font=fuente)
        if bbox[2] - bbox[0] <= max_ancho:
            actual = prueba
        else:
            if actual:
                lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas


def pegar_logo(img: Image.Image, x: int, y: int, tamano: int):
    if not LOGO_PATH.exists():
        return
    logo = Image.open(LOGO_PATH).convert("RGBA")
    logo.thumbnail((tamano, tamano), Image.Resampling.LANCZOS)
    offset_x = x + (tamano - logo.width) // 2
    offset_y = y + (tamano - logo.height) // 2
    img.paste(logo, (offset_x, offset_y), logo)


# ==============================================================================
# GENERACIÓN DE GUION CON GEMINI (CONFIGURADO PARA ~55-60 SEGUNDOS)
# ==============================================================================

def obtener_modelos_gemini_activos(api_key: str) -> list[str]:
    res = requests.get(
        f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}",
        timeout=20,
    )
    if not res.ok:
        raise RuntimeError(f"Error al consultar modelos de Gemini ({res.status_code}): {res.text}")

    excluidos = ("omni", "live", "image", "audio", "tts", "embedding", "vision")
    modelos = res.json().get("models", [])
    validos = [
        m["name"]
        for m in modelos
        if "generateContent" in m.get("supportedGenerationMethods", [])
        and "flash" in m["name"].lower()
        and not any(bloqueado in m["name"].lower() for bloqueado in excluidos)
    ]

    prioridad = [
        "models/gemini-2.5-flash-lite",
        "models/gemini-2.5-flash",
        "models/gemini-2.0-flash",
        "models/gemini-2.0-flash-lite",
        "models/gemini-flash-latest",
        "models/gemini-1.5-flash",
    ]

    def clave_orden(nombre: str):
        if nombre in prioridad:
            return (0, prioridad.index(nombre), nombre)
        return (1, 999, nombre)

    validos.sort(key=clave_orden)
    if not validos:
        raise RuntimeError("No se encontró ningún modelo Flash estándar activo en tu API Key de Gemini.")
    return validos


def limpiar_json_gemini(texto: str) -> dict:
    limpio = texto.strip()
    limpio = re.sub(r"^```(?:json)?\s*", "", limpio)
    limpio = re.sub(r"\s*```$", "", limpio)
    return json.loads(limpio)


def generar_guion_gemini(tema_usuario: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Falta la variable de entorno GEMINI_API_KEY.")

    candidatos = obtener_modelos_gemini_activos(api_key)
    tema_texto = tema_usuario.strip() or "El comando de Bash en Linux que te salva la vida en prácticas y exámenes de ASIR y SMR"
    prompt = f"""
Eres Carlos, técnico superior ASIR y creador de TecnoCore Academia (academia española de Linux, Bash y FP SMR/ASIR).
Crea el guion y escenas para un vídeo vertical de TikTok / Reels / YouTube Shorts de 55 a 60 segundos sobre:
"{tema_texto}"

IMPORTANTE:
- El guion hablado ('guion_locucion') debe tener entre 135 y 155 palabras para durar exactamente 55-60 segundos con ritmo ágil, cercano, juvenil y súper claro.
- Empieza con un gancho brutal en los primeros 3 segundos, explica el error que comete todo el mundo, enseña el comando truco paso a paso, cuenta un caso real de examen o servidor, y cierra invitando al 'Curso Cero de Bash' de TecnoCore (6 bloques, 20 temas, 200 ejercicios guiados, oferta lanzamiento 99 euros frente a 144 euros habitual).

Devuelve SOLO un JSON válido con esta estructura exacta:
{{
  "tema_elegido": "Título corto del vídeo",
  "gancho_3s": "Frase directa e impactante para portada (máx 11 palabras)",
  "guion_locucion": "Texto hablado continuo de 135 a 155 palabras, natural y con mucha energía.",
  "escenas_terminal": [
    {{
      "titulo_bloque": "EL ERROR TÍPICO EN LINUX",
      "comando": "$ comando_lento_o_erroneo",
      "salida": "salida con fallo o pérdida de tiempo",
      "nota": "Por qué esto te hace suspender o perder horas"
    }},
    {{
      "titulo_bloque": "EL TRUCO PRO EN BASH",
      "comando": "$ comando_pro_rapido",
      "salida": "resultado limpio al instante",
      "nota": "Así lo resuelves en una sola línea"
    }}
  ],
  "claves_examen": [
    "Ahorra un 90% de tiempo en terminal real",
    "Pregunta clásica en exámenes de ASIR y SMR",
    "Cero errores manuales en servidores Linux"
  ],
  "youtube_shorts": {{
    "titulo": "Título SEO < 65 chars #Shorts",
    "descripcion": "Descripción completa con temario del Curso Cero de Bash en TecnoCore (99€ oferta vs 144€) y hashtags."
  }},
  "tiktok": {{
    "descripcion": "Copy corto con gancho + CTA a TecnoCore Academia + 5 hashtags"
  }}
}}
"""
    ultimo_error = "No se pudo obtener respuesta de Gemini."
    for ronda in range(2):
        for modelo in candidatos:
            url = f"https://generativelanguage.googleapis.com/v1beta/{modelo}:generateContent?key={api_key}"
            resp = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.75, "responseMimeType": "application/json"},
                },
                timeout=45,
            )
            if resp.ok:
                print(f"   → Usando modelo activo: {modelo}")
                raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return limpiar_json_gemini(raw)

            ultimo_error = f"Error {resp.status_code} en {modelo}: {resp.text}"
            if resp.status_code in (429, 404, 500, 502, 503, 504):
                print(f"   → {modelo} saturado o sin cuota ({resp.status_code}), saltando al siguiente...")
                continue
            raise RuntimeError(ultimo_error)

        if ronda == 0:
            time.sleep(2)

    raise RuntimeError(f"Ningún modelo Flash pudo responder ahora mismo.\nDetalle: {ultimo_error}")


def asegurar_guion_60s(plan: dict) -> str:
    """Si admin.html envió un guion corto (~30s), lo amplía de forma natural para alcanzar ~55-60s."""
    guion = str(plan.get("guion_locucion", "")).strip()
    palabras = guion.split()
    if len(palabras) >= 115:
        return guion

    escenas = plan.get("escenas_terminal", [])
    nota_extra = ""
    if escenas and isinstance(escenas, list):
        nota_extra = str(escenas[-1].get("nota", "")).strip()

    ampliacion = (
        f" {nota_extra} "
        "En exámenes prácticos de SMR y ASIR, o cuando administras un servidor Linux real bajo presión, "
        "dominar este tipo de comandos marca la diferencia entre quedarte bloqueado o resolverlo en segundos. "
        "Si quieres aprender Bash desde cero con ejemplos reales, tienes disponible el Curso Cero de Bash en TecnoCore Academia: "
        "seis bloques completos, veinte temas paso a paso y doscientos ejercicios guiados con diploma verificable, "
        "ahora mismo en oferta de lanzamiento por noventa y nueve euros en lugar de ciento cuarenta y cuatro. "
        "Guarda este vídeo para repasarlo antes de tu próxima práctica y entra hoy en TecnoCore."
    )
    return re.sub(r"\s+", " ", (guion + ampliacion)).strip()


# ==============================================================================
# SÍNTESIS DE VOZ VIRAL NATURAL + TIEMPOS EXACTOS POR PALABRA
# ==============================================================================

def limpiar_texto_para_voz(texto: str) -> str:
    """Convierte símbolos técnicos y monedas a lenguaje natural para que la voz suene humana."""
    t = str(texto or "").strip()
    t = t.replace("€", " euros").replace("%", " por ciento")
    t = t.replace("&&", " y ").replace("||", " o ").replace("|", " barra ")
    t = t.replace("~/", " tu carpeta personal ")
    t = re.sub(r"\s+", " ", t)
    return t


async def _sintetizar_edge(texto: str, voz: str, ruta_mp3: Path) -> list[dict]:
    try:
        comunicador = edge_tts.Communicate(texto, voz, rate="+7%", pitch="+2Hz", boundary="WordBoundary")
    except TypeError:
        comunicador = edge_tts.Communicate(texto, voz, rate="+7%")

    tiempos = []
    with open(ruta_mp3, "wb") as f_audio:
        async for chunk in comunicador.stream():
            if chunk["type"] == "audio":
                f_audio.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                inicio = round(chunk["offset"] / 10_000_000, 3)
                dur = round(chunk["duration"] / 10_000_000, 3)
                tiempos.append({
                    "palabra": chunk["text"],
                    "inicio": inicio,
                    "fin": round(inicio + dur, 3),
                })
    return tiempos


async def generar_audio_y_tiempos(texto: str, ruta_mp3: Path, ruta_tiempos: Path) -> tuple[float, list[dict]]:
    texto_voz = limpiar_texto_para_voz(texto)
    voces_a_probar = [VOZ_IA, "es-ES-XimenaNeural", "es-MX-DaliaNeural", "es-ES-ElviraNeural", "es-ES-AlvaroNeural"]
    voces_ordenadas = list(dict.fromkeys(voces_a_probar))

    tiempos = []
    for voz in voces_ordenadas:
        try:
            print(f"   🎙️ Generando locución natural con {voz}...")
            tiempos = await _sintetizar_edge(texto_voz, voz, ruta_mp3)
            if ruta_mp3.exists() and ruta_mp3.stat().st_size > 1500:
                break
        except Exception as e:
            print(f"   ⚠️ Aviso con {voz} ({e}), probando siguiente voz...")

    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(ruta_mp3)
    ]
    duracion = float(subprocess.check_output(cmd).decode().strip())

    if not tiempos:
        palabras = texto_voz.split()
        pesos = [max(2, len(p)) + (4 if p.endswith((",", ".", "!", "?")) else 0) for p in palabras]
        total_peso = max(1, sum(pesos))
        cursor = 0.0
        for p, w in zip(palabras, pesos):
            seg = (w / total_peso) * duracion
            tiempos.append({
                "palabra": p,
                "inicio": round(cursor, 3),
                "fin": round(cursor + seg, 3),
            })
            cursor += seg

    with open(ruta_tiempos, "w", encoding="utf-8") as f_json:
        json.dump(tiempos, f_json, ensure_ascii=False, indent=2)

    return duracion, tiempos


# ==============================================================================
# DIBUJITOS VECTORIALES ANIMADOS (PIL) PARA CADA ESCENA
# ==============================================================================

def dibujar_mascot_corebot(d: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    """Dibuja la mascota robot/mascota tech de TecnoCore con parpadeo, flotación y ondas."""
    bob = int(10 * math.sin(t * 4.5))
    cy = cy + bob

    # Ondas de antena pulsantes
    pulso = (t * 2.0) % 1.0
    r_onda = int(18 + pulso * 28)
    d.arc([cx - r_onda, cy - 155 - r_onda, cx + r_onda, cy - 155 + r_onda], 210, 330, fill="#38bdf8", width=3)

    # Antena
    d.line([(cx, cy - 95), (cx, cy - 145)], fill="#38bdf8", width=6)
    d.ellipse([cx - 11, cy - 162, cx + 11, cy - 140], fill="#fbbf24", outline="#ffffff", width=2)

    # Auriculares laterales
    d.rounded_rectangle([cx - 122, cy - 45, cx - 96, cy + 25], radius=12, fill="#0ea5e9", outline="#ffffff", width=2)
    d.rounded_rectangle([cx + 96, cy - 45, cx + 122, cy + 25], radius=12, fill="#0ea5e9", outline="#ffffff", width=2)

    # Cabeza redondeada
    d.rounded_rectangle([cx - 102, cy - 95, cx + 102, cy + 75], radius=38, fill="#0f294a", outline="#38bdf8", width=4)

    # Pantalla visor
    d.rounded_rectangle([cx - 80, cy - 68, cx + 80, cy + 32], radius=24, fill="#020617", outline="#1e3a5f", width=2)

    # Ojos con parpadeo cada 3 segundos
    parpadeo = (t % 3.2) > 3.05
    if parpadeo:
        d.line([(cx - 52, cy - 22), (cx - 22, cy - 22)], fill="#4ade80", width=6)
        d.line([(cx + 22, cy - 22), (cx + 52, cy - 22)], fill="#4ade80", width=6)
    else:
        d.ellipse([cx - 54, cy - 40, cx - 20, cy - 6], fill="#4ade80")
        d.ellipse([cx + 20, cy - 40, cx + 54, cy - 6], fill="#4ade80")
        d.ellipse([cx - 44, cy - 33, cx - 34, cy - 23], fill="#ffffff")
        d.ellipse([cx + 30, cy - 33, cx + 40, cy - 23], fill="#ffffff")

    # Sonrisa digital
    d.arc([cx - 28, cy - 5, cx + 28, cy + 20], 15, 165, fill="#38bdf8", width=4)

    # Cuerpo / pecho con símbolo >_
    d.rounded_rectangle([cx - 72, cy + 84, cx + 72, cy + 150], radius=24, fill="#0b1f3a", outline="#38bdf8", width=3)
    f_mini = cargar_fuente(28, mono=True, negrita=True)
    d.text((cx - 34, cy + 100), ">_ OK", fill="#4ade80", font=f_mini)


def dibujar_servidor_alerta(d: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    """Dibuja un rack de servidor con LEDs rojos parpadeantes, humo y alerta botando."""
    # Humo animado subiendo
    for i in range(4):
        fase = (t * 1.4 + i * 0.25) % 1.0
        hx = cx - 45 + i * 30 + int(12 * math.sin(t * 3 + i))
        hy = int(cy - 95 - fase * 75)
        radio = int(12 + fase * 14)
        d.ellipse([hx - radio, hy - radio, hx + radio, hy + radio], fill="#334155")

    # Torre de servidor
    d.rounded_rectangle([cx - 95, cy - 85, cx + 95, cy + 95], radius=22, fill="#0f172a", outline="#ef4444", width=4)
    for row in range(3):
        ry = cy - 62 + row * 48
        d.rounded_rectangle([cx - 72, ry, cx + 72, ry + 34], radius=8, fill="#1e293b")
        led_on = (int(t * 6) + row) % 2 == 0
        led_color = "#ef4444" if led_on else "#7f1d1d"
        d.ellipse([cx - 56, ry + 10, cx - 42, ry + 24], fill=led_color)
        d.line([(cx - 25, ry + 17), (cx + 52, ry + 17)], fill="#475569", width=4)

    # Triángulo de peligro animado a la derecha
    rebote = int(8 * abs(math.sin(t * 5.5)))
    tx, ty = cx + 115, cy - 55 - rebote
    d.polygon([(tx, ty - 42), (tx - 40, ty + 30), (tx + 40, ty + 30)], fill="#fbbf24", outline="#ffffff")
    f_warn = cargar_fuente(38, mono=False, negrita=True)
    d.text((tx - 9, ty - 18), "!", fill="#0f172a", font=f_warn)


def dibujar_cohete_pro(d: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    """Dibuja un cohete despegando con fuego animado y estrellitas alrededor."""
    vibracion_x = int(3 * math.sin(t * 18))
    flote_y = int(10 * math.sin(t * 4.0))
    cx += vibracion_x
    cy += flote_y

    # Llama propulsora animada
    llama_largo = int(55 + 24 * math.sin(t * 22))
    d.polygon(
        [(cx - 26, cy + 65), (cx + 26, cy + 65), (cx, cy + 65 + llama_largo)],
        fill="#f97316",
    )
    d.polygon(
        [(cx - 14, cy + 65), (cx + 14, cy + 65), (cx, cy + 65 + int(llama_largo * 0.65))],
        fill="#fde047",
    )

    # Aletas laterales
    d.polygon([(cx - 42, cy + 20), (cx - 76, cy + 72), (cx - 34, cy + 58)], fill="#0ea5e9")
    d.polygon([(cx + 42, cy + 20), (cx + 76, cy + 72), (cx + 34, cy + 58)], fill="#0ea5e9")

    # Cuerpo del cohete
    d.ellipse([cx - 44, cy - 88, cx + 44, cy + 72], fill="#f8fafc", outline="#38bdf8", width=3)
    # Punta roja/cian
    d.pieslice([cx - 42, cy - 92, cx + 42, cy - 10], 180, 360, fill="#38bdf8")

    # Ventanilla
    d.ellipse([cx - 22, cy - 28, cx + 22, cy + 16], fill="#0f172a", outline="#38bdf8", width=4)
    d.ellipse([cx - 12, cy - 18, cx - 2, cy - 8], fill="#7dd3fc")

    # Estrellitas destellando
    for sx, sy, fase in [(cx - 115, cy - 45, 0.0), (cx + 115, cy - 20, 1.5), (cx - 100, cy + 45, 3.0)]:
        r = int(6 + 5 * abs(math.sin(t * 4 + fase)))
        d.line([(sx - r, sy), (sx + r, sy)], fill="#fbbf24", width=3)
        d.line([(sx, sy - r), (sx, sy + r)], fill="#fbbf24", width=3)


def dibujar_medalla_examen(d: ImageDraw.ImageDraw, cx: int, cy: int, t: float):
    """Dibuja una medalla/trofeo de Matrícula de Honor con brillo rotatorio."""
    pulso = int(5 * math.sin(t * 5))
    # Cintas inferiores
    d.polygon([(cx - 45, cy + 40), (cx - 75, cy + 125), (cx - 15, cy + 105)], fill="#0284c7")
    d.polygon([(cx + 45, cy + 40), (cx + 75, cy + 125), (cx + 15, cy + 105)], fill="#0284c7")

    # Círculo exterior dorado
    r = 68 + pulso
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#fbbf24", outline="#fef08a", width=5)
    d.ellipse([cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14], fill="#d97706")

    f_10 = cargar_fuente(46, mono=False, negrita=True)
    d.text((cx - 28, cy - 26), "10", fill="#ffffff", font=f_10)


def dibujar_particulas_fondo(d: ImageDraw.ImageDraw, t: float):
    """Dibuja partículas tech flotando suavemente por los bordes del lienzo."""
    semillas = [
        (95, 340, 18, "$"),
        (965, 420, 22, "01"),
        (110, 890, 15, "{}"),
        (950, 960, 20, "#!"),
        (130, 1290, 17, ">_"),
        (940, 1280, 19, "sh"),
    ]
    f_part = cargar_fuente(22, mono=True, negrita=True)
    for x0, y0, vel, simbolo in semillas:
        y = int(y0 + 18 * math.sin(t * 1.8 + x0))
        x = int(x0 + 10 * math.cos(t * 1.3 + vel))
        d.text((x, y), simbolo, fill="#132c52", font=f_part)


# ==============================================================================
# CONSTRUCCIÓN DE LAS 5 ESCENAS Y RENDERIZADO FRAME A FRAME
# ==============================================================================

def crear_base_tecnocore(subtitulo_superior: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#040814")
    draw = ImageDraw.Draw(img)

    # Rejilla tech sutil de fondo
    for gx in range(36, WIDTH - 36, 60):
        draw.line([(gx, 36), (gx, HEIGHT - 36)], fill="#081224", width=1)
    for gy in range(36, HEIGHT - 36, 60):
        draw.line([(36, gy), (WIDTH - 36, gy)], fill="#081224", width=1)

    # Marco principal neón
    draw.rounded_rectangle([32, 32, WIDTH - 32, HEIGHT - 32], radius=44, outline="#0ea5e9", width=2)
    draw.rounded_rectangle([38, 38, WIDTH - 38, HEIGHT - 38], radius=40, outline="#16325c", width=3)

    # Cabecera con logo
    pegar_logo(img, 74, 70, 88)
    f_marca = cargar_fuente(34, mono=False, negrita=True)
    f_sub = cargar_fuente(22, mono=True, negrita=True)
    draw.text((178, 74), "TECNOCORE ACADEMIA", fill="#ffffff", font=f_marca)
    draw.text((178, 118), subtitulo_superior, fill="#38bdf8", font=f_sub)

    # Badge superior derecha
    draw.rounded_rectangle([WIDTH - 245, 80, WIDTH - 74, 132], radius=16, fill="#0c2444", outline="#38bdf8", width=2)
    draw.ellipse([WIDTH - 225, 98, WIDTH - 209, 114], fill="#4ade80")
    draw.text((WIDTH - 198, 92), "BASH PRO", fill="#e2e8f0", font=f_sub)

    draw.line([(74, 182), (WIDTH - 74, 182)], fill="#16325c", width=2)

    # Pie fijo
    f_pie = cargar_fuente(22, mono=True, negrita=False)
    draw.text((74, HEIGHT - 102), "tecnocoreacademia.github.io  ·  Linux & Bash FP", fill="#64748b", font=f_pie)
    return img, draw


def construir_fondos_escenas(plan: dict) -> list[dict]:
    """Prepara las 5 escenas completas para un vídeo dinámico de ~60 segundos."""
    escenas_data = []
    f_titulo = cargar_fuente(56, mono=False, negrita=True)
    f_tag = cargar_fuente(26, mono=True, negrita=True)
    f_nota = cargar_fuente(32, mono=False, negrita=False)

    escenas_terminal = plan.get("escenas_terminal", [])
    esc_1 = escenas_terminal[0] if len(escenas_terminal) >= 1 else {
        "titulo_bloque": "EL ERROR TÍPICO EN LINUX",
        "comando": "$ find /var/log -name '*.log' | xargs rm",
        "salida": "rm: error con espacios en nombres de archivo",
        "nota": "Un fallo clásico que rompe scripts en exámenes",
    }
    esc_2 = escenas_terminal[1] if len(escenas_terminal) >= 2 else {
        "titulo_bloque": "EL TRUCO PRO EN BASH",
        "comando": "$ find /var/log -name '*.log' -delete",
        "salida": "[OK] 1.240 logs limpiados en 0.04s sin fallos",
        "nota": "Más rápido, seguro y limpio en una sola línea",
    }

    # ------------------------------------------------------------------
    # ESCENA 1: GANCHO 3s + MASCOTA COREBOT + MINI TERMINAL
    # ------------------------------------------------------------------
    img1, d1 = crear_base_tecnocore("LINUX · BASH · SMR & ASIR")
    d1.rounded_rectangle([74, 215, 510, 276], radius=16, fill="#0e274d", outline="#38bdf8", width=2)
    d1.text((98, 230), "⚡ TRUCO DE TERMINAL", fill="#38bdf8", font=f_tag)

    y = 305
    gancho = plan.get("gancho_3s") or plan.get("tema_elegido", "Domina Bash en Linux")
    for linea in dividir_lineas(d1, gancho, f_titulo, WIDTH - 160)[:3]:
        d1.text((74, y), linea, fill="#ffffff", font=f_titulo)
        y += 72

    # Caja terminal inferior de portada (el robot CoreBot se dibuja encima animado)
    term_y = 890
    d1.rounded_rectangle([74, term_y, WIDTH - 74, term_y + 290], radius=26, fill="#020617", outline="#38bdf8", width=3)
    d1.ellipse([106, term_y + 24, 124, term_y + 42], fill="#ef4444")
    d1.ellipse([136, term_y + 24, 154, term_y + 42], fill="#f59e0b")
    d1.ellipse([166, term_y + 24, 184, term_y + 42], fill="#22c55e")
    d1.text((215, term_y + 20), "tecnocore@linux:~", fill="#64748b", font=f_tag)

    escenas_data.append({
        "tipo": "hook",
        "base": img1,
        "term_y": term_y,
        "comando": "carlos@tecnocore:~$ ./truco_pro.sh",
        "salida": "[OK] Lo que antes tardabas 20 min, ahora 1 seg.",
    })

    # ------------------------------------------------------------------
    # ESCENA 2: EL PROBLEMA (CON DIBUJO DE SERVIDOR ECHANDO HUMO)
    # ------------------------------------------------------------------
    img2, d2 = crear_base_tecnocore("PASO 1 · LO QUE DEBES EVITAR")
    d2.rounded_rectangle([74, 215, WIDTH - 74, 282], radius=16, fill="#2a1019", outline="#ef4444", width=2)
    d2.text((98, 232), esc_1.get("titulo_bloque", "EL ERROR TÍPICO").upper(), fill="#fca5a5", font=f_tag)

    # Terminal de fallo (compacta para dejar sitio al dibujito del servidor arriba/lado)
    d2.rounded_rectangle([74, 520, WIDTH - 74, 1020], radius=26, fill="#020617", outline="#ef4444", width=3)
    d2.ellipse([106, 548, 124, 566], fill="#ef4444")
    d2.ellipse([136, 548, 154, 566], fill="#f59e0b")
    d2.ellipse([166, 548, 184, 566], fill="#22c55e")
    d2.text((215, 544), "bash — modo lento / error", fill="#fca5a5", font=f_tag)

    d2.rounded_rectangle([74, 1045, WIDTH - 74, 1285], radius=22, fill="#1a0d16", outline="#ef4444", width=2)
    d2.text((104, 1068), "⚠️ POR QUÉ FALLA:", fill="#fca5a5", font=f_tag)
    ny = 1114
    for l_nota in dividir_lineas(d2, esc_1.get("nota", ""), f_nota, WIDTH - 210)[:3]:
        d2.text((104, ny), l_nota, fill="#f8fafc", font=f_nota)
        ny += 44

    escenas_data.append({
        "tipo": "problema",
        "base": img2,
        "comando": esc_1.get("comando", "$ ls -l"),
        "salida": esc_1.get("salida", "Error de ejecución"),
    })

    # ------------------------------------------------------------------
    # ESCENA 3: LA SOLUCIÓN PRO (CON COHETE ANIMADO + TERMINAL EN VIVO)
    # ------------------------------------------------------------------
    img3, d3 = crear_base_tecnocore("PASO 2 · MÉTODO PRO BASH")
    d3.rounded_rectangle([74, 215, WIDTH - 74, 282], radius=16, fill="#0a2922", outline="#4ade80", width=2)
    d3.text((98, 232), esc_2.get("titulo_bloque", "EL TRUCO PRO EN BASH").upper(), fill="#4ade80", font=f_tag)

    d3.rounded_rectangle([74, 520, WIDTH - 74, 1020], radius=26, fill="#020617", outline="#4ade80", width=3)
    d3.ellipse([106, 548, 124, 566], fill="#ef4444")
    d3.ellipse([136, 548, 154, 566], fill="#f59e0b")
    d3.ellipse([166, 548, 184, 566], fill="#22c55e")
    d3.text((215, 544), "bash — nivel administrador", fill="#4ade80", font=f_tag)

    d3.rounded_rectangle([74, 1045, WIDTH - 74, 1285], radius=22, fill="#082026", outline="#4ade80", width=2)
    d3.text((104, 1068), "💡 CLAVE DE PROFE:", fill="#4ade80", font=f_tag)
    ny = 1114
    for l_nota in dividir_lineas(d3, esc_2.get("nota", ""), f_nota, WIDTH - 210)[:3]:
        d3.text((104, ny), l_nota, fill="#f8fafc", font=f_nota)
        ny += 44

    escenas_data.append({
        "tipo": "solucion",
        "base": img3,
        "comando": esc_2.get("comando", "$ ls -la"),
        "salida": esc_2.get("salida", "[OK] Completado"),
    })

    # ------------------------------------------------------------------
    # ESCENA 4: CLAVES DE EXAMEN ASIR/SMR (MEDALLA 10 + CHECKLIST ANIMADO)
    # ------------------------------------------------------------------
    img4, d4 = crear_base_tecnocore("PASO 3 · IMPACTO EN EXÁMENES FP")
    d4.rounded_rectangle([74, 215, WIDTH - 74, 282], radius=16, fill="#0e274d", outline="#fbbf24", width=2)
    d4.text((98, 232), "🎯 POR QUÉ TE DA PUNTOS EN ASIR Y SMR", fill="#fbbf24", font=f_tag)

    claves = plan.get("claves_examen") or [
        "Ahorra un 90% de tiempo en terminal real",
        "Pregunta clásica en exámenes de ASIR y SMR",
        "Cero errores manuales en servidores Linux",
    ]
    escenas_data.append({
        "tipo": "claves",
        "base": img4,
        "claves": claves[:3],
    })

    # ------------------------------------------------------------------
    # ESCENA 5: CIERRE OFERTA CURSO CERO DE BASH (99 €)
    # ------------------------------------------------------------------
    img_end, d_end = crear_base_tecnocore("FORMACIÓN OFICIAL TECNOCORE")

    f_cta_tit = cargar_fuente(56, mono=False, negrita=True)
    f_cta_sub = cargar_fuente(31, mono=False, negrita=False)
    f_precio = cargar_fuente(70, mono=False, negrita=True)

    d_end.text((168, 475), "CURSO CERO DE BASH", fill="#ffffff", font=f_cta_tit)
    d_end.text((165, 552), "6 Bloques · 20 Temas · 200 Ejercicios", fill="#38bdf8", font=f_cta_sub)

    d_end.rounded_rectangle([105, 625, WIDTH - 105, 955], radius=30, fill="#0d1f3d", outline="#fbbf24", width=4)
    d_end.text((255, 658), "🔥 OFERTA LANZAMIENTO", fill="#fbbf24", font=f_tag)
    d_end.text((210, 725), "99 €", fill="#4ade80", font=f_precio)
    d_end.text((435, 750), "(Antes 144 €)", fill="#94a3b8", font=f_cta_sub)
    # Tachado rojo encima de 144 €
    d_end.line([(535, 768), (645, 768)], fill="#ef4444", width=5)
    d_end.text((195, 845), "Diploma oficial verificable incluido", fill="#e2e8f0", font=f_cta_sub)

    escenas_data.append({
        "tipo": "cta",
        "base": img_end,
    })

    return escenas_data


def dibujar_subtitulos_karaoke(
    draw: ImageDraw.ImageDraw,
    tiempos: list[dict],
    t_actual: float,
    f_sub: ImageFont.FreeTypeFont,
):
    """Pinta subtítulos estilo TikTok/CapCut con fondo resaltado en amarillo sobre la palabra activa."""
    if not tiempos:
        return

    idx_activo = -1
    for i, item in enumerate(tiempos):
        if item["inicio"] <= t_actual <= item["fin"] + 0.14:
            idx_activo = i
            break
    if idx_activo == -1:
        anteriores = [i for i, item in enumerate(tiempos) if item["inicio"] <= t_actual]
        if not anteriores:
            return
        idx_activo = anteriores[-1]

    tam_bloque = 4
    inicio_bloque = (idx_activo // tam_bloque) * tam_bloque
    bloque = tiempos[inicio_bloque : inicio_bloque + tam_bloque]
    if not bloque:
        return

    palabras = [b["palabra"] for b in bloque]
    espacio = draw.textbbox((0, 0), " ", font=f_sub)[2] + 6
    anchos = [draw.textbbox((0, 0), p, font=f_sub)[2] for p in palabras]
    ancho_total = sum(anchos) + espacio * max(0, len(palabras) - 1)

    pad_x, pad_y = 36, 22
    box_w = min(WIDTH - 100, ancho_total + pad_x * 2)
    box_x0 = (WIDTH - box_w) // 2
    box_y0 = 1340
    box_y1 = box_y0 + 100

    draw.rounded_rectangle(
        [box_x0, box_y0, box_x0 + box_w, box_y1],
        radius=26,
        fill="#061024",
        outline="#38bdf8",
        width=3,
    )

    cursor_x = (WIDTH - ancho_total) // 2
    text_y = box_y0 + pad_y
    for offset_idx, (palabra, w_pal) in enumerate(zip(palabras, anchos)):
        es_activa = (inicio_bloque + offset_idx) == idx_activo
        if es_activa:
            # Pastilla amarilla vibrante detrás de la palabra activa
            draw.rounded_rectangle(
                [cursor_x - 10, text_y - 6, cursor_x + w_pal + 10, text_y + 52],
                radius=12,
                fill="#fbbf24",
            )
            draw.text((cursor_x, text_y), palabra, fill="#040814", font=f_sub)
        else:
            draw.text((cursor_x, text_y), palabra, fill="#f8fafc", font=f_sub)
        cursor_x += w_pal + espacio


def renderizar_frame_escena(
    escena: dict,
    progreso_escena: float,
    t_global: float,
    tiempos: list[dict],
    fuentes: dict,
) -> Image.Image:
    """Compone cada frame con dibujitos animados, terminal escribiendo en vivo y subtítulos."""
    frame = escena["base"].copy()
    d = ImageDraw.Draw(frame)

    # Partículas tech sutiles en movimiento
    dibujar_particulas_fondo(d, t_global)

    cursor_visible = int(t_global * 2.6) % 2 == 0
    cursor_char = " █" if cursor_visible else ""
    tipo = escena["tipo"]

    if tipo == "hook":
        # Mascota CoreBot animada encima de la terminal
        dibujar_mascot_corebot(d, WIDTH // 2, 705, t_global)

        ty = escena["term_y"]
        cmd = escena["comando"]
        n_chars = int(min(1.0, progreso_escena / 0.45) * len(cmd))
        cmd_parcial = cmd[:n_chars] + (cursor_char if progreso_escena < 0.55 else "")
        d.text((106, ty + 95), cmd_parcial, fill="#4ade80", font=fuentes["cmd"])

        if progreso_escena >= 0.48:
            sal = escena["salida"]
            n_sal = int(min(1.0, (progreso_escena - 0.48) / 0.35) * len(sal))
            d.text((106, ty + 165), sal[:n_sal], fill="#e2e8f0", font=fuentes["out"])

    elif tipo in ("problema", "solucion"):
        # Dibujo animado superior (servidor con humo vs cohete despegando)
        if tipo == "problema":
            dibujar_servidor_alerta(d, WIDTH // 2, 400, t_global)
            color_cmd = "#fca5a5"
        else:
            dibujar_cohete_pro(d, WIDTH // 2, 395, t_global)
            color_cmd = "#4ade80"

        cmd = escena["comando"]
        n_chars = int(min(1.0, progreso_escena / 0.40) * len(cmd))
        cmd_mostrado = cmd[:n_chars] + (cursor_char if progreso_escena < 0.44 else "")

        ty = 605
        for l_cmd in dividir_lineas(d, cmd_mostrado, fuentes["cmd"], WIDTH - 210)[:3]:
            d.text((106, ty), l_cmd, fill=color_cmd, font=fuentes["cmd"])
            ty += 48

        if progreso_escena >= 0.42:
            ty += 24
            sal = escena["salida"]
            n_sal = int(min(1.0, (progreso_escena - 0.42) / 0.40) * len(sal))
            sal_mostrada = sal[:n_sal] + (cursor_char if progreso_escena >= 0.82 else "")
            for l_out in dividir_lineas(d, sal_mostrada, fuentes["out"], WIDTH - 210)[:5]:
                d.text((106, ty), l_out, fill="#e2e8f0", font=fuentes["out"])
                ty += 42

    elif tipo == "claves":
        # Medalla dorada animada arriba + 3 tarjetas que van entrando progresivamente
        dibujar_medalla_examen(d, WIDTH // 2, 390, t_global)

        claves = escena["claves"]
        for idx, texto_clave in enumerate(claves):
            umbral = idx * 0.25
            if progreso_escena >= umbral:
                desplazamiento = int(max(0.0, 1.0 - (progreso_escena - umbral) / 0.18) * 140)
                cy = 575 + idx * 225
                x0 = 84 + desplazamiento
                x1 = WIDTH - 84 + desplazamiento

                d.rounded_rectangle([x0, cy, x1, cy + 185], radius=24, fill="#0b1b36", outline="#38bdf8", width=3)
                # Círculo verde con check
                d.ellipse([x0 + 28, cy + 56, x0 + 96, cy + 124], fill="#22c55e")
                d.line([(x0 + 46, cy + 92), (x0 + 58, cy + 106), (x0 + 80, cy + 74)], fill="#040814", width=6)

                ty = cy + 48
                for l_c in dividir_lineas(d, texto_clave, fuentes["clave"], WIDTH - 320)[:2]:
                    d.text((x0 + 120, ty), l_c, fill="#f8fafc", font=fuentes["clave"])
                    ty += 46

    elif tipo == "cta":
        # Logo flotando suavemente con estrellas alrededor
        flote = int(10 * math.sin(t_global * 3.8))
        pegar_logo(frame, (WIDTH - 210) // 2, 225 + flote, 210)

        for sx, sy, fase in [(330, 260, 0.0), (750, 270, 1.2), (310, 395, 2.4), (770, 390, 3.6)]:
            r = int(8 + 7 * abs(math.sin(t_global * 4.5 + fase)))
            d.line([(sx - r, sy), (sx + r, sy)], fill="#fbbf24", width=4)
            d.line([(sx, sy - r), (sx, sy + r)], fill="#fbbf24", width=4)

        # Botón CTA con pulso vibrante
        pulso = int(10 * math.sin(t_global * 6.0))
        x0, y0 = 135 - pulso, 1015 - (pulso // 2)
        x1, y1 = WIDTH - 135 + pulso, 1130 + (pulso // 2)
        d.rounded_rectangle([x0, y0, x1, y1], radius=28, fill="#38bdf8", outline="#ffffff", width=3)
        d.text((225, 1050), "👉 Empieza hoy en TecnoCore", fill="#040814", font=fuentes["boton"])

    # Subtítulos karaoke sincronizados con la voz
    dibujar_subtitulos_karaoke(d, tiempos, t_global, fuentes["karaoke"])

    return frame


def montar_video_animado_ffmpeg(
    escenas_data: list[dict],
    tiempos: list[dict],
    ruta_mp3: Path,
    duracion_total: float,
    ruta_mp4: Path,
):
    # Distribución equilibrada de las 5 escenas a lo largo de los ~60 segundos
    pesos = [0.14, 0.25, 0.27, 0.18, 0.16][: len(escenas_data)]
    suma = sum(pesos)
    pesos = [p / suma for p in pesos]

    intervalos = []
    acc = 0.0
    for esc, peso in zip(escenas_data, pesos):
        dur = duracion_total * peso
        intervalos.append((acc, acc + dur, esc))
        acc += dur

    fuentes = {
        "cmd": cargar_fuente(32, mono=True, negrita=True),
        "out": cargar_fuente(27, mono=True, negrita=False),
        "clave": cargar_fuente(34, mono=False, negrita=True),
        "boton": cargar_fuente(38, mono=False, negrita=True),
        "karaoke": cargar_fuente(42, mono=False, negrita=True),
    }

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(ruta_mp3),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        str(ruta_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total_frames = max(1, int(math.ceil(duracion_total * FPS)))
    dur_transicion = 0.30

    try:
        for f_idx in range(total_frames):
            t = f_idx / FPS

            idx_esc = len(intervalos) - 1
            for i, (t0, t1, _) in enumerate(intervalos):
                if t0 <= t < t1:
                    idx_esc = i
                    break

            t0, t1, esc_actual = intervalos[idx_esc]
            progreso_esc = min(1.0, max(0.0, (t - t0) / max(0.01, t1 - t0)))
            frame = renderizar_frame_escena(esc_actual, progreso_esc, t, tiempos, fuentes)

            # Transición suave entre escenas
            if idx_esc > 0 and (t - t0) < dur_transicion:
                alpha = (t - t0) / dur_transicion
                _, _, esc_prev = intervalos[idx_esc - 1]
                frame_prev = renderizar_frame_escena(esc_prev, 1.0, t, tiempos, fuentes)
                frame = Image.blend(frame_prev, frame, alpha)

            # Barra de progreso animada inferior
            d_prog = ImageDraw.Draw(frame)
            prog_global = min(1.0, t / max(0.01, duracion_total))
            bar_x0, bar_x1 = 74, WIDTH - 74
            bar_y = HEIGHT - 54
            d_prog.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 10], radius=5, fill="#0f2342")
            ancho_fill = int((bar_x1 - bar_x0) * prog_global)
            if ancho_fill > 6:
                d_prog.rounded_rectangle([bar_x0, bar_y, bar_x0 + ancho_fill, bar_y + 10], radius=5, fill="#38bdf8")

            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg terminó con código de error {ret}")


# ==============================================================================
# PUBLICACIÓN AUTOMÁTICA EN REDES (YouTube Shorts, TikTok, Instagram, Facebook)
# ==============================================================================

def subir_a_supabase_temporal(ruta_mp4: Path) -> str | None:
    sb_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    sb_key = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    bucket = os.environ.get("SUPABASE_REELS_BUCKET", "reels-public").strip()
    if not sb_url or not sb_key:
        return None

    nombre_obj = f"reel_{int(time.time())}.mp4"
    endpoint = f"{sb_url}/storage/v1/object/{bucket}/{nombre_obj}"
    headers = {
        "Authorization": f"Bearer {sb_key}",
        "apikey": sb_key,
        "Content-Type": "video/mp4",
        "x-upsert": "true",
    }
    with open(ruta_mp4, "rb") as f:
        resp = requests.post(endpoint, headers=headers, data=f, timeout=120)
    if not resp.ok:
        print(f"   ⚠️ Error subiendo MP4 temporal a Supabase ({resp.status_code}): {resp.text}")
        return None

    return f"{sb_url}/storage/v1/object/public/{bucket}/{nombre_obj}"


def publicar_youtube_shorts(ruta_mp4: Path, plan: dict) -> str:
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not (client_id and client_secret and refresh_token):
        return "⏭️ YouTube Shorts omitido (faltan secrets YOUTUBE_CLIENT_ID / SECRET / REFRESH_TOKEN)."

    tok_res = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if not tok_res.ok:
        return f"❌ Error token YouTube ({tok_res.status_code}): {tok_res.text}"
    access_token = tok_res.json()["access_token"]

    yt_info = plan.get("youtube_shorts", {})
    titulo = (yt_info.get("titulo") or plan.get("tema_elegido") or "Truco Bash Linux #Shorts")[:95]
    if "#shorts" not in titulo.lower():
        titulo = f"{titulo[:85]} #Shorts"
    descripcion = yt_info.get("descripcion") or plan.get("guion_locucion", "")

    metadata = {
        "snippet": {
            "title": titulo,
            "description": descripcion,
            "tags": ["linux", "bash", "asir", "smr", "fp", "tecnocore", "shorts"],
            "categoryId": "27",
        },
        "status": {
            "privacyStatus": os.environ.get("YOUTUBE_PRIVACY", "public"),
            "selfDeclaredMadeForKids": False,
        },
    }

    tamano = ruta_mp4.stat().st_size
    init_res = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(tamano),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=metadata,
        timeout=30,
    )
    if not init_res.ok:
        return f"❌ Error iniciando subida a YouTube ({init_res.status_code}): {init_res.text}"

    upload_url = init_res.headers["Location"]
    with open(ruta_mp4, "rb") as f_vid:
        up_res = requests.put(
            upload_url,
            headers={"Content-Type": "video/mp4", "Content-Length": str(tamano)},
            data=f_vid,
            timeout=180,
        )
    if not up_res.ok:
        return f"❌ Error subiendo vídeo a YouTube ({up_res.status_code}): {up_res.text}"

    vid_id = up_res.json().get("id", "")
    return f"✅ YouTube Shorts publicado: https://youtube.com/shorts/{vid_id}"


def obtener_token_tiktok_valido() -> str:
    access_token = os.environ.get("TIKTOK_ACCESS_TOKEN", "").strip()
    refresh_token = os.environ.get("TIKTOK_REFRESH_TOKEN", "").strip()
    client_key = os.environ.get("TIKTOK_CLIENT_KEY", "").strip()
    client_secret = os.environ.get("TIKTOK_CLIENT_SECRET", "").strip()

    if refresh_token and client_key and client_secret:
        try:
            res = requests.post(
                "https://open.tiktokapis.com/v2/oauth/token/",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "client_key": client_key,
                    "client_secret": client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
                timeout=30,
            )
            data = res.json()
            if res.ok and data.get("access_token"):
                print("   🔄 Token de TikTok renovado automáticamente con TIKTOK_REFRESH_TOKEN.")
                return data["access_token"]
            print(f"   ⚠️ Aviso al renovar token TikTok ({res.status_code}), usando TIKTOK_ACCESS_TOKEN guardado.")
        except Exception as e:
            print(f"   ⚠️ Error de red renovando token TikTok ({e}), usando TIKTOK_ACCESS_TOKEN guardado.")

    return access_token


def publicar_tiktok(ruta_mp4: Path, plan: dict) -> str:
    access_token = obtener_token_tiktok_valido()
    if not access_token:
        return "⏭️ TikTok omitido (faltan secrets TIKTOK_ACCESS_TOKEN / TIKTOK_REFRESH_TOKEN)."

    copy_tt = (plan.get("tiktok", {}).get("descripcion") or plan.get("tema_elegido") or "Truco Bash Linux")[:2200]
    tamano = ruta_mp4.stat().st_size
    modo = os.environ.get("TIKTOK_MODE", "inbox").strip().lower()

    if modo == "direct":
        endpoint = "https://open.tiktokapis.com/v2/post/publish/video/init/"
        payload = {
            "post_info": {
                "title": copy_tt,
                "privacy_level": "PUBLIC_TO_EVERYONE",
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": tamano,
                "chunk_size": tamano,
                "total_chunk_count": 1,
            },
        }
    else:
        endpoint = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        payload = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": tamano,
                "chunk_size": tamano,
                "total_chunk_count": 1,
            }
        }

    init_res = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        json=payload,
        timeout=30,
    )
    if not init_res.ok:
        return f"❌ Error iniciando subida a TikTok ({init_res.status_code}): {init_res.text}"

    init_data = init_res.json()
    err_code = init_data.get("error", {}).get("code")
    if err_code and err_code != "ok":
        return f"❌ TikTok rechazó la inicialización ({err_code}): {init_res.text}"

    upload_url = init_data.get("data", {}).get("upload_url")
    if not upload_url:
        return f"❌ TikTok no devolvió upload_url: {init_res.text}"

    with open(ruta_mp4, "rb") as f_vid:
        up_res = requests.put(
            upload_url,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(tamano),
                "Content-Range": f"bytes 0-{tamano - 1}/{tamano}",
            },
            data=f_vid,
            timeout=180,
        )
    if not up_res.ok:
        return f"❌ Error subiendo binario a TikTok ({up_res.status_code}): {up_res.text}"

    return "✅ TikTok enviado correctamente (revisa tu bandeja/notificación en la app de TikTok)."


def publicar_instagram_reels(video_public_url: str | None, plan: dict) -> str:
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    if not (token and ig_user_id):
        return "⏭️ Instagram Reels omitido (faltan secrets META_ACCESS_TOKEN / IG_USER_ID)."
    if not video_public_url:
        return "⏭️ Instagram Reels omitido (necesita SUPABASE_URL y SUPABASE_SERVICE_KEY para URL pública)."

    caption = plan.get("tiktok", {}).get("descripcion") or plan.get("tema_elegido", "")
    c_res = requests.post(
        f"https://graph.facebook.com/v21.0/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_public_url,
            "caption": caption,
            "share_to_feed": "true",
            "access_token": token,
        },
        timeout=45,
    )
    if not c_res.ok:
        return f"❌ Error creando contenedor Instagram ({c_res.status_code}): {c_res.text}"

    creation_id = c_res.json()["id"]

    for _ in range(18):
        time.sleep(5)
        st = requests.get(
            f"https://graph.facebook.com/v21.0/{creation_id}",
            params={"fields": "status_code", "access_token": token},
            timeout=20,
        ).json()
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code == "ERROR":
            return f"❌ Instagram falló procesando el vídeo: {st}"

    p_res = requests.post(
        f"https://graph.facebook.com/v21.0/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": token},
        timeout=30,
    )
    if not p_res.ok:
        return f"❌ Error publicando Reel en Instagram ({p_res.status_code}): {p_res.text}"

    return f"✅ Instagram Reel publicado (ID: {p_res.json().get('id')})"


def publicar_facebook_reels(video_public_url: str | None, plan: dict) -> str:
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    fb_page_id = os.environ.get("FB_PAGE_ID", "").strip()
    if not (token and fb_page_id):
        return "⏭️ Facebook Reels omitido (faltan secrets META_ACCESS_TOKEN / FB_PAGE_ID)."
    if not video_public_url:
        return "⏭️ Facebook Reels omitido (necesita SUPABASE_URL y SUPABASE_SERVICE_KEY para URL pública)."

    descripcion = plan.get("tiktok", {}).get("descripcion") or plan.get("tema_elegido", "")
    init_res = requests.post(
        f"https://graph.facebook.com/v21.0/{fb_page_id}/video_reels",
        data={"upload_phase": "start", "access_token": token},
        timeout=30,
    )
    if not init_res.ok:
        return f"❌ Error iniciando Reel en Facebook ({init_res.status_code}): {init_res.text}"

    video_id = init_res.json()["video_id"]

    up_res = requests.post(
        f"https://rupload.facebook.com/video-upload/v21.0/{video_id}",
        headers={"Authorization": f"OAuth {token}", "file_url": video_public_url},
        timeout=90,
    )
    if not up_res.ok:
        return f"❌ Error subiendo vídeo a Facebook ({up_res.status_code}): {up_res.text}"

    fin_res = requests.post(
        f"https://graph.facebook.com/v21.0/{fb_page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": descripcion,
            "access_token": token,
        },
        timeout=45,
    )
    if not fin_res.ok:
        return f"❌ Error publicando Reel en Facebook ({fin_res.status_code}): {fin_res.text}"

    return f"✅ Facebook Reel publicado (Video ID: {video_id})"


def publicar_en_redes_seleccionadas(ruta_mp4: Path, plan: dict, plataformas_raw: str):
    plataformas = {p.strip().lower() for p in plataformas_raw.split(",") if p.strip()}
    if not plataformas:
        print("ℹ️ Ninguna red social marcada para subida automática. Vídeo guardado en salida_reels/.")
        return

    print(f"🚀 5/5 Publicando automáticamente en: {', '.join(sorted(plataformas))}...")
    resultados = []

    video_public_url = None
    if plataformas & {"instagram", "facebook"}:
        video_public_url = subir_a_supabase_temporal(ruta_mp4)

    if "youtube" in plataformas:
        resultados.append(publicar_youtube_shorts(ruta_mp4, plan))
    if "tiktok" in plataformas:
        resultados.append(publicar_tiktok(ruta_mp4, plan))
    if "instagram" in plataformas:
        resultados.append(publicar_instagram_reels(video_public_url, plan))
    if "facebook" in plataformas:
        resultados.append(publicar_facebook_reels(video_public_url, plan))

    print("\n📊 RESUMEN DE PUBLICACIÓN:")
    for r in resultados:
        print(f"   {r}")

    ruta_resumen = SALIDA_DIR / "resultado_publicacion.txt"
    ruta_resumen.write_text("\n".join(resultados), encoding="utf-8")


def main():
    argumento = " ".join(sys.argv[1:]).strip()
    plan_env = os.environ.get("PLAN_JSON_INPUT", "").strip()
    plataformas_env = os.environ.get("PLATAFORMAS_DESTINO", "").strip()

    ruta_json_entrada = Path(argumento) if argumento.endswith(".json") else None

    if plan_env:
        print("📂 1/5 Cargando plan exacto enviado desde admin.html...")
        plan = json.loads(plan_env)
    elif ruta_json_entrada and ruta_json_entrada.exists():
        print(f"📂 1/5 Cargando plan descargado desde {ruta_json_entrada.name}...")
        with open(ruta_json_entrada, "r", encoding="utf-8") as f:
            plan = json.load(f)
    else:
        print("🧠 1/5 Generando guion de 60 segundos con Gemini...")
        plan = generar_guion_gemini(argumento)

    guion_final = asegurar_guion_60s(plan)
    plan["guion_locucion"] = guion_final

    ruta_plan = SALIDA_DIR / "plan_y_copys.json"
    with open(ruta_plan, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    print("🎙️ 2/5 Generando voz viral natural y tiempos palabra por palabra...")
    ruta_mp3 = SALIDA_DIR / "locucion.mp3"
    ruta_tiempos = SALIDA_DIR / "tiempos_palabras.json"
    duracion, tiempos = asyncio.run(generar_audio_y_tiempos(guion_final, ruta_mp3, ruta_tiempos))
    print(f"   ⏱️ Duración total generada: {duracion:.1f} segundos")

    print(f"🎨 3/5 Preparando 5 escenas con dibujitos animados y logo ({LOGO_PATH.name})...")
    escenas_data = construir_fondos_escenas(plan)

    print("🎬 4/5 Renderizando animaciones, terminal en vivo y subtítulos karaoke en FFmpeg...")
    ruta_mp4 = SALIDA_DIR / "video_final.mp4"
    montar_video_animado_ffmpeg(escenas_data, tiempos, ruta_mp3, duracion, ruta_mp4)

    publicar_en_redes_seleccionadas(ruta_mp4, plan, plataformas_env)

    print("\n✅ ¡PROCESO COMPLETADO!")
    print(f"   📹 Vídeo MP4 ({duracion:.1f}s): {ruta_mp4}")


if __name__ == "__main__":
    main()