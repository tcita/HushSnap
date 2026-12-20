"""
Floating OCR text popup widget.
"""

import logging

from PyQt6 import QtCore, QtGui, QtWidgets

from ..config import get_ocr_font_size, update_ocr_font_size, get_resource_dir
from ..constants import APP_ICON_FILENAME
from ..dpi import cursor_screen
from .. import platform as platform_api
from ..ocr.text import _iter_url_spans, find_url_at_position, normalize_url
from .styles import BRAND_GREEN

logger = logging.getLogger(__name__)

# ── Window geometry: the single source of truth for size calculations ─────────
# The window is a frameless, translucent surface.  The dark card is inset by
# OUTER_MARGIN on every side (a fully transparent ring holding the painted drop
# shadow and the mouse grab zone for edge-resizing), and the text inside the
# card is inset again by the QPlainTextEdit viewport margins:
#
#   window
#     └─ OUTER_MARGIN            (transparent shadow / resize grip)
#         └─ text_block (card)
#             └─ text_edit
#                 └─ viewport, inset by _VIEWPORT_MARGINS
#                     └─ laid-out text
#
# The text area is therefore smaller than the window by a FIXED amount on each
# axis.  The two derived numbers below are the ONLY conversion between
# "window size" and "text size": added when sizing the window from text, and
# subtracted when measuring text from the window.  Never apply a second margin
# on top of them — that was the old bug (the text was measured ~32px too narrow,
# so every near-full-width line wrapped twice and the window came out ~2x tall).
OUTER_MARGIN = 36
_VIEWPORT_MARGINS = (24, 24, 24, 34)   # left, top, right, bottom
_H_CHROME = 2 * OUTER_MARGIN + _VIEWPORT_MARGINS[0] + _VIEWPORT_MARGINS[2]  # 120
_V_CHROME = 2 * OUTER_MARGIN + _VIEWPORT_MARGINS[1] + _VIEWPORT_MARGINS[3]  # 130

# Extra width for the 4px vertical scrollbar and font-metric rounding.  Added
# when choosing the window width; deliberately NOT subtracted again when
# measuring text, so the measurement matches the width text is really laid out
# in.  (A scrollbar only appears once content overflows the screen clamp.)
_WIDTH_SLACK = 8
# QTextDocument measurement vs QPlainTextEdit rendering can differ by a few px
# (hinting, wrap rounding).  Stay slightly too tall rather than clip the last
# line — ScrollBarAsNeeded is kept as the backstop (see commit 7edfaf5).
_HEIGHT_SAFETY = 8

# ── Size floors (policy limits, NOT geometry) ────────────────────────────────
# _MIN_LINE_WIDTH floors the WINDOW width for one-line captures.  It must never
# be used as a text-measurement width: that would make the measurement wider
# than reality and under-count wrapped lines (the opposite failure).
_MIN_LINE_WIDTH = 200
_MIN_TEXT_HEIGHT = 40       # prevents the text area collapsing to a sliver
WINDOW_MIN_WIDTH = 280      # hard floor for the window
WINDOW_MIN_HEIGHT = 180     # hard floor for the window (short results)

# ── Hit-testing / screen clamping ────────────────────────────────────────────
# RESIZE_HIT matches OUTER_MARGIN: the grab zone for edge-resizing IS the
# transparent ring around the card.
RESIZE_HIT = 36
CORNER_HIT = 52  # Wide corner zone — corners are point targets, need the extra room
# Screen-edge margins for clamping the final geometry.
_SCREEN_MARGIN_W = 40
_SCREEN_MARGIN_H = 60
# Screen-area fraction cap for max popup width.
_MAX_WIDTH_SCREEN_FRAC = 0.75
# Edge-attach threshold: if the window edge is within this many px of a screen
# edge, it stays anchored so the popup grows inward rather than pushing off-screen.
_EDGE_THRESHOLD = 80

# ── Loading-card layout constants ────────────────────────────────────────────
_LOADING_MAX_IMG_W = 480
_LOADING_MAX_IMG_H = 360
_LOADING_FALLBACK_W = 280
_LOADING_FALLBACK_H = 180
_LOADING_PROGRESS_BAR_H = 2
_LOADING_CARD_MIN_W = 280
_LOADING_CARD_MAX_W = 480
_LOADING_CARD_MAX_H = 400
_LOADING_SCREEN_FRAC = 0.55
# Default compact size before any text is loaded.
_DEFAULT_W = 420
_DEFAULT_H = 200

# ── Link styling (http(s) URLs and magnet: links in recognised text) ─────────
# What is coloured here is exactly what Ctrl+Click will open (see
# ``ocr.text._iter_url_spans``).  No auto-joining across line breaks is done:
# a link split over two hard-wrapped lines stays plain text until the user
# joins it — WYSIWYG, no inference of user intent.
_LINK_COLOR = "#7ab7ff"          # light blue — reads on the dark card
_LINK_UNDERLINE = QtGui.QTextCharFormat.UnderlineStyle.SingleUnderline


class UrlHighlighter(QtGui.QSyntaxHighlighter):
    """Highlights http(s) URLs and magnet: links so they read as clickable.

    Shares the URL span logic with the click/hover handling via
    ``ocr.text._iter_url_spans`` — whatever is coloured is exactly what
    Ctrl+Click will open.  Re-runs automatically whenever the document text
    changes (including user edits), so edited URLs stay highlighted.
    """

    def __init__(self, parent: QtGui.QTextDocument):
        super().__init__(parent)
        self._fmt = QtGui.QTextCharFormat()
        self._fmt.setForeground(QtGui.QColor(_LINK_COLOR))
        self._fmt.setUnderlineStyle(_LINK_UNDERLINE)
        self._fmt.setToolTip(None)

    def highlightBlock(self, text: str) -> None:
        for start, end, _ in _iter_url_spans(text):
            self.setFormat(start, end - start, self._fmt)


class OcrPopupCard(QtWidgets.QFrame):
    """Rounded popup card painted directly onto its transparent parent window."""

    _RADIUS = 12.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setMouseTracking(True)

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        # Avoid QSS border-radius here: on a translucent top-level window Qt
        # can leave a few light pre-fill pixels at the extreme corners.
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rect = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setBrush(QtGui.QColor("#1e1e1e"))
        border = QtGui.QColor(BRAND_GREEN if self.underMouse() else "#2a2a2a")
        border.setAlpha(120 if self.underMouse() else 255)
        painter.setPen(QtGui.QPen(border, 1.0))
        painter.drawRoundedRect(rect, self._RADIUS, self._RADIUS)


class OcrPopup(QtWidgets.QWidget):
    """Semi-transparent floating popup for recognized OCR text."""
    pin_toggled = QtCore.pyqtSignal(bool)
    font_size_changed = QtCore.pyqtSignal()

    def __init__(self, translate, parent=None):
        super().__init__(parent)
        self.translate = translate
        self._drag_pos = None
        self._resize_edge = None
        self._resize_start_global = None
        self._resize_start_geom = None
        self._resize_grabbed_mouse = False
        self._last_pixmap = None
        self._pinned = False
        self._plain_text = ""
        self._anchor_pos = None  # (x, y) screen coords for thumbnail transition
        self._intended_rect = QtCore.QRect() # Track where we WANT to be, bypassing DPI/shadow offsets

        self.setWindowFlags(
            QtCore.Qt.WindowType.Window
            | QtCore.Qt.WindowType.Tool
            | QtCore.Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover, True)
        if platform_api.IS_MACOS:
            # Qt.Tool panels default to hidesOnDeactivate=True on macOS; the
            # popup manages its own visibility via pinned/ActivationChange.
            self.setAttribute(
                QtCore.Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True
            )
            # On macOS an accessory app's Tool panel can keep reporting
            # isActiveWindow()==True after another app is activated, so
            # ActivationChange alone does not hide it.  Watch the application
            # activation state as well (matches Windows focus-loss hide).
            app = QtWidgets.QApplication.instance()
            if app is not None:
                app.applicationStateChanged.connect(
                    self._on_application_state_changed
                )
        self.setMouseTracking(True)

        self._app_icon = QtGui.QIcon(str(get_resource_dir() / APP_ICON_FILENAME))

        # ── outer shell ──────────────────────────────────────────────
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(
            OUTER_MARGIN, OUTER_MARGIN, OUTER_MARGIN, OUTER_MARGIN
        )

        # ── pin & close buttons (absolutely positioned, overlay on content) ──
        self.pin_btn = QtWidgets.QPushButton(self)
        self.pin_btn.setObjectName("ocrPinBtn")
        self.pin_btn.setFixedSize(24, 24)
        self.pin_btn.setCheckable(True)
        self.pin_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.pin_btn.clicked.connect(self._on_pin_toggled)

        self.close_btn = QtWidgets.QPushButton(self)
        self.close_btn.setObjectName("ocrCloseBtn")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.close_btn.setIcon(self._make_close_icon())
        self.close_btn.setIconSize(QtCore.QSize(14, 14))
        self.close_btn.clicked.connect(self.hide)

        # Copy button — floating bottom-right
        self.copy_btn = QtWidgets.QPushButton(self)
        self.copy_btn.setObjectName("ocrCopyBtn")
        self.copy_btn.setFixedSize(34, 34)
        self.copy_btn.setIconSize(QtCore.QSize(18, 18))
        self.copy_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.copy_btn.clicked.connect(self._on_copy_clicked)

        # Font size stepper — tiny ± buttons (overlay, top-right, left of close)
        self.font_minus_btn = QtWidgets.QPushButton("−", self)
        self.font_minus_btn.setObjectName("ocrFontBtn")
        self.font_minus_btn.setFixedSize(20, 20)
        self.font_minus_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.font_minus_btn.clicked.connect(self._on_font_minus)

        self.font_plus_btn = QtWidgets.QPushButton("+", self)
        self.font_plus_btn.setObjectName("ocrFontBtn")
        self.font_plus_btn.setFixedSize(20, 20)
        self.font_plus_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.font_plus_btn.clicked.connect(self._on_font_plus)

        # ── unified card (the only container) ────────────────────────
        self.text_block = OcrPopupCard()
        self.text_block.setObjectName("ocrTextBlock")
        self.text_block.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )

        outer.addWidget(self.text_block, 1)

        # Bring overlay buttons to front (text_block would otherwise cover them)
        self.pin_btn.raise_()
        self.close_btn.raise_()
        self.copy_btn.raise_()
        self.font_minus_btn.raise_()
        self.font_plus_btn.raise_()

        # Main layout for the card: text on top, copy button on bottom
        self.bubble_layout = QtWidgets.QVBoxLayout(self.text_block)
        self.bubble_layout.setContentsMargins(0, 0, 0, 0)
        self.bubble_layout.setSpacing(0)

        # ── loading state ──
        self.loading_container = QtWidgets.QWidget()
        self.loading_layout = QtWidgets.QVBoxLayout(self.loading_container)
        self.loading_layout.setContentsMargins(0, 0, 0, 0)
        self.loading_layout.setSpacing(0)

        self.loading_bar = QtWidgets.QProgressBar()
        self.loading_bar.setFixedHeight(2)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setStyleSheet(
            f"QProgressBar {{ background: transparent; border: none; }}"
            f"QProgressBar::chunk {{ background-color: {BRAND_GREEN}; }}"
        )
        
        self.loading_img_label = QtWidgets.QLabel()
        self.loading_img_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.loading_img_label.setStyleSheet("background: transparent; border-radius: 12px;")
        
        self.loading_layout.addWidget(self.loading_bar)
        self.loading_layout.addWidget(self.loading_img_label, 1)
        self.loading_container.hide()
        self.bubble_layout.addWidget(self.loading_container, 1)

        # Single QPlainTextEdit for both read and edit modes.
        # This guarantees perfect whitespace preservation and native scrolling.
        self.text_edit = QtWidgets.QPlainTextEdit()
        self.text_edit.setObjectName("ocrText")
        # Accept focus on click, not on show — no blinking cursor on appearance.
        self.text_edit.setFocusPolicy(QtCore.Qt.FocusPolicy.ClickFocus)
        self.text_edit.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )
        self.text_edit.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        # Enable native scrolling within the bubble
        self.text_edit.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.text_edit.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # NOTE (hard vs soft line break): word-wrap is ON with no H-scroll, so a
        # hard "\n" and a soft wrap look identical.  Deleting a "\n" on a narrow
        # window may appear to do nothing — the joined line simply soft-wraps to
        # the same visual lines (widen the window to reveal it).  This matches
        # Notepad with word-wrap; it is standard editor semantics, not a bug.
        # Deliberately NOT auto-resizing the window on every edit to "prove"
        # the deletion — that would fight the user's own resize.
        
        # Padding inside the card.  These are part of _H_CHROME / _V_CHROME —
        # keep them in sync via _VIEWPORT_MARGINS, never hard-code them twice.
        # The bottom margin leaves room for the floating copy / font buttons.
        self.text_edit.setViewportMargins(*_VIEWPORT_MARGINS)

        # Match the measurement document (which uses documentMargin 0) so the
        # actual available text width equals the calculated width — otherwise
        # Qt's default 4 px document margin eats 8 px of horizontal space and
        # the longest line wraps inside the window.
        self.text_edit.document().setDocumentMargin(0)

        self.bubble_layout.addWidget(self.text_edit, 1)

        # Install event filter on text_edit viewport so edge cursor
        # detection works even when the mouse is over the child widget.
        self.text_edit.viewport().installEventFilter(self)
        self.text_block.installEventFilter(self)

        # Enable hover events on the text viewport.  Without WA_Hover the
        # viewport — the widget actually under the cursor — receives no
        # HoverMove on a plain hover (it has no mouse tracking either), so the
        # URL link-hover feedback (Ctrl+Click tooltip + hand cursor) wired into
        # the eventFilter above never fired in real use.  The popup itself has
        # WA_Hover, but that does not deliver hover to this child viewport.
        self.text_edit.viewport().setAttribute(
            QtCore.Qt.WidgetAttribute.WA_Hover, True
        )

        # ── caret colour ────────────────────────────────────────────
        pal = self.text_edit.palette()
        pal.setColor(QtGui.QPalette.ColorRole.Text, QtGui.QColor(BRAND_GREEN))
        # Ensure viewport is transparent
        pal.setColor(QtGui.QPalette.ColorRole.Base, QtCore.Qt.GlobalColor.transparent)
        self.text_edit.setPalette(pal)

        self._apply_stylesheet()
        self.apply_font_size()
        self._refresh_labels()

        # Highlight http(s) URLs as clickable links.  Attached to the document
        # so it re-runs on every edit (including user corrections).
        self._url_highlighter = UrlHighlighter(self.text_edit.document())

        # Compact default; height auto-fits content on show_text.
        # User resizes freely — scroll area handles overflow.
        self.resize(_DEFAULT_W, _DEFAULT_H)

        self._morph_anim = None
        self._anchor_pos = None
        self._anchor_geom = None
        self._is_loading = False

    # ── stylesheet ───────────────────────────────────────────────────
    def _apply_stylesheet(self):
        self.setStyleSheet((
            "/* Neutral dark theme — matches thumbnail card */"

            "OcrPopup {"
            " background-color: transparent;"
            " border: none;"
            "}"

            "/* ── unified card ── */"
            "#ocrTextBlock {"
            " background: transparent;"
            " border: none;"
            "}"

            "#ocrText {"
            " background-color: transparent;"
            " color: #e0e0e0;"
            " border: none;"
            " border-radius: 0;"
            " padding: 0px;"
            " font-family: \"Microsoft YaHei\", \"Microsoft JhengHei\", \"PingFang SC\", \"Hiragino Sans GB\", \"Heiti SC\", sans-serif;"
            " line-height: 1.6;"
            " selection-background-color: rgba(95, 201, 138, 80);"
            " selection-color: #ffffff;"
            "}"
            "#ocrText:focus {"
            " background-color: transparent;"
            "}"

            "/* ── floating overlay buttons (subdued, transparent background) ── */"
            "#ocrCopyBtn {"
            " color: #5fc98a;"
            " border: none;"
            " border-radius: 15px;"
            " background: rgba(0, 0, 0, 60);"
            " font-size: 13px;"
            " font-family: \"Microsoft YaHei\", \"Microsoft JhengHei\", \"PingFang SC\", \"Hiragino Sans GB\", \"Heiti SC\", sans-serif;"
            "}"
            "#ocrCopyBtn:hover { background: rgba(95, 201, 138, 40); }"

            "#ocrPinBtn {"
            " color: rgba(255, 255, 255, 100);"
            " border: none;"
            " border-radius: 12px;"
            " background: rgba(0, 0, 0, 60);"
            " font-size: 13px;"
            " font-family: \"Microsoft YaHei\", \"Microsoft JhengHei\", \"PingFang SC\", \"Hiragino Sans GB\", \"Heiti SC\", sans-serif;"
            "}"
            "#ocrPinBtn:hover { background: rgba(95, 201, 138, 40); color: #5fc98a; }"
            "#ocrPinBtn[pin=\"true\"] { color: #5fc98a; background: rgba(95, 201, 138, 30); }"

            "#ocrCloseBtn {"
            " color: rgba(255, 255, 255, 100);"
            " border: none;"
            " border-radius: 12px;"
            " background: rgba(0, 0, 0, 60);"
            " font-size: 14px;"
            " font-weight: bold;"
            "}"
            "#ocrCloseBtn:hover { background: #f44336; color: #FFF; }"

            "#ocrFontBtn {"
            " color: rgba(255, 255, 255, 80);"
            " border: none;"
            " border-radius: 10px;"
            " background: rgba(0, 0, 0, 60);"
            " font-size: 14px;"
            " font-family: \"Microsoft YaHei\", \"Microsoft JhengHei\", \"PingFang SC\", \"Hiragino Sans GB\", \"Heiti SC\", sans-serif;"
            "}"
            "#ocrFontBtn:hover {"
            " background: rgba(95, 201, 138, 40);"
            " color: #5fc98a;"
            "}"

            "/* ── custom vertical scrollbar ── */"
            "QScrollBar:vertical {"
            " background: transparent;"
            " width: 4px;"
            " margin: 4px 0px 4px 0px;"
            "}"
            "QScrollBar::handle:vertical {"
            " background: #444444;"
            " min-height: 20px;"
            " border-radius: 2px;"
            "}"
            "QScrollBar::handle:vertical:hover {"
            " background: #5fc98a;"
            "}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {"
            " height: 0px;"
            "}"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {"
            " background: transparent;"
            "}"
        ).replace("#5fc98a", BRAND_GREEN))

    # ── paint / window chrome ────────────────────────────────────────
    def paintEvent(self, event):
        """Paint the card's soft shadow without a QGraphicsEffect surface."""
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        card_rect = QtCore.QRectF(self.text_block.geometry())
        for i in range(1, 10):
            alpha = int(25 * (1.0 - i / 10.0))
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, alpha), 2))
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(
                card_rect.adjusted(-i + 0.5, -i + 0.5, i - 0.5, i - 0.5),
                12 + i,
                12 + i,
            )

    # ── label refresh ────────────────────────────────────────────────
    def _refresh_labels(self):
        self.copy_btn.setIcon(self._make_copy_icon())
        self.pin_btn.setIcon(self._make_pin_icon(self._pinned))
        self.pin_btn.setIconSize(QtCore.QSize(16, 16))
        self.close_btn.setIcon(self._make_close_icon())
        self.close_btn.setIconSize(QtCore.QSize(14, 14))

        self.copy_btn.setToolTip(self.translate("ocr_copy_btn"))
        self.pin_btn.setToolTip(self.translate("ocr_pin_btn"))
        self.close_btn.setToolTip(self.translate("close_btn"))
        self.font_minus_btn.setToolTip(self.translate("ocr_font_minus"))
        self.font_plus_btn.setToolTip(self.translate("ocr_font_plus"))

    # ── show / hide text ─────────────────────────────────────────────
    def show_loading(self, pixmap=None):
        """Show the popup in a loading state at the thumbnail's position."""
        logging.debug("[OCR_CHAIN] show_loading")
        self._is_loading = True
        self._last_pixmap = pixmap

        self.text_edit.hide()
        self.copy_btn.hide()
        self.font_minus_btn.hide()
        self.font_plus_btn.hide()
        self.loading_container.show()

        # ── determine the actual content size ──────────────────────────
        # Keep the image preview moderate so the loading card stays
        # close in width to the eventual text card — avoids a
        # jarring "expand then shrink" when OCR finishes.
        if pixmap:
            img_w, img_h = pixmap.width(), pixmap.height()
            scale = min(
                _LOADING_MAX_IMG_W / img_w,
                _LOADING_MAX_IMG_H / img_h,
                1.0,
            )
            content_w = int(img_w * scale)
            content_h = int(img_h * scale)
            self.loading_img_label.setPixmap(pixmap.scaled(
                content_w, content_h,
                QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                QtCore.Qt.TransformationMode.SmoothTransformation,
            ))
        else:
            content_w, content_h = _LOADING_FALLBACK_W, _LOADING_FALLBACK_H

        if self._anchor_geom:
            m = OUTER_MARGIN

            # Loading card width: bounded to a narrow band so the
            # transition to the text card is a 1D height change.
            card_w = max(content_w, _LOADING_CARD_MIN_W)
            card_w = min(card_w, _LOADING_CARD_MAX_W)
            card_h = min(content_h + _LOADING_PROGRESS_BAR_H, _LOADING_CARD_MAX_H)

            # Ensure it fits on screen
            screen = cursor_screen()
            if screen:
                area = screen.availableGeometry()
                card_w = min(card_w, int(area.width() * _LOADING_SCREEN_FRAC))
                card_h = min(card_h, int(area.height() * _LOADING_SCREEN_FRAC))

            target_w = card_w + 2 * m
            target_h = card_h + 2 * m

            # Centre on the thumbnail anchor …
            cx = self._anchor_geom.center().x()
            cy = self._anchor_geom.center().y()
            x = int(cx - target_w / 2)
            y = int(cy - target_h / 2)

            # … then clamp so the *full* target sits inside the screen
            if screen:
                x = max(area.left(), min(x, area.right() - target_w))
                y = max(area.top(), min(y, area.bottom() - target_h))

            self.setGeometry(x, y, target_w, target_h)
        else:
            self.resize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)
            self._place_on_screen()

        self._refresh_labels()
        self.show()
        self.raise_()
        self.activateWindow()

    def show_text(self, text, pixmap=None, lines=None):
        logging.debug("[OCR_CHAIN] show_text entered, text_len=%d", len(text or ""))
        self._is_loading = False
        if pixmap is not None:
            self._last_pixmap = pixmap

        self.loading_container.hide()
        self.text_edit.show()
        self.copy_btn.show()
        self.font_minus_btn.show()
        self.font_plus_btn.show()

        self._refresh_labels()
        self.apply_font_size()

        self._plain_text = text
        self.text_edit.setPlainText(text)

        was_visible = self.isVisible()
        self._adjust_window_size(fit_width=True)
        self.text_edit.verticalScrollBar().setValue(0)

        # Only position on first appearance; _adjust_window_size already
        # clamps to the screen for the target size.
        if not was_visible:
            self._place_on_screen()

        self._update_button_positions()
        self.show()
        self.raise_()
        self.activateWindow()
        logging.info("[OCR_CHAIN] show_text done, visible=%s", self.isVisible())

    def set_intended_geom(self, geom):
        """Update the target geometry that this window is moving towards."""
        self._intended_rect = QtCore.QRect(geom)

    def intended_pos(self):
        """Return the logical intended top-left, preferring _intended_rect over pos()."""
        if self._intended_rect.isValid():
            return self._intended_rect.topLeft()
        return self.pos()

    def move(self, *args):
        if len(args) == 1:
            self.set_intended_geom(QtCore.QRect(args[0], self.size()))
        else:
            self.set_intended_geom(QtCore.QRect(args[0], args[1], self.width(), self.height()))
        super().move(*args)

    def setGeometry(self, *args):
        if len(args) == 1:
            self.set_intended_geom(args[0])
        else:
            self.set_intended_geom(QtCore.QRect(*args))
        super().setGeometry(*args)

    # ── properties ───────────────────────────────────────────────────
    @property
    def last_pixmap(self):
        return self._last_pixmap

    # ── copy ─────────────────────────────────────────────────────────
    def copy_text(self):
        text = self.text_edit.toPlainText()
        clipboard = QtWidgets.QApplication.clipboard()
        if clipboard:
            clipboard.setText(text)

    def get_plain_text(self):
        return self.text_edit.toPlainText()

    # ── height auto-fit (width stays user-controlled) ────────────────
    def _adjust_window_size(self, fit_width=False):
        """Fit the window to the text.

        Height is always adjusted to prevent vertical overflow.  Width is
        adjusted only on the initial ``show_text`` call (*fit_width*=True);
        later resizes honour the user's chosen width.

        The conversion between window size and text size uses ONLY
        ``_H_CHROME`` / ``_V_CHROME`` (derived from the layout at the top of
        this file).  Step 1 adds the horizontal chrome to size the window from
        the longest line; step 2 subtracts that same chrome to measure the text
        at the width it will really be laid out in.  Keeping the two in sync is
        what makes the line count — and therefore the height — correct.
        """
        if self._is_loading:
            # During loading, we don't adjust size based on text
            return

        font = self.text_edit.font()
        fm = QtGui.QFontMetrics(font)
        text = self.text_edit.toPlainText() or " "

        # ── 1. Window width: fit the longest unwrapped line ─────────────
        if fit_width:
            longest_px = max(
                (fm.horizontalAdvance(line) for line in text.split("\n")),
                default=0.0,
            )
            # Policy floor: a single short line still makes a usable card.
            longest_px = max(longest_px, float(_MIN_LINE_WIDTH))

            desired_w = int(longest_px + _H_CHROME + _WIDTH_SLACK)
            desired_w = max(desired_w, WINDOW_MIN_WIDTH)

            screen = QtWidgets.QApplication.screenAt(self.pos())
            if not screen:
                screen = cursor_screen()
            if screen:
                max_w = int(screen.availableGeometry().width() * _MAX_WIDTH_SCREEN_FRAC)
                desired_w = min(desired_w, max_w)

            # Not visible yet? Resize immediately; otherwise the geometry
            # animation in step 3 handles the change.
            if not self.isVisible():
                self.resize(desired_w, self.height())

            target_w = desired_w
        else:
            target_w = self.width()

        # ── 2. Text height, measured at the REAL text width ─────────────
        # Subtract the same _H_CHROME used above so QTextDocument wraps at
        # exactly the points QPlainTextEdit will.  No second "text padding"
        # here — that was the old double-subtraction bug.  The floor only
        # guards against a zero/negative width; using _MIN_LINE_WIDTH here
        # would make the measurement WIDER than reality and under-count
        # wrapped lines (the opposite failure).
        text_w = max(target_w - _H_CHROME, 1)

        td = QtGui.QTextDocument()
        td.setDocumentMargin(0)
        td.setDefaultFont(font)
        td.setTextWidth(text_w)
        # QPlainTextEdit uses plain text, so measure with setPlainText.
        td.setPlainText(text)
        text_h = int(td.size().height())
        td.deleteLater()

        text_h = max(text_h, _MIN_TEXT_HEIGHT)
        total_h = int(text_h + _V_CHROME + _HEIGHT_SAFETY)
        total_h = max(total_h, WINDOW_MIN_HEIGHT)

        # ── 3. Clamp to the screen and apply ────────────────────────────
        screen = QtWidgets.QApplication.screenAt(self.pos())
        if not screen or not self.isVisible():
            screen = cursor_screen()

        if screen:
            area = screen.availableGeometry()
            # Don't exceed screen dimensions
            max_w = area.width() - _SCREEN_MARGIN_W
            max_h = area.height() - _SCREEN_MARGIN_H
            total_h = min(total_h, max_h)
            new_w = min(target_w, max_w)
        else:
            new_w = target_w

        self.text_block.setMinimumHeight(0)
        self.text_block.setMaximumHeight(16777215)

        target_geom = self.geometry()
        old_right = target_geom.right()
        old_bottom = target_geom.bottom()

        target_geom.setWidth(new_w)
        target_geom.setHeight(int(total_h))

        if screen:
            area = screen.availableGeometry()

            # Anchor edges that already sit close to a screen border so
            # the popup feels "attached" — it grows inward instead of
            # pushing off-screen every time the text changes.
            if old_right >= area.right() - _EDGE_THRESHOLD:
                target_geom.moveRight(old_right)
            if old_bottom >= area.bottom() - _EDGE_THRESHOLD:
                target_geom.moveBottom(old_bottom)

            # Safety clamp — keeps the window on screen
            tx = max(area.left(), min(target_geom.x(), area.right() - target_geom.width()))
            ty = max(area.top(), min(target_geom.y(), area.bottom() - target_geom.height()))
            target_geom.moveTo(tx, ty)

        if self.isVisible():
            # Already visible? Smoothly animate to the new size to prevent "jumping"
            # when OCR results populate or user edits text.
            if hasattr(self, "_size_anim") and self._size_anim:
                self._size_anim.stop()
            
            # If we are already visible, we don't want the next showEvent to trigger
            # another anchor animation.
            self._anchor_pos = None
            self._anchor_geom = None

            self._size_anim = QtCore.QPropertyAnimation(self, b"geometry")
            self._size_anim.setDuration(250)
            self._size_anim.setStartValue(self.geometry())
            self._size_anim.setEndValue(target_geom)
            self._size_anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            self._size_anim.start()
        else:
            # Not yet visible? Just set the geometry directly so showEvent's 
            # zoom animation has the correct target size.
            self.setGeometry(target_geom)

    # ── pin setter ──────────────────────────────────────────────────
    def set_pinned(self, pinned):
        if bool(pinned) == bool(self._pinned):
            return
        self.pin_btn.blockSignals(True)
        self.pin_btn.setChecked(bool(pinned))
        self.pin_btn.blockSignals(False)
        self._on_pin_toggled(bool(pinned))

    def apply_font_size(self):
        font = self.text_edit.font()
        font.setPointSizeF(get_ocr_font_size() * 0.75)
        self.text_edit.setFont(font)

    def _on_font_minus(self):
        new_val = max(8, get_ocr_font_size() - 1)
        update_ocr_font_size(new_val)
        self.apply_font_size()
        self.font_size_changed.emit()

    def _on_font_plus(self):
        new_val = min(48, get_ocr_font_size() + 1)
        update_ocr_font_size(new_val)
        self.apply_font_size()
        self.font_size_changed.emit()

    # ── custom icons ─────────────────────────────────────────────────
    @staticmethod
    def _make_close_icon():
        from .icon_utils import load_svg_icon
        return load_svg_icon("close", "#d4f5e2", "#ffffff", size=24)

    @staticmethod
    def _make_copy_icon():
        from .icon_utils import load_svg_icon
        return load_svg_icon("copy_simple", BRAND_GREEN, "#a3f2c2", size=24)

    @staticmethod
    def _make_check_icon():
        from .icon_utils import load_svg_icon
        return load_svg_icon("check", "#d4f5e2", "#ffffff", size=24)

    @staticmethod
    def _make_success_check_icon():
        from .icon_utils import load_svg_icon
        return load_svg_icon("check", BRAND_GREEN, "#a3f2c2", size=24)

    @staticmethod
    def _make_x_icon():
        from .icon_utils import load_svg_icon
        return load_svg_icon("close", BRAND_GREEN, "#a3f2c2", size=24)

    @staticmethod
    def _make_pin_icon(checked=False):
        from .icon_utils import load_svg_icon
        name = "pin" if checked else "pin_unlocked"
        return load_svg_icon(name, BRAND_GREEN, "#a3f2c2", size=24)

    # ── pin ──────────────────────────────────────────────────────────
    def _on_pin_toggled(self, checked):
        self._pinned = checked
        self.pin_btn.setProperty("pin", checked)
        self.pin_btn.setIcon(self._make_pin_icon(checked))
        self.pin_btn.style().unpolish(self.pin_btn)
        self.pin_btn.style().polish(self.pin_btn)
        self.pin_btn.setToolTip(
            self.translate("ocr_unpin_btn" if checked else "ocr_pin_btn")
        )
        # Pin → topmost so it stays visible above other windows.
        # Unpin → back to normal z-order, and if another window is
        # active the popup will hide via ActivationChange.
        self._set_topmost(checked)
        self.pin_toggled.emit(checked)

    def _set_topmost(self, on):
        """Toggle topmost without recreating the window (Win32/macOS)."""
        platform_api.set_window_topmost(self, on)

    # ── copy button ──────────────────────────────────────────────────
    def _on_copy_clicked(self):
        self.copy_text()
        self._animate_copy_success()

    def _animate_copy_success(self):
        """Phase 1: smooth background morph to green success tint, then checkmark."""
        btn = self.copy_btn

        if hasattr(self, "_copy_anim") and self._copy_anim is not None:
            self._copy_anim.stop()
            self._copy_anim = None
        btn.setEnabled(False)

        bg_normal = QtGui.QColor(0, 0, 0, 60)
        bg_success = QtGui.QColor(95, 201, 138, 60)

        def _interp(a, b, t):
            return QtGui.QColor(
                int(a.red() + (b.red() - a.red()) * t),
                int(a.green() + (b.green() - a.green()) * t),
                int(a.blue() + (b.blue() - a.blue()) * t),
                int(a.alpha() + (b.alpha() - a.alpha()) * t),
            )

        def _apply(bg):
            btn.setStyleSheet(
                f"#ocrCopyBtn {{ background: rgba({bg.red()},{bg.green()},{bg.blue()},{bg.alpha()}); }}"
            )

        self._copy_anim = QtCore.QVariantAnimation()
        self._copy_anim.setDuration(250)
        self._copy_anim.setStartValue(0.0)
        self._copy_anim.setEndValue(1.0)
        self._copy_anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._copy_anim.valueChanged.connect(
            lambda v: _apply(_interp(bg_normal, bg_success, v))
        )

        def _on_phase1_done():
            btn.setIcon(self._make_success_check_icon())
            btn.setIconSize(QtCore.QSize(16, 16))
            QtCore.QTimer.singleShot(900, self._animate_copy_reverse)

        self._copy_anim.finished.connect(_on_phase1_done)
        self._copy_anim.start()

    def _animate_copy_reverse(self):
        """Phase 2: fade background back to normal, restore copy icon."""
        btn = self.copy_btn

        bg_success = QtGui.QColor(95, 201, 138, 60)
        bg_normal = QtGui.QColor(0, 0, 0, 60)

        def _interp(a, b, t):
            return QtGui.QColor(
                int(a.red() + (b.red() - a.red()) * t),
                int(a.green() + (b.green() - a.green()) * t),
                int(a.blue() + (b.blue() - a.blue()) * t),
                int(a.alpha() + (b.alpha() - a.alpha()) * t),
            )

        def _apply(bg):
            btn.setStyleSheet(
                f"#ocrCopyBtn {{ background: rgba({bg.red()},{bg.green()},{bg.blue()},{bg.alpha()}); }}"
            )

        self._copy_anim = QtCore.QVariantAnimation()
        self._copy_anim.setDuration(350)
        self._copy_anim.setStartValue(0.0)
        self._copy_anim.setEndValue(1.0)
        self._copy_anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._copy_anim.valueChanged.connect(
            lambda v: _apply(_interp(bg_success, bg_normal, v))
        )

        def _on_done():
            btn.setIcon(self._make_copy_icon())
            btn.setIconSize(QtCore.QSize(16, 16))
            btn.setStyleSheet("")  # clear inline style → global QSS takes over
            btn.setEnabled(True)
            self._copy_anim = None

        self._copy_anim.finished.connect(_on_done)
        self._copy_anim.start()

    # ── window resize / drag ─────────────────────────────────────────
    def _get_edge(self, pos):
        edge = QtCore.Qt.Edge(0)
        hit = RESIZE_HIT
        corner = CORNER_HIT
        w, h = self.width(), self.height()

        # ── expanded corner detection ──────────────────────────────
        # Use a wider zone for corners so diagonal resize is easier to grab.
        near_left_c = pos.x() <= corner
        near_right_c = pos.x() >= w - corner
        near_top_c = pos.y() <= corner
        near_bottom_c = pos.y() >= h - corner

        if (near_left_c or near_right_c) and (near_top_c or near_bottom_c):
            if near_left_c:
                edge |= QtCore.Qt.Edge.LeftEdge
            if near_right_c:
                edge |= QtCore.Qt.Edge.RightEdge
            if near_top_c:
                edge |= QtCore.Qt.Edge.TopEdge
            if near_bottom_c:
                edge |= QtCore.Qt.Edge.BottomEdge
            return edge

        # ── standard edge detection ─────────────────────────────────
        if pos.x() <= hit:
            edge |= QtCore.Qt.Edge.LeftEdge
        elif pos.x() >= w - hit:
            edge |= QtCore.Qt.Edge.RightEdge
        if pos.y() <= hit:
            edge |= QtCore.Qt.Edge.TopEdge
        elif pos.y() >= h - hit:
            edge |= QtCore.Qt.Edge.BottomEdge
        return edge

    def _update_cursor(self, edge, target=None):
        if edge in (
            QtCore.Qt.Edge.LeftEdge | QtCore.Qt.Edge.TopEdge,
            QtCore.Qt.Edge.RightEdge | QtCore.Qt.Edge.BottomEdge,
        ):
            cursor = QtCore.Qt.CursorShape.SizeFDiagCursor
        elif edge in (
            QtCore.Qt.Edge.RightEdge | QtCore.Qt.Edge.TopEdge,
            QtCore.Qt.Edge.LeftEdge | QtCore.Qt.Edge.BottomEdge,
        ):
            cursor = QtCore.Qt.CursorShape.SizeBDiagCursor
        elif edge & (QtCore.Qt.Edge.LeftEdge | QtCore.Qt.Edge.RightEdge):
            cursor = QtCore.Qt.CursorShape.SizeHorCursor
        elif edge & (QtCore.Qt.Edge.TopEdge | QtCore.Qt.Edge.BottomEdge):
            cursor = QtCore.Qt.CursorShape.SizeVerCursor
        else:
            cursor = None

        res_cursor = cursor or QtCore.Qt.CursorShape.ArrowCursor
        self.setCursor(res_cursor)
        
        if target:
            if cursor:
                target.setCursor(cursor)
            else:
                # Restore default: IBeam for text viewport, Arrow for others
                if target == self.text_edit.viewport():
                    target.setCursor(QtCore.Qt.CursorShape.IBeamCursor)
                else:
                    target.setCursor(QtCore.Qt.CursorShape.ArrowCursor)

    def _event_global_pos(self, event, obj) -> QtCore.QPoint:
        """Return the mouse event's global screen position (Qt 6 API safe)."""
        try:
            if hasattr(event, "globalPosition"):
                return event.globalPosition().toPoint()
        except Exception:
            pass
        if hasattr(event, "position"):
            pos = event.position()
        else:
            pos = event.pos() if hasattr(event, "pos") else QtCore.QPointF(0, 0)
        point = pos.toPoint() if hasattr(pos, "toPoint") else pos
        return obj.mapToGlobal(point)

    def _try_system_resize(self, edge) -> bool:
        """Use the platform's native edge resize where supported (Windows).

        Qt/macOS does not implement startSystemResize() for these frameless
        Tool panels (it returns False / does nothing), so macOS uses the manual
        resize path below instead.
        """
        if platform_api.IS_MACOS:
            return False
        wh = self.windowHandle()
        if wh is None:
            return False
        try:
            return bool(wh.startSystemResize(edge))
        except Exception:
            return False

    def _begin_resize(self, edge, global_pos: QtCore.QPoint) -> None:
        self._resize_edge = edge
        self._resize_start_global = QtCore.QPoint(global_pos)
        self._resize_start_geom = self.geometry()
        self._drag_pos = None
        self._update_cursor(edge, self)
        try:
            self.grabMouse()
            self._resize_grabbed_mouse = True
        except Exception:
            self._resize_grabbed_mouse = False

    def _update_resize(self, global_pos: QtCore.QPoint) -> None:
        if self._resize_edge is None or self._resize_start_geom is None:
            return
        dx = global_pos.x() - self._resize_start_global.x()
        dy = global_pos.y() - self._resize_start_global.y()
        start = self._resize_start_geom
        left, top = start.left(), start.top()
        right, bottom = start.right(), start.bottom()
        min_w, min_h = WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT
        edge = self._resize_edge
        if edge & QtCore.Qt.Edge.LeftEdge:
            left = min(left + dx, right - min_w + 1)
        if edge & QtCore.Qt.Edge.RightEdge:
            right = max(right + dx, left + min_w - 1)
        if edge & QtCore.Qt.Edge.TopEdge:
            top = min(top + dy, bottom - min_h + 1)
        if edge & QtCore.Qt.Edge.BottomEdge:
            bottom = max(bottom + dy, top + min_h - 1)
        self.setGeometry(
            QtCore.QRect(QtCore.QPoint(left, top), QtCore.QPoint(right, bottom))
        )

    def _finish_resize(self) -> None:
        self._resize_edge = None
        self._resize_start_global = None
        self._resize_start_geom = None
        if self._resize_grabbed_mouse:
            self._resize_grabbed_mouse = False
            try:
                self.releaseMouse()
            except Exception:
                pass

    def eventFilter(self, obj, event):
        """Intercept HoverMove and MousePress on child widgets for edge resizing
        and Ctrl+Click link opening."""
        etype = event.type()
        if self._resize_edge is not None and etype in (
            QtCore.QEvent.Type.MouseMove,
            QtCore.QEvent.Type.MouseButtonRelease,
        ):
            if etype == QtCore.QEvent.Type.MouseMove:
                self._update_resize(self._event_global_pos(event, obj))
            else:
                self._finish_resize()
            return True
        if etype in (QtCore.QEvent.Type.HoverMove, QtCore.QEvent.Type.MouseButtonPress):
            # Map child coords to window coords
            if hasattr(event, "position"):
                pos = event.position()
            else:
                # Fallback for older event types if any
                pos = event.pos() if hasattr(event, "pos") else QtCore.QPointF(0, 0)

            global_pos = obj.mapToGlobal(pos.toPoint() if hasattr(pos, "toPoint") else pos)
            local_pos = self.mapFromGlobal(global_pos)
            edge = self._get_edge(local_pos)

            if etype == QtCore.QEvent.Type.HoverMove:
                # A URL under the pointer takes priority over edge-resize cursor
                # feedback.  The first (top-left) line of OCR text sits inside
                # the corner resize band (CORNER_HIT), so without this a link
                # there would show a resize cursor and no "Ctrl+Click" tooltip —
                # the hover feedback was being swallowed by the edge logic.
                url = self._url_under(obj, pos)
                if url is not None:
                    ctrl = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier)
                    obj.setCursor(
                        QtCore.Qt.CursorShape.PointingHandCursor
                        if ctrl
                        else QtCore.Qt.CursorShape.IBeamCursor
                    )
                    QtWidgets.QToolTip.showText(
                        global_pos,
                        self.translate("ocr_link_open_hint"),
                        self.text_edit,
                    )
                else:
                    self._update_cursor(edge, obj)
                    QtWidgets.QToolTip.hideText()
            elif etype == QtCore.QEvent.Type.MouseButtonPress:
                if event.button() == QtCore.Qt.MouseButton.LeftButton:
                    # Ctrl+Click on a URL opens it, taking priority over edge
                    # resize so a link in the corner band is reachable.
                    ctrl = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier)
                    if ctrl:
                        url = self._url_under(obj, pos)
                        if url:
                            QtGui.QDesktopServices.openUrl(QtCore.QUrl(normalize_url(url)))
                            return True
                    if edge:
                        if not self._try_system_resize(edge):
                            self._begin_resize(edge, self._event_global_pos(event, obj))
                        return True  # Eat the event so child doesn't start selection
        return super().eventFilter(obj, event)

    # ── link hover / open ─────────────────────────────────────────────
    def _url_under(self, obj, pos) -> str | None:
        """Return the URL under *pos* (relative to *obj*), or None.

        Only meaningful over the text viewport; returns None elsewhere so the
        surrounding edge-resize / drag logic is unaffected.
        """
        if obj is not self.text_edit.viewport():
            return None
        point = pos.toPoint() if hasattr(pos, "toPoint") else pos
        cursor = self.text_edit.cursorForPosition(point)
        block = cursor.block()
        return find_url_at_position(block.text(), cursor.position() - block.position())

    def enterEvent(self, event):
        self._update_button_positions()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
        QtWidgets.QToolTip.hideText()
        super().leaveEvent(event)

    def event(self, event):
        if event.type() == QtCore.QEvent.Type.HoverMove:
            pos = event.position().toPoint()
            self._update_cursor(self._get_edge(pos), self)
        return super().event(event)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            edge = self._get_edge(event.position().toPoint())
            global_pos = self._event_global_pos(event, self)
            if edge:
                if not self._try_system_resize(edge):
                    self._begin_resize(edge, global_pos)
            else:
                # Use startSystemMove for smoother native-feeling drag when
                # supported; otherwise fall back to manual window dragging.
                moved = False
                if self.windowHandle():
                    try:
                        moved = bool(self.windowHandle().startSystemMove())
                    except Exception:
                        moved = False
                if not moved:
                    self._drag_pos = global_pos - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if (
            self._resize_edge is not None
            and event.buttons() & QtCore.Qt.MouseButton.LeftButton
        ):
            self._update_resize(self._event_global_pos(event, self))
            event.accept()
            return
        if event.buttons() == QtCore.Qt.MouseButton.LeftButton and self._drag_pos:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        if self._resize_edge is not None:
            self._finish_resize()
        self._drag_pos = None
        event.accept()

    def set_anchor_pos(self, x, y, width=None, height=None):
        """Set preferred screen position for the next show.
        If width/height are provided, a morph animation will be triggered."""
        if width and height:
            self._anchor_geom = QtCore.QRect(int(x - width/2), int(y - height/2), width, height)
        else:
            self._anchor_pos = (x, y)
            self._anchor_geom = None

    def clear_anchor(self):
        """Clear any stored morph anchor so the next show does not animate."""
        self._anchor_geom = None
        self._anchor_pos = None

    def _place_on_screen(self):
        """Position the popup, preferring the anchor point from a thumbnail click."""
        screen = cursor_screen()
        if not screen:
            return
        area = screen.availableGeometry()
        margin = 20

        if self._anchor_geom is not None:
            # Use morph logic: we need the target size first
            target_w, target_h = self.width(), self.height()
            
            # Align centre of target with centre of anchor
            ax, ay = self._anchor_geom.center().x(), self._anchor_geom.center().y()
            x = int(ax - target_w / 2)
            y = int(ay - target_h / 2)
        elif self._anchor_pos is not None:
            ax, ay = self._anchor_pos
            self._anchor_pos = None
            # Place popup so its centre aligns with the anchor (the thumbnail centre)
            x = int(ax - self.width() / 2)
            y = int(ay - self.height() / 2)
        elif self.isVisible():
            # If already visible, just preserve current position but ensure it's on screen
            x, y = self.x(), self.y()
        else:
            # Default: bottom-right corner
            x = area.right() - self.width() - margin
            y = area.bottom() - self.height() - margin

        # Clamp so the window never overflows any screen edge
        x = max(x, area.left())
        y = max(y, area.top())
        x = min(x, area.right() - self.width())
        y = min(y, area.bottom() - self.height())

        self.move(x, y)

    def _update_button_positions(self):
        """Position overlay buttons — all inset inside the card."""
        bw, bh = self.pin_btn.width(), self.pin_btn.height()       # 24×24
        cw, ch = self.copy_btn.width(), self.copy_btn.height()      # 34×34
        border = OUTER_MARGIN
        inset = 5  # px inside the card edge

        # Pin — top-left inside
        self.pin_btn.move(border + inset, border + inset)
        # Close — top-right inside
        self.close_btn.move(
            self.width() - border - inset - bw,
            border + inset,
        )
        # Copy — inside card, bottom-right corner
        self.copy_btn.move(
            self.width() - border - inset - cw,
            self.height() - border - inset - ch,
        )
        # Font ± buttons — left of copy, vertically centred with it
        fbw = self.font_minus_btn.width()  # 20
        gap = 4
        # Font ± — inside the card, bottom-left, vertically aligned with copy
        copy_center_y = self.height() - border - inset - ch // 2
        fb_top = copy_center_y - fbw // 2
        self.font_minus_btn.move(border + inset, fb_top)
        self.font_plus_btn.move(border + inset + fbw + gap, fb_top)

        self.pin_btn.raise_()
        self.close_btn.raise_()
        self.copy_btn.raise_()
        self.font_minus_btn.raise_()
        self.font_plus_btn.raise_()

    # ── window events ────────────────────────────────────────────────
    def resizeEvent(self, event):
        """Handle window resize and update overlay button positions."""
        super().resizeEvent(event)
        self._update_button_positions()

    def showEvent(self, event):
        # Fade-in and optional Morph from thumbnail
        self.setWindowOpacity(0.0)
        
        target_geom = self.geometry()
        
        if hasattr(self, "_anchor_geom") and self._anchor_geom:
            start_geom = self._anchor_geom
            self._anchor_geom = None
            
            # Combine Opacity and Geometry into a ParallelAnimationGroup
            self._show_anim = QtCore.QParallelAnimationGroup(self)
            
            # 1. Opacity
            fade = QtCore.QPropertyAnimation(self, b"windowOpacity")
            fade.setDuration(250)
            fade.setStartValue(0.0)
            fade.setEndValue(1.0)
            fade.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            
            # 2. Geometry (Morph)
            morph = QtCore.QPropertyAnimation(self, b"geometry")
            morph.setDuration(300)
            morph.setStartValue(start_geom)
            morph.setEndValue(target_geom)
            morph.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)  # smooth landing, no bounce
            
            self._show_anim.addAnimation(fade)
            self._show_anim.addAnimation(morph)
            self._show_anim.finished.connect(self._apply_mac_window_level)
            self._show_anim.start()
        else:
            self._fade_in = QtCore.QPropertyAnimation(self, b"windowOpacity")
            self._fade_in.setDuration(150)
            self._fade_in.setStartValue(0.0)
            self._fade_in.setEndValue(1.0)
            self._fade_in.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
            self._fade_in.finished.connect(self._apply_mac_window_level)
            self._fade_in.start()

        super().showEvent(event)
        if platform_api.IS_MACOS:
            # Qt.Tool panels default to a floating NSWindow level; match the
            # Windows semantics: normal z-order until the user pins it.  Apply
            # after Qt finishes showing (Qt resets the level during first show
            # and again while the opacity animation runs).
            QtCore.QTimer.singleShot(0, self._apply_mac_window_level)
        if self.windowHandle() and not self._app_icon.isNull():
            self.windowHandle().setIcon(self._app_icon)

    def _apply_mac_window_level(self):
        if not platform_api.IS_MACOS:
            return
        if self.isVisible():
            platform_api.set_window_topmost(self, bool(self._pinned))
            platform_api.set_window_shadow(self, False)

    def _reassert_mac_pinned_topmost(self):
        """Re-apply the pinned floating NSWindow level after focus changes.

        Qt/AppKit can reset a Tool panel's NSWindow level back to 0 when the
        app deactivates, making a pinned popup fall behind other windows (it
        looks closed).  Re-assert the level shortly after activation changes.
        """
        if not platform_api.IS_MACOS or not self._pinned or not self.isVisible():
            return
        platform_api.set_window_topmost(self, True)
        platform_api.set_window_shadow(self, False)

    def _on_application_state_changed(self, state):
        if not platform_api.IS_MACOS:
            return
        if self._pinned:
            # Re-apply now and after Qt finishes its deactivation bookkeeping.
            self._reassert_mac_pinned_topmost()
            QtCore.QTimer.singleShot(0, self._reassert_mac_pinned_topmost)
            QtCore.QTimer.singleShot(100, self._reassert_mac_pinned_topmost)
            return
        if state != QtCore.Qt.ApplicationState.ApplicationActive:
            self.hide()

    def changeEvent(self, event):
        if event.type() == QtCore.QEvent.Type.ActivationChange:
            if not self._pinned and not self.isActiveWindow():
                self.hide()
            elif platform_api.IS_MACOS and self._pinned:
                self._reassert_mac_pinned_topmost()
                QtCore.QTimer.singleShot(0, self._reassert_mac_pinned_topmost)
        super().changeEvent(event)

    def is_pinned(self) -> bool:
        """Return True if the popup is pinned."""
        return self._pinned

    def hideEvent(self, event):
        self._last_pixmap = None
        super().hideEvent(event)
        if self.testAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose):
            self.deleteLater()
