#!/usr/bin/python3
"""Lee en voz alta texto seleccionado, archivos (TXT, MD, PDF) o texto suelto."""
import argparse, base64, fcntl, hashlib, json, os, re, socket, subprocess, sys, time
import urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CASA = Path.home()
CONFIG = CASA / ".config/lector/config.json"
CACHE = Path(os.environ.get("LECTOR_CACHE", CASA / ".cache/lector"))
USO = Path(os.environ.get("LECTOR_USO", CASA / ".local/share/lector/uso.json"))
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
SOCKET = Path(os.environ.get("LECTOR_SOCKET", RUN / "lector-mpv.sock"))
TOKEN = RUN / "lector-token"
VOCES = {"kore": "es-US-Chirp3-HD-Kore", "orus": "es-US-Chirp3-HD-Orus"}
PRIMERO, RESTO, ADELANTO, DIAS_CACHE = 180, 600, 2, 30


class Aviso(Exception):
    """Problema explicable al usuario."""


# ---------- texto ----------
def dolares(m):
    entero, dec = m[1], m[2]
    if not dec and (d := re.fullmatch(r"(\d+)\.(\d{1,2})", entero)):
        entero, dec = d[1], d[2]
    return f"{entero} dólares" + (f" con {dec}" if dec and int(dec) else "")


def limpiar(t):
    """Quita marcas visuales y une líneas cortadas, sin cambiar el contenido."""
    t = t.replace("\r", "").replace("\u00ad", "").replace("\f", "\n\n")
    t = re.sub(r"!?\[([^\]]*)\]\([^)\s]*\)", r"\1", t)
    t = re.sub(r"https?://\S*[^\s.,;:)\]»\"']", "enlace", t)
    t = re.sub(r"\*\*|__(?=\w)|(?<=\w)__|`+", "", t)
    t = re.sub(r"(?:US\$|U\$S|USD)\s?(\d+(?:\.\d+)*)(?:,(\d{1,2})(?!\d))?", dolares, t)
    parrafos, previa = [], ""
    for linea in t.split("\n"):
        l = linea.strip()
        if not l or re.fullmatch(r"[-*_=|:\s]{3,}", l):
            previa = ""
            continue
        marca = re.match(r"(#{1,6}|[-*•>]|\d+[.)])\s+", l)
        if marca and not marca[1][0].isdigit():
            l = l[marca.end():]
        titulo = bool(marca) and marca[1][0] == "#"
        corta = len(previa) < 50 and l[:1].isupper() and previa[-1:] not in ",;"
        if previa and not marca and not corta and parrafos:
            if re.search(r"[a-záéíóúñü]-$", parrafos[-1]) and l[:1].islower():
                parrafos[-1] = parrafos[-1][:-1] + l
            else:
                parrafos[-1] += " " + l
        else:
            parrafos.append(l)
        previa = "" if titulo else l
    return "\n\n".join(p if p[-1] in ".,;:!?…" else p + "." for p in parrafos)


def fragmentar(texto):
    """Primer fragmento corto, para empezar rápido; los demás, más largos."""
    piezas = []
    for p in re.split(r"(?<=[.!?…])\s+|\n\s*\n", texto.strip()):
        while len(p) > (tope := RESTO if piezas else PRIMERO):
            corte = max(p.rfind(s, 0, tope) for s in (", ", "; ", ": "))
            corte = corte + 1 if corte > 40 else p.rfind(" ", 0, tope)
            corte = corte if corte > 0 else tope
            piezas.append(p[:corte].strip())
            p = p[corte:].strip()
        if p:
            piezas.append(p)
    salida = []
    for p in piezas:
        tope = PRIMERO if len(salida) == 1 else RESTO
        if salida and len(salida[-1]) + len(p) + 1 <= tope:
            salida[-1] += " " + p
        else:
            salida.append(p)
    return [s for s in salida if re.search(r"\w", s)]


def obtener_texto(entrada):
    if entrada == ["-"]:
        return sys.stdin.read()
    if entrada:
        ruta = Path(entrada[0]).expanduser()
        try:
            es_archivo = len(entrada) == 1 and ruta.is_file()
        except OSError:
            es_archivo = False
        if not es_archivo:
            return " ".join(entrada)
        if ruta.suffix.lower() == ".pdf":
            r = subprocess.run(["pdftotext", str(ruta), "-"], capture_output=True, text=True)
            if r.returncode or not r.stdout.strip():
                raise Aviso("No pude extraer texto de ese PDF (¿es escaneado?).")
            return r.stdout
        try:
            return ruta.read_text()
        except UnicodeDecodeError:
            raise Aviso("Ese archivo no es texto. Acepto TXT, MD y PDF.") from None
    for origen in ("primary", "clipboard"):
        r = subprocess.run(["xclip", "-o", "-selection", origen, "-t", "UTF8_STRING"],
                           capture_output=True, text=True, timeout=5)
        if r.stdout.strip():
            return r.stdout
    raise Aviso("No hay texto seleccionado.")


# ---------- Google ----------
def token(cfg, nuevo=False):
    if not nuevo and TOKEN.exists() and time.time() - TOKEN.stat().st_mtime < 2400:
        return TOKEN.read_text()
    r = subprocess.run(["gcloud", "auth", "print-access-token", f"--account={cfg['cuenta']}"],
                       capture_output=True, text=True, timeout=40)
    if r.returncode:
        raise Aviso("Venció la sesión de Google. Ejecutá: gcloud auth login --no-activate "
                    + cfg["cuenta"])
    tmp = TOKEN.with_suffix(f".{os.getpid()}.{time.monotonic_ns()}")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
        f.write(r.stdout.strip())
    tmp.replace(TOKEN)
    return r.stdout.strip()


def anotar_uso(n, limite):
    """Reserva caracteres del mes antes de pedirlos; corta al llegar al límite."""
    USO.parent.mkdir(parents=True, exist_ok=True)
    with open(USO, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        uso, mes = json.loads(f.read() or "{}"), time.strftime("%Y-%m")
        if uso.get(mes, 0) + n > limite:
            raise Aviso(f"Llegaste al límite mensual de {limite:,} caracteres.".replace(",", "."))
        uso[mes] = uso.get(mes, 0) + n
        f.seek(0); f.truncate(); f.write(json.dumps(uso))


def generar(texto, voz, cfg):
    archivo = CACHE / (hashlib.sha256(f"{voz}\n{texto}".encode()).hexdigest() + ".ogg")
    if archivo.exists():
        os.utime(archivo)
        return archivo
    anotar_uso(len(texto), cfg["limite_mensual"])
    cuerpo = json.dumps({"input": {"text": texto}, "voice": {"languageCode": voz[:5], "name": voz},
                         "audioConfig": {"audioEncoding": "OGG_OPUS"}}).encode()
    for intento in range(3):
        req = urllib.request.Request(
            "https://texttospeech.googleapis.com/v1/text:synthesize", cuerpo,
            {"Authorization": f"Bearer {token(cfg, intento == 1)}",
             "x-goog-user-project": cfg["proyecto"], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                audio = base64.b64decode(json.load(r)["audioContent"])
            break
        except urllib.error.HTTPError as e:
            detalle = e.read().decode(errors="replace")
            if intento == 2 or e.code not in (401, 429, 500, 502, 503):
                raise Aviso(f"Google respondió {e.code}: {detalle[:250]}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if intento == 2:
                raise Aviso(f"No pude conectar con Google: {e}") from None
        time.sleep(1)
    tmp = archivo.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(audio)
    tmp.replace(archivo)
    return archivo


# ---------- reproductor ----------
class Mpv:
    def __init__(self):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.settimeout(5)
        self.s.connect(str(SOCKET))
        self.f, self.n = self.s.makefile("rb"), 0

    def __call__(self, *comando):
        self.n += 1
        self.s.sendall(json.dumps({"command": comando, "request_id": self.n}).encode() + b"\n")
        for linea in self.f:
            r = json.loads(linea)
            if r.get("request_id") == self.n and "error" in r:
                return r.get("data")
        raise ConnectionError("mpv cerrado")


def activo():
    try:
        return Mpv()
    except OSError:
        return None


def parar():
    m = activo()
    if not m:
        return False
    try:
        m("quit")
    except OSError:
        pass
    for _ in range(40):
        if not activo():
            break
        time.sleep(0.05)
    return True


def reproducir(partes, voz, velocidad, cfg):
    with open(SOCKET.with_suffix(".lock"), "w") as candado:
        fcntl.flock(candado, fcntl.LOCK_EX)
        parar()
        SOCKET.unlink(missing_ok=True)
        subprocess.Popen(["mpv", "--no-config", "--no-video", "--no-terminal", "--idle=yes",
                          f"--input-ipc-server={SOCKET}", f"--speed={velocidad}",
                          *(["--ao=null"] if os.environ.get("LECTOR_MUDO") else [])],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(100):
            if mpv := activo():
                break
            time.sleep(0.05)
        else:
            raise Aviso("No pude iniciar mpv.")
    grupo, pedidos, cargados = ThreadPoolExecutor(2), {}, 0
    try:
        while True:
            pos = mpv("get_property", "playlist-pos")
            quieto = mpv("get_property", "idle-active")
            actual = cargados if quieto or pos is None or pos < 0 else pos
            # Solo se genera un poco por delante de lo que se escucha.
            for i in range(len(pedidos), min(len(partes), actual + ADELANTO + 1)):
                pedidos[i] = grupo.submit(generar, partes[i], voz, cfg)
            if cargados in pedidos and pedidos[cargados].done():
                mpv("loadfile", str(pedidos[cargados].result()), "append-play")
                cargados += 1
                if cargados == 1 and os.environ.get("LECTOR_DEPURAR"):
                    print(f"primer audio: {time.monotonic() - INICIO:.1f} s", flush=True)
                time.sleep(0.1)
            elif cargados == len(partes) and quieto:
                mpv("quit")
                break
            else:
                time.sleep(0.1)
    except (OSError, ValueError):
        pass  # se detuvo la lectura o la reemplazó otra
    except BaseException:
        try:
            mpv("quit")
        except OSError:
            pass
        raise
    grupo.shutdown(wait=False, cancel_futures=True)


def avisar(mensaje):
    print(mensaje, file=sys.stderr)
    if not sys.stderr.isatty() and not os.environ.get("LECTOR_MUDO"):
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications",
                        "--object-path", "/org/freedesktop/Notifications", "--method",
                        "org.freedesktop.Notifications.Notify", "Lector", "0",
                        "audio-speakers", "Lector", mensaje, "[]", "{}", "6000"],
                       capture_output=True, timeout=5)


def main():
    ap = argparse.ArgumentParser(prog="leer", description=__doc__)
    ap.add_argument("entrada", nargs="*", help="archivo, texto o - ; sin nada, lee la selección")
    ap.add_argument("-v", "--voz", choices=VOCES)
    ap.add_argument("-x", "--velocidad", type=float, help="por ejemplo 1.25")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--pausa", action="store_true", help="pausa o continúa")
    g.add_argument("--parar", action="store_true")
    g.add_argument("--uso", action="store_true", help="caracteres usados este mes")
    a = ap.parse_args()
    if a.velocidad is not None and not 0.5 <= a.velocidad <= 3:
        ap.error("la velocidad va de 0.5 a 3")
    cfg = {"voz": "kore", "velocidad": 1.0, "limite_mensual": 900_000,
           **json.loads(CONFIG.read_text())}
    if a.parar:
        parar()
    elif a.pausa:
        if m := activo():
            m("cycle", "pause")
    elif a.uso:
        n = json.loads(USO.read_text() or "{}").get(time.strftime("%Y-%m"), 0) if USO.exists() else 0
        print(f"{n:,} de {cfg['limite_mensual']:,} caracteres este mes".replace(",", "."))
    elif a.velocidad and not a.entrada and (m := activo()):
        m("set_property", "speed", a.velocidad)
    else:
        partes = fragmentar(limpiar(obtener_texto(a.entrada)))
        if not partes:
            raise Aviso("No hay texto para leer.")
        CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
        for viejo in CACHE.glob("*.ogg"):
            if time.time() - viejo.stat().st_mtime > DIAS_CACHE * 86400:
                viejo.unlink(missing_ok=True)
        voz = a.voz or cfg["voz"]
        velocidad = a.velocidad or cfg.get("velocidades", {}).get(voz, cfg["velocidad"])
        reproducir(partes, VOCES[voz], velocidad, cfg)


INICIO = time.monotonic()
if __name__ == "__main__":
    codigo = 0
    try:
        main()
    except Aviso as e:
        avisar(str(e))
        codigo = 1
    except KeyboardInterrupt:
        parar()
    sys.stdout.flush()
    os._exit(codigo)  # no esperar audios que ya nadie va a escuchar
