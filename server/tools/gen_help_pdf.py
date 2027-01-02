#!/usr/bin/env python3
"""tools/gen_help_pdf.py — Render the in-game help to two PDF manuals.

Writes two documents:
  TADA_Player_Manual.pdf     every command a regular player can use and
                             every concept topic, as 'help' shows them to
                             a player, plus the line editor's '.h' help
  TADA_Staff_Manual.pdf      the Administrative commands (server control,
                             editplayer, editmonsters, ...), the staff-only
                             parts of shared commands (e.g. 'news #post'),
                             the line editor's admin-only commands, and
                             guides to the scenery and dialogue editors

Which manual something lands in comes from its Help object, so a new
command sorts itself: HelpCategory.ADMINISTRATIVE goes in the staff
manual, anything else in the player manual. For a command both can use,
put the staff-only switches in a HelpSection (or admin_notes), never in
usage/description -- those go in the player manual.

Walks the live command registry (CommandProcessor.discover()) and the
standalone concept topics (commands/help._TOPICS), formats each one with
commands.help.format_help() -- the same formatter the live 'help' command
uses -- and lays the result out as a PDF via reportlab.

format_help()'s output is meant for a real client's send pipeline, which
still has two escaping passes left to run on it (network_context.py's
ctx.send() -> tada_utilities.substitute_tokens(), then
formatting.ansi_encode()/petscii_encode() -> formatting.highlight_brackets()):
  - |color|...|reset| tokens get resolved to real color codes/removed
  - [[literal]] double-bracket escapes (written by format_help()'s
    _auto_escape(), see Help's class docstring) collapse to a literal
    [literal] via highlight_brackets()
  - %% double-percent escapes (see the "tokens" concept topic) collapse
    to a literal % via substitute_tokens()
This script has no live client/player to run the real pipeline against,
so it reproduces the same three collapses directly (strip |tokens|, run
highlight_brackets() with a PlainCodec, collapse %% -> %) -- skipping
any of them would leave the PDF showing raw [[...]] / %% escapes instead
of the literal text a player actually sees.

Usage:
    .venv/bin/python3 tools/gen_help_pdf.py [--player-output player.pdf] [--staff-output staff.pdf]

Both default to the server/ directory. The editor's help lives in
text_editor.py (each DotCommand's help_text, rendered through
_format_help_text() exactly as '.h <letter>' does), not in commands/help.py,
so collect_editor_entries() gathers it separately.

Re-run this whenever help text changes; there's no cached/derived state to
go stale otherwise.
"""
import argparse
import re
import sys
from dataclasses import replace
from types import SimpleNamespace
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).parent.parent))

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak

from commands.command_processor import CommandProcessor
from commands.help import HelpCategory, _TOPICS, _TOPIC_PRIMARY_NAME, format_help
from formatting import highlight_brackets, plain_encode, PlainCodec

_PLAIN_CODEC = PlainCodec()


def strip_tokens(line: str) -> str:
    """Resolve a format_help() line down to what a player actually sees:
    strip |color| tokens via plain_encode() -- the plain-text client's own
    pass, which also shows an escaped ||token|| as the literal |token| (a
    bare |token| regex here used to eat it down to '||') -- collapse
    [[literal]] to [literal] (and apply [highlight] as plain text,
    delimiters removed) via highlight_brackets(), and collapse %% to a
    literal % -- see this module's docstring."""
    line = plain_encode(line)
    line = highlight_brackets(line, _PLAIN_CODEC)
    line = line.replace("%%", "%")
    return line


def _commands():
    """Yield (name, aliases, help_obj) once per distinct live command."""
    cp = CommandProcessor()
    cp.discover()
    seen_ids = set()
    for name, cmd in sorted(cp.get_all_commands().items()):
        help_obj = getattr(cmd, "help", None)
        if help_obj is None or id(help_obj) in seen_ids:
            continue
        seen_ids.add(id(help_obj))
        yield name, [a for a in getattr(cmd, "aliases", []) if a and a != name], help_obj


def _topics():
    """Yield (name, aliases, help_obj) once per distinct concept topic."""
    seen_ids = set()
    for name, help_obj in sorted(_TOPICS.items()):
        if id(help_obj) in seen_ids:
            continue
        seen_ids.add(id(help_obj))
        primary = _TOPIC_PRIMARY_NAME.get(id(help_obj), name)
        yield primary, [n for n, h in _TOPICS.items() if h is help_obj and n != primary], help_obj


def _entry(kind, name, aliases, help_obj, category=None, is_privileged=False):
    """Render one Help object into the dict build_pdf() lays out."""
    lines = format_help(help_obj, command_name=name, aliases=aliases,
                        is_privileged=is_privileged) or []
    return {"kind": kind, "name": name, "aliases": aliases,
            "category": category or help_obj.category.value,
            "lines": [strip_tokens(l) for l in lines]}


def collect_player_entries():
    """Everything a regular player can use, rendered as a player sees it
    (no admin notes, no flag-gated sections)."""
    entries = [_entry("command", name, aliases, h) for name, aliases, h in _commands()
               if h.category != HelpCategory.ADMINISTRATIVE]
    entries += [_entry("topic", name, aliases, h) for name, aliases, h in _topics()]
    return entries


STAFF_EXTRAS = "Staff extras on player commands"


def _staff_only(help_obj):
    """A copy of *help_obj* with the player-facing parts blanked out, so
    only its summary, flag-gated sections, and admin notes/examples render."""
    return replace(help_obj, description="", usage=[], examples=[], notes=[],
                   petscii_notes=[], see_also=[])


def collect_staff_entries():
    """Administrative commands in full, then just the staff-only parts of
    the commands players also use."""
    entries = []
    for name, aliases, h in _commands():
        if h.category == HelpCategory.ADMINISTRATIVE:
            entries.append(_entry("command", name, aliases, h, is_privileged=True))
        elif h.sections or h.admin_notes or h.admin_examples:
            entries.append(_entry("command", name, aliases, _staff_only(h),
                                  category=STAFF_EXTRAS, is_privileged=True))
    # Most topics' admin_notes are notes on the source code, not something
    # staff can type. Only a topic with admin_examples shows staff syntax.
    for name, aliases, h in _topics():
        if h.admin_examples:
            entries.append(_entry("topic", name, aliases, _staff_only(h),
                                  category=STAFF_EXTRAS, is_privileged=True))
    return entries


EDITOR_COMMANDS = "Line editor"
EDITOR_TOPICS = "Line editor topics"
EDITOR_ADMIN = "Line editor: admin-only commands"

# Width the editor's examples tables (_format_examples_table()) are laid out
# at -- the same 78 columns a full-width terminal player gets.
EDITOR_WIDTH = 78


def collect_editor_entries():
    """Return (player entries, staff entries, intro lines) for the line
    editor's '.h' help, read from a real
    text_editor.Editor -- its dot_command_table and privileged_commands are
    built per session, so a minimal stand-in context is enough (Editor()
    only reads ctx.player.client_settings.screen_columns)."""
    import text_editor

    ctx = SimpleNamespace(player=SimpleNamespace(
        client_settings=SimpleNamespace(screen_columns=EDITOR_WIDTH)))
    editor = text_editor.Editor(ctx)

    def entry(name, title, category, help_text):
        lines = [strip_tokens(l) for l in
                 text_editor._format_help_text(help_text, EDITOR_WIDTH)]
        return {"kind": "dot", "name": name, "title": title, "aliases": [],
                "category": category, "lines": lines, "has_header": False}

    player = [entry(f".{c.command_key}", c.command_text, EDITOR_COMMANDS, c.help_text)
              for c in editor.dot_command_table]
    player.append(entry(".h colors", "Colors", EDITOR_TOPICS, text_editor._COLOR_TOPIC_TEXT))
    staff = [entry(f".{c.command_key}", c.command_text, EDITOR_ADMIN, c.help_text)
             for c in editor.privileged_commands]
    intro = [strip_tokens(l) for l in text_editor.EDITOR_INTRO_LINES]
    intro.append(strip_tokens(text_editor.EDITOR_HELP_HINT))
    return player, staff, intro


SCENERY_GUIDE = "Scenery editor guide"
DIALOGUE_GUIDE = "Dialogue editor guide"


def collect_scenery_entries():
    """The scenery editor's own help (scenery/editor_help.py): what '?' shows
    in each menu, what each menu line does, and the state names to pick from.
    These are sentences rather than columns, so build_pdf() sets them as
    ordinary text, with what you type in bold ("rich")."""
    from scenery.editor_help import GUIDES, HELP, MENU_LINES, STATE_NAMES

    def entry(name, lines):
        return _guide_entry(SCENERY_GUIDE, name, lines)

    return [
        entry("Start here", GUIDES["main"]),
        entry("The room menu", GUIDES["room"]),
        entry("The object menu", GUIDES["object"]),
        entry("The state menu", GUIDES["state"]),
        entry("Names for states", [
            'When you add a state, the editor lists these names. Type a number, or make up a '
            'name of your own. Players never see it.', "",
            *(f"- {kind}: {', '.join(names)}" for kind, names in STATE_NAMES)]),
        entry("The menu for going somewhere", GUIDES["on"]),
        entry("The menu for something players can do", GUIDES["do"]),
        entry("What every menu line does", _menu_lines(MENU_LINES, HELP)),
    ]


def collect_dialogue_entries():
    """The same for the dialogue editor (dialogue_help.py)."""
    from dialogue_help import GUIDES, HELP, MENU_LINES
    return [
        _guide_entry(DIALOGUE_GUIDE, "Start here", GUIDES["main"]),
        _guide_entry(DIALOGUE_GUIDE, "A character's lines", GUIDES["lines"]),
        _guide_entry(DIALOGUE_GUIDE, "What every menu line does", _menu_lines(MENU_LINES, HELP)),
    ]


def _guide_entry(category, name, lines):
    return {"kind": "guide", "name": name, "aliases": [], "category": category,
            "lines": [l.replace("{key}", "Enter") for l in lines],
            "has_header": False, "rich": True}


def _menu_lines(menus, help_texts):
    """Each menu's name, then its lines and what 'h' says about them."""
    found = []
    for menu, lines in menus:
        found += ["", f"|heading|{menu}|reset|"]
        found += [f"- |command|{label}|reset|: {help_texts[key]}" for label, key in lines.items()]
    return found[1:]


def _rich(line):
    """A line with |command| and |heading| markup as reportlab markup."""
    line = re.sub(r"\|(?:command|heading)\|(.*?)\|reset\|", r"<b>\1</b>", escape(line))
    return line.replace("%%", "%")


CATEGORY_ORDER = [
    "General", "Movement", "Combat", "Communication", "Interaction",
    "Administrative", SCENERY_GUIDE, DIALOGUE_GUIDE, "Authentication", "Miscellaneous", "Concept",
    EDITOR_COMMANDS, EDITOR_TOPICS, STAFF_EXTRAS, EDITOR_ADMIN,
]


def build_pdf(entries, out_path: Path, *, subtitle, count_line, intro=None, category_intros=None):
    """Lay *entries* out as a PDF: title page, contents, then one section
    per category. Shared by both documents -- an entry's "kind" picks its
    label line, and "has_header" (format_help() output, default True) says
    whether its first lines are a name/category header to skip. *intro* is
    printed on the title page, and *category_intros* maps a category to
    lines printed under its heading."""
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("TitlePage", parent=styles["Title"], fontSize=28, spaceAfter=12)
    subtitle_style = ParagraphStyle("Subtitle", parent=styles["Normal"], fontSize=13,
                                     alignment=TA_CENTER, textColor=colors.HexColor("#555555"))
    cat_heading_style = ParagraphStyle("CatHeading", parent=styles["Heading1"], fontSize=20,
                                        spaceBefore=0, spaceAfter=14, textColor=colors.HexColor("#1a1a1a"))
    entry_name_style = ParagraphStyle("EntryName", parent=styles["Heading2"], fontSize=14,
                                       spaceBefore=0, spaceAfter=2, textColor=colors.HexColor("#0b4f6c"))
    entry_meta_style = ParagraphStyle("EntryMeta", parent=styles["Normal"], fontSize=8.5,
                                       textColor=colors.HexColor("#888888"), spaceAfter=6)
    body_mono_style = ParagraphStyle("BodyMono", parent=styles["Normal"], fontName="Courier",
                                      fontSize=8.7, leading=11.2, spaceAfter=0)
    guide_style = ParagraphStyle("Guide", parent=styles["Normal"], fontSize=10, leading=13.5)
    guide_heading_style = ParagraphStyle("GuideHeading", parent=guide_style, keepWithNext=1)
    toc_entry_style = ParagraphStyle("TocEntry", parent=styles["Normal"], fontSize=10, leading=14)
    toc_cat_style = ParagraphStyle("TocCat", parent=styles["Heading2"], fontSize=13,
                                    spaceBefore=10, spaceAfter=4)

    by_cat = defaultdict(list)
    for e in entries:
        by_cat[e["category"]].append(e)
    for cat in by_cat:
        # these are in an order of their own already
        if cat not in (EDITOR_COMMANDS, EDITOR_ADMIN, SCENERY_GUIDE, DIALOGUE_GUIDE):
            by_cat[cat].sort(key=lambda e: e["name"])
    ordered_cats = [c for c in CATEGORY_ORDER if c in by_cat]
    ordered_cats += [c for c in by_cat if c not in ordered_cats]

    story = []
    story.append(Spacer(1, 2.2 * inch))
    story.append(Paragraph("TADA", title_style))
    story.append(Paragraph(subtitle, subtitle_style))
    story.append(Spacer(1, 0.3 * inch))
    story.append(Paragraph(count_line, subtitle_style))
    if intro:
        story.append(Spacer(1, 0.5 * inch))
        for line in intro:
            story.append(Paragraph(escape(line), styles["Normal"]))
            story.append(Spacer(1, 4))
    story.append(PageBreak())

    story.append(Paragraph("Table of Contents", cat_heading_style))
    for cat in ordered_cats:
        story.append(Paragraph(escape(cat), toc_cat_style))
        story.append(Paragraph(", ".join(escape(e["name"]) for e in by_cat[cat]), toc_entry_style))
    story.append(PageBreak())

    for cat_i, cat in enumerate(ordered_cats):
        story.append(Paragraph(escape(cat), cat_heading_style))
        for line in (category_intros or {}).get(cat, []):
            story.append(Paragraph(escape(line), styles["Normal"]))
            story.append(Spacer(1, 8))
        for e in by_cat[cat]:
            header = escape(e["name"])
            if e.get("title"):
                header += " &mdash; " + escape(e["title"])
            if e["aliases"]:
                header += "  <font color='#888888' size=10>(" + escape(", ".join(e["aliases"])) + ")</font>"
            story.append(Paragraph(header, entry_name_style))
            kind_label = {"command": "Command", "topic": "Concept topic",
                          "dot": "Editor command"}.get(e["kind"], "Entry")
            if e["kind"] == "dot" and cat == EDITOR_TOPICS:
                kind_label = "Editor topic"
            if not e.get("rich"):       # a guide page needs no label
                story.append(Paragraph(f"{kind_label} &mdash; {escape(cat)}", entry_meta_style))

            # format_help()'s first couple of lines are the name/category
            # header and a rule -- already rendered above, so skip through
            # the rule line to avoid duplicating them. (Editor entries
            # have no such header.) The one-line summary sits between the
            # two, and isn't shown anywhere else, so keep that.
            if e.get("has_header", True):
                text_lines, summary, started = [], [], False
                for ln in e["lines"][1:]:
                    if not started:
                        if ln.strip() == "" or set(ln.strip()) <= {"-"}:
                            started = True
                        else:
                            summary.append(ln)
                        continue
                    text_lines.append(ln)
                if summary and text_lines and text_lines[0].strip():
                    summary.append("")
                text_lines = summary + text_lines
                if not text_lines:
                    text_lines = e["lines"]
            else:
                text_lines = e["lines"]

            if e.get("rich"):
                for line in text_lines:
                    # a heading stays on the same page as what follows it
                    heading = line.startswith("|heading|")
                    story.append(Paragraph(_rich(line), guide_heading_style if heading
                                           else guide_style) if line else Spacer(1, 6))
                story.append(Spacer(1, 14))
                continue

            html = "<br/>".join(
                escape(l).replace("  ", "&nbsp;&nbsp;") if l.strip() else "&nbsp;"
                for l in text_lines
            )
            story.append(Paragraph(html, body_mono_style))
            story.append(Spacer(1, 14))
        if cat_i != len(ordered_cats) - 1:
            story.append(PageBreak())

    def add_page_number(canvas_obj, doc):
        canvas_obj.saveState()
        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.setFillColor(colors.HexColor("#999999"))
        canvas_obj.drawCentredString(LETTER[0] / 2, 0.5 * inch, str(doc.page))
        canvas_obj.restoreState()

    doc = SimpleDocTemplate(
        str(out_path), pagesize=LETTER,
        leftMargin=0.85 * inch, rightMargin=0.85 * inch,
        topMargin=0.75 * inch, bottomMargin=0.75 * inch,
        title=f"TADA {subtitle}",
    )
    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)


def main():
    server_dir = Path(__file__).parent.parent
    parser = argparse.ArgumentParser(description="Export in-game help to two PDF manuals.")
    parser.add_argument("--player-output", default=server_dir / "TADA_Player_Manual.pdf",
                        type=Path, help="player manual (default: %(default)s)")
    parser.add_argument("--staff-output", default=server_dir / "TADA_Staff_Manual.pdf",
                        type=Path, help="staff manual (default: %(default)s)")
    args = parser.parse_args()

    player, staff = collect_player_entries(), collect_staff_entries()
    editor_player, editor_staff, editor_intro = collect_editor_entries()

    def count(entries, kind, category=None):
        return sum(1 for e in entries
                   if e["kind"] == kind and category in (None, e["category"]))

    n_dot = count(editor_player, "dot", EDITOR_COMMANDS)
    build_pdf(player + editor_player, args.player_output,
              subtitle="Player Manual",
              count_line=f"{count(player, 'command')} commands &nbsp;&bull;&nbsp; "
                         f"{count(player, 'topic')} concept topics &nbsp;&bull;&nbsp; "
                         f"{n_dot} line editor commands",
              category_intros={EDITOR_COMMANDS: editor_intro})
    print(f"Wrote {args.player_output} ({count(player, 'command')} commands, "
          f"{count(player, 'topic')} concept topics, {n_dot} line editor commands)")

    n_admin = count(staff, "command", HelpCategory.ADMINISTRATIVE.value)
    n_extra = sum(1 for e in staff if e["category"] == STAFF_EXTRAS)
    build_pdf(staff + collect_scenery_entries() + collect_dialogue_entries() + editor_staff, args.staff_output,
              subtitle="Staff Manual",
              count_line=f"{n_admin} staff commands &nbsp;&bull;&nbsp; "
                         f"{n_extra} player commands with staff extras &nbsp;&bull;&nbsp; "
                         f"{len(editor_staff)} line editor commands",
              intro=["For Administrators, Dungeon Masters and Helpstaff. Each entry says "
                     "who can use it. Everything else is in the Player Manual."],
              category_intros={SCENERY_GUIDE: [
                  "For editscenery. The same help is inside the editor: type ? or h in any "
                  "menu, or h and a number for one line."],
                  DIALOGUE_GUIDE: [
                  "For editdialogue. This help is inside the editor too, with the same keys."], STAFF_EXTRAS: [
                  "Players can use these too. Only the parts that staff see are listed "
                  "here; the rest of each entry is in the Player Manual."]})
    print(f"Wrote {args.staff_output} ({n_admin} staff commands, {n_extra} with staff "
          f"extras, {len(editor_staff)} line editor commands)")


if __name__ == "__main__":
    main()
