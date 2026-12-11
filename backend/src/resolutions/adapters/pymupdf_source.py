from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image

from ..application import latido
from ..application.ports import Band, LineBox
from ..domain.diploma import TextLine
from ..domain.formulario import Trozo
from .mupdf_messages import APERTURAS, drenar

#: PDF user space is 72 dpi. Every render scales from there.
_PDF_DPI = 72.0

#: Con qué calidad se comprime una página que va a viajar por la red. Ochenta y
#: cinco y no setenta y cinco: la diferencia de peso es de 140 KB por página, y
#: lo que se lee son trazos de pluma donde el artefacto de compresión cae justo
#: encima del dato. Comprobado sobre la cara 3 del libro 7, manuscrita: misma
#: cédula, mismo nombre, mismos folios y misma fecha que en PNG.
CALIDAD_JPEG = 85

#: Cuánto puede apartarse la imagen de fondo del tamaño de la hoja, en puntos,
#: para seguir considerándola la hoja entera. Dos: lo que deja un escáner al
#: redondear.
_TOLERANCIA_DE_COBERTURA = 2.0

#: Por encima de este peso no se manda el escaneo original: un JPEG de 600 ppp
#: a color pesa más que la copia en gris a 300 que se mandaría en su lugar, y
#: lo que se gana en rasterizado se pierde subiéndolo. Un libro de la
#: Universidad escaneado en gris a 300 ppp da medio mega por cara.
_PESO_MAXIMO_ESCANEADA = 1_500_000

#: A cuánto se rasteriza para contar tinta. No se va a leer nada con esto: se
#: va a preguntar si la esquina está escrita o en blanco, y para eso sobra.
_INK_DPI = 144.0

#: Por debajo de este lado en píxeles la banda no da para contar columnas.
_INK_MIN_SIDE = 10

#: Cuánto más oscuro que el papel de la banda para contar como entintado. Sobre
#: el gris que devuelve el escáner en las hojas pegadas al lomo, menos de esto
#: empieza a contar la propia textura del papel.
_INK_CONTRAST = 45

#: Y a partir de cuánto ya no es tinta de nadie. Lo escrito a mano sale gris
#: medio; el canto del libro y la sombra del alimentador salen negro saturado.
_INK_SATURATION = 150

#: Qué parte de la columna tiene que estar entintada para que deje de ser un
#: trazo. Una columna llena de arriba abajo es el canto, no una letra.
_INK_FULL_COLUMN = 0.50

#: Cuántas columnas a cada lado de esa franja se descartan con ella. El borde
#: negro deja un halo gris alrededor que tiene el tono de la escritura, y sin
#: esto ese halo se contaba como folio en las hojas más deterioradas del libro.
_INK_HALO = 20


class PdfQueNoSeAbre(ValueError):
    """Un PDF que no se puede leer, con el motivo dicho para el operador.

    Sin esto el trabajo fallaba con lo que dijera MuPDF -- «FileDataError:
    Failed to open file» --, y un PDF con contraseña se abría sin texto y se
    inventariaba como una hoja en blanco, sin decir por qué.
    """

    #: El mensaje ya está escrito para quien opera: se enseña tal cual, sin el
    #: nombre de la clase delante.
    para_el_operador = True


class OrigenNoDisponible(OSError):
    """El PDF está pero no se deja leer: la unidad, no el papel.

    Lo de Z:, una unidad de Zoho WorkDrive TrueSync: el archivo dice su tamaño
    pero, sin conexión con la nube, leerlo falla con «Invalid argument», y
    MuPDF lo contaba como «está dañado». No se reintentaba, y se perdió así
    media muestra de resoluciones el 2026-10-19 con los PDF intactos.
    """

    para_el_operador = True


def _se_deja_leer(path: Path, nombre: str) -> None:
    """Lee los primeros bytes: si eso falla, el problema es la unidad."""
    try:
        with open(path, "rb") as archivo:
            archivo.read(1024)
    except FileNotFoundError:
        raise
    except OSError as error:
        raise OrigenNoDisponible(
            f"«{nombre}» no se pudo leer de la unidad ({error.strerror or error}): la carpeta "
            "de red o de la nube (WorkDrive, OneDrive…) no está entregando el archivo. Se "
            "reintentará; si sigue, revise que la unidad esté conectada y sincronizando."
        ) from error


def _abrir(path: Path, nombre: str):
    try:
        tamano = path.stat().st_size
    except FileNotFoundError:
        raise PdfQueNoSeAbre(
            f"«{nombre}» ya no está en su sitio: se movió o se borró antes de leerlo"
        ) from None
    except PermissionError:
        raise PdfQueNoSeAbre(
            f"«{nombre}» no se deja leer: otro programa lo tiene abierto o no hay permiso"
        ) from None
    # Cualquier otro OSError al mirarlo -- la unidad de red que se cayó un
    # momento -- sube tal cual: no dice nada del PDF, se explica como lo que es
    # y la corrida lo reintenta. Antes se contaba como «está dañado».
    if tamano == 0:
        raise PdfQueNoSeAbre(f"«{nombre}» está vacío (0 bytes): el escaneo no se guardó entero")
    try:
        # Las aperturas, de una en una en el proceso (``APERTURAS``).
        with APERTURAS:
            documento = pymupdf.open(path)
    except FileNotFoundError:
        raise PdfQueNoSeAbre(
            f"«{nombre}» ya no está en su sitio: se movió o se borró antes de leerlo"
        ) from None
    except PermissionError:
        raise PdfQueNoSeAbre(
            f"«{nombre}» no se deja leer: otro programa lo tiene abierto o no hay permiso"
        ) from None
    except Exception as error:  # noqa: BLE001 - MuPDF tiene sus propias excepciones
        # Antes de llamarlo dañado: ¿se deja leer siquiera? Si no, es la unidad.
        _se_deja_leer(path, nombre)
        raise PdfQueNoSeAbre(
            f"«{nombre}» está dañado y no se puede abrir como PDF ({type(error).__name__})"
        ) from error
    if documento.needs_pass:
        documento.close()
        raise PdfQueNoSeAbre(
            f"«{nombre}» está protegido con contraseña: hay que quitársela y volver a cargarlo"
        )
    if documento.page_count == 0:
        documento.close()
        raise PdfQueNoSeAbre(f"«{nombre}» no tiene ninguna página")
    return documento


class PyMuPDFPageSource:
    """A PDF opened once, read page by page.

    Pixmaps are produced on demand and dropped immediately. Rendering a 400-page
    scan eagerly would cost hundreds of megabytes per document, and multiplying
    that by the worker count is how a machine falls over under load.
    """

    def __init__(self, path: Path, nombre: str | None = None) -> None:
        self._path = path
        #: Cómo llamó el operador al archivo. Las subidas se guardan en disco
        #: con un nombre generado, y un aviso que dice "6ea93142663d.pdf" no le
        #: sirve a nadie para saber qué documento venía defectuoso.
        self._nombre = nombre or path.name
        self._document = _abrir(path, self._nombre)
        #: La capa de texto ya extraída, por número de página.
        self._textos: dict[int, str] = {}
        #: Los renglones de cada página con su geometría, en las dos formas en
        #: que se piden, sacados de una sola pasada sobre la estructura de la
        #: página. ``lines_of`` y ``boxes_of`` recorrían esa estructura cada
        #: uno por su cuenta, y en un libro de diplomas se piden las dos --
        #: y ``boxes_of`` varias veces: al rastrear la cédula y al recortar el
        #: nombre --, de modo que MuPDF reconstruía la misma página tres o
        #: cuatro veces por cara.
        self._renglones: dict[int, tuple[list[TextLine], list[LineBox]]] = {}
        #: Las páginas escaneadas giradas -- de cabeza o acostadas -- y el giro
        #: que las endereza, en grados como los aplica MuPDF: se rasterizan
        #: derechas (``enderezar``, ``orientar_las_hojas``).
        self._giros: dict[int, int] = {}

    @property
    def page_count(self) -> int:
        return self._document.page_count

    def enderezar(self, page_number: int, giro: int = 180) -> None:
        """Rasteriza esta página girada ``giro`` grados: media vuelta si se escaneó al revés.

        La hoja de notas de Medicina va a veces cabeza abajo (INTERNADOS
        ROTATORIO 1978-1984, págs. 30, 59, 65): su pie, con el nombre, queda
        arriba e invertido, y el renglón que se recortaba era otro. Una banda
        pedida se refleja para que siga siendo la misma zona de la hoja
        derecha. Su capa de texto, leída al revés, no dice dónde está nada:
        ``boxes_of`` no devuelve renglones y quien recorte usa la altura de las
        demás.

        Un cuarto de vuelta -- 90 o 270 -- es la hoja que entró acostada
        (``orientar_las_hojas``). Con 0 vuelve a rasterizarse como está.
        """
        giro %= 360
        if giro not in (0, 90, 180, 270):
            raise ValueError(f"giro de {giro} grados: sólo 0, 90, 180 o 270")
        if giro:
            self._giros[page_number] = giro
        else:
            self._giros.pop(page_number, None)

    def orientar_las_hojas(self) -> dict[int, int]:
        """Endereza cada hoja que se escaneó girada, mirada en su tinta; devuelve las que giró y cuánto.

        La de cabeza da media vuelta; la acostada -- el libro de lado en el
        escáner --, un cuarto. Ante la duda se deja como vino
        (``adapters.orientacion_de_la_hoja``). Las que ya se enderezaron a mano
        no se tocan. Cuesta unos 25 ms por hoja: el libro de 300 hojas de
        UPD3859712, siete segundos (2026-12-03).
        """
        from .orientacion_de_la_hoja import orientacion_de

        giradas: dict[int, int] = {}
        for numero in range(1, self.page_count + 1):
            if numero in self._giros:
                continue
            latido.pulso()
            try:
                giro = orientacion_de(self._document[numero - 1]).giro
            except Exception:  # noqa: BLE001 - una hoja que no se deja mirar se lee como vino
                continue
            if giro:
                self.enderezar(numero, giro)
                giradas[numero] = giro
        return giradas

    @property
    def giros(self) -> dict[int, int]:
        """Las páginas enderezadas y su giro: lo que el ensamblador aplica a sus PDF para que salgan derechas."""
        return dict(self._giros)

    def giro_de(self, page_number: int) -> int:
        """Cuántos grados se gira esta página al rasterizarla: 0 si se escaneó derecha."""
        return self._giros.get(page_number, 0)

    @property
    def clave_de_lo_leido(self) -> str:
        """Con qué se reconoce este documento en lo que se leyó de él (``application.lo_leido``)."""
        try:
            return str(Path(self._path).resolve())
        except OSError:
            return str(self._path)

    @property
    def nombre(self) -> str:
        """Cómo lo llamó el operador: «UPD… RESOLUCIONES … 1924-1928.pdf». Dice los años del libro (2026-11-30)."""
        return self._nombre

    def text_of(self, page_number: int) -> str:
        """La capa de texto de una página, extraída una sola vez.

        Se guarda lo extraído porque el mismo texto se pide tres veces por
        página en el recorrido normal: al calcular la huella que decide los
        cortes, al preguntarle al catálogo qué clase de papel es cada unidad, y
        al buscarle la fecha. Medido sobre un expediente de 97 páginas eran 249
        extracciones para 97 hojas, y MuPDF vuelve a recorrer la página entera
        cada vez.

        La memoria es acotada y muere con la fuente: el texto plano de ese
        expediente son unos 300 KB, y un `PyMuPDFPageSource` vive lo que dura
        un documento. Guardarlo aquí y no en la aplicación es deliberado --
        el coste es de esta implementación, no del caso de uso, y así ninguna
        firma de `application/` cambia para resolverlo.
        """
        latido.pulso()
        guardado = self._textos.get(page_number)
        if guardado is None:
            guardado = self._document[page_number - 1].get_text("text")
            self._textos[page_number] = guardado
        return guardado

    def sheet_of(self, page_number: int) -> tuple[int, int]:
        """El tamaño físico de la hoja, en puntos enteros.

        Redondeado porque lo que interesa es de qué lote de escaneo salió, no su
        medida exacta: un alimentador no entrega dos veces el mismo decimal.
        """
        rect = self._document[page_number - 1].rect
        return (round(rect.width), round(rect.height))

    def boxes_of(self, page_number: int) -> list[LineBox]:
        """Dónde está cada renglón de la página, en el orden de :meth:`text_of`.

        Es lo que permite distinguir un encabezado de una frase que empieza por
        la palabra "Resolución". Un encabezado va centrado y arriba; en el acta
        de comité del folio 245 del libro 00960-00979, la frase "La Dra. Rosaura
        Arrieta Flórez realiza la respectiva sustentación de la…" parte a mitad
        de página y su segundo renglón empieza justamente por "Resolución No.
        00520 de 202.". En texto plano ese renglón es indistinguible de un
        encabezado; en la página está a media altura y pegado al margen
        izquierdo, y ahí no hay ninguna duda.

        El orden tiene que ser el de ``text_of`` porque las candidatas se
        localizan por número de renglón. MuPDF construye los dos de la misma
        estructura interna, así que coinciden; aun así el llamador comprueba el
        texto antes de fiarse de la caja, porque una geometría mal alineada
        descartaría encabezados de verdad y perder una resolución en silencio es
        exactamente lo que esto viene a evitar.
        """
        # La capa de una hoja girada, leída de lado o de cabeza, no dice dónde
        # está nada en la hoja derecha.
        if page_number in self._giros:
            return []
        return list(self._renglones_de(page_number)[1])

    def size_of(self, page_number: int) -> tuple[float, float]:
        """El ancho y el alto de la página derecha, en puntos: para pasar cajas a fracciones.

        La acostada que se endereza un cuarto de vuelta cambia el ancho por el alto.
        """
        rect = self._document[page_number - 1].rect
        if self._giros.get(page_number) in (90, 270):
            return rect.height, rect.width
        return rect.width, rect.height

    def trozos_of(self, page_number: int) -> list[Trozo]:
        """Los trozos de texto de la página con su caja y su letra.

        Es lo que deja leer un formulario relleno a máquina en su orden: lo
        rellenado va en otra letra y un poco por encima de su renglón, y sólo la
        caja dice a qué renglón pertenece (ver ``domain.formulario``).
        """
        page = self._document[page_number - 1]
        return [
            Trozo(span["text"], *span["bbox"], f"{span['font']}|{span['flags'] & 16}")
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", ())
            for span in line["spans"]
        ]

    def lines_of(self, page_number: int) -> list[TextLine]:
        """The page's lines with enough geometry to know what sits above what.

        ``text_of`` is not enough for a form. These books hand back their lines
        in an order that puts the registration date before the graduate's name,
        so a reader that trusts reading order picks the wrong line off the page.
        The position does not lie.
        """
        return list(self._renglones_de(page_number)[0])

    def _renglones_de(self, page_number: int) -> tuple[list[TextLine], list[LineBox]]:
        guardado = self._renglones.get(page_number)
        if guardado is None:
            guardado = self._extraer_renglones(page_number)
            self._renglones[page_number] = guardado
        return guardado

    def _extraer_renglones(self, page_number: int) -> tuple[list[TextLine], list[LineBox]]:
        """Una pasada por la estructura de la página, y de ella las dos listas."""
        page = self._document[page_number - 1]
        rect = page.rect
        con_medida = bool(rect.width and rect.height)
        lines: list[TextLine] = []
        cajas: list[LineBox] = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", ()):
                texto = "".join(span["text"] for span in line["spans"])
                x0, y0, x1, _ = line["bbox"]
                if con_medida:
                    cajas.append(
                        LineBox(
                            text=texto,
                            center_x=((x0 + x1) / 2 - rect.x0) / rect.width,
                            top=(y0 - rect.y0) / rect.height,
                        )
                    )
                limpio = texto.strip()
                if limpio:
                    lines.append(TextLine(text=limpio, y=y0, x=x0))
        lines.sort(key=lambda item: (item.y, item.x))
        return lines, cajas

    def ink_of(self, page_number: int, band: Band) -> tuple[float, float] | None:
        """Cuánta tinta hay en esa banda, por columnas y sin leer nada.

        Dos cuentas, las dos en proporción de columnas de la banda: cuántas
        llevan tinta de espesor de escritura y cuántas están oscuras de arriba
        abajo. La segunda existe porque el canto del libro y la sombra del
        alimentador entran en la banda tan negros como un trazo, y sólo se
        distinguen por la forma: una firma se reparte a lo ancho, un defecto de
        escaneo llena la columna entera.

        El umbral es relativo al papel de la propia banda, no un valor fijo: el
        escaneo de un libro encuadernado cambia de tono de una hoja a la
        siguiente -- la que estaba junto al lomo sale gris -- y un umbral
        absoluto leería esa hoja entera como tinta.

        Se rasteriza a 144 ppp, que es poco para leer y de sobra para saber si
        hay algo escrito. A esa escala la banda del folio son unos cuarenta mil
        píxeles y el libro entero se mide en once segundos.
        """
        latido.pulso()
        page = self._document[page_number - 1]
        giro = self._giros.get(page_number, 0)
        clip = _recorte(page.rect, _banda_sin_girar(band, giro))
        zoom = _INK_DPI / _PDF_DPI
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(zoom, zoom).prerotate(giro),
            clip=clip,
            colorspace=pymupdf.csGRAY,
            alpha=False,
        )
        ancho, alto, muestras = pixmap.width, pixmap.height, pixmap.samples
        if ancho < _INK_MIN_SIDE or alto < _INK_MIN_SIDE:
            return None

        # El papel de esta banda, no un blanco de referencia: la hoja pegada al
        # lomo sale gris entera y un umbral absoluto la leería como tinta.
        papel = _mediana(muestras, ancho, alto)
        entintado = papel - _INK_CONTRAST
        saturado = papel - _INK_SATURATION

        # Cada píxel se clasifica de una vez con una tabla de 256 entradas, y
        # cada columna se suma sobre un corte con paso. Es la misma cuenta que
        # hacía un bucle en Python píxel a píxel, y da los mismos números en
        # todas las páginas contra las que se comprobó; lo que cambia es que
        # el libro entero se mide en un segundo en vez de en diez.
        #
        # Lo escrito a mano sale en grises; lo que pone el escáner -- canto,
        # sombra, borde de la hoja levantada -- sale negro del todo. Quedarse
        # con los grises descarta casi todo el defecto de escaneo sin tocar la
        # escritura: eso es la segunda tabla.
        es_oscuro = bytes(1 if valor < entintado else 0 for valor in range(256))
        es_trazo = bytes(1 if saturado <= valor < entintado else 0 for valor in range(256))
        oscuros = muestras.translate(es_oscuro)
        trazos = muestras.translate(es_trazo)
        oscuras = [sum(oscuros[x::ancho]) for x in range(ancho)]
        trazo = [sum(trazos[x::ancho]) for x in range(ancho)]

        # Una columna entintada de arriba abajo no es un trazo: es el canto del
        # libro. Se veta ella y lo que tiene al lado, porque alrededor de esa
        # franja queda un halo gris que sí tiene tono de escritura.
        vetadas: set[int] = set()
        for x in range(ancho):
            if oscuras[x] > _INK_FULL_COLUMN * alto:
                vetadas.update(range(max(0, x - _INK_HALO), min(ancho, x + _INK_HALO + 1)))

        tinta = sum(trazo[x] for x in range(ancho) if x not in vetadas)
        # Normalizado por el cuadrado del alto -- "cuántos caracteres caben en
        # esto" -- y no por el área de la banda: medido en fracción de ancho, un
        # folio de un dígito se perdía por pequeño al lado de uno de tres.
        return (tinta / (alto * alto), len(vetadas) / ancho)

    def render(
        self,
        page_number: int,
        band: Band | None = None,
        dpi: int = 200,
        formato: str = "png",
        *,
        girar: bool = False,
        ensanchar: float = 1.0,
    ) -> bytes:
        """La página, o una banda de ella, rasterizada en gris.

        ``formato`` es ``"png"`` para lo que va a leer el motor de casa -- que
        lo lee un 20 % más rápido que otra cosa -- y ``"jpeg"`` para lo que va
        a viajar al proveedor de pago, que lo recibe igual pero pesa cuatro
        veces menos y, sobre todo, se codifica cinco veces más rápido: sobre
        una cara de 300 ppp, escribir el PNG cuesta un cuarto de segundo del
        hilo que rasteriza, y ese hilo es el único que puede rasterizar.

        ``girar`` da la banda tal cual, girada media vuelta: el renglón de un
        acta escaneada de cabeza (``render_girada``).

        ``ensanchar`` estira la imagen a lo ancho: separa las cifras manuscritas
        que se tocan, para que el juez de la cifra no lea dos como una
        (2026-12-11).

        La banda se pide en la hoja derecha: en la que se enderezó
        (``enderezar``) es la misma zona de la hoja que se ve derecha, y la
        imagen sale derecha.
        """
        page = self._document[page_number - 1]
        giro = self._giros.get(page_number, 0)
        clip = None
        if band is not None:
            # ``girar`` es la media vuelta de la banda tal cual está en la
            # página: la que se tomaría sin enderezar, volteada.
            clip = _recorte(page.rect, band if girar else _banda_sin_girar(band, giro))
        if girar:
            giro = (giro + 180) % 360

        zoom = dpi / _PDF_DPI
        # prerotate gira antes de escalar: el ancho es el de la imagen ya derecha.
        matriz = pymupdf.Matrix(zoom * ensanchar, zoom)
        pixmap = page.get_pixmap(
            matrix=matriz.prerotate(giro) if giro else matriz,
            clip=clip,
            # Greyscale: Tesseract binarises anyway, and it is a third of the
            # bytes to move around per page.
            colorspace=pymupdf.csGRAY,
            alpha=False,
        )
        # Una página más rasterizada: el trabajo sigue vivo (2026-11-27). Cubre
        # los bucles que sólo renderizan, sin pedirle nada a nadie.
        latido.pulso()
        if formato == "jpeg":
            # Con PIL y no con MuPDF: el codificador de MuPDF tarda 160 ms en
            # una cara de 300 ppp y el de PIL -- libjpeg-turbo -- catorce, y
            # los dos producen el mismo JPEG a la misma calidad.
            salida = BytesIO()
            Image.frombuffer(
                "L", (pixmap.width, pixmap.height), pixmap.samples, "raw", "L", 0, 1
            ).save(salida, "JPEG", quality=CALIDAD_JPEG)
            return salida.getvalue()
        return pixmap.tobytes("png")

    def tira_de_la_cifra(
        self,
        page_number: int,
        band: Band,
        dpi: int = 600,
        borrar: tuple[tuple[float, float, float, float], ...] | list[tuple[float, float, float, float]] = (),
        zonas: list[tuple[float, float, float, float]] | tuple[tuple[float, float, float, float], ...] = ((0.0, 0.0, 1.0, 1.0),),
    ) -> bytes | None:
        """La cifra escrita a mano en ``band``, trazo por trazo, enderezada y en una tira (``trazos_de_la_cifra``).

        ``borrar``: las palabras impresas de la banda, en fracciones de ella;
        ``zonas``: dónde puede ir sólo la tinta del dato (``zonas_de_la_tinta``).
        ``None`` si la tinta no se deja partir en trazos.
        """
        from .trazos_de_la_cifra import tira_en_jpeg

        return tira_en_jpeg(self.render(page_number, band, dpi), borrar, zonas)

    def render_girada(self, page_number: int, band: Band | None = None, dpi: int = 200) -> bytes:
        """La banda de la página girada media vuelta: el renglón de una hoja escaneada de cabeza.

        Gira MuPDF al rasterizar, sin PIL: la aplicación lo pedía girando la
        imagen ella misma, y el núcleo no depende de librerías de imagen
        (``scripts/check_layers.py``).
        """
        return self.render(page_number, band, dpi, girar=True)

    def imagen_escaneada(self, page_number: int) -> bytes | None:
        """El JPEG con que se escaneó esta cara, tal cual está dentro del PDF.

        Un libro escaneado es, página por página, una sola imagen que cubre la
        hoja entera, y rasterizarla para mandarla al proveedor es decodificar
        ese JPEG, volver a muestrearlo y volver a comprimirlo: 170 ms de este
        hilo por cara -- el único que puede rasterizar -- para obtener una copia
        peor de lo que ya había. Sacar la imagen tal cual cuesta un milisegundo
        y es la misma tinta que vio el escáner.

        Sólo cuando es seguro que lo que hay dentro es lo que se ve: una única
        imagen, en JPEG, que cubre la página, sin rotación ni en la página ni
        en su colocación, y de un peso que compense mandarla entera. Cualquier
        otra cosa -- dos imágenes, una girada, un escaneo a 600 ppp de cinco
        megas -- devuelve ``None`` y quien pregunta rasteriza como siempre.
        """
        page = self._document[page_number - 1]
        if page.rotation or page_number in self._giros:
            return None
        imagenes = page.get_images(full=True)
        if len(imagenes) != 1:
            return None
        xref = imagenes[0][0]
        try:
            colocaciones = page.get_image_rects(xref, transform=True)
        except Exception:  # noqa: BLE001 - sin colocación no se sabe qué se ve
            return None
        if len(colocaciones) != 1:
            return None
        rect, matriz = colocaciones[0]
        hoja = page.rect
        if abs(rect.width - hoja.width) > _TOLERANCIA_DE_COBERTURA or abs(
            rect.height - hoja.height
        ) > _TOLERANCIA_DE_COBERTURA:
            return None
        if abs(matriz.b) > 1e-6 or abs(matriz.c) > 1e-6 or matriz.a <= 0 or matriz.d <= 0:
            return None
        try:
            extraida = self._document.extract_image(xref)
        except Exception:  # noqa: BLE001 - una imagen que no se deja sacar se rasteriza
            return None
        if extraida.get("ext") not in ("jpeg", "jpg"):
            return None
        # Gris o RGB. Un JPEG en CMYK es de imprenta, no de escáner, y no todo
        # el mundo lo decodifica como se ve.
        if int(extraida.get("colorspace") or 0) > 3:
            return None
        imagen = extraida.get("image") or b""
        if not imagen or len(imagen) > _PESO_MAXIMO_ESCANEADA:
            return None
        return imagen

    def close(self) -> None:
        self._document.close()
        # Y con él, el texto que se guardó de sus páginas: la fuente se cierra
        # cuando el documento está entregado, y a partir de ahí nadie va a
        # volver a pedirlo.
        self._textos.clear()
        self._renglones.clear()
        # Lo que MuPDF fue anotando mientras se leía el documento -- un perfil
        # de color roto, un objeto que no está donde dice -- traducido y con el
        # nombre del archivo delante. Aquí y no en cada página: las páginas se
        # leen en varios hilos sobre este mismo PDF y el almacén de MuPDF es uno
        # solo para todo el proceso, así que decir de qué página vino cada aviso
        # sería adjudicarlo al azar.
        drenar(self._nombre)

    def __enter__(self) -> PyMuPDFPageSource:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _banda_sin_girar(band: Band, giro: int) -> Band:
    """La zona de la página sin girar que se ve en ``band`` de la página girada ``giro`` grados.

    MuPDF, al girar con ``prerotate``, lleva la fracción (u, v) de la página a
    (1 - v, u) con 90, a (1 - u, 1 - v) con 180 y a (v, 1 - u) con 270. Aquí se
    deshace: en la acostada de UPD3859712 que se endereza con 270, la franja de
    arriba de la hoja derecha es el borde derecho de la página escaneada.
    """
    if giro == 90:
        return Band(band.y0, 1 - band.x1, band.y1, 1 - band.x0)
    if giro == 180:
        return Band(1 - band.x1, 1 - band.y1, 1 - band.x0, 1 - band.y0)
    if giro == 270:
        return Band(1 - band.y1, band.x0, 1 - band.y0, band.x1)
    return band


def _recorte(rect: pymupdf.Rect, band: Band) -> pymupdf.Rect:
    """La banda, en fracciones de la página, en puntos de la página."""
    return pymupdf.Rect(
        rect.x0 + band.x0 * rect.width,
        rect.y0 + band.y0 * rect.height,
        rect.x0 + band.x1 * rect.width,
        rect.y0 + band.y1 * rect.height,
    )


def _mediana(muestras: bytes, ancho: int, alto: int) -> int:
    """El tono de gris que parte la banda por la mitad, sin ordenar los píxeles.

    Se cuenta un histograma de 256 celdas y se recorre hasta pasar la mitad.
    Ordenar cuarenta mil bytes para quedarse con el del medio costaba más que
    todo el resto de la medida.
    """
    histograma = Image.frombuffer("L", (ancho, alto), muestras, "raw", "L", 0, 1).histogram()
    mitad = len(muestras) // 2
    acumulado = 0
    for valor, cuenta in enumerate(histograma):
        acumulado += cuenta
        if acumulado > mitad:
            return valor
    return 255


class PyMuPDFDocumentStore:
    def __init__(self, nombre: str | None = None) -> None:
        #: El nombre con que se informa de lo que traiga el documento. Lo pone
        #: quien monta el trabajo, que es el único que sabe cómo se llamaba el
        #: archivo antes de subirlo.
        self._nombre = nombre

    def open(self, document: Path) -> PyMuPDFPageSource:
        return PyMuPDFPageSource(document, self._nombre)
