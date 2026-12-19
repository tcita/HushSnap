"""
HushSnap system tray module.
Creates tray icon, context menu (right-click menu), and tray interaction logic.
"""

import io
from pathlib import Path
from PyQt6 import QtCore, QtGui, QtWidgets

from ..config import get_resource_dir
from ..constants import APP_ICON_FILENAME
from ..dpi import grab_all_screens
from .. import platform as platform_api
from .styles import BRAND_GREEN, RoundedMenu, is_dark_appearance


def _apply_round_mask(pil_img, radius_fraction=0.18):
    """Apply a rounded-corner alpha mask to a PIL RGBA image.

    Draws a rounded-rectangle mask so that the four corner pixels (and the
    anti-aliased fringe) are fully transparent.  This prevents Windows from
    rendering the residual dark anti-alias pixels in the corners as opaque
    blobs on a light (e.g. white) taskbar/menu background.

    Args:
        pil_img (PIL.Image.Image): Source image, must be RGBA.
        radius_fraction (float): Corner radius as a fraction of the shorter
            edge.  0.18 ≈ the visual rounding of the HushSnap logo.

    Returns:
        PIL.Image.Image: A new RGBA image with corners masked to alpha=0.
    """
    from PIL import Image, ImageDraw
    w, h = pil_img.size
    r = max(1, int(min(w, h) * radius_fraction))

    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)

    result = pil_img.copy()
    # Multiply existing alpha with the mask so we never *add* opacity
    orig_alpha = pil_img.split()[3]
    from PIL import ImageChops
    new_alpha = ImageChops.multiply(orig_alpha, mask)
    result.putalpha(new_alpha)
    return result


def load_app_icon(ico_path: Path) -> QtGui.QIcon:
    """Load a multi-size QIcon from an .ico file with correct corner transparency.

    Qt (and Windows) sometimes retain semi-transparent anti-alias fringe pixels
    in the corners of ICO frames.  On a light taskbar or menu background these
    dark pixels appear as four sharp 'ears', making the icon look like a black
    rounded-rectangle placed on a white canvas.

    This function:
    1. Opens every size frame stored in the .ico with PIL.
    2. Applies a rounded-corner alpha mask (_apply_round_mask) so the four
       corners are completely transparent.
    3. Converts each masked frame to QPixmap and adds it to a QIcon.

    Falls back to a plain QIcon(str(ico_path)) if PIL is not available or the
    file cannot be read.
    """
    try:
        from PIL import Image
    except ImportError:
        return QtGui.QIcon(str(ico_path))

    try:
        with open(ico_path, "rb") as f:
            raw = f.read()

        ico_img = Image.open(io.BytesIO(raw))
        sizes = sorted(ico_img.ico.sizes(), key=lambda s: s[0])

        q_icon = QtGui.QIcon()
        for sz in sizes:
            frame = ico_img.ico.getimage(sz).convert("RGBA")
            masked = _apply_round_mask(frame)

            data = masked.tobytes("raw", "RGBA")
            qimg = QtGui.QImage(
                data,
                masked.width,
                masked.height,
                QtGui.QImage.Format.Format_RGBA8888,
            ).copy()  # .copy() detaches from the Python buffer
            q_icon.addPixmap(QtGui.QPixmap.fromImage(qimg))

        return q_icon if not q_icon.isNull() else QtGui.QIcon(str(ico_path))
    except Exception:
        # Silently fall back to the unmasked icon
        return QtGui.QIcon(str(ico_path))


def _make_compact_tray_icon(base_icon: QtGui.QIcon, logical_px: int = 16) -> QtGui.QIcon:
    """Build a smaller 1x/2x tray QIcon for the macOS menu bar.

    The full app icon is a filled rounded square; at the default ~22pt status
    item size it looks noticeably heavier than system glyphs.  Render it at
    *logical_px* (with a Retina 2x variant) so it sits visually in line with
    the other menu-bar icons.
    """
    compact = QtGui.QIcon()
    src = base_icon.pixmap(128, 128)
    for scale in (1, 2):
        px = logical_px * scale
        pm = src.scaled(
            px, px,
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation,
        )
        if scale == 2:
            pm.setDevicePixelRatio(2.0)
        compact.addPixmap(pm)
    return compact if not compact.isNull() else base_icon


def load_tinted_pixmap(icon_path, color_hex):
    """
    Load an SVG icon as a QPixmap and tint it using CompositionMode_SourceIn.
    
    Args:
        icon_path (Path): Path to the SVG file.
        color_hex (str): Tint color in hex format (e.g. '#888888').
        
    Returns:
        QPixmap: Tinted pixmap.
    """
    icon = QtGui.QIcon(str(icon_path))
    pixmap = icon.pixmap(16, 16)
    if pixmap.isNull():
        return pixmap
    painter = QtGui.QPainter(pixmap)
    painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QtGui.QColor(color_hex))
    painter.end()
    return pixmap


class MenuItemWidget(QtWidgets.QWidget):
    """
    Custom widget designed for tray menu items to support custom QSS,
    beautiful layout padding, tinted icons, and rounded shortcut badges.
    """
    triggered = QtCore.pyqtSignal()
    
    def __init__(self, text, icon_path, color_hex, shortcut="", is_danger=False, parent=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self.is_danger = is_danger
        self.setObjectName("MenuItemWidget")
        self._icon_path = icon_path
        self._icon_color = color_hex

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)

        # Icon label
        self.icon_label = QtWidgets.QLabel()
        self.icon_label.setFixedSize(16, 16)
        layout.addWidget(self.icon_label)

        # Text label
        self.text_label = QtWidgets.QLabel(text)
        layout.addWidget(self.text_label)

        layout.addStretch()

        # Shortcut badge
        self.shortcut_label = QtWidgets.QLabel()
        layout.addWidget(self.shortcut_label)

        if shortcut:
            self.shortcut_label.setText(shortcut)
        else:
            self.shortcut_label.hide()

        # Keep hover enter/leave on the row itself rather than on child
        # labels, so moving across text/icon doesn't flicker the highlight.
        for child in (self.icon_label, self.text_label, self.shortcut_label):
            child.setAttribute(
                QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
            )

        self.setLayout(layout)

        # QSS Stylesheets for hover highlight effects
        self.normal_style = """
            #MenuItemWidget {
                background-color: transparent;
                border-radius: 6px;
            }
        """
        self.hover_style = """
            #MenuItemWidget {
                background-color: #F0F0F0;
                border-radius: 6px;
            }
        """
        self._dark = False
        self.refresh_theme()

    def refresh_theme(self):
        """Apply light or dark styling (macOS native NSMenu follows Dark Mode)."""
        dark = platform_api.IS_MACOS and is_dark_appearance()
        self._dark = dark
        font = (
            " font-family: \"Microsoft YaHei\", \"Microsoft JhengHei\", "
            "\"PingFang SC\", \"Hiragino Sans GB\", \"Heiti SC\", sans-serif;"
        )
        if dark:
            self.normal_style = """
                #MenuItemWidget {
                    background-color: transparent;
                    border-radius: 6px;
                }
            """
            self.hover_style = """
                #MenuItemWidget {
                    background-color: rgba(255, 255, 255, 30);
                    border-radius: 6px;
                }
            """
            text_color = "#FF6B6B" if self.is_danger else "#F2F2F2"
            weight = "bold" if self.is_danger else "normal"
            self.text_label.setStyleSheet(
                f"color: {text_color}; font-size: 13px; font-weight: {weight};"
                f" background-color: transparent;{font}"
            )
            self.shortcut_label.setStyleSheet(
                "color: #F0F0F0; font-size: 11px; padding: 2px 6px; "
                "background-color: rgba(255, 255, 255, 34); border-radius: 4px; "
                f"font-weight: 500;{font}"
            )
            if self.is_danger:
                icon_color = "#FF6B6B"
            elif self._icon_color.lower() in ("#888888", "#888"):
                icon_color = "#C9C9C9"
            else:
                icon_color = self._icon_color
        else:
            self.normal_style = """
                #MenuItemWidget {
                    background-color: transparent;
                    border-radius: 6px;
                }
            """
            self.hover_style = """
                #MenuItemWidget {
                    background-color: #F0F0F0;
                    border-radius: 6px;
                }
            """
            text_color = "#D32F2F" if self.is_danger else "#333333"
            weight = "bold" if self.is_danger else "normal"
            self.text_label.setStyleSheet(
                f"color: {text_color}; font-size: 13px; font-weight: {weight};"
                f" background-color: transparent;{font}"
            )
            self.shortcut_label.setStyleSheet(
                "color: #666666; font-size: 11px; padding: 2px 6px; "
                "background-color: #F0F0F0; border-radius: 4px; font-weight: 500;"
                f"{font}"
            )
            icon_color = self._icon_color
        if self._icon_path:
            pixmap = load_tinted_pixmap(self._icon_path, icon_color)
            if not pixmap.isNull():
                self.icon_label.setPixmap(pixmap)
        self.setStyleSheet(self.normal_style)

    def enterEvent(self, event):
        self.setStyleSheet(self.hover_style)
        super().enterEvent(event)
        
    def leaveEvent(self, event):
        self.setStyleSheet(self.normal_style)
        super().leaveEvent(event)
        
    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.triggered.emit()
        super().mouseReleaseEvent(event)


class StyledMenuAction(QtWidgets.QWidgetAction):
    """
    Custom QWidgetAction that integrates the MenuItemWidget.
    Supports standard action signals and dynamic shortcut updates.
    """
    def __init__(self, text, icon_path, color_hex, shortcut="", is_danger=False, on_triggered=None, parent_menu=None):
        super().__init__(parent_menu)
        self.widget = MenuItemWidget(text, icon_path, color_hex, shortcut, is_danger, parent_menu)
        self.setDefaultWidget(self.widget)
        
        # Propagate widget click to standard QAction.trigger()
        self.widget.triggered.connect(self.trigger)
        
        if on_triggered:
            self.triggered.connect(on_triggered)
            
        # Ensure context menu closes after click
        self.triggered.connect(parent_menu.close)
            
    def update_shortcut(self, shortcut):
        """Update the text of the shortcut badge dynamically."""
        if shortcut:
            self.widget.shortcut_label.setText(shortcut)
            self.widget.shortcut_label.show()
        else:
            self.widget.shortcut_label.hide()


def create_tray(
    app,
    translate,
    on_trigger,
    on_open_settings,
    on_open_config_dir,
    on_quit,
    initial_hotkey="",
):
    """
    Initialize and create the system tray icon and its menu.
    
    Args:
        app (QApplication): Application instance.
        translate (callable): Translation function.
        on_trigger (callable): Callback to trigger screenshot from tray.
        on_open_settings (callable): Callback to open settings window.
        on_open_config_dir (callable): Callback to open config directory.
        on_quit (callable): Callback to quit application.
        initial_hotkey (str): Initial main screenshot hotkey name.
        
    Returns:
        tuple: (tray_icon, settings_action) for later dynamic operations.
    """
    # Load tray icon with rounded-corner alpha mask applied to every ICO frame.
    # This prevents dark anti-alias pixels in the four corners from appearing as
    # white 'ears' on a light taskbar/menu background (common in MSIX packages).
    full_app_icon = load_app_icon(get_resource_dir() / APP_ICON_FILENAME)
    app.setWindowIcon(full_app_icon)
    tray_icon_image = (
        _make_compact_tray_icon(full_app_icon, 16)
        if platform_api.IS_MACOS else full_app_icon
    )

    # Create tray icon object.
    tray_icon = QtWidgets.QSystemTrayIcon(tray_icon_image, app)
    # Tooltip shown when hovering the tray icon (otherwise Windows renders an empty bubble).
    tray_icon.setToolTip(translate("tray_tooltip"))
    # Create right-click context menu.
    # Create right-click context menu.
    # Opaque menu card; rounded corners are drawn by the OS via DWM on
    # Windows 11 (RoundedMenu requests DWMWCP_ROUND on show).  Previously the
    # tray menu used QSS rounded corners + per-pixel alpha, which composites
    # as solid black corners without DWM composition (VMs, RDP, basic theme);
    # an opaque card avoids that entirely and Windows 10 falls back to a clean
    # square.
    tray_menu = RoundedMenu(light=True)
    if not platform_api.IS_MACOS:
        tray_icon.setContextMenu(tray_menu)
    # On macOS, QSystemTrayIcon.setContextMenu() converts the QMenu to a
    # native NSMenu.  NSMenu items backed by custom views (QWidgetAction) do
    # not receive Qt hover events and must draw their own highlight, so we
    # popup the Qt QMenu ourselves on activation instead — this preserves the
    # same custom widgets + hover highlight behaviour as Windows.
    # Tray is shown after OCR engine load completes (see app.py).
    # Delaying the tray gives a subtle "still loading" signal to the user.

    # Resolve local icon directory paths
    icons_dir = Path(__file__).resolve().parent / "icons"
    screenshot_icon_path = icons_dir / "screenshot.svg"
    settings_icon_path = icons_dir / "settings.svg"
    folder_icon_path = icons_dir / "folder.svg"
    power_icon_path = icons_dir / "power.svg"

    def _popup_mac_menu():
        refresh_menu_theme()
        if tray_menu.isVisible():
            tray_menu.close()
            return
        geom = tray_icon.geometry()
        screen = None
        if geom.isValid() and not geom.isEmpty():
            screen = QtWidgets.QApplication.screenAt(geom.center())
        screen = screen or QtWidgets.QApplication.primaryScreen()
        hint = tray_menu.sizeHint()
        if screen is not None:
            area = screen.availableGeometry()
            if geom.isValid() and not geom.isEmpty():
                x = geom.right() - hint.width() + 1
                y = geom.bottom() + 4
                x = max(area.left() + 4, min(x, area.right() - hint.width() - 4))
                if y + hint.height() > area.bottom():
                    y = max(area.top(), geom.top() - hint.height() - 4)
                pos = QtCore.QPoint(x, int(y))
            else:
                pos = QtGui.QCursor.pos()
        else:
            pos = QtGui.QCursor.pos()
        tray_menu.popup(pos)

    def on_tray_icon_activated(reason):
        """
        Handle tray icon activation.
        On Windows, a single-click (Trigger) starts the screenshot flow
        directly.  On macOS the tray menu is a Qt popup (so custom item
        widgets get hover feedback); opening the menu is left to the menu's
        Screenshot item.
        """
        if platform_api.IS_MACOS:
            if reason in (
                QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
                QtWidgets.QSystemTrayIcon.ActivationReason.Context,
            ):
                _popup_mac_menu()
            return
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            screens_and_pixmaps = grab_all_screens()
            if screens_and_pixmaps:
                # Trigger screenshot selection UI.
                on_trigger(screens_and_pixmaps)

    # Bind activation event (e.g. single click).
    tray_icon.activated.connect(on_tray_icon_activated)

    # Define delay capture helper
    def do_capture():
        screens_and_pixmaps = grab_all_screens()
        if screens_and_pixmaps:
            on_trigger(screens_and_pixmaps)

    # 1. Screenshot Action
    def on_screenshot_triggered():
        QtCore.QTimer.singleShot(200, do_capture)

    screenshot_action = StyledMenuAction(
        text=translate("menu_screenshot"),
        icon_path=screenshot_icon_path,
        color_hex=BRAND_GREEN,
        shortcut=initial_hotkey,
        is_danger=False,
        on_triggered=on_screenshot_triggered,
        parent_menu=tray_menu
    )
    tray_menu.addAction(screenshot_action)

    tray_menu.addSeparator()

    # 2. Settings Action
    settings_action = StyledMenuAction(
        text=translate("menu_settings"),
        icon_path=settings_icon_path,
        color_hex="#888888",
        shortcut="",
        is_danger=False,
        on_triggered=on_open_settings,
        parent_menu=tray_menu
    )
    tray_menu.addAction(settings_action)

    # 3. Config Directory Action
    config_dir_action = StyledMenuAction(
        text=translate("menu_open_install_dir"),
        icon_path=folder_icon_path,
        color_hex="#888888",
        shortcut="",
        is_danger=False,
        on_triggered=on_open_config_dir,
        parent_menu=tray_menu
    )
    tray_menu.addAction(config_dir_action)

    tray_menu.addSeparator()
    
    # 4. Quit Action
    quit_action = StyledMenuAction(
        text=translate("menu_quit"),
        icon_path=power_icon_path,
        color_hex="#D32F2F",
        shortcut="",
        is_danger=True,
        on_triggered=on_quit,
        parent_menu=tray_menu
    )
    tray_menu.addAction(quit_action)

    # Expose dynamic text and shortcut updater method
    def update_shortcuts(hotkey):
        screenshot_action.update_shortcut(hotkey)

    tray_icon.update_shortcuts = update_shortcuts

    # On macOS the tray menu is rendered by the native NSMenu (which follows
    # the system's Dark/Light appearance).  Refresh the custom item widgets
    # whenever the menu is about to open so colors stay readable in both.
    def refresh_menu_theme():
        for widget in tray_menu.findChildren(MenuItemWidget):
            widget.refresh_theme()
    tray_menu.aboutToShow.connect(refresh_menu_theme)
    if platform_api.IS_MACOS:
        refresh_menu_theme()

    return tray_icon, settings_action
