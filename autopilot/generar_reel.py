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
FPS = 25
# Voces recomendadas de Edge-TTS (España):
# - "es-ES-XimenaNeural" (femenina, súper natural y dinámica — recomendada)
# - "es-ES-ElviraNeural" (femenina, muy clara)
# - "es-ES-AlvaroNeural" (masculina, estilo locutor clásico)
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
        print(f"⚠️ Aviso: No se encontró logo.png en {LOGO_PATH}. Se generará sin logotipo.")
        return
    logo = Image.open(LOGO_PATH).convert("RGBA")
    logo.thumbnail((tamano, tamano), Image.Resampling.LANCZOS)
    offset_x = x + (tamano - logo.width) // 2
    offset_y = y + (tamano - logo.height) // 2
    img.paste(logo, (offset_x, offset_y), logo)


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
    tema_texto = tema_usuario.strip() or "Un comando oculto de Bash en Linux que te salva en exámenes de ASIR y SMR"
    prompt = f"""
Eres Carlos, técnico superior ASIR y creador de TecnoCore Academia (academia española de Linux, Bash y FP SMR/ASIR).
Crea el guion y escenas para un vídeo vertical (Reels/TikTok/Shorts) de 32-38 segundos sobre:
"{tema_texto}"

Incluye de forma natural al final una llamada a la acción al 'Curso Cero de Bash' de TecnoCore (6 bloques, 20 temas, 200 ejercicios guiados, oferta lanzamiento 99 € frente a 144 € habitual).

Devuelve SOLO un JSON válido con esta estructura exacta:
{{
  "tema_elegido": "Título corto del vídeo",
  "gancho_3s": "Frase directa e impactante para portada (máx 11 palabras)",
  "guion_locucion": "Texto hablado continuo de 65 a 85 palabras, cercano, claro y con ritmo.",
  "escenas_terminal": [
    {{
      "titulo_bloque": "EL PROBLEMA EN LINUX",
      "comando": "$ comando_ejemplo",
      "salida": "salida realista corta",
      "nota": "Por qué pasa esto en servidores o prácticas"
    }},
    {{
      "titulo_bloque": "EL TRUCO PRO EN BASH",
      "comando": "$ comando_pro",
      "salida": "resultado limpio",
      "nota": "Te ahorra tiempo y suma puntos en examen"
    }}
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
                    "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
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


def limpiar_texto_para_voz(texto: str) -> str:
    """Suaviza símbolos para que la voz neuronal suene natural en español."""
    t = str(texto or "").strip()
    t = t.replace("€", " euros").replace("%", " por ciento")
    t = t.replace("&&", " y ").replace("|", " barra ")
    t = re.sub(r"\s+", " ", t)
    return t


async def _sintetizar_edge(texto: str, voz: str, ruta_mp3: Path) -> list[dict]:
    try:
        comunicador = edge_tts.Communicate(texto, voz, rate="+8%", pitch="+1Hz", boundary="WordBoundary")
    except TypeError:
        comunicador = edge_tts.Communicate(texto, voz, rate="+8%")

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
    voces_a_probar = [VOZ_IA, "es-ES-XimenaNeural", "es-ES-ElviraNeural", "es-ES-AlvaroNeural"]
    voces_ordenadas = list(dict.fromkeys(voces_a_probar))

    tiempos = []
    for voz in voces_ordenadas:
        try:
            print(f"   🎙️ Sintetizando voz con {voz}...")
            tiempos = await _sintetizar_edge(texto_voz, voz, ruta_mp3)
            if ruta_mp3.exists() and ruta_mp3.stat().st_size > 1000:
                break
        except Exception as e:
            print(f"   ⚠️ Fallo con {voz} ({e}), probando voz alternativa...")

    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(ruta_mp3)
    ]
    duracion = float(subprocess.check_output(cmd).decode().strip())

    # Si Edge-TTS no devolvió marcas por palabra, repartimos proporcionalmente a la longitud de cada palabra
    if not tiempos:
        palabras = texto_voz.split()
        pesos = [max(2, len(p)) + (3 if p.endswith((",", ".", "!", "?")) else 0) for p in palabras]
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
# RENDERIZADO VISUAL ANIMADO (Terminal Typing + Subtítulos Karaoke + Transiciones)
# ==============================================================================

def crear_base_tecnocore(subtitulo_superior: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#040814")
    draw = ImageDraw.Draw(img)

    # Rejilla tech sutil de fondo
    for gx in range(36, WIDTH - 36, 60):
        draw.line([(gx, 36), (gx, HEIGHT - 36)], fill="#091326", width=1)
    for gy in range(36, HEIGHT - 36, 60):
        draw.line([(36, gy), (WIDTH - 36, gy)], fill="#091326", width=1)

    # Tarjeta principal con doble borde neón
    draw.rounded_rectangle([34, 34, WIDTH - 34, HEIGHT - 34], radius=44, outline="#0ea5e9", width=2)
    draw.rounded_rectangle([40, 40, WIDTH - 40, HEIGHT - 40], radius=40, outline="#16325c", width=3)

    # Cabecera
    pegar_logo(img, 76, 72, 88)
    f_marca = cargar_fuente(34, mono=False, negrita=True)
    f_sub = cargar_fuente(22, mono=True, negrita=True)
    draw.text((180, 76), "TECNOCORE ACADEMIA", fill="#ffffff", font=f_marca)
    draw.text((180, 120), subtitulo_superior, fill="#38bdf8", font=f_sub)

    # Pill LIVE / BASH arriba a la derecha
    draw.rounded_rectangle([WIDTH - 245, 82, WIDTH - 76, 134], radius=16, fill="#0c2444", outline="#38bdf8", width=2)
    draw.ellipse([WIDTH - 225, 100, WIDTH - 209, 116], fill="#4ade80")
    draw.text((WIDTH - 198, 94), "BASH PRO", fill="#e2e8f0", font=f_sub)

    draw.line([(76, 184), (WIDTH - 76, 184)], fill="#16325c", width=2)

    # Pie de tarjeta
    f_pie = cargar_fuente(22, mono=True, negrita=False)
    draw.text((76, HEIGHT - 104), "tecnocoreacademia.github.io  ·  Linux & Bash FP", fill="#64748b", font=f_pie)
    return img, draw


def construir_fondos_escenas(plan: dict) -> list[dict]:
    """Pre-renderiza la capa base de cada escena y guarda sus datos de animación."""
    escenas_data = []
    f_titulo = cargar_fuente(60, mono=False, negrita=True)
    f_tag = cargar_fuente(27, mono=True, negrita=True)
    f_nota = cargar_fuente(33, mono=False, negrita=False)

    # ESCENA 1: Portada / Gancho 3s
    img1, d1 = crear_base_tecnocore("LINUX · BASH · SMR & ASIR")
    d1.rounded_rectangle([76, 235, 515, 298], radius=16, fill="#0e274d", outline="#38bdf8", width=2)
    d1.text((100, 250), "⚡ TRUCO DE TERMINAL", fill="#38bdf8", font=f_tag)

    y = 345
    gancho = plan.get("gancho_3s") or plan.get("tema_elegido", "Domina Bash en Linux")
    for linea in dividir_lineas(d1, gancho, f_titulo, WIDTH - 160):
        d1.text((76, y), linea, fill="#ffffff", font=f_titulo)
        y += 78

    term_y = max(650, y + 45)
    d1.rounded_rectangle([76, term_y, WIDTH - 76, term_y + 320], radius=26, fill="#020617", outline="#38bdf8", width=3)
    d1.ellipse([108, term_y + 26, 126, term_y + 44], fill="#ef4444")
    d1.ellipse([138, term_y + 26, 156, term_y + 44], fill="#f59e0b")
    d1.ellipse([168, term_y + 26, 186, term_y + 44], fill="#22c55e")
    d1.text((215, term_y + 22), "tecnocore@linux:~", fill="#64748b", font=f_tag)

    escenas_data.append({
        "tipo": "hook",
        "base": img1,
        "term_y": term_y,
        "comando": "carlos@tecnocore:~$ ./automatizar.sh",
        "salida": "[OK] Lo que antes tardabas 20 min, ahora 1 seg.",
    })

    # ESCENAS 2 y 3: Terminal práctica animada
    for idx, esc in enumerate(plan.get("escenas_terminal", [])[:2], start=2):
        img, d = crear_base_tecnocore(f"PASO {idx - 1} · PRÁCTICA REAL")
        d.rounded_rectangle([76, 225, WIDTH - 76, 294], radius=16, fill="#0e274d", outline="#fbbf24", width=2)
        d.text((100, 243), esc.get("titulo_bloque", "EJEMPLO BASH").upper(), fill="#fbbf24", font=f_tag)

        # Ventana de terminal (el texto se escribe animado frame a frame)
        d.rounded_rectangle([76, 325, WIDTH - 76, 975], radius=28, fill="#020617", outline="#1e3a5f", width=3)
        d.ellipse([110, 355, 128, 373], fill="#ef4444")
        d.ellipse([140, 355, 158, 373], fill="#f59e0b")
        d.ellipse([170, 355, 188, 373], fill="#22c55e")
        d.text((220, 351), "bash — 80x24", fill="#64748b", font=f_tag)

        # Tarjeta Clave de Profe (encima de la zona de subtítulos)
        d.rounded_rectangle([76, 1005, WIDTH - 76, 1285], radius=24, fill="#0b1933", outline="#38bdf8", width=2)
        d.text((106, 1030), "💡 CLAVE DE PROFE:", fill="#38bdf8", font=f_tag)
        ny = 1080
        for l_nota in dividir_lineas(d, esc.get("nota", ""), f_nota, WIDTH - 220)[:3]:
            d.text((106, ny), l_nota, fill="#f8fafc", font=f_nota)
            ny += 46

        escenas_data.append({
            "tipo": "terminal",
            "base": img,
            "comando": esc.get("comando", "$ ls -la"),
            "salida": esc.get("salida", ""),
        })

    # ESCENA FINAL: Cierre con Logo Grande + Oferta Curso Cero de Bash
    img_end, d_end = crear_base_tecnocore("FORMACIÓN OFICIAL TECNOCORE")
    pegar_logo(img_end, (WIDTH - 210) // 2, 225, 210)

    f_cta_tit = cargar_fuente(56, mono=False, negrita=True)
    f_cta_sub = cargar_fuente(32, mono=False, negrita=False)
    f_precio = cargar_fuente(66, mono=False, negrita=True)

    d_end.text((170, 470), "CURSO CERO DE BASH", fill="#ffffff", font=f_cta_tit)
    d_end.text((165, 550), "6 Bloques · 20 Temas · 200 Ejercicios", fill="#38bdf8", font=f_cta_sub)

    d_end.rounded_rectangle([110, 635, WIDTH - 110, 965], radius=30, fill="#0d1f3d", outline="#fbbf24", width=4)
    d_end.text((260, 668), "🔥 OFERTA LANZAMIENTO", fill="#fbbf24", font=f_tag)
    d_end.text((220, 735), "99 €", fill="#4ade80", font=f_precio)
    d_end.text((435, 758), "(Antes 144 €)", fill="#94a3b8", font=f_cta_sub)
    d_end.text((195, 855), "Diploma oficial verificable incluido", fill="#e2e8f0", font=f_cta_sub)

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
    """Pinta subtítulos dinámicos de 4 palabras resaltando la palabra activa en amarillo."""
    if not tiempos:
        return

    # Buscar índice de la palabra que suena en t_actual
    idx_activo = -1
    for i, item in enumerate(tiempos):
        if item["inicio"] <= t_actual <= item["fin"] + 0.12:
            idx_activo = i
            break
    if idx_activo == -1:
        # Si estamos entre dos palabras, cogemos la última ya empezada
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
    espacio = draw.textbbox((0, 0), " ", font=f_sub)[2]
    anchos = [draw.textbbox((0, 0), p, font=f_sub)[2] for p in palabras]
    ancho_total = sum(anchos) + espacio * max(0, len(palabras) - 1)

    # Caja contenedor en zona segura (y = 1345..1475)
    pad_x, pad_y = 34, 22
    box_w = min(WIDTH - 120, ancho_total + pad_x * 2)
    box_x0 = (WIDTH - box_w) // 2
    box_y0 = 1350
    box_y1 = box_y0 + 96

    draw.rounded_rectangle(
        [box_x0, box_y0, box_x0 + box_w, box_y1],
        radius=24,
        fill="#071329",
        outline="#38bdf8",
        width=3,
    )

    cursor_x = (WIDTH - ancho_total) // 2
    text_y = box_y0 + pad_y
    for offset_idx, (palabra, w_pal) in enumerate(zip(palabras, anchos)):
        es_activa = (inicio_bloque + offset_idx) == idx_activo
        color = "#fbbf24" if es_activa else "#f8fafc"
        if es_activa:
            # Sombra/relieve sutil para la palabra activa
            draw.text((cursor_x + 2, text_y + 2), palabra, fill="#000000", font=f_sub)
        draw.text((cursor_x, text_y), palabra, fill=color, font=f_sub)
        cursor_x += w_pal + espacio


def renderizar_frame_escena(
    escena: dict,
    progreso_escena: float,
    t_global: float,
    tiempos: list[dict],
    fuentes: dict,
) -> Image.Image:
    """Compone un frame animado para la escena dada."""
    frame = escena["base"].copy()
    d = ImageDraw.Draw(frame)
    cursor_visible = int(t_global * 2.5) % 2 == 0
    cursor_char = " █" if cursor_visible else ""

    tipo = escena["tipo"]

    if tipo == "hook":
        ty = escena["term_y"]
        cmd = escena["comando"]
        # Escribe el comando en el primer 45% de la escena
        n_chars = int(min(1.0, progreso_escena / 0.45) * len(cmd))
        cmd_parcial = cmd[:n_chars] + (cursor_char if progreso_escena < 0.55 else "")
        d.text((108, ty + 115), cmd_parcial, fill="#4ade80", font=fuentes["cmd"])

        # Muestra el [OK] después del 50%
        if progreso_escena >= 0.50:
            sal = escena["salida"]
            n_sal = int(min(1.0, (progreso_escena - 0.50) / 0.35) * len(sal))
            d.text((108, ty + 185), sal[:n_sal], fill="#e2e8f0", font=fuentes["out"])

    elif tipo == "terminal":
        cmd = escena["comando"]
        n_chars = int(min(1.0, progreso_escena / 0.38) * len(cmd))
        cmd_mostrado = cmd[:n_chars] + (cursor_char if progreso_escena < 0.42 else "")

        ty = 425
        for l_cmd in dividir_lineas(d, cmd_mostrado, fuentes["cmd"], WIDTH - 220):
            d.text((110, ty), l_cmd, fill="#4ade80", font=fuentes["cmd"])
            ty += 50

        # Salida del comando aparece progresivamente a partir del 40%
        if progreso_escena >= 0.40:
            ty += 26
            sal = escena["salida"]
            n_sal = int(min(1.0, (progreso_escena - 0.40) / 0.40) * len(sal))
            sal_mostrada = sal[:n_sal] + (cursor_char if progreso_escena >= 0.80 else "")
            for l_out in dividir_lineas(d, sal_mostrada, fuentes["out"], WIDTH - 220)[:7]:
                d.text((110, ty), l_out, fill="#e2e8f0", font=fuentes["out"])
                ty += 44

    elif tipo == "cta":
        # Botón CTA con efecto pulso suave
        pulso = int(8 * math.sin(t_global * 6.0))
        x0, y0 = 140 - pulso, 1020 - (pulso // 2)
        x1, y1 = WIDTH - 140 + pulso, 1130 + (pulso // 2)
        d.rounded_rectangle([x0, y0, x1, y1], radius=26, fill="#38bdf8", outline="#ffffff", width=3)
        d.text((225, 1052), "👉 Empieza hoy en TecnoCore", fill="#050b18", font=fuentes["boton"])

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
    pesos = [0.18, 0.32, 0.32, 0.18][: len(escenas_data)]
    suma = sum(pesos)
    pesos = [p / suma for p in pesos]

    # Intervalos acumulados de cada escena
    intervalos = []
    acc = 0.0
    for esc, peso in zip(escenas_data, pesos):
        dur = duracion_total * peso
        intervalos.append((acc, acc + dur, esc))
        acc += dur

    fuentes = {
        "cmd": cargar_fuente(33, mono=True, negrita=True),
        "out": cargar_fuente(28, mono=True, negrita=False),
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
        "-preset", "fast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        str(ruta_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total_frames = max(1, int(math.ceil(duracion_total * FPS)))
    dur_transicion = 0.28  # Fundido suave entre escenas

    try:
        for f_idx in range(total_frames):
            t = f_idx / FPS

            # Localizar escena actual
            idx_esc = len(intervalos) - 1
            for i, (t0, t1, _) in enumerate(intervalos):
                if t0 <= t < t1:
                    idx_esc = i
                    break

            t0, t1, esc_actual = intervalos[idx_esc]
            progreso_esc = min(1.0, max(0.0, (t - t0) / max(0.01, t1 - t0)))
            frame = renderizar_frame_escena(esc_actual, progreso_esc, t, tiempos, fuentes)

            # Fundido cruzado al entrar en una nueva escena
            if idx_esc > 0 and (t - t0) < dur_transicion:
                alpha = (t - t0) / dur_transicion
                _, _, esc_prev = intervalos[idx_esc - 1]
                frame_prev = renderizar_frame_escena(esc_prev, 1.0, t, tiempos, fuentes)
                frame = Image.blend(frame_prev, frame, alpha)

            # Barra de progreso inferior animada
            d_prog = ImageDraw.Draw(frame)
            prog_global = min(1.0, t / max(0.01, duracion_total))
            bar_x0, bar_x1 = 76, WIDTH - 76
            bar_y = HEIGHT - 56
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
    """Sube el MP4 a un bucket público de Supabase Storage para que Meta (IG/FB) lo descargue."""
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
    """Renueva automáticamente el access_token de TikTok usando el refresh_token anual."""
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
        return f"❌ TikTok rechazó la inicialización ({err_code}):