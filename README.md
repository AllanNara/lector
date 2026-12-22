# Lector

Lee en voz alta el texto seleccionado en Debian con GNOME (X11), usando las voces
Kore y Orus de Google Text-to-Speech (Chirp 3 HD).

## Instalación

Requiere Python 3.11+, `gcloud`, `mpv`, `xclip` y `pdftotext` (paquete `poppler-utils`).

1. En Google Cloud, crear un proyecto con facturación y habilitar Text-to-Speech.
2. Iniciar sesión sin cambiar la cuenta activa: `gcloud auth login --no-activate CUENTA`
3. Copiar `config.ejemplo.json` a `~/.config/lector/config.json` y completarlo.
4. Instalar el comando: `ln -s "$PWD/leer.py" ~/.local/bin/leer`

## Uso

```sh
leer                  # texto seleccionado (o el portapapeles, si no hay selección)
leer -v orus nota.md  # archivo TXT, MD o PDF
leer -x 1.25          # velocidad
leer --pausa          # pausa o continúa
leer --parar
leer --uso            # caracteres usados este mes
```

Atajos de GNOME (Configuración → Teclado → Atajos personalizados), con la ruta completa del comando:

| Atajo | Comando |
|---|---|
| Super+Z | `leer -v orus` |
| Super+X | `leer -v kore` |
| Super+C | `leer --pausa` |
| Super+W | `leer --parar` |

## Privacidad y gasto

El texto leído se envía a Google. Los audios quedan en `~/.cache/lector` y se borran tras
30 días sin uso. La lectura se detiene al llegar a `limite_mensual`.

## Pruebas

`python3 -B test_leer.py`

`probar_voces.py` y `presentaciones.py` comparan voces de Google y OpenAI. Necesitan `uv` y
una clave de OpenAI en `~/.config/lector/openai.key`.

## Licencia

[MIT](LICENSE)
