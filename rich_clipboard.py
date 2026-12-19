import base64
import binascii
import re
from html.parser import HTMLParser
from urllib.parse import quote

from PySide6.QtCore import QBuffer, QIODevice, QMimeData
from PySide6.QtGui import QFont, QImage, QTextCursor, QTextDocument, QTextDocumentFragment, QTextListFormat


PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
BULLET_MARKERS = {
    QTextListFormat.Style.ListDisc: "•",
    QTextListFormat.Style.ListCircle: "◦",
    QTextListFormat.Style.ListSquare: "▪",
}


class FragmentContext(HTMLParser):
    VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
                 "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.open_tags = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID_TAGS:
            self.open_tags.append((tag, self.get_starttag_text()))

    def handle_endtag(self, tag):
        for index in range(len(self.open_tags) - 1, -1, -1):
            if self.open_tags[index][0] == tag:
                del self.open_tags[index:]
                break


def html_fragment_with_context(html):
    # QTextEdit otherwise discards styling on elements surrounding the
    # clipboard's selection markers, such as a bold span or list item.
    start = re.search(r"<!--\s*StartFragment\s*-->", html, re.IGNORECASE)
    if start is None:
        return None
    end = re.search(r"<!--\s*EndFragment\s*-->", html[start.end():], re.IGNORECASE)
    if end is None:
        return None
    prefix = html[:start.start()]
    fragment = html[start.end():start.end() + end.start()]
    context = FragmentContext()
    try:
        context.feed(prefix)
        ancestors = context.open_tags[:]
        context.feed(fragment)
    except (ValueError, AssertionError):
        return None
    if not ancestors:
        return fragment
    head = re.search(r"<head\b[^>]*>.*?</head\s*>", prefix, re.IGNORECASE | re.DOTALL)
    opening = []
    for tag, original in ancestors:
        opening.append(original)
        if tag == "html" and head is not None:
            opening.append(head.group())
    closing = [f"</{tag}>" for tag, _ in reversed(context.open_tags)]
    return "".join(opening) + fragment + "".join(closing)


def image_as_png(image):
    buffer = QBuffer()
    if not image.isNull() and buffer.open(QIODevice.OpenModeFlag.WriteOnly) and image.save(buffer, "PNG"):
        return bytes(buffer.data())
    return b""


def embedded_png(source):
    match = re.fullmatch(r"data:image/[a-z0-9.+-]+;base64,([A-Za-z0-9+/=]+)", source, re.IGNORECASE)
    if match is None:
        return b""
    try:
        data = base64.b64decode(match[1], validate=True)
    except binascii.Error:
        return b""
    if len(data) >= 24 and data.startswith(PNG_HEADER):
        return data
    return image_as_png(QImage.fromData(data))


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


def selection_rtf(document):
    font = document.defaultFont()
    family = escape_rtf(font.family().replace(";", ""))
    size = max(1, round(font.pointSizeF() * 2))
    parts = [
        r"{\rtf1\ansi\uc1\deff0{\fonttbl{\f0 " + family + r";}}"
        r"{\colortbl;\red0\green0\blue255;}\f0\fs" + str(size) + " ",
    ]
    first_block = block = document.begin()
    while block.isValid():
        if block != first_block:
            parts.append(r"\par ")
        text_list = block.textList()
        if text_list is not None:
            marker = BULLET_MARKERS.get(text_list.format().style(), text_list.itemText(block))
            parts.append(escape_rtf(marker) + r"\tab ")
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            fmt = fragment.charFormat()
            if fmt.isImageFormat():
                image = fmt.toImageFormat()
                png = embedded_png(image.name())
                if png:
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
                if fmt.fontItalic():
                    body = r"{\i " + body + "}"
                if fmt.fontUnderline():
                    body = r"{\ul " + body + "}"
                if fmt.fontPointSize() > 0:
                    body = "{\\fs" + str(round(fmt.fontPointSize() * 2)) + " " + body + "}"
                if fmt.isAnchor() and fmt.anchorHref():
                    href = escape_rtf(quote(fmt.anchorHref(), safe=":/?#[]@!$&'()*+,;=%"))
                    body = '{\\field{\\*\\fldinst HYPERLINK "' + href + '"}{\\fldrslt\\cf1 ' + body + "}}"
                parts.append(body)
            fragments += 1
        block = block.next()
    parts.append("}")
    return "".join(parts).encode("ascii")


def clipboard_data(cursor):
    document = QTextDocument()
    document.setDefaultFont(cursor.document().defaultFont())
    QTextCursor(document).insertFragment(QTextDocumentFragment(cursor))
    html = document.toHtml()
    # Qt uses these markers for the native Windows HTML clipboard offsets.
    html = re.sub(r"<body\b[^>]*>", r"\g<0><!--StartFragment-->", html, count=1)
    html = html.replace("</body>", "<!--EndFragment--></body>", 1)
    mime = QMimeData()
    mime.setHtml(html)
    mime.setData('application/x-qt-windows-mime;value="Rich Text Format"', selection_rtf(document))
    mime.setText(document.toPlainText())
    return mime
