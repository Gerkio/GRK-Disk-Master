"""
GRK Disk Master Pro - Material 3 design tokens.
Three palettes: dark (default), light, high_contrast.

Switching is restart-required because CTk widgets capture colors on creation
and don't expose listeners. apply_theme() mutates the shared COLORS dict in
place (so module-level imports stay valid) and configures CTk's appearance
mode. The new theme takes effect for every widget built after the call.
"""
from tkinter import ttk

import customtkinter as ctk

# ============================================================
#  Palettes
# ============================================================

_DARK = {
    'surface_dim':       '#141218',
    'surface':           '#1c1b20',
    'surface_bright':    '#3a373f',
    'surface_c_lowest':  '#0e0d12',
    'surface_c_low':     '#1d1b20',
    'surface_c':         '#211f26',
    'surface_c_high':    '#2b292f',
    'surface_c_highest': '#36343b',

    'primary':              '#cfbcff',
    'on_primary':           '#371e73',
    'primary_container':    '#4f378a',
    'on_primary_container': '#ebddff',

    'secondary':              '#ccc2db',
    'on_secondary':           '#332d41',
    'secondary_container':    '#4a4458',
    'on_secondary_container': '#e8def8',

    'tertiary':              '#efb8c8',
    'on_tertiary':           '#4a2532',
    'tertiary_container':    '#633b48',
    'on_tertiary_container': '#ffd8e4',

    'error':              '#ffb4ab',
    'on_error':           '#690005',
    'error_container':    '#93000a',
    'on_error_container': '#ffdad6',
    'warning':            '#ffd54f',
    'success':            '#81c995',
    'info':               '#90caf9',

    'on_surface':         '#e6e0e9',
    'on_surface_var':     '#cac4cf',
    'outline':            '#948f99',
    'outline_var':        '#49454e',

    'scrim':              '#000000',
    'inverse_surface':    '#e6e0e9',
    'inverse_on_surface': '#322f35',
}

_LIGHT = {
    'surface_dim':       '#ded8e1',
    'surface':           '#fef7ff',
    'surface_bright':    '#fef7ff',
    'surface_c_lowest':  '#ffffff',
    'surface_c_low':     '#f7f2fa',
    'surface_c':         '#f1ecf4',
    'surface_c_high':    '#ebe6ee',
    'surface_c_highest': '#e6e0e9',

    'primary':              '#6750a4',
    'on_primary':           '#ffffff',
    'primary_container':    '#eaddff',
    'on_primary_container': '#21005d',

    'secondary':              '#625b71',
    'on_secondary':           '#ffffff',
    'secondary_container':    '#e8def8',
    'on_secondary_container': '#1e192b',

    'tertiary':              '#7d5260',
    'on_tertiary':           '#ffffff',
    'tertiary_container':    '#ffd8e4',
    'on_tertiary_container': '#370b1e',

    'error':              '#b3261e',
    'on_error':           '#ffffff',
    'error_container':    '#f9dedc',
    'on_error_container': '#410e0b',
    'warning':            '#b75c00',
    'success':            '#1b873b',
    'info':               '#0d6abf',

    'on_surface':         '#1d1b20',
    'on_surface_var':     '#49454f',
    'outline':            '#7a757f',
    'outline_var':        '#cac4d0',

    'scrim':              '#000000',
    'inverse_surface':    '#322f35',
    'inverse_on_surface': '#f5eff7',
}

_HIGH_CONTRAST = {
    'surface_dim':       '#000000',
    'surface':           '#000000',
    'surface_bright':    '#101010',
    'surface_c_lowest':  '#000000',
    'surface_c_low':     '#0a0a0a',
    'surface_c':         '#181818',
    'surface_c_high':    '#262626',
    'surface_c_highest': '#363636',

    'primary':              '#ffeb3b',
    'on_primary':           '#000000',
    'primary_container':    '#ffd600',
    'on_primary_container': '#000000',

    'secondary':              '#ffffff',
    'on_secondary':           '#000000',
    'secondary_container':    '#202020',
    'on_secondary_container': '#ffffff',

    'tertiary':              '#00e5ff',
    'on_tertiary':           '#000000',
    'tertiary_container':    '#0c1e22',
    'on_tertiary_container': '#00e5ff',

    'error':              '#ff1744',
    'on_error':           '#ffffff',
    'error_container':    '#400003',
    'on_error_container': '#ff8a8a',
    'warning':            '#ffeb3b',
    'success':            '#00e676',
    'info':               '#00b0ff',

    'on_surface':         '#ffffff',
    'on_surface_var':     '#e0e0e0',
    'outline':            '#ffffff',
    'outline_var':        '#666666',

    'scrim':              '#000000',
    'inverse_surface':    '#ffffff',
    'inverse_on_surface': '#000000',
}

PALETTES = {'dark': _DARK, 'light': _LIGHT, 'high_contrast': _HIGH_CONTRAST}

# Default — mutated in place by apply_theme().
COLORS = dict(_DARK)
ACTIVE_THEME = 'dark'


def apply_theme(name: str):
    """Switch the active palette. Must be called BEFORE the first widget is
    built; widgets created earlier retain their captured colors (CTk has no
    re-theming hook, so a process restart is required for full repaint)."""
    global ACTIVE_THEME
    if name not in PALETTES:
        name = 'dark'
    COLORS.clear()
    COLORS.update(PALETTES[name])
    ACTIVE_THEME = name
    try:
        ctk.set_appearance_mode('Light' if name == 'light' else 'Dark')
    except Exception:
        pass


# ============================================================
#  Live theme switching (ThemeManager)
# ============================================================
# CTk widgets capture colors at construction, so a full live repaint needs
# widgets to be rebuilt or to re-read COLORS on notify. This registry provides
# the subscribe/notify hook; ttk-based widgets (Treeviews/scrollbars) repaint
# live via apply_ttk_theme(). Already-built ctk widgets that don't subscribe
# still need a rebuild — kept honest in the UI messaging.
_subscribers: list = []


def subscribe(callback):
    """Register a no-arg callback invoked after each apply_theme_live().
    Returns an unsubscribe function. The callback should re-read COLORS and
    restyle whatever it owns."""
    if callback not in _subscribers:
        _subscribers.append(callback)

    def _unsub():
        if callback in _subscribers:
            _subscribers.remove(callback)
    return _unsub


def apply_theme_live(name: str, root=None):
    """Switch palette and propagate to the running UI without a restart:
    mutate COLORS, restyle ttk (live for Treeviews) and notify subscribers.
    Returns the number of subscribers notified."""
    apply_theme(name)
    if root is not None:
        try:
            apply_ttk_theme(root)
        except Exception:
            pass
    notified = 0
    for cb in list(_subscribers):
        try:
            cb()
            notified += 1
        except Exception:
            pass
    return notified


# ============================================================
#  Spacing / radius / motion
# ============================================================
SPACING = {'xs': 4, 'sm': 8, 'md': 12, 'lg': 16, 'xl': 24, '2xl': 32, '3xl': 48}
RADIUS  = {'none': 0, 'xs': 4, 'sm': 8, 'md': 12, 'lg': 16, 'xl': 24, 'full': 999}

# ============================================================
#  Typography (Segoe UI Variable falls back to Segoe UI)
# ============================================================
FONT_FAMILY = 'Segoe UI'
FONT_MONO   = 'Cascadia Mono'

TYPE = {
    # name        family       size weight
    'display':   (FONT_FAMILY, 28,  'normal'),
    'headline':  (FONT_FAMILY, 22,  'normal'),
    'title':     (FONT_FAMILY, 18,  'bold'),
    'subtitle':  (FONT_FAMILY, 14,  'bold'),
    'body':      (FONT_FAMILY, 12,  'normal'),
    'body_bold': (FONT_FAMILY, 12,  'bold'),
    'label':     (FONT_FAMILY, 11,  'normal'),
    'caption':   (FONT_FAMILY, 10,  'normal'),
    'mono':      (FONT_MONO,   11,  'normal'),
    'mono_sm':   (FONT_MONO,   10,  'normal'),
}

# ============================================================
#  ttk styling (Treeview, Scrollbar, Notebook)
# ============================================================
def apply_ttk_theme(root):
    style = ttk.Style(root)
    try:
        style.theme_use('clam')
    except Exception:
        pass

    # Treeview (results tables)
    style.configure('GRK.Treeview',
                    background=COLORS['surface_c_low'],
                    fieldbackground=COLORS['surface_c_low'],
                    foreground=COLORS['on_surface'],
                    rowheight=28,
                    borderwidth=0,
                    font=TYPE['body'])
    style.configure('GRK.Treeview.Heading',
                    background=COLORS['surface_c_high'],
                    foreground=COLORS['on_surface'],
                    borderwidth=0,
                    relief='flat',
                    font=TYPE['subtitle'],
                    padding=8)
    style.map('GRK.Treeview',
              background=[('selected', COLORS['primary_container'])],
              foreground=[('selected', COLORS['on_primary_container'])])
    style.map('GRK.Treeview.Heading',
              background=[('active', COLORS['surface_c_highest'])])
    style.layout('GRK.Treeview', [('GRK.Treeview.treearea', {'sticky': 'nswe'})])

    # Vertical scrollbar
    style.configure('GRK.Vertical.TScrollbar',
                    background=COLORS['surface_c_high'],
                    troughcolor=COLORS['surface_c_low'],
                    bordercolor=COLORS['surface_c_low'],
                    arrowcolor=COLORS['on_surface_var'],
                    relief='flat')
    style.map('GRK.Vertical.TScrollbar',
              background=[('active', COLORS['surface_c_highest'])])

    return style
