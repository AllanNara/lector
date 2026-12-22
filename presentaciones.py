#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["websockets>=14"]
# ///
"""Genera una presentación corta de cada voz en resultados/presentaciones/."""
import sys, wave
from concurrent.futures import ThreadPoolExecutor
import probar_voces as p

cuenta, proyecto = sys.argv[1:3]
clave = p.CLAVE.read_text().strip()
salida = p.AQUI / "resultados/presentaciones"
salida.mkdir(parents=True, exist_ok=True)
VOCES = [("google", v) for v in ("Kore", "Charon", "Aoede", "Leda", "Puck", "Orus")]
VOCES[2:2] = [("openai", "marin"), ("openai", "cedar")]


def generar(tarea):
    n, (motor, voz) = tarea
    marca = "Google" if motor == "google" else "OpenAI"
    texto = (f"Hola, soy {voz.capitalize()}, una de las voces de {marca}. Puedo leerte artículos, "
             "apuntes o mensajes mientras hacés otra cosa. ¿Te gusta cómo sueno?")
    try:
        pcm = (p.google_tts(texto, f"es-US-Chirp3-HD-{voz}", cuenta, proyecto) if motor == "google"
               else p.openai_tts(texto, voz, clave))[0]
        wav = salida / f"{n}-{motor}-{voz.lower()}.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(p.HZ); w.writeframes(pcm)
        oido = p.transcribir(wav, clave)
        return True, f"ok {wav.name} {len(pcm) / 2 / p.HZ:.1f} s | {oido}"
    except Exception as e:
        return False, f"FALLÓ {voz}: {str(e)[:250]}"


with ThreadPoolExecutor(4) as g:
    res = list(g.map(generar, enumerate(VOCES, 1)))
print("\n".join(m for _, m in res))
sys.exit(not all(ok for ok, _ in res))
