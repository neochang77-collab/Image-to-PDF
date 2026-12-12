"""Image to PDF - WinUI 3 (Fluent) dark edition. Same features as before, fast startup.

Design notes
  * Fluent dark tokens (Mica base #202020, card #2B2B2B, accent #60CDFF, 4px controls / 8px cards).
  * Native Mica backdrop on Windows 11 22H2+ (falls back to a solid #202020 elsewhere).
    Set USE_MICA = False (or env IMAGETOPDF_NO_MICA=1) to force the solid fallback.
  * Everything is laid out with layouts / logical pixels -> scales with Windows display scaling
    (100-300 %, fractional included). Settings pane reflows from 2 columns to 1 and scrolls on small windows.
"""
import sys, os, ctypes
from PySide6.QtCore import Qt, QThread, Signal, QRectF, QRect, QSize, QUrl, QLocale
from PySide6.QtGui import (QPainter, QColor, QPen, QPainterPath, QFont, QFontDatabase, QFontMetrics, QIcon, QPixmap,
                           QPalette, QAction, QGuiApplication, QKeySequence, QShortcut, QDesktopServices)
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame, QLabel,
    QListWidget, QPushButton, QToolButton, QAbstractButton, QRadioButton, QCheckBox, QLineEdit, QFileDialog, QMenu,
    QAbstractItemView, QButtonGroup, QProgressBar, QDoubleSpinBox, QSpinBox, QScrollArea, QSizePolicy,
    QStyledItemDelegate, QStyle)

import engine  # light: heavy libs are imported lazily inside engine.build

USE_MICA = os.environ.get("IMAGETOPDF_NO_MICA") != "1"

# ---------------------------------------------------------------- Fluent dark tokens
T = dict(
    bg="#202020", layer="#272727", card="#2B2B2B", well="#242424", stroke="#353535",
    ctl="#383838", ctl_hover="#3E3E3E", ctl_press="#323232", ctl_stroke="#474747", ctl_off="#323232",
    strong="#9A9A9A", strong_off="#5C5C5C",
    text="#FFFFFF", text2="#C8C8C8", text3="#9D9D9D", disabled="#6E6E6E",
    accent="#60CDFF", accent_hover="#5BBDEA", accent_press="#55ADD5", accent_off="#434343", on_accent="#000000",
    on_accent_off="#8D8D8D", menu="#2C2C2C", menu_stroke="#454545",
)
ICON_FONT = None          # "Segoe Fluent Icons" / "Segoe MDL2 Assets" when available (set in main)
NUM_SUFFIX = {"inches": "in", "cm": "cm", "mm": "mm"}

_QSS = """
QWidget { color: @text; }
QLabel { background: transparent; }
QLabel#title { font-size: 20pt; font-weight: 600; }
QLabel#subtitle { color: @text2; }
QLabel#caption { color: @text2; font-size: 9pt; }
QLabel#caption:disabled, QLabel:disabled { color: @disabled; }
QLabel#cardTitle { font-size: 11pt; font-weight: 600; }
QLabel#count { color: @text3; font-size: 9pt; }

#card { background: @card; border: 1px solid @stroke; border-radius: 8px; }
#sep { background: @stroke; border: none; min-height: 1px; max-height: 1px; }
#footer { background: @layer; border-top: 1px solid @stroke; }
#settingsScroll, #settingsInner { background: transparent; border: none; }

QLineEdit, QSpinBox, QDoubleSpinBox { background: @ctl; border: 1px solid @ctl_stroke; border-bottom: 1px solid @strong;
  border-radius: 4px; padding: 0 10px; selection-background-color: @accent; selection-color: @on_accent; }
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover { background: @ctl_hover; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus { background: #1F1F1F; border-bottom: 2px solid @accent; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled { background: @ctl_off; color: @disabled;
  border: 1px solid @stroke; }
QLineEdit:read-only { color: @text2; }

QPushButton { background: @ctl; border: 1px solid @ctl_stroke; border-radius: 4px; padding: 0 14px; }
QPushButton:hover { background: @ctl_hover; }
QPushButton:pressed { background: @ctl_press; color: @text2; }
QPushButton:disabled { background: @ctl_off; color: @disabled; border: 1px solid @stroke; }
QPushButton#accent { background: @accent; border: 1px solid @accent; color: @on_accent; font-weight: 600; padding: 0 18px; }
QPushButton#accent:hover { background: @accent_hover; border-color: @accent_hover; }
QPushButton#accent:pressed { background: @accent_press; border-color: @accent_press; color: #1A1A1A; }
QPushButton#accent:disabled { background: @accent_off; border-color: @accent_off; color: @on_accent_off; }

QToolButton { background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 0 8px; }
QToolButton:hover { background: rgba(255,255,255,15); }
QToolButton:pressed { background: rgba(255,255,255,8); }
QToolButton:disabled { color: @disabled; }

QListWidget#fileList { background: @well; border: 1px solid @stroke; border-radius: 6px; outline: 0; }
QListWidget#fileList:focus { border: 1px solid @strong_off; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #7A7A7A; border-radius: 3px; min-height: 36px; margin: 0 3px; }
QScrollBar::handle:vertical:hover { background: #A0A0A0; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: #7A7A7A; border-radius: 3px; min-width: 36px; margin: 3px 0; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: none; }

QProgressBar { background: #4A4A4A; border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }
QProgressBar::chunk { background: @accent; border-radius: 2px; }

#infoBox { border-radius: 6px; border: 1px solid rgba(255,255,255,18); }
#infoBox[sev="success"] { background: #393D1B; } #infoBox[sev="error"] { background: #442726; }
#infoBox[sev="warning"] { background: #433519; } #infoBox[sev="info"] { background: #303030; }
QLabel#infoIcon { border-radius: 10px; color: #000000; font-weight: 700; font-size: 9pt;
  min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; }
QLabel#infoIcon[sev="success"] { background: #6CCB5F; } QLabel#infoIcon[sev="error"] { background: #FF99A4; }
QLabel#infoIcon[sev="warning"] { background: #FCE100; } QLabel#infoIcon[sev="info"] { background: @accent; }
QLabel#infoTitle { font-weight: 600; } QLabel#infoMsg { color: @text2; }

QMenu { background: @menu; border: 1px solid @menu_stroke; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 7px 28px 7px 12px; margin: 1px 2px; border-radius: 4px; }
QMenu::item:selected { background: #3D3D3D; }
QMenu::item:disabled { color: @disabled; }
QMenu::separator { height: 1px; background: @menu_stroke; margin: 4px 8px; }
QToolTip { background: @menu; color: @text; border: 1px solid @menu_stroke; padding: 4px 8px; }
"""
QSS = _QSS
for _k in sorted(T, key=len, reverse=True):
    QSS = QSS.replace("@" + _k, T[_k])


# ---------------------------------------------------------------- helpers
def repolish(w):
    w.style().unpolish(w); w.style().polish(w)


def fh(w, h=32):
    w.setFixedHeight(h); return w


def glyph_icon(ch, size=16):
    """QIcon from a Segoe Fluent / MDL2 glyph (normal + disabled). Empty icon if the font is missing."""
    if not ICON_FONT:
        return QIcon()
    scale = max(QGuiApplication.primaryScreen().devicePixelRatio(), 2.0)
    icon = QIcon()
    for mode, col in ((QIcon.Mode.Normal, T["text"]), (QIcon.Mode.Disabled, T["disabled"])):
        pm = QPixmap(int(size * scale), int(size * scale)); pm.setDevicePixelRatio(scale); pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        f = QFont(ICON_FONT); f.setPixelSize(size); p.setFont(f); p.setPen(QColor(col))
        p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, ch); p.end()
        icon.addPixmap(pm, mode)
    return icon


def dark_icon_glyph(ch, size=16):
    """Same glyph in black (for the accent button)."""
    if not ICON_FONT:
        return QIcon()
    scale = max(QGuiApplication.primaryScreen().devicePixelRatio(), 2.0)
    pm = QPixmap(int(size * scale), int(size * scale)); pm.setDevicePixelRatio(scale); pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm); f = QFont(ICON_FONT); f.setPixelSize(size); p.setFont(f); p.setPen(QColor(T["on_accent"]))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, ch); p.end()
    return QIcon(pm)



# ---------------------------------------------------------------- app logo (vector: crisp at any DPI)
def paint_logo(p, x, y, s):
    """Rounded accent tile with a document page showing a picture glyph (image -> PDF)."""
    from PySide6.QtGui import QLinearGradient, QPolygonF
    from PySide6.QtCore import QPointF
    p.save(); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setPen(Qt.PenStyle.NoPen)
    g = QLinearGradient(x, y, x, y + s); g.setColorAt(0, QColor("#7CD8FF")); g.setColorAt(1, QColor("#3FA9EA"))
    p.setBrush(g); p.drawRoundedRect(QRectF(x, y, s, s), s * 0.22, s * 0.22)
    P = lambda fx, fy: QPointF(x + fx * s, y + fy * s)
    x0, x1, y0, y1, f = 0.27, 0.73, 0.17, 0.83, 0.15
    p.setBrush(QColor("#FFFFFF"))
    p.drawPolygon(QPolygonF([P(x0, y0), P(x1 - f, y0), P(x1, y0 + f), P(x1, y1), P(x0, y1)]))
    p.setBrush(QColor("#BFE6FA")); p.drawPolygon(QPolygonF([P(x1 - f, y0), P(x1 - f, y0 + f), P(x1, y0 + f)]))
    p.setBrush(QColor("#3FA9EA")); p.drawEllipse(P(0.42, 0.42), s * 0.05, s * 0.05)
    p.setBrush(QColor("#1B7FB8")); p.drawPolygon(QPolygonF([P(0.31, 0.76), P(0.46, 0.52), P(0.61, 0.76)]))
    p.setBrush(QColor("#3FA9EA")); p.drawPolygon(QPolygonF([P(0.50, 0.76), P(0.60, 0.62), P(0.69, 0.76)]))
    p.restore()


class Logo(QWidget):
    def __init__(self, size=44):
        super().__init__(); self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self); paint_logo(p, 0, 0, self.width())


def app_icon():
    ic = QIcon()
    for sz in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        pm = QPixmap(sz, sz); pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm); paint_logo(p, 0, 0, sz); p.end(); ic.addPixmap(pm)
    return ic

# ---------------------------------------------------------------- controls
class NumberBox(QDoubleSpinBox):
    """WinUI NumberBox look: no spin arrows, trailing zeros trimmed, locale-correct."""
    def __init__(self, value=0.0, suffix="", minw=96):
        super().__init__()
        self.setDecimals(3); self.setRange(0, 9999); self.setValue(value); self.setSuffix(suffix)
        self.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
        self.setMinimumWidth(minw); self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); fh(self)

    def textFromValue(self, v):
        loc = QLocale(self.locale()); loc.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
        s = loc.toString(float(v), "f", 3); dp = loc.decimalPoint()
        if dp in s:
            s = s.rstrip("0").rstrip(dp)
        return s or "0"


def int_box(lo, hi, v, suffix="", minw=96):
    s = QSpinBox(); s.setRange(lo, hi); s.setValue(v); s.setSuffix(suffix)
    s.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons); s.setMinimumWidth(minw)
    s.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed); return fh(s)


_B = 20   # indicator size (logical px)


def _paint_toggle(w, radio):
    p = QPainter(w); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    on, en = w.isChecked(), w.isEnabled()
    hov, dn = en and w.underMouse(), en and w.isDown()
    box = QRectF(0.5, (w.height() - _B) / 2 + 0.5, _B - 1, _B - 1)
    if on:
        fill = QColor(T["accent_press"] if dn else T["accent_hover"] if hov else T["accent"]) if en else QColor(T["accent_off"])
        pen = Qt.PenStyle.NoPen
    else:
        fill = QColor(255, 255, 255, 8 if dn else 21 if hov else 11) if en else QColor(0, 0, 0, 0)
        pen = QPen(QColor(T["strong"] if en else T["strong_off"]), 1)
    p.setPen(pen); p.setBrush(fill)
    p.drawEllipse(box) if radio else p.drawRoundedRect(box, 4, 4)
    if on:
        mark = QColor(T["on_accent"] if en else T["on_accent_off"])
        if radio:
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(mark); p.drawEllipse(box.center(), 3.5 + (0 if dn else 0.5), 3.5 + (0 if dn else 0.5))
        else:
            path = QPainterPath(); x, y = box.left(), box.top()
            path.moveTo(x + 5.0, y + 9.8); path.lineTo(x + 8.0, y + 12.8); path.lineTo(x + 14.2, y + 6.0)
            p.setPen(QPen(mark, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(path)
    p.setFont(w.font()); p.setPen(QColor(T["text"] if en else T["disabled"]))
    p.drawText(QRect(_B + 10, 0, w.width() - _B - 10, w.height()),
               int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), w.text())
    if getattr(w, "_kb", False):
        p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(QColor("#FFFFFF"), 1.5))
        p.drawRoundedRect(QRectF(w.rect()).adjusted(1, 2, -1, -2), 4, 4)


def _toggle_hint(w):
    return QSize(_B + 10 + w.fontMetrics().horizontalAdvance(w.text()) + 6, 30)


class FluentCheck(QCheckBox):
    def __init__(self, text, checked=False):
        super().__init__(text); self._kb = False; self.setChecked(checked)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover); self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    def sizeHint(self): return _toggle_hint(self)
    def minimumSizeHint(self): return _toggle_hint(self)
    def paintEvent(self, _): _paint_toggle(self, False)
    def enterEvent(self, e): super().enterEvent(e); self.update()
    def leaveEvent(self, e): super().leaveEvent(e); self.update()
    def focusInEvent(self, e):
        self._kb = e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)
        super().focusInEvent(e)
    def focusOutEvent(self, e): self._kb = False; super().focusOutEvent(e)
    def mousePressEvent(self, e): self._kb = False; super().mousePressEvent(e)


class FluentRadio(QRadioButton):
    def __init__(self, text, group=None, checked=False):
        super().__init__(text); self._kb = False
        if group: group.addButton(self)
        self.setChecked(checked)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover); self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    def sizeHint(self): return _toggle_hint(self)
    def minimumSizeHint(self): return _toggle_hint(self)
    def paintEvent(self, _): _paint_toggle(self, True)
    def enterEvent(self, e): super().enterEvent(e); self.update()
    def leaveEvent(self, e): super().leaveEvent(e); self.update()
    def focusInEvent(self, e):
        self._kb = e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)
        super().focusInEvent(e)
    def focusOutEvent(self, e): self._kb = False; super().focusOutEvent(e)
    def mousePressEvent(self, e): self._kb = False; super().mousePressEvent(e)


class Card(QFrame):
    """Settings-style card: 8px radius, 1px stroke, 16px padding."""
    def __init__(self, title=None):
        super().__init__(); self.setObjectName("card")
        self.body = QVBoxLayout(self); self.body.setContentsMargins(16, 14, 16, 16); self.body.setSpacing(8)
        if title:
            t = QLabel(title); t.setObjectName("cardTitle"); self.body.addWidget(t); self.body.addSpacing(2)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)


def caption(text):
    l = QLabel(text); l.setObjectName("caption"); return l


def field(label, widget):
    """Caption above a control. Returns (layout, label)."""
    box = QVBoxLayout(); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(4)
    l = caption(label); box.addWidget(l); box.addWidget(widget); return box, l


def hline():
    f = QFrame(); f.setObjectName("sep"); f.setFixedHeight(1); return f


def indent_row(*items, indent=30, stretch=True):
    h = QHBoxLayout(); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(16); h.addSpacing(indent - 16 if indent > 16 else 0)
    for it in items: h.addWidget(it)
    if stretch: h.addStretch(1)
    return h


# ---------------------------------------------------------------- info bar
class InfoBar(QWidget):
    """WinUI InfoBar (success / error / warning / info) with optional action + close."""
    def __init__(self):
        super().__init__(); self._cb = None
        outer = QVBoxLayout(self); outer.setContentsMargins(24, 0, 24, 12)
        self.box = QFrame(); self.box.setObjectName("infoBox"); outer.addWidget(self.box)
        h = QHBoxLayout(self.box); h.setContentsMargins(14, 10, 8, 10); h.setSpacing(12)
        self.icon = QLabel(); self.icon.setObjectName("infoIcon"); self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v = QVBoxLayout(); v.setSpacing(1)
        self.title = QLabel(); self.title.setObjectName("infoTitle")
        self.msg = QLabel(); self.msg.setObjectName("infoMsg"); self.msg.setWordWrap(True)
        self.msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.title); v.addWidget(self.msg)
        self.act = fh(QPushButton(), 30); self.act.clicked.connect(lambda: self._cb and self._cb())
        self.x = QToolButton(); self.x.setText("✕"); self.x.setFixedSize(32, 32); self.x.setToolTip("Dismiss")
        self.x.clicked.connect(self.hide)
        h.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop); h.addLayout(v, 1); h.addWidget(self.act, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.x, 0, Qt.AlignmentFlag.AlignVCenter); self.hide()

    def show_msg(self, sev, title, msg="", action=None, cb=None):
        for w in (self.box, self.icon):
            w.setProperty("sev", sev); repolish(w)
        self.icon.setText({"success": "✓", "error": "✕", "warning": "!", "info": "i"}[sev])
        self.title.setText(title); self.msg.setText(msg); self.msg.setVisible(bool(msg))
        self._cb = cb; self.act.setVisible(bool(action)); self.act.setText(action or "")
        self.show()


# ---------------------------------------------------------------- file list
class FileDelegate(QStyledItemDelegate):
    H = 52

    def sizeHint(self, opt, idx):
        return QSize(opt.rect.width(), self.H)

    def paint(self, p, opt, idx):
        p.save(); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(opt.rect).adjusted(4, 2, -4, -2)
        sel = bool(opt.state & QStyle.StateFlag.State_Selected)
        hov = bool(opt.state & QStyle.StateFlag.State_MouseOver)
        if sel or hov:
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(255, 255, 255, 24 if sel else 12)); p.drawRoundedRect(r, 4, 4)
        if sel:   # accent selection pill
            p.setBrush(QColor(T["accent"])); p.drawRoundedRect(QRectF(r.left() + 1, r.center().y() - 9, 3, 18), 1.5, 1.5)
        num_w = 34
        base = opt.font
        small = QFont(base); small.setPointSizeF(max(base.pointSizeF() - 1.0, 7.0))
        p.setFont(small); p.setPen(QColor(T["text3"]))
        p.drawText(QRectF(r.left() + 6, r.top(), num_w, r.height()), int(Qt.AlignmentFlag.AlignCenter), str(idx.row() + 1))
        x = r.left() + 6 + num_w + 6; w = r.right() - 12 - x
        name, folder = idx.data(Qt.ItemDataRole.DisplayRole) or "", idx.data(Qt.ItemDataRole.UserRole) or ""
        p.setFont(base); p.setPen(QColor(T["text"]))
        p.drawText(QRectF(x, r.top() + 6, w, r.height() / 2 - 4), int(Qt.AlignmentFlag.AlignVCenter),
                   QFontMetrics(base).elidedText(name, Qt.TextElideMode.ElideMiddle, int(w)))
        p.setFont(small); p.setPen(QColor(T["text3"]))
        p.drawText(QRectF(x, r.center().y() + 1, w, r.height() / 2 - 5), int(Qt.AlignmentFlag.AlignVCenter),
                   QFontMetrics(small).elidedText(folder, Qt.TextElideMode.ElideMiddle, int(w)))
        p.restore()


class FileList(QListWidget):
    changed = Signal()

    def __init__(self):
        super().__init__(); self.setObjectName("fileList")
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAcceptDrops(True); self.paths = []; self._drag = False
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setItemDelegate(FileDelegate(self)); self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

    def _append(self, p):
        self.paths.append(p)
        self.addItem(os.path.basename(p)); it = self.item(self.count() - 1)
        it.setToolTip(p); it.setData(Qt.ItemDataRole.UserRole, os.path.dirname(p))

    def add(self, files):
        for f in files:
            if f not in self.paths and os.path.splitext(f)[1].lower() in engine.EXTS:
                self._append(f)
        self.changed.emit()

    # --- drag & drop
    def _set_drag(self, v):
        self._drag = v; self.viewport().update()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction(); self._set_drag(True)
        else: e.ignore()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
        else: e.ignore()

    def dragLeaveEvent(self, e):
        self._set_drag(False); e.accept()

    def dropEvent(self, e):
        self._set_drag(False)
        out = []
        for f in (u.toLocalFile() for u in e.mimeData().urls()):
            out += [os.path.join(f, x) for x in sorted(os.listdir(f), key=engine.natural_key)] if os.path.isdir(f) else [f]
        self.add(out); e.acceptProposedAction()

    # --- editing
    def rebuild(self, order, select=()):
        self.paths = []; self.clear()
        for p in order: self._append(p)
        for i in select: self.item(i).setSelected(True)
        self.changed.emit()

    def move(self, d):
        rows = sorted(self.row(i) for i in self.selectedItems())
        if not rows: return
        p = self.paths[:]
        seq = rows if d < 0 else rows[::-1]
        for r in seq:
            t = r + d
            if 0 <= t < len(p) and t not in rows:
                p[r], p[t] = p[t], p[r]; rows[rows.index(r)] = t
        self.rebuild(p, rows)

    def remove_selected(self):
        rows = {self.row(i) for i in self.selectedItems()}
        self.rebuild([p for i, p in enumerate(self.paths) if i not in rows])

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Delete: self.remove_selected()
        else: super().keyPressEvent(e)

    # --- empty / drop-target visuals
    def paintEvent(self, e):
        super().paintEvent(e)
        empty = self.count() == 0
        if not (empty or self._drag): return
        p = QPainter(self.viewport()); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.viewport().rect()).adjusted(10, 10, -10, -10)
        if self._drag:
            p.setPen(QPen(QColor(T["accent"]), 1.5, Qt.PenStyle.DashLine)); p.setBrush(QColor(96, 205, 255, 22))
        else:
            p.setPen(QPen(QColor(255, 255, 255, 46), 1, Qt.PenStyle.DashLine)); p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 6, 6)
        if not empty: return
        f1 = QFont(self.font()); f1.setWeight(QFont.Weight.DemiBold)
        f2 = QFont(self.font()); f2.setPointSizeF(max(f2.pointSizeF() - 1, 7))
        h1, h2 = QFontMetrics(f1).height(), QFontMetrics(f2).height()
        ic = 40 if ICON_FONT else 0
        top = r.center().y() - (ic + h1 + h2 + 8) / 2
        if ic:
            fi = QFont(ICON_FONT); fi.setPixelSize(32); p.setFont(fi); p.setPen(QColor(T["text3"]))
            p.drawText(QRectF(r.left(), top, r.width(), ic), int(Qt.AlignmentFlag.AlignCenter), "")
        p.setFont(f1); p.setPen(QColor(T["text"]))
        p.drawText(QRectF(r.left(), top + ic, r.width(), h1 + 4), int(Qt.AlignmentFlag.AlignCenter), "Drag & drop images or folders here")
        p.setFont(f2); p.setPen(QColor(T["text3"]))
        p.drawText(QRectF(r.left(), top + ic + h1 + 6, r.width(), h2 + 4), int(Qt.AlignmentFlag.AlignCenter), "or use Add files  ·  right-click for more")


# ---------------------------------------------------------------- responsive settings pane
class SettingsPane(QScrollArea):
    """Two independent columns of cards; collapses to a single column when narrow, scrolls when short."""
    BREAK = 640

    def __init__(self, cards_left, cards_right):
        super().__init__(); self.setObjectName("settingsScroll")
        self.setWidgetResizable(True); self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards = list(cards_left) + list(cards_right); self._split = len(cards_left); self._cols = 0
        inner = QWidget(); inner.setObjectName("settingsInner"); self.setWidget(inner)
        row = QHBoxLayout(inner); row.setContentsMargins(0, 0, 6, 0); row.setSpacing(16)
        self.a, self.b = QVBoxLayout(), QVBoxLayout()
        for c in (self.a, self.b): c.setSpacing(16); c.setContentsMargins(0, 0, 0, 0)
        row.addLayout(self.a, 1); row.addLayout(self.b, 1)
        self._flow(2)

    def _flow(self, cols):
        if cols == self._cols: return
        self._cols = cols
        for lay in (self.a, self.b):
            while lay.count():
                lay.takeAt(0)
        if cols == 2:
            for i, c in enumerate(self.cards): (self.a if i < self._split else self.b).addWidget(c)
        else:
            for c in self.cards: self.a.addWidget(c)
        self.a.addStretch(1); self.b.addStretch(1)
        for c in self.cards: c.show()

    def resizeEvent(self, e):
        super().resizeEvent(e); self._flow(2 if e.size().width() >= self.BREAK else 1)


# ---------------------------------------------------------------- worker
class Worker(QThread):
    progress = Signal(int, int)
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, files, opts):
        super().__init__(); self.files, self.opts = files, opts

    def run(self):
        try:
            self.done.emit(engine.build(self.files, self.opts, lambda a, b: self.progress.emit(a, b)))
        except Exception as e:
            self.failed.emit(f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------- window
class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Image to PDF"); self.setWindowIcon(app_icon())
        self.unit = "inches"; self.worker = None; self._mica = False
        if USE_MICA and sys.platform == "win32":
            try: self._mica = sys.getwindowsversion().build >= 22621   # Win11 22H2+: system backdrop API
            except Exception: pass
        if self._mica: self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._build(); self.setStyleSheet(QSS); self._sync()
        self.setMinimumSize(740, 540); self._initial_size()
        QShortcut(QKeySequence("Ctrl+O"), self).activated.connect(self.add_files)

    def _initial_size(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        w, h = min(1200, int(scr.width() * 0.92)), min(780, int(scr.height() * 0.92))
        self.resize(max(w, 740), max(h, 540))
        self.move(scr.x() + (scr.width() - self.width()) // 2, scr.y() + (scr.height() - self.height()) // 2)

    # ----- backdrop / title bar
    def paintEvent(self, _):
        if not self._mica:
            QPainter(self).fillRect(self.rect(), QColor(T["bg"]))

    def showEvent(self, e):
        super().showEvent(e)
        if sys.platform != "win32": return
        try:
            hwnd = int(self.winId()); dw = ctypes.windll.dwmapi

            def attr(a, v):
                return dw.DwmSetWindowAttribute(hwnd, a, ctypes.byref(ctypes.c_int(v)), 4)
            if attr(20, 1) != 0: attr(19, 1)                   # dark title bar (Win10 1809-1909 used id 19)
            if self._mica:
                class M(ctypes.Structure): _fields_ = [(n, ctypes.c_int) for n in ("l", "r", "t", "b")]
                dw.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(M(-1, -1, -1, -1)))
                attr(38, 2)                                    # DWMSBT_MAINWINDOW = Mica
            else:
                attr(35, 0x00202020); attr(36, 0x00FFFFFF)     # caption colour/text matching the page (Win11)
        except Exception:
            pass

    # ----- UI
    def _build(self):
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)

        # header
        hd = QHBoxLayout(); hd.setContentsMargins(24, 20, 24, 14)
        hd.setSpacing(14); hd.addWidget(Logo(48), 0, Qt.AlignmentFlag.AlignVCenter)
        tv = QVBoxLayout(); tv.setSpacing(2)
        t = QLabel("Image to PDF"); t.setObjectName("title")
        s = QLabel("BMP, GIF, JPG, PNG, TIF, WEBP, AVIF, HEIC, DNG …"); s.setObjectName("subtitle")
        tv.addWidget(t); tv.addWidget(s); hd.addLayout(tv, 1)
        hd.addWidget(caption("v5.8"), 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(hd)

        self.info = InfoBar(); root.addWidget(self.info)

        # body
        body = QHBoxLayout(); body.setContentsMargins(24, 0, 24, 16); body.setSpacing(16)
        body.addWidget(self._files_card(), 4)
        body.addWidget(self._settings(), 7)
        root.addLayout(body, 1)

        # footer / command bar
        foot = QFrame(); foot.setObjectName("footer")
        fl = QHBoxLayout(foot); fl.setContentsMargins(24, 12, 24, 12); fl.setSpacing(16)
        self.status = QLabel(); self.status.setObjectName("subtitle")
        self.bar = QProgressBar(); self.bar.setTextVisible(False); self.bar.setFixedSize(220, 4)
        sp = self.bar.sizePolicy(); sp.setRetainSizeWhenHidden(True); self.bar.setSizePolicy(sp); self.bar.setVisible(False)
        self.save = fh(QPushButton("Save output"), 36); self.save.setObjectName("accent"); self.save.setMinimumWidth(150)
        self.save.setIcon(dark_icon_glyph("")); self.save.clicked.connect(self.run)
        fl.addWidget(self.status, 1); fl.addWidget(self.bar, 0, Qt.AlignmentFlag.AlignVCenter); fl.addWidget(self.save)
        root.addWidget(foot)

    def _files_card(self):
        c = Card(); c.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding); c.setMinimumWidth(320)
        top = QHBoxLayout(); top.setSpacing(8)
        tl = QLabel("Images"); tl.setObjectName("cardTitle"); self.count = QLabel(); self.count.setObjectName("count")
        top.addWidget(tl); top.addStretch(1); top.addWidget(self.count); c.body.addLayout(top)

        bar = QHBoxLayout(); bar.setSpacing(4)
        add = fh(QPushButton("Add files"), 32); add.setObjectName("accent"); add.setIcon(dark_icon_glyph(""))
        add.clicked.connect(self.add_files); bar.addWidget(add); bar.addSpacing(8)
        self.tb = []
        for glyph, fallback, tip, fn in (("", "▲", "Move up", lambda: self.list.move(-1)),
                                         ("", "▼", "Move down", lambda: self.list.move(1)),
                                         ("", "✕", "Remove selected (Del)", lambda: self.list.remove_selected())):
            b = QToolButton(); b.setToolTip(tip); b.setFixedSize(36, 32); b.setAutoRaise(True)
            if ICON_FONT: b.setIcon(glyph_icon(glyph)); b.setIconSize(QSize(16, 16))
            else: b.setText(fallback)
            b.clicked.connect(fn); bar.addWidget(b); self.tb.append(b)
        bar.addStretch(1); c.body.addLayout(bar)

        self.list = FileList(); self.list.setToolTip("")
        self.list.customContextMenuRequested.connect(self.menu)
        self.list.changed.connect(self._refresh); self.list.itemSelectionChanged.connect(self._refresh)
        c.body.addWidget(self.list, 1)
        return c

    def _settings(self):
        # --- Output format
        self.ug, og = QButtonGroup(self), QButtonGroup(self)
        self.u_in, self.u_cm, self.u_mm = (FluentRadio("inches", self.ug, True), FluentRadio("cm", self.ug), FluentRadio("mm", self.ug))
        for w in (self.u_in, self.u_cm, self.u_mm): w.toggled.connect(self.unit_changed)
        self.o_pdf, self.o_xps = FluentRadio("PDF", og, True), FluentRadio("XPS", og)
        self.o_xps.setEnabled(False); self.o_xps.setToolTip("XPS output is not available in this build")
        c_fmt = Card("Units and format")
        c_fmt.body.addWidget(caption("Unit of measure")); c_fmt.body.addLayout(indent_row(self.u_in, self.u_cm, self.u_mm, indent=0))
        c_fmt.body.addWidget(caption("Output file type")); c_fmt.body.addLayout(indent_row(self.o_pdf, self.o_xps, indent=0))

        # --- Page size
        self.pg = QButtonGroup(self)
        self.match = FluentRadio("Match image size (+ margins)", self.pg, True); self.spec = FluentRadio("Specify page size", self.pg)
        self.pw, self.ph = NumberBox(8.5, " in"), NumberBox(11, " in")
        fw, self.lw = field("Width", self.pw); fhh, self.lh = field("Height", self.ph)
        grid = QHBoxLayout(); grid.setSpacing(12); grid.addLayout(fw, 1); grid.addLayout(fhh, 1)
        self.shrink, self.enlarge = FluentCheck("Shrink over-sized images to page", True), FluentCheck("Enlarge small images to page", True)
        self.match.toggled.connect(self._sync)
        c_pg = Card("Page size")
        for w in (self.match, self.spec): c_pg.body.addWidget(w)
        c_pg.body.addLayout(grid); c_pg.body.addWidget(self.shrink); c_pg.body.addWidget(self.enlarge)

        # --- Margins (value order must stay top, left, bottom, right)
        self.mval = [NumberBox(0, " in") for _ in range(4)]
        names = ("Top", "Left", "Bottom", "Right"); pos = {0: (0, 0), 1: (1, 0), 2: (0, 1), 3: (1, 1)}
        mg = QGridLayout(); mg.setHorizontalSpacing(12); mg.setVerticalSpacing(10); mg.setColumnStretch(0, 1); mg.setColumnStretch(1, 1)
        for i, n in enumerate(names):
            lay, _ = field(n, self.mval[i]); mg.addLayout(lay, *pos[i])
        c_mg = Card("Margins"); c_mg.body.addLayout(mg)

        # --- Image position
        self.posg = QButtonGroup(self)
        self.center, self.tl = FluentRadio("Centered", self.posg, True), FluentRadio("Top-left corner", self.posg)
        self.exif = FluentCheck("Use EXIF rotation if present", True)
        c_pos = Card("Image position on page")
        c_pos.body.addLayout(indent_row(self.center, self.tl, indent=0)); c_pos.body.addWidget(self.exif)

        # --- Color and quality
        self.cg = QButtonGroup(self)
        self.conv = FluentCheck("Convert colors"); self.cmy = FluentRadio("CMYK", self.cg, True); self.bw = FluentRadio("Black + white", self.cg)
        self.lim = FluentCheck("Limit color image DPI"); self.dpi = int_box(36, 2400, 300, " DPI"); self.dpi.setMaximumWidth(160)
        self.q = int_box(1, 100, 100, " %"); self.q.setMaximumWidth(160)
        self.conv.toggled.connect(self._sync); self.lim.toggled.connect(self._sync)
        c_col = Card("Color and quality")
        c_col.body.addWidget(self.conv); c_col.body.addLayout(indent_row(self.cmy, self.bw))
        c_col.body.addWidget(self.lim); c_col.body.addLayout(indent_row(self.dpi))
        c_col.body.addSpacing(2); qlay, _ = field("Color image quality", self.q); c_col.body.addLayout(qlay)

        # --- Output location and naming
        self.pathg, self.sg = QButtonGroup(self), QButtonGroup(self)
        self.p_first = FluentRadio("Use folder of first image", self.pathg, True); self.p_folder = FluentRadio("Write files to folder:", self.pathg)
        self.folder = fh(QLineEdit(os.path.join(os.path.expanduser("~"), "Desktop"))); self.folder.setReadOnly(True)
        self.folder.setToolTip(self.folder.text()); self.folder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.browse = fh(QPushButton("Browse…")); self.browse.clicked.connect(self.pick_folder)
        self.p_folder.toggled.connect(self._sync)
        self.single, self.multi = FluentRadio("Single PDF named:", self.sg, True), FluentRadio("One PDF per image", self.sg)
        self.sname = fh(QLineEdit("output")); self.sname.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.keep = FluentCheck("Include original extension in name", True); self.single.toggled.connect(self._sync)
        c_out = Card("Output")
        c_out.body.addWidget(self.p_first); c_out.body.addWidget(self.p_folder)
        c_out.body.addLayout(indent_row(self.folder, self.browse, stretch=False))
        c_out.body.addSpacing(4); c_out.body.addWidget(hline()); c_out.body.addSpacing(4)
        c_out.body.addWidget(self.single)
        c_out.body.addLayout(indent_row(self.sname, QLabel(".pdf"), stretch=False))
        c_out.body.addWidget(self.multi); c_out.body.addLayout(indent_row(self.keep))

        return SettingsPane([c_out, c_pg], [c_pos, c_col, c_mg, c_fmt])

    # ----- state
    def _sync(self, *_):
        spec = self.spec.isChecked()
        for w in (self.pw, self.ph, self.shrink, self.enlarge, self.lw, self.lh): w.setEnabled(spec)
        pf = self.p_folder.isChecked(); self.folder.setEnabled(pf); self.browse.setEnabled(pf)
        s = self.single.isChecked(); self.sname.setEnabled(s); self.keep.setEnabled(not s)
        for w in (self.cmy, self.bw): w.setEnabled(self.conv.isChecked())
        self.dpi.setEnabled(self.lim.isChecked())
        for w in self.findChildren(FluentCheck) + self.findChildren(FluentRadio): w.update()
        self._refresh()

    def _refresh(self):
        if not hasattr(self, "save"): return      # still building
        n = len(self.list.paths)
        self.count.setText(f"{n} file{'' if n == 1 else 's'}" if n else "")
        sel = bool(self.list.selectedItems())
        for b in self.tb: b.setEnabled(sel)
        self.save.setEnabled(n > 0 and not (self.worker and self.worker.isRunning()))
        if n == 0: self.status.setText("Add images to get started")
        else:
            out = "1 PDF file" if self.single.isChecked() else f"{n} PDF files"
            self.status.setText(f"{n} image{'' if n == 1 else 's'} ready  ·  {out}")

    # ----- behaviour
    def unit_changed(self):
        new = "inches" if self.u_in.isChecked() else "cm" if self.u_cm.isChecked() else "mm"
        if new == self.unit: return
        k = engine.UNITS[self.unit] / engine.UNITS[new]
        for s in (self.pw, self.ph, *self.mval):
            s.setValue(round(s.value() * k, 3)); s.setSuffix(" " + NUM_SUFFIX[new])
        self.unit = new

    def add_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Add images", "", "Images (*" + " *".join(engine.EXTS) + ");;All files (*.*)")
        self.list.add(fs)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Output folder", self.folder.text())
        if d: self.folder.setText(d); self.folder.setToolTip(d)

    def menu(self, pos):
        m = QMenu(self); L = self.list
        m.setWindowFlags(m.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        m.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)   # needed for the rounded corners
        key = lambda p: engine.natural_key(os.path.basename(p))
        acts = [("Add files…", self.add_files), ("Select all", L.selectAll), None,
                ("Sort by name (A–Z, natural)", lambda: L.rebuild(sorted(L.paths, key=key))),
                ("Sort by name (Z–A)", lambda: L.rebuild(sorted(L.paths, key=key, reverse=True))),
                ("Reverse order", lambda: L.rebuild(L.paths[::-1])), None,
                ("Remove selected", L.remove_selected), ("Clear list", lambda: L.rebuild([]))]
        for it in acts:
            if it is None: m.addSeparator(); continue
            a = QAction(it[0], m); a.triggered.connect(it[1]); m.addAction(a)
        m.exec(L.mapToGlobal(pos))

    def options(self):
        k = engine.UNITS[self.unit]
        m = tuple(s.value() * k for s in self.mval)
        return engine.Options(match_size=self.match.isChecked(), page_w=self.pw.value() * k, page_h=self.ph.value() * k,
            shrink=self.shrink.isChecked(), enlarge=self.enlarge.isChecked(), margins=m,
            out_folder=self.folder.text() if self.p_folder.isChecked() else "",
            single=self.single.isChecked(), single_name=self.sname.text().strip() or "output", keep_ext=self.keep.isChecked(),
            centered=self.center.isChecked(), exif=self.exif.isChecked(), convert=self.conv.isChecked(),
            convert_mode="BW" if self.bw.isChecked() else "CMYK", limit_dpi=self.lim.isChecked(), dpi=self.dpi.value(), quality=self.q.value())

    def run(self):
        if not self.list.paths:
            self.info.show_msg("warning", "Add some image files first."); return
        self.info.hide(); self.save.setEnabled(False)
        self.bar.setVisible(True); self.bar.setRange(0, len(self.list.paths)); self.bar.setValue(0)
        self.worker = Worker(self.list.paths[:], self.options())
        self.worker.progress.connect(lambda a, b: self.bar.setValue(a))
        self.worker.done.connect(self.finished); self.worker.failed.connect(self.error); self.worker.start()

    def _end_run(self):
        self.bar.setVisible(False)
        if self.worker: self.worker.wait()
        self._refresh()

    def finished(self, outs):
        self._end_run()
        if not outs:
            self.info.show_msg("warning", "Nothing was saved."); return
        folder = os.path.dirname(outs[0])
        self.info.show_msg("success", f"Saved {len(outs)} PDF file{'' if len(outs) == 1 else 's'}",
                           outs[0] if len(outs) == 1 else folder, "Open folder",
                           lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder)))

    def error(self, msg):
        self._end_run(); self.info.show_msg("error", "Couldn't create the PDF", msg)


def _dark_palette():
    p = QPalette(); C = QColor
    for role, col in ((QPalette.ColorRole.Window, T["bg"]), (QPalette.ColorRole.WindowText, T["text"]),
                      (QPalette.ColorRole.Base, T["well"]), (QPalette.ColorRole.AlternateBase, T["card"]),
                      (QPalette.ColorRole.Text, T["text"]), (QPalette.ColorRole.Button, T["ctl"]),
                      (QPalette.ColorRole.ButtonText, T["text"]), (QPalette.ColorRole.ToolTipBase, T["menu"]),
                      (QPalette.ColorRole.ToolTipText, T["text"]), (QPalette.ColorRole.Highlight, T["accent"]),
                      (QPalette.ColorRole.HighlightedText, T["on_accent"]), (QPalette.ColorRole.PlaceholderText, T["text3"]),
                      (QPalette.ColorRole.Link, T["accent"])):
        p.setColor(role, C(col))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, C(T["disabled"]))
    return p


def main():
    global ICON_FONT
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)  # 125 % / 150 % stay crisp
    app = QApplication(sys.argv); app.setStyle("Fusion"); app.setPalette(_dark_palette()); app.setWindowIcon(app_icon())
    f = QFont(); f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans", "Sans Serif"]); f.setPointSizeF(10)
    app.setFont(f)
    fams = set(QFontDatabase.families())
    ICON_FONT = next((n for n in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if n in fams), None)
    w = Window(); w.show(); sys.exit(app.exec())


if __name__ == "__main__":
    main()
