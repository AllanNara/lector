import unittest, leer
class T(unittest.TestCase):
    def test_limpiar(self):
        c = leer.limpiar
        for a, b in [("Cuesta US$ 48,50.", "Cuesta 48 dólares con 50."), ("US$1.40 y US$1.200", "1 dólares con 40 y 1.200 dólares."),
                     ("USD 20.", "20 dólares."), ("# Título\nTexto **fuerte** y `x_y`.", "Título.\n\nTexto fuerte y x_y."),
                     ("- uno\n- dos", "uno.\n\ndos."), ("ver [guía](http://a.b/c).", "ver guía."),
                     ("Mirá https://a.b/c?d=1.", "Mirá enlace."), ("una línea larga que viene cortada desde un docu-\nmento común.", "una línea larga que viene cortada desde un documento común."),
                     ("snake_case y __init__", "snake_case y init.")]:
            self.assertEqual(c(a), b)
    def test_fragmentos(self):
        for t in ["Hola mundo, esto es una prueba. " * 100, "x" * 2000, "palabra " * 500, "Hola."]:
            f = leer.fragmentar(t)
            self.assertEqual("".join("".join(f).split()), "".join(t.split()))
            self.assertLessEqual(len(f[0]), leer.PRIMERO); self.assertLessEqual(max(map(len, f)), leer.RESTO)
        self.assertEqual(leer.fragmentar("— . —"), [])
unittest.main()
