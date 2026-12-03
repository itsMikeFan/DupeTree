"""Design tokens -> Qt stylesheet and palette. Widgets never hard-code colours:
they use QSS (generated here) or read `tokens()` when painting by hand."""

import json
import os
import sys

from PySide6.QtGui import QColor, QFont, QPalette

THEME_IDS = ("midnight", "daylight", "graphite", "nord", "espresso", "dusk", "lagoon", "contrast")
ACCENT_PRESETS = ("#7B8CFF", "#3D5AFE", "#2DD4AA", "#88C0D0", "#F472B6", "#F59E0B",
                  "#22C55E", "#EF4444")

_BASE = {
    "dark": json.loads('{"bg.app":"#0F1115","bg.surface":"#171A21","bg.raised":"#1F232C",'
                       '"border.subtle":"#2A2F3A","text.primary":"#E6E8EE",'
                       '"text.secondary":"#9AA3B2","accent":"#7B8CFF","accent.on":"#0B0D12",'
                       '"status.confirmed":"#3FB97F","status.likely":"#5AA9FF",'
                       '"status.caution":"#E5A84B","status.danger":"#F06A6A",'
                       '"map.video":"#5B8DEF","map.images":"#3FB9A0","map.audio":"#C77DDB",'
                       '"map.documents":"#E5A84B","map.archives":"#E0736A","map.programs":"#9DB55A",'
                       '"map.system":"#8A93A6","map.other":"#5C6577"}'),
    "light": json.loads('{"bg.app":"#F6F7F9","bg.surface":"#FFFFFF","bg.raised":"#FFFFFF",'
                        '"border.subtle":"#E2E5EA","text.primary":"#161A22",'
                        '"text.secondary":"#5B6473","accent":"#3D5AFE","accent.on":"#FFFFFF",'
                        '"status.confirmed":"#1A7F4B","status.likely":"#0B5CAD",'
                        '"status.caution":"#8A5A00","status.danger":"#C62828",'
                        '"map.video":"#3D6FD6","map.images":"#1F9A82","map.audio":"#A255BC",'
                        '"map.documents":"#C98A1E","map.archives":"#C9504A","map.programs":"#6E8C2C",'
                        '"map.system":"#7A8394","map.other":"#A3ABB8"}'),
}

_current = {}


def resource_dir():
    # PyInstaller unpacks data files into sys._MEIPASS
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def theme_dirs():
    dirs = [os.path.join(resource_dir(), "themes")]
    if os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(__file__)), "themes")):
        dirs.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), "themes"))
    from ..engine.store import data_dir
    user = os.path.join(data_dir(), "themes")
    os.makedirs(user, exist_ok=True)
    dirs.append(user)
    return dirs


def available_themes():
    """[(id, name, base, colours)] built-in first, then user themes from %APPDATA%."""
    seen, out = set(), []
    for d in theme_dirs():
        try:
            names = sorted(os.listdir(d), key=lambda n: (THEME_IDS.index(n[:-5])
                                                         if n[:-5] in THEME_IDS else 99, n))
        except OSError:
            continue
        for n in names:
            if not n.endswith(".json") or n[:-5] in seen:
                continue
            try:
                with open(os.path.join(d, n), encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                continue
            base = "light" if data.get("base") == "light" else "dark"
            colours = dict(_BASE[base])
            colours.update({k: v for k, v in data.get("color", {}).items()
                            if isinstance(v, str) and QColor(v).isValid()})
            seen.add(n[:-5])
            out.append((n[:-5], data.get("name", n[:-5]), base, colours))
    return out


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * t),
                  round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t)).name()


def _on_colour(bg):
    c = QColor(bg)
    lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
    return "#0B0D12" if lum > 0.5 else "#FFFFFF"


def load(theme_id, accent=None, system_dark=True):
    """Builds the token set for a theme id ("system" follows Windows)."""
    themes = {t[0]: t for t in available_themes()}
    if theme_id == "system" or theme_id not in themes:
        theme_id = "midnight" if system_dark or theme_id != "system" else "daylight"
        if theme_id not in themes:
            theme_id = next(iter(themes))
    _id, name, base, c = themes[theme_id]
    t = dict(c)
    if accent and QColor(accent).isValid():
        t["accent"] = accent
        t["accent.on"] = _on_colour(accent)
    t["id"], t["name"], t["base"] = theme_id, name, base
    # derived shades: hover and pressed mix 12% and 24% toward text.primary
    t["accent.hover"] = mix(t["accent"], t["text.primary"], 0.12)
    t["accent.pressed"] = mix(t["accent"], t["text.primary"], 0.24)
    t["accent.soft"] = mix(t["bg.surface"], t["accent"], 0.16)
    t["accent.faint"] = mix(t["bg.surface"], t["accent"], 0.08)
    t["hover"] = mix(t["bg.surface"], t["text.primary"], 0.05)
    t["raised.hover"] = mix(t["bg.raised"], t["text.primary"], 0.08)
    t["danger.soft"] = mix(t["bg.surface"], t["status.danger"], 0.10)
    t["danger.hover"] = mix(t["status.danger"], t["text.primary"], 0.12)
    t["danger.on"] = _on_colour(t["status.danger"])
    t["track"] = t["bg.raised"] if t["bg.raised"] != t["bg.surface"] else mix(t["bg.surface"], t["text.primary"], 0.12)
    t["contrast"] = theme_id == "contrast"
    _current.clear()
    _current.update(t)
    return t


def tokens():
    return _current


def soft(token, alpha=0.15):
    """A status colour laid over the surface, for badge backgrounds."""
    return mix(_current["bg.surface"], _current[token], alpha)


def font_family():
    return ["Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans", "sans-serif"]


def mono_family():
    return ["Cascadia Mono", "Consolas", "DejaVu Sans Mono", "monospace"]


def app_font():
    f = QFont()
    f.setFamilies(font_family())
    f.setPixelSize(13)
    return f


def palette(t):
    p = QPalette()
    c = lambda k: QColor(t[k])  # noqa: E731
    p.setColor(QPalette.Window, c("bg.app"))
    p.setColor(QPalette.WindowText, c("text.primary"))
    p.setColor(QPalette.Base, c("bg.surface"))
    p.setColor(QPalette.AlternateBase, c("bg.raised"))
    p.setColor(QPalette.Text, c("text.primary"))
    p.setColor(QPalette.PlaceholderText, c("text.secondary"))
    p.setColor(QPalette.Button, c("bg.raised"))
    p.setColor(QPalette.ButtonText, c("text.primary"))
    p.setColor(QPalette.Highlight, c("accent"))
    p.setColor(QPalette.HighlightedText, c("accent.on"))
    p.setColor(QPalette.ToolTipBase, c("bg.raised"))
    p.setColor(QPalette.ToolTipText, c("text.primary"))
    p.setColor(QPalette.Link, c("accent"))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, c("text.secondary"))
    return p


def qss(t, density="compact"):
    row = 28 if density == "compact" else 36
    bw = "2px" if t["contrast"] else "1px"
    return f"""
* {{ outline: none; }}
QWidget {{ color: {t['text.primary']}; font-size: 13px; }}
QMainWindow, #Root, QStackedWidget, #Page {{ background: {t['bg.app']}; }}
QToolTip {{ background: {t['bg.raised']}; color: {t['text.primary']}; border: 1px solid {t['border.subtle']};
           padding: 6px 8px; border-radius: 6px; }}
QLabel {{ background: transparent; }}
QLabel[role="display"] {{ font-size: 28px; font-weight: 600; }}
QLabel[role="title"] {{ font-size: 20px; font-weight: 600; }}
QLabel[role="heading"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="secondary"] {{ color: {t['text.secondary']}; }}
QLabel[role="caption"] {{ color: {t['text.secondary']}; font-size: 11.5px; }}
QLabel[role="mono"] {{ color: {t['text.secondary']}; font-size: 12px; }}
QLabel[tone="ok"] {{ color: {t['status.confirmed']}; font-weight: 600; }}
QLabel[tone="caution"] {{ color: {t['status.caution']}; font-weight: 600; }}
QLabel[tone="danger"] {{ color: {t['status.danger']}; font-weight: 600; }}

#Rail {{ background: {t['bg.surface']}; border-right: {bw} solid {t['border.subtle']}; }}
#Rail QToolButton {{ border: none; border-radius: 8px; padding: 0; background: transparent; }}
#Rail QToolButton:hover {{ background: {t['hover']}; }}
#Rail QToolButton:checked {{ background: {t['accent.soft']}; }}
#Rail QToolButton:focus {{ border: 2px solid {t['accent']}; }}

QFrame[card="true"] {{ background: {t['bg.surface']}; border: {bw} solid {t['border.subtle']}; border-radius: 12px; }}
QFrame[card="true"][hoverable="true"]:hover {{ border-color: {t['text.secondary']}; }}
QFrame[card="true"][selected="true"] {{ border: 2px solid {t['accent']}; }}
QFrame[card="true"]:focus {{ border: 2px solid {t['accent']}; }}
QFrame[raised="true"] {{ background: {t['bg.raised']}; border: {bw} solid {t['border.subtle']}; border-radius: 12px; }}
QFrame[note="danger"] {{ background: {t['danger.soft']}; border: 1px solid {t['status.danger']}; border-radius: 8px; }}
QFrame[note="info"] {{ background: {t['accent.faint']}; border: 1px solid {t['accent']}; border-radius: 8px; }}
QFrame#Footer {{ background: {t['bg.surface']}; border-top: {bw} solid {t['border.subtle']}; }}
QFrame[divider="true"] {{ background: {t['border.subtle']}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{ background: {t['bg.raised']}; color: {t['text.primary']}; border: {bw} solid {t['border.subtle']};
              border-radius: 8px; padding: 0 14px; min-height: 34px; font-weight: 600; }}
QPushButton:hover {{ background: {t['raised.hover']}; }}
QPushButton:pressed {{ background: {t['hover']}; }}
QPushButton:focus {{ border: 2px solid {t['accent']}; }}
QPushButton:disabled {{ color: {t['text.secondary']}; background: {t['bg.surface']}; }}
QPushButton[variant="primary"] {{ background: {t['accent']}; color: {t['accent.on']}; border-color: {t['accent']}; }}
QPushButton[variant="primary"]:hover {{ background: {t['accent.hover']}; }}
QPushButton[variant="primary"]:pressed {{ background: {t['accent.pressed']}; }}
QPushButton[variant="primary"]:focus {{ border: 2px solid {t['text.primary']}; }}
QPushButton[variant="primary"]:disabled {{ background: {t['accent.soft']}; color: {t['text.secondary']}; border-color: {t['accent.soft']}; }}
QPushButton[variant="danger"] {{ background: {t['status.danger']}; color: {t['danger.on']}; border-color: {t['status.danger']}; }}
QPushButton[variant="danger"]:hover {{ background: {t['danger.hover']}; }}
QPushButton[variant="danger"]:disabled {{ background: {t['danger.soft']}; color: {t['text.secondary']}; border-color: {t['danger.soft']}; }}
QPushButton[variant="ghost"] {{ background: transparent; border-color: transparent; color: {t['accent']}; padding: 0 8px; }}
QPushButton[variant="ghost"]:hover {{ background: {t['hover']}; }}
QPushButton[size="large"] {{ min-height: 44px; padding: 0 28px; font-size: 14px; }}
QPushButton[chip="true"] {{ background: {t['bg.surface']}; color: {t['text.secondary']}; border-radius: 15px;
              min-height: 28px; padding: 0 12px; font-weight: 400; font-size: 12.5px; }}
QPushButton[chip="true"]:hover {{ color: {t['text.primary']}; }}
QPushButton[chip="true"]:checked {{ background: {t['accent.soft']}; color: {t['text.primary']}; border-color: {t['accent']}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {t['bg.surface']}; border: {bw} solid {t['border.subtle']};
              border-radius: 8px; padding: 0 10px; min-height: 32px; selection-background-color: {t['accent']};
              selection-color: {t['accent.on']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 2px solid {t['accent']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {t['bg.raised']}; border: 1px solid {t['border.subtle']};
              selection-background-color: {t['accent.soft']}; selection-color: {t['text.primary']}; padding: 4px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 18px; border: none; }}

QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; border: 1.5px solid {t['text.secondary']};
              border-radius: 4px; background: {t['bg.surface']}; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {t['accent']}; border-color: {t['accent']}; }}
QCheckBox:focus, QRadioButton:focus {{ color: {t['accent']}; }}
QCheckBox:disabled, QRadioButton:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled {{
              color: {t['text.secondary']}; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {t['border.subtle']};
              background: {t['track']}; }}

QSlider::groove:horizontal {{ height: 4px; background: {t['track']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {t['accent']}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['border.subtle']}; border-radius: 3px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {t['text.secondary']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['border.subtle']}; border-radius: 3px; min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QTreeView, QListWidget, QTreeWidget {{ background: {t['bg.surface']}; border: {bw} solid {t['border.subtle']};
              border-radius: 12px; padding: 4px 0; }}
QTreeView::item {{ min-height: {row}px; }}
QTreeWidget::item, QListWidget::item {{ min-height: {row + 4}px; padding: 0 6px; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: {t['accent.soft']}; color: {t['text.primary']}; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {t['hover']}; }}
QHeaderView::section {{ background: {t['bg.surface']}; color: {t['text.secondary']}; border: none;
              border-bottom: 1px solid {t['border.subtle']}; padding: 6px 8px; font-weight: 600; }}
QSplitter::handle {{ background: transparent; width: 12px; }}
QMenu {{ background: {t['bg.raised']}; border: 1px solid {t['border.subtle']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 16px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t['accent.soft']}; }}
QProgressBar {{ background: {t['track']}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 3px; }}
"""
