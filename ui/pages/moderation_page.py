"""Page Modération & journaux : journal d'activité, avertissements, sanctions et historique des tickets."""
from __future__ import annotations

import csv
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QPlainTextEdit,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import vps as vps_core
from core.plan import SANCTION_LABELS, TICKET_TYPE_EMOJI, TICKET_TYPE_LABELS
from core.utils import human_datetime, truncate
from ui.components import (
    AppDialog, EmptyState, PageHeader, Pill, SearchBar, btn, clear_layout, confirm, confirm_option, label, row,
    section_label, small,
)
from ui.theme import COLORS, font

# ---------------------------------------------------------------------------
# Référentiels d'affichage
# ---------------------------------------------------------------------------
CATEGORY_LABELS: dict[str, str] = {
    "serveur": "Serveur", "ia": "IA", "discord": "Discord", "bot": "Bot",
    "sauvegarde": "Sauvegarde", "system": "Système", "securite": "Sécurité",
}
CATEGORY_KINDS: dict[str, str] = {
    "serveur": "accent", "ia": "purple", "discord": "cyan", "bot": "ok",
    "sauvegarde": "warn", "system": "muted", "securite": "err",
}
CATEGORY_ICONS: dict[str, str] = {
    "serveur": "server", "ia": "sparkles", "discord": "message", "bot": "bot",
    "sauvegarde": "archive", "system": "cpu", "securite": "shield",
}
JOURNAL_CATEGORIES: list[str | None] = [None, "serveur", "ia", "discord", "bot", "sauvegarde", "system", "securite"]

STATUS_META: dict[str, tuple[str, str, str]] = {
    # statut -> (libellé, variante de pastille, icône)
    "success": ("Succès", "ok", "check"),
    "info": ("Information", "accent", "info"),
    "warning": ("Avertissement", "warn", "warning"),
    "error": ("Erreur", "err", "x"),
}
SANCTION_SHORT: dict[str, tuple[str, str]] = {
    "warn": ("Avertissement", "warn"), "mute": ("Exclusion temporaire", "accent"),
    "kick": ("Expulsion", "warn"), "ban": ("Bannissement", "err"),
}


def _fmt_duration(minutes: Any) -> str:
    try:
        m = int(minutes or 0)
    except (TypeError, ValueError):
        m = 0
    if m <= 0:
        return "—"
    if m < 60:
        return f"{m} min"
    if m < 1440:
        h, r = divmod(m, 60)
        return f"{h} h" if r == 0 else f"{h} h {r:02d}"
    d, r = divmod(m, 1440)
    h = r // 60
    return f"{d} j" if h == 0 else f"{d} j {h} h"


def _status_pill(status: str | None) -> Pill:
    text, kind, ic = STATUS_META.get((status or "").lower(), ((status or "—").capitalize(), "muted", "info"))
    return Pill(text, kind, ic)


def _item(text: Any, *, color: str | None = None, bold: bool = False, mono: bool = False,
          tooltip: str | None = None) -> QTableWidgetItem:
    shown = "—" if text is None or str(text).strip() == "" else str(text)
    it = QTableWidgetItem(shown)
    if color:
        it.setForeground(QColor(color))
    it.setFont(font(12 if mono else 12.5, 700 if bold else 500, mono=mono))
    if tooltip or shown != str(text or ""):
        it.setToolTip(tooltip if tooltip is not None else str(text))
    return it


def _pill_cell(pill: Pill) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(8, 0, 8, 0)
    lay.setSpacing(0)
    lay.addWidget(pill)
    lay.addStretch(1)
    return w


def _button_cell(*buttons: QWidget) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(8, 0, 8, 0)
    lay.setSpacing(6)
    lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    for b in buttons:
        lay.addWidget(b)
    return w


class _TableCard(QWidget):
    """Carte contenant un tableau (ou un état vide) superposés."""

    def __init__(self, columns: list[str], *, stretch_col: int | None = None, row_height: int = 40):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack)
        self._stretch_col = stretch_col

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(6, 6, 6, 6)
        cl.setSpacing(0)
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(False)
        self.table.setWordWrap(False)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        vh = self.table.verticalHeader()
        vh.setVisible(False)
        vh.setDefaultSectionSize(row_height)
        hh = self.table.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setFixedHeight(38)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        hh.setStretchLastSection(False)
        for i in range(len(columns)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        if stretch_col is not None:
            hh.setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(140)
        cl.addWidget(self.table)
        self.stack.addWidget(card)

        self.empty_card = QFrame()
        self.empty_card.setObjectName("card")
        self.empty_lay = QVBoxLayout(self.empty_card)
        self.empty_lay.setContentsMargins(0, 0, 0, 0)
        self.empty_lay.setSpacing(0)
        self.stack.addWidget(self.empty_card)

    def show_empty(self, icon_name: str, title: str, text: str, color: str = COLORS["accent"]) -> None:
        clear_layout(self.empty_lay)
        self.empty_lay.addWidget(EmptyState(icon_name, title, text, color=color), 1)
        self.stack.setCurrentIndex(1)

    def show_table(self) -> None:
        self.stack.setCurrentIndex(0)

    def reset(self) -> None:
        self.table.setRowCount(0)

    def fit_columns(self) -> None:
        """Ajuste la largeur des colonnes (les widgets intégrés ignorent ResizeToContents)."""
        t = self.table
        hh = t.horizontalHeader()
        hfm = QFontMetrics(hh.font())
        for c in range(t.columnCount()):
            if c == self._stretch_col:
                continue
            head_item = t.horizontalHeaderItem(c)
            width = hfm.horizontalAdvance(head_item.text() if head_item else "") + 30
            for r in range(t.rowCount()):
                cw = t.cellWidget(r, c)
                if cw is not None:
                    hint = max(cw.sizeHint().width(), cw.minimumSizeHint().width())
                    width = max(width, min(hint + 28, 340))
                else:
                    it = t.item(r, c)
                    if it is not None:
                        fm = QFontMetrics(it.font())
                        text_w = max(fm.horizontalAdvance(it.text()), it.sizeHint().width())
                        width = max(width, min(text_w + 34, 340))
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            t.setColumnWidth(c, int(width))


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------
class ModerationPage(QWidget):
    TABS = ("journal", "warnings", "sanctions", "tickets")

    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self._refreshing = False
        self._journal_cat: str | None = None
        self._journal_search: str = ""
        self._ticket_filter: str | None = None
        self._journal_rows: list[dict[str, Any]] = []
        self._warn_rows: list[dict[str, Any]] = []
        self._sanction_rows: list[dict[str, Any]] = []
        self._ticket_rows: list[dict[str, Any]] = []
        self._log = logging.getLogger("nxdisbuild")

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(14)

        root.addWidget(PageHeader(
            "Modération & journaux",
            "Journal d'activité, avertissements, sanctions et historique des tickets.",
            [
                btn("Synchroniser le VPS", "server",
                    tooltip="Lire les tickets, avertissements et sanctions enregistrés par les bots hébergés sur le VPS",
                    on_click=self._sync_vps),
                btn("Actualiser", "refresh", on_click=self._refresh_all),
            ],
        ))

        # Barre d'onglets segmentée
        bar = QFrame()
        bar.setObjectName("inset")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(5, 5, 5, 5)
        bl.setSpacing(4)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self._tab_buttons: list[Any] = []
        for i, (text, ic) in enumerate((
            ("Journal d'activité", "list"),
            ("Avertissements", "warning"),
            ("Sanctions", "gavel"),
            ("Tickets", "ticket"),
        )):
            b = btn(text, ic, "seg", checkable=True, on_click=lambda checked=False, idx=i: self._switch_tab(idx))
            self._tab_group.addButton(b, i)
            self._tab_buttons.append(b)
            bl.addWidget(b)
        bl.addStretch(1)
        self._tab_hint = small("", wrap=False)
        bl.addWidget(self._tab_hint)
        self._tab_buttons[0].setChecked(True)
        root.addWidget(bar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_journal_tab())
        self.stack.addWidget(self._build_warnings_tab())
        self.stack.addWidget(self._build_sanctions_tab())
        self.stack.addWidget(self._build_tickets_tab())
        root.addWidget(self.stack, 1)

        self._refresh_all()

    # ------------------------------------------------------------ construction
    def _build_journal_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        # Filtres par catégorie
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self._cat_group = QButtonGroup(self)
        self._cat_group.setExclusive(True)
        self._cat_chips: dict[str | None, Any] = {}
        for i, ck in enumerate(JOURNAL_CATEGORIES):
            text = "Tous" if ck is None else CATEGORY_LABELS.get(ck, ck)
            b = btn(text, None, "chip", checkable=True, on_click=lambda checked=False, cat=ck: self._set_journal_cat(cat))
            self._cat_group.addButton(b, i)
            self._cat_chips[ck] = b
            chips.addWidget(b)
        chips.addStretch(1)
        self._cat_chips[None].setChecked(True)
        lay.addLayout(chips)

        # Recherche + actions
        line = QHBoxLayout()
        line.setSpacing(8)
        self.journal_search = SearchBar("Rechercher une action, une cible, un détail…")
        self.journal_search.setMaximumWidth(380)
        self.journal_search.textChanged.connect(self._on_journal_search)
        line.addWidget(self.journal_search, 1)
        line.addStretch(1)
        line.addWidget(btn("Exporter", "download", size="sm", tooltip="Exporter le journal filtré (JSON ou CSV)", on_click=self._export_journal))
        line.addWidget(btn("Effacer le journal", "trash", "danger", size="sm", tooltip="Supprimer les entrées du journal", on_click=self._clear_journal))
        lay.addLayout(line)

        # Pastilles de synthèse
        self._j_pill_total = Pill("0 entrée", "accent", "list")
        self._j_pill_ok = Pill("0 succès", "ok", "check")
        self._j_pill_warn = Pill("0 avertissements", "warn", "warning")
        self._j_pill_err = Pill("0 erreurs", "err", "x")
        lay.addWidget(row(
            self._j_pill_total, self._j_pill_ok, self._j_pill_warn, self._j_pill_err, None,
            small("Double-cliquez sur une ligne pour afficher les détails.", wrap=False),
            spacing=8,
        ))

        self.journal_card = _TableCard(["Date", "Catégorie", "Action", "Cible", "Statut"], stretch_col=2)
        self.journal_card.table.cellDoubleClicked.connect(self._on_journal_double_click)
        lay.addWidget(self.journal_card, 1)
        return tab

    def _build_warnings_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self._w_pill_active = Pill("0 actif", "warn", "warning")
        self._w_pill_revoked = Pill("0 révoqué", "muted", "check")
        lay.addWidget(row(self._w_pill_active, self._w_pill_revoked, None, spacing=8))
        self.warn_card = _TableCard(
            ["Date", "Membre", "Modérateur", "Raison", "Source", "Origine", "Statut", "Action"], stretch_col=3,
        )
        lay.addWidget(self.warn_card, 1)
        return tab

    def _build_sanctions_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self._s_pill_total = Pill("0 sanction", "accent", "gavel")
        self._s_pill_warn = Pill("0 avertissement", "warn", "warning")
        self._s_pill_mute = Pill("0 exclusion", "accent", "clock")
        self._s_pill_kick = Pill("0 expulsion", "warn", "logout")
        self._s_pill_ban = Pill("0 bannissement", "err", "lock")
        lay.addWidget(row(
            self._s_pill_total, self._s_pill_warn, self._s_pill_mute, self._s_pill_kick, self._s_pill_ban,
            None, spacing=8,
        ))
        self.sanction_card = _TableCard(
            ["Date", "Membre", "Type", "Durée", "Raison", "Modérateur", "Source", "Origine", "Statut"], stretch_col=4,
        )
        lay.addWidget(self.sanction_card, 1)
        return tab

    def _build_tickets_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        line = QHBoxLayout()
        line.setSpacing(8)
        self._tk_group = QButtonGroup(self)
        self._tk_group.setExclusive(True)
        self._tk_chips: dict[str | None, Any] = {}
        for i, (value, text) in enumerate(((None, "Tous"), ("open", "Ouverts"), ("closed", "Fermés"))):
            b = btn(text, None, "chip", checkable=True, on_click=lambda checked=False, v=value: self._set_ticket_filter(v))
            self._tk_group.addButton(b, i)
            self._tk_chips[value] = b
            line.addWidget(b)
        self._tk_chips[None].setChecked(True)
        line.addStretch(1)
        self._tk_pill_open = Pill("0 ouvert", "ok", "ticket")
        self._tk_pill_closed = Pill("0 fermé", "muted", "check")
        line.addWidget(self._tk_pill_open)
        line.addWidget(self._tk_pill_closed)
        lay.addLayout(line)
        self.ticket_card = _TableCard(
            ["Date", "Type", "Sujet", "Ouvreur", "Statut", "Salon", "Réclamé par", "Origine"], stretch_col=2,
        )
        lay.addWidget(self.ticket_card, 1)
        return tab

    # -------------------------------------------------------------- navigation
    def _switch_tab(self, idx: int) -> None:
        idx = max(0, min(idx, len(self.TABS) - 1))
        self.stack.setCurrentIndex(idx)
        for i, b in enumerate(self._tab_buttons):
            b.setChecked(i == idx)
        hints = {
            "journal": "Actions récentes de l'application",
            "warnings": "Avertissements enregistrés par les bots ou manuellement",
            "sanctions": "Expulsions, exclusions temporaires et bannissements",
            "tickets": "Tickets ouverts via les panneaux publiés",
        }
        self._tab_hint.setText(hints.get(self.TABS[idx], ""))
        self._refresh_tab(self.TABS[idx])

    def on_show(self, **kwargs: Any) -> None:
        tab = kwargs.get("tab")
        if isinstance(tab, int):
            self._switch_tab(tab)
        elif isinstance(tab, str) and tab in self.TABS:
            self._switch_tab(self.TABS.index(tab))
        else:
            self._refresh_tab(self.TABS[max(0, self.stack.currentIndex())])
        try:
            self.main.sync_vps_activity()  # synchronisation automatique (limitée à une toutes les 15 s)
        except Exception:
            pass

    def _sync_vps(self) -> None:
        """Bouton « Synchroniser le VPS » : lit l'activité des bots hébergés sur le VPS."""
        self.main.sync_vps_activity(manual=True)

    def _origin_bots(self) -> dict[int, Any]:
        """Cache bot_id → bot pour afficher l'origine sans une requête SQL par cellule."""
        try:
            return {int(b["id"]): b for b in self.ctx.db.list_bots()}
        except Exception:
            return {}

    def _origin_item(self, row: dict[str, Any], bots: dict[int, Any]) -> QTableWidgetItem:
        is_vps = bool(row.get("source_bot_id"))
        return _item(vps_core.activity_origin_label(self.ctx, row, bots),
                     color=COLORS["accent"] if is_vps else COLORS["text3"])

    def on_topic(self, topic: str) -> None:
        if topic == "operations":
            self._refresh_journal()
        elif topic == "warnings":
            self._refresh_warnings()
        elif topic == "sanctions":
            self._refresh_sanctions()
        elif topic == "tickets":
            self._refresh_tickets()
        elif topic in ("servers", "active_server"):
            self._refresh_all()

    def on_close(self) -> None:
        pass

    # ------------------------------------------------------------ rafraîchir
    def _refresh_tab(self, name: str) -> None:
        if name == "journal":
            self._refresh_journal()
        elif name == "warnings":
            self._refresh_warnings()
        elif name == "sanctions":
            self._refresh_sanctions()
        elif name == "tickets":
            self._refresh_tickets()

    def _refresh_all(self) -> None:
        for name in self.TABS:
            self._refresh_tab(name)
        idx = max(0, self.stack.currentIndex())
        self._tab_hint.setText({
            "journal": "Actions récentes de l'application",
            "warnings": "Avertissements enregistrés par les bots ou manuellement",
            "sanctions": "Expulsions, exclusions temporaires et bannissements",
            "tickets": "Tickets ouverts via les panneaux publiés",
        }.get(self.TABS[idx], ""))

    # --------------------------------------------------------------- journal
    def _set_journal_cat(self, cat: str | None) -> None:
        if self._journal_cat == cat:
            return
        self._journal_cat = cat
        self._refresh_journal()

    def _on_journal_search(self, text: str) -> None:
        self._journal_search = (text or "").strip()
        self._refresh_journal()

    def _refresh_journal(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            cats = [self._journal_cat] if self._journal_cat else None
            rows = self.ctx.db.list_operations(limit=400, categories=cats, search=self._journal_search or None)
            self._journal_rows = list(rows or [])
            self._fill_journal()
        except Exception as exc:  # base indisponible ou corrompue
            self._log.warning("Journal d'activité indisponible : %s", exc)
            self._journal_rows = []
            self.journal_card.show_empty("terminal", "Journal indisponible", f"Lecture impossible : {exc}", COLORS["red"])
        finally:
            self._refreshing = False

    def _fill_journal(self) -> None:
        rows = self._journal_rows
        by_status = {"success": 0, "warning": 0, "error": 0, "info": 0}
        for op in rows:
            st = (op.get("status") or "").lower()
            by_status[st] = by_status.get(st, 0) + 1
        n = len(rows)
        self._j_pill_total.set(f"{n} entrée{'s' if n > 1 else ''}", "accent", "list")
        self._j_pill_ok.set(f"{by_status['success']} succès", "ok", "check")
        self._j_pill_warn.set(f"{by_status['warning']} avertissement{'s' if by_status['warning'] > 1 else ''}", "warn", "warning")
        self._j_pill_err.set(f"{by_status['error']} erreur{'s' if by_status['error'] > 1 else ''}", "err", "x")

        table = self.journal_card.table
        table.setRowCount(0)
        if not rows:
            if self._journal_cat is not None or self._journal_search:
                self.journal_card.show_empty(
                    "search", "Aucun résultat",
                    "Aucune opération ne correspond à ce filtre. Changez de catégorie ou modifiez la recherche.",
                )
            else:
                self.journal_card.show_empty(
                    "terminal", "Journal vide",
                    "Les actions réalisées dans NX-DisBuild (serveurs, IA, Discord, bots, sauvegardes, sécurité) "
                    "seront enregistrées ici automatiquement.",
                )
            return
        self.journal_card.show_table()
        table.setRowCount(len(rows))
        for r, op in enumerate(rows):
            cat = op.get("category") or "system"
            table.setItem(r, 0, _item(human_datetime(op.get("created_at")), tooltip=str(op.get("created_at") or "")))
            table.setCellWidget(r, 1, _pill_cell(Pill(
                CATEGORY_LABELS.get(cat, str(cat).capitalize()), CATEGORY_KINDS.get(cat, "muted"),
                CATEGORY_ICONS.get(cat, "info"),
            )))
            action = str(op.get("action") or "—")
            table.setItem(r, 2, _item(action, bold=True, tooltip=action))
            target = str(op.get("target") or "")
            table.setItem(r, 3, _item(truncate(target, 46), tooltip=target or None, color=COLORS["text2"]))
            table.setCellWidget(r, 4, _pill_cell(_status_pill(op.get("status"))))
        self.journal_card.fit_columns()

    def _on_journal_double_click(self, row_idx: int, _col: int) -> None:
        if 0 <= row_idx < len(self._journal_rows):
            self._show_op_details(self._journal_rows[row_idx])

    @staticmethod
    def _format_details(raw: Any) -> str:
        if not raw:
            return "{}"
        try:
            data = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            return str(raw)
        if isinstance(data, dict) and not data:
            return "{}"
        try:
            return json.dumps(data, ensure_ascii=False, indent=2, default=str)
        except (TypeError, ValueError):
            return str(data)

    def _show_op_details(self, op: dict[str, Any]) -> None:
        dlg = AppDialog(self, "Détail de l'opération", icon_name="terminal", width=600)
        cat = op.get("category") or "system"
        st_text, st_kind, st_icon = STATUS_META.get((op.get("status") or "").lower(),
                                                   (str(op.get("status") or "—").capitalize(), "muted", "info"))

        def kv(key: str, value: str) -> QWidget:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(10)
            lk = label(key, size=12, weight=600, color=COLORS["text3"], wrap=False)
            lk.setFixedWidth(84)
            lv = label(value, size=13, weight=500, wrap=True, selectable=True)
            h.addWidget(lk, 0, Qt.AlignmentFlag.AlignTop)
            h.addWidget(lv, 1)
            return w

        box = QFrame()
        box.setObjectName("inset")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(14, 12, 14, 12)
        bl.setSpacing(8)
        bl.addWidget(kv("Date", f"{human_datetime(op.get('created_at'))}  ·  {op.get('created_at') or '—'}"))
        bl.addWidget(kv("Catégorie", CATEGORY_LABELS.get(cat, str(cat).capitalize())))
        bl.addWidget(kv("Action", str(op.get("action") or "—")))
        bl.addWidget(kv("Cible", str(op.get("target") or "—")))
        st_row = QWidget()
        sh = QHBoxLayout(st_row)
        sh.setContentsMargins(0, 0, 0, 0)
        sh.setSpacing(10)
        lk = label("Statut", size=12, weight=600, color=COLORS["text3"], wrap=False)
        lk.setFixedWidth(84)
        sh.addWidget(lk, 0, Qt.AlignmentFlag.AlignVCenter)
        sh.addWidget(Pill(st_text, st_kind, st_icon), 0, Qt.AlignmentFlag.AlignVCenter)
        sh.addStretch(1)
        bl.addWidget(st_row)
        dlg.add(box)

        dlg.add(section_label("Détails (JSON)"))
        details_text = self._format_details(op.get("details_json"))
        edit = QPlainTextEdit(details_text)
        edit.setReadOnly(True)
        edit.setFont(font(12, 500, mono=True))
        edit.setFixedHeight(180)
        edit.setStyleSheet(
            "QPlainTextEdit { background: #0D1116; border: 1px solid #191E27; border-radius: 9px; "
            "padding: 8px; color: #C9D0DC; }"
        )
        dlg.add(edit)

        def copy_json() -> None:
            QApplication.clipboard().setText(details_text)
            self.main.toast("Détails copiés dans le presse-papiers.", "info")

        dlg.add_footer("Copier le JSON", "ghost", icon_name="copy", close_after=False, on_click=copy_json)
        dlg.add_footer("Fermer", "primary", default=True)
        dlg.finish()
        dlg.exec()

    def _export_journal(self) -> None:
        rows = list(self._journal_rows)
        if not rows:
            self.main.toast("Aucune entrée à exporter.", "warning")
            return
        default_name = f"journal_nx-disbuild_{datetime.now():%Y%m%d_%H%M}.json"
        path, selected = QFileDialog.getSaveFileName(
            self, "Exporter le journal d'activité", default_name,
            "Journal au format JSON (*.json);;Journal au format CSV (*.csv)",
        )
        if not path:
            return
        p = Path(path)
        suffix = p.suffix.lower()
        as_csv = suffix == ".csv" or (suffix != ".json" and "csv" in (selected or "").lower())
        if not suffix:
            p = p.with_suffix(".csv" if as_csv else ".json")
        try:
            if as_csv:
                with p.open("w", encoding="utf-8-sig", newline="") as fh:
                    writer = csv.writer(fh, delimiter=";")
                    writer.writerow(["Date", "Catégorie", "Action", "Cible", "Statut", "Détails"])
                    for op in rows:
                        writer.writerow([
                            op.get("created_at") or "", CATEGORY_LABELS.get(op.get("category") or "", op.get("category") or ""),
                            op.get("action") or "", op.get("target") or "", op.get("status") or "",
                            self._format_details(op.get("details_json")),
                        ])
            else:
                payload = {
                    "app": "NX-DisBuild",
                    "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "filters": {"category": self._journal_cat, "search": self._journal_search},
                    "count": len(rows),
                    "entries": [
                        {
                            "created_at": op.get("created_at"), "category": op.get("category"), "action": op.get("action"),
                            "target": op.get("target"), "status": op.get("status"),
                            "details": json.loads(op.get("details_json") or "{}") if self._is_json_obj(op.get("details_json")) else op.get("details_json"),
                        }
                        for op in rows
                    ],
                }
                p.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        except (OSError, ValueError) as exc:
            self.main.toast(f"Export impossible : {exc}", "error")
            return
        self.ctx.log("system", "Journal d'activité exporté", p.name, "success", {"entrees": len(rows), "format": "csv" if as_csv else "json"})
        self.main.toast(f"Journal exporté : {p.name}", "success")

    @staticmethod
    def _is_json_obj(raw: Any) -> bool:
        try:
            return isinstance(json.loads(raw or "{}"), dict)
        except (TypeError, ValueError):
            return False

    def _clear_journal(self) -> None:
        ok, keep = confirm_option(
            self, "Effacer le journal d'activité",
            "Toutes les entrées du journal seront supprimées. Cette action est irréversible.",
            confirm_label="Effacer", danger=True,
            details="Le journal alimente la page Modération & journaux ainsi que l'historique des actions. "
                    "Les sauvegardes, serveurs et autres données ne sont pas affectés.",
            checkbox_text="Conserver les 50 entrées les plus récentes", checkbox_checked=True,
        )
        if not ok:
            return
        try:
            self.ctx.db.clear_operations(keep_last=50 if keep else 0)
            self.ctx.log("securite", "Journal d'activité effacé",
                         "50 dernières entrées conservées" if keep else "toutes les entrées supprimées",
                         "success", {"conserve": 50 if keep else 0})
        except Exception as exc:
            self.main.toast(f"Effacement impossible : {exc}", "error")
            return
        self.main.toast("Journal d'activité effacé.", "success")
        self._refresh_journal()

    # ----------------------------------------------------------- avertissements
    def _refresh_warnings(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            rows = self.ctx.db.list_warnings(400)
            self._warn_rows = list(rows or [])
            self._fill_warnings()
        except Exception as exc:
            self._log.warning("Avertissements indisponibles : %s", exc)
            self._warn_rows = []
            self.warn_card.show_empty("warning", "Avertissements indisponibles", f"Lecture impossible : {exc}", COLORS["red"])
        finally:
            self._refreshing = False

    def _fill_warnings(self) -> None:
        rows = self._warn_rows
        active = [w for w in rows if w.get("active")]
        revoked = len(rows) - len(active)
        self._w_pill_active.set(f"{len(active)} actif{'s' if len(active) > 1 else ''}", "warn" if active else "muted", "warning")
        self._w_pill_revoked.set(f"{revoked} révoqué{'s' if revoked > 1 else ''}", "muted", "check")

        table = self.warn_card.table
        table.setRowCount(0)
        if not rows:
            self.warn_card.show_empty(
                "inbox", "Aucun avertissement",
                "Les avertissements appliqués par un bot Discord ou enregistrés manuellement apparaîtront ici.",
            )
            return
        self.warn_card.show_table()
        table.setRowCount(len(rows))
        bots = self._origin_bots()
        for r, w in enumerate(rows):
            is_active = bool(w.get("active"))
            member = str(w.get("member_name") or w.get("member_id") or "—")
            reason = str(w.get("reason") or "")
            table.setItem(r, 0, _item(human_datetime(w.get("created_at")), tooltip=str(w.get("created_at") or "")))
            table.setItem(r, 1, _item(member, bold=True))
            table.setItem(r, 2, _item(str(w.get("moderator") or "—"), color=COLORS["text2"]))
            table.setItem(r, 3, _item(truncate(reason, 70), tooltip=reason or None, color=COLORS["text2"]))
            table.setItem(r, 4, _item(str(w.get("source") or "manuel").capitalize(), color=COLORS["text3"]))
            table.setItem(r, 5, self._origin_item(w, bots))
            table.setCellWidget(r, 6, _pill_cell(Pill("Actif", "warn", "warning") if is_active else Pill("Révoqué", "muted", "check")))
            if is_active:
                btn_revoke = btn("Révoquer", "undo", "danger", size="xs")
                btn_revoke.clicked.connect(
                    lambda checked=False, wid=int(w["id"]), m=member, rs=reason: self._revoke_warning(wid, m, rs)
                )
                table.setCellWidget(r, 7, _button_cell(btn_revoke))
            else:
                table.setItem(r, 7, _item("—", color=COLORS["text4"]))
        self.warn_card.fit_columns()

    def _revoke_warning(self, warning_id: int, member: str, reason: str) -> None:
        if not confirm(
            self, "Révoquer l'avertissement",
            f"Révoquer l'avertissement de « {member or 'ce membre'} » ?",
            confirm_label="Révoquer", danger=True, icon_name="undo",
            details=reason or None,
        ):
            return
        try:
            self.ctx.db.revoke_warning(warning_id)
            self.ctx.log("serveur", "Avertissement révoqué", member, "success", {"warning_id": warning_id})
        except Exception as exc:
            self.main.toast(f"Révocation impossible : {exc}", "error")
            return
        self.main.toast("Avertissement révoqué.", "success")
        self._refresh_warnings()

    # ---------------------------------------------------------------- sanctions
    def _refresh_sanctions(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            rows = self.ctx.db.list_sanctions(400)
            self._sanction_rows = list(rows or [])
            self._fill_sanctions()
        except Exception as exc:
            self._log.warning("Sanctions indisponibles : %s", exc)
            self._sanction_rows = []
            self.sanction_card.show_empty("gavel", "Sanctions indisponibles", f"Lecture impossible : {exc}", COLORS["red"])
        finally:
            self._refreshing = False

    def _fill_sanctions(self) -> None:
        rows = self._sanction_rows
        counts: dict[str, int] = {"warn": 0, "mute": 0, "kick": 0, "ban": 0}
        for s in rows:
            k = (s.get("type") or "warn").lower()
            counts[k] = counts.get(k, 0) + 1
        n = len(rows)
        self._s_pill_total.set(f"{n} sanction{'s' if n > 1 else ''}", "accent", "gavel")
        self._s_pill_warn.set(f"{counts['warn']} avertissement{'s' if counts['warn'] > 1 else ''}", "warn", "warning")
        self._s_pill_mute.set(f"{counts['mute']} exclusion{'s' if counts['mute'] > 1 else ''}", "accent", "clock")
        self._s_pill_kick.set(f"{counts['kick']} expulsion{'s' if counts['kick'] > 1 else ''}", "warn", "logout")
        self._s_pill_ban.set(f"{counts['ban']} bannissement{'s' if counts['ban'] > 1 else ''}", "err", "lock")

        table = self.sanction_card.table
        table.setRowCount(0)
        if not rows:
            self.sanction_card.show_empty(
                "gavel", "Aucune sanction",
                "Les exclusions temporaires, expulsions et bannissements enregistrés par les bots ou manuellement "
                "apparaîtront ici.",
            )
            return
        self.sanction_card.show_table()
        table.setRowCount(len(rows))
        bots = self._origin_bots()
        for r, s in enumerate(rows):
            stype = (s.get("type") or "warn").lower()
            short_label, kind = SANCTION_SHORT.get(stype, (stype.capitalize(), "muted"))
            full_label = SANCTION_LABELS.get(stype, short_label)
            status = str(s.get("status") or "Appliquée")
            status_kind = "ok" if status.lower() in ("appliquée", "appliquee", "active") else "muted"
            member = str(s.get("member_name") or s.get("member_id") or "—")
            reason = str(s.get("reason") or "")
            table.setItem(r, 0, _item(human_datetime(s.get("created_at")), tooltip=str(s.get("created_at") or "")))
            table.setItem(r, 1, _item(member, bold=True))
            table.setCellWidget(r, 2, _pill_cell(Pill(short_label, kind, "gavel")))
            table.setItem(r, 3, _item(_fmt_duration(s.get("duration_minutes")), color=COLORS["text2"]))
            table.setItem(r, 4, _item(truncate(reason, 70), tooltip=(f"{full_label} — {reason}" if reason else full_label), color=COLORS["text2"]))
            table.setItem(r, 5, _item(str(s.get("moderator") or "—"), color=COLORS["text2"]))
            table.setItem(r, 6, _item(str(s.get("source") or "manuel").capitalize(), color=COLORS["text3"]))
            table.setItem(r, 7, self._origin_item(s, bots))
            table.setCellWidget(r, 8, _pill_cell(Pill(status, status_kind, "check" if status_kind == "ok" else "clock")))
        self.sanction_card.fit_columns()

    # ------------------------------------------------------------------ tickets
    def _set_ticket_filter(self, value: str | None) -> None:
        if self._ticket_filter == value:
            return
        self._ticket_filter = value
        self._refresh_tickets()

    def _refresh_tickets(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            rows = self.ctx.db.list_tickets(limit=400)
            self._ticket_rows = list(rows or [])
            self._fill_tickets()
        except Exception as exc:
            self._log.warning("Tickets indisponibles : %s", exc)
            self._ticket_rows = []
            self.ticket_card.show_empty("ticket", "Tickets indisponibles", f"Lecture impossible : {exc}", COLORS["red"])
        finally:
            self._refreshing = False

    def _fill_tickets(self) -> None:
        all_rows = self._ticket_rows
        n_open = sum(1 for t in all_rows if (t.get("status") or "open") == "open")
        n_closed = len(all_rows) - n_open
        self._tk_pill_open.set(f"{n_open} ouvert{'s' if n_open > 1 else ''}", "ok" if n_open else "muted", "ticket")
        self._tk_pill_closed.set(f"{n_closed} fermé{'s' if n_closed > 1 else ''}", "muted", "check")
        if self._ticket_filter == "open":
            rows = [t for t in all_rows if (t.get("status") or "open") == "open"]
        elif self._ticket_filter == "closed":
            rows = [t for t in all_rows if (t.get("status") or "open") != "open"]
        else:
            rows = all_rows

        table = self.ticket_card.table
        table.setRowCount(0)
        if not rows:
            if self._ticket_filter is not None and all_rows:
                self.ticket_card.show_empty(
                    "search", "Aucun ticket dans ce filtre",
                    "Aucun ticket ne correspond au statut sélectionné. Choisissez « Tous » pour voir l'historique complet.",
                )
            else:
                self.ticket_card.show_empty(
                    "ticket", "Aucun ticket",
                    "Les tickets ouverts via les panneaux publiés par un bot apparaissent ici. "
                    "Publiez un panneau depuis la page Tickets pour commencer.",
                )
            return
        self.ticket_card.show_table()
        table.setRowCount(len(rows))
        bots = self._origin_bots()
        for r, t in enumerate(rows):
            ttype = str(t.get("type") or "support").lower()
            type_text = f"{TICKET_TYPE_EMOJI.get(ttype, '🎫')} {TICKET_TYPE_LABELS.get(ttype, ttype.capitalize())}"
            subject = str(t.get("subject") or "—")
            opener = str(t.get("opener_name") or t.get("opener_id") or "—")
            is_open = (t.get("status") or "open") == "open"
            channel_id = str(t.get("channel_id") or "")
            table.setItem(r, 0, _item(human_datetime(t.get("created_at")), tooltip=str(t.get("created_at") or "")))
            table.setItem(r, 1, _item(type_text, bold=True))
            table.setItem(r, 2, _item(truncate(subject, 60), tooltip=subject))
            table.setItem(r, 3, _item(opener, color=COLORS["text2"]))
            table.setCellWidget(r, 4, _pill_cell(Pill("Ouvert", "ok", "ticket") if is_open else Pill("Fermé", "muted", "check")))
            table.setItem(r, 5, _item(f"#{channel_id}" if channel_id else "—", mono=True, color=COLORS["text3"], tooltip=channel_id or None))
            table.setItem(r, 6, _item(str(t.get("claimed_by") or "—"), color=COLORS["text2"]))
            table.setItem(r, 7, self._origin_item(t, bots))
        self.ticket_card.fit_columns()
