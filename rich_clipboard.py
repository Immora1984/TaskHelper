import base64
import binascii
import re
from urllib.parse import quote

from PySide6.QtCore import QMimeData
from PySide6.QtGui import QFont, QTextCursor, QTextDocument, QTextDocumentFragment


def escape_rtf(text):
    encoded = text.encode("utf-16-le", errors="surrogatepass")
    units = (
        int.from_bytes(encoded[index:index + 2], "little", signed=True)
        for index in range(0, len(encoded), 2)
    )
    parts = []
    for unit in units:
        if unit == 9:
            parts.append(r"\tab ")
        elif unit in (10, 13, 8232):
            parts.append(r"\line ")
        elif 32 <= unit < 127:
            char = chr(unit)
            parts.append("\\" + char if char in "\\{}" else char)
        else:
            parts.append(f"\\u{unit}?")
    return "".join(parts)


def selection_rtf(cursor):
    document = QTextDocument()
    QTextCursor(document).insertFragment(QTextDocumentFragment(cursor))
    parts = [r"{\rtf1\ansi\uc1{\colortbl;\red0\green0\blue255;} "]
    first_block = block = document.begin()
    while block.isValid():
        if block != first_block:
            parts.append(r"\par ")
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            fmt = fragment.charFormat()
            if fmt.isImageFormat():
                image = fmt.toImageFormat()
                match = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", image.name())
                if match:
                    try:
                        png = base64.b64decode(match[1], validate=True)
                    except binascii.Error:
                        png = b""
                    if len(png) >= 24 and png.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
                        width = int.from_bytes(png[16:20], "big")
                        height = int.from_bytes(png[20:24], "big")
                        parts.append(
                            f"{{\\pict\\pngblip\\picw{width}\\pich{height}"
                            f"\\picwgoal{round((image.width() or width) * 15)}"
                            f"\\pichgoal{round((image.height() or height) * 15)} {png.hex()}}}"
                        )
            else:
                body = escape_rtf(fragment.text())
                if fmt.fontWeight() >= QFont.Weight.Bold:
                    body = r"{\b " + body + "}"
                if fmt.fontUnderline():
                    body = r"{\ul " + body + "}"
                if fmt.isAnchor() and fmt.anchorHref():
                    href = escape_rtf(quote(fmt.anchorHref(), safe=":/?#[]@!$&'()*+,;=%"))
                    body = '{\\field{\\*\\fldinst HYPERLINK "' + href + '"}{\\fldrslt\\cf1 ' + body + "}}"
                parts.append(body)
            fragments += 1
        block = block.next()
    parts.append("}")
    return "".join(parts).encode("ascii")


def clipboard_data(cursor):
    fragment = QTextDocumentFragment(cursor)
    mime = QMimeData()
    mime.setText(fragment.toPlainText())
    mime.setHtml(fragment.toHtml())
    mime.setData('application/x-qt-windows-mime;value="Rich Text Format"', selection_rtf(cursor))
    return mime
