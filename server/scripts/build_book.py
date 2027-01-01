#!/usr/bin/env python3
"""scripts/build_book.py -- PROGRAMMERS_GUIDE.md and FUNCTIONS.md as one PDF.

Part I is the guide and part II is the reference, with a title page, a table
of contents, links that work inside the book, and an index of every function
and command.

Usage (from server/):
    .venv/bin/python scripts/build_book.py [output.pdf]

The PDF goes to server/TADA_Programmers_Guide.pdf unless you say otherwise.
Needs pandoc and LuaLaTeX. On Ubuntu:
    sudo apt install pandoc texlive-luatex texlive-latex-extra \\
        texlive-fonts-recommended lmodern fonts-symbola
"""
from __future__ import annotations

import datetime
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SERVER = SCRIPTS.parent
GITHUB = 'https://github.com/Pinacolada64/TADA/blob/master/'

# file name -> what its headings' ids start with, so that two headings with
# the same words don't clash
PARTS = {'PROGRAMMERS_GUIDE.md': 'guide', 'FUNCTIONS.md': 'ref'}


def slug(heading: str) -> str:
    """The id GitHub gives a heading, which is what links use."""
    return re.sub(r'[^\w\- ]', '', heading.lower()).strip().replace(' ', '-')


def outside_code(text: str, change) -> str:
    """Apply *change* to everything except ``` blocks."""
    pieces = re.split(r'(^```.*?^```$)', text, flags=re.M | re.S)
    return ''.join(p if p.startswith('```') else change(p) for p in pieces)


def chapterize(name: str) -> str:
    """One of the two files, ready to be part of the book: its title is gone,
    '## ' headings are chapters, and links point inside the book."""
    prefix = PARTS[name]

    def heading(match: re.Match) -> str:
        level, words = match[1], match[2]
        shown = re.sub(r'^\d+\. ', '', words)     # LaTeX numbers chapters itself
        return f'{level[1:]} {shown} {{#{prefix}-{slug(words)}}}'

    def link(match: re.Match) -> str:
        target, _, anchor = match[1].partition('#')
        if target.startswith('http'):
            return match[0]
        target = target or name
        if target in PARTS:
            part = PARTS[target]
            return f'](#{part}-{anchor})' if anchor else f'](#{part}-start)'
        path = posixpath.normpath(f'server/{target}')      # '../' works too
        return f']({GITHUB}{path}{"#" + anchor if anchor else ""})'

    def change(text: str) -> str:
        text = re.sub(r'<!--.*?-->\n?', '', text, flags=re.S)
        text = re.sub(r'^---$\n', '', text, flags=re.M)
        # __main__ is a name here, not the word "main" in bold
        text = re.sub(r'(`[^`\n]*`)|__(\w+?)__',
                      lambda m: m[1] or rf'\_\_{m[2]}\_\_', text)
        text = re.sub(r'^(#{2,5}) (.+?)[ \t]*$', heading, text, flags=re.M)
        return re.sub(r'\]\(([^)\s]+)\)', link, text)

    text = (SERVER / name).read_text(encoding='utf-8')
    text = text[text.index('\n') + 1:]                  # the title
    text = re.sub(r'^\*\*Contents\*\*.*?(?=^---$)', '', text, flags=re.M | re.S)
    # a list of changes up to 2026, which is only worth having in the file
    text = text.split('\n## Older history\n')[0] + '\n'
    text = re.sub(r'^Last checked against the code: .*\n', '', text, flags=re.M)
    return outside_code(text, change)


def book() -> str:
    """Both files as one Markdown document."""
    guide, reference = (chapterize(name) for name in PARTS)
    # What comes before the first chapter is the preface to that part.
    def part(title: str, prefix: str, text: str, preface: str) -> str:
        intro, chapters = re.split(r'(?m)^(?=# )', text, maxsplit=1)
        return (f'```{{=latex}}\n\\part{{{title}}}\\hypertarget{{{prefix}-start}}{{}}\n```\n\n'
                f'# {preface} {{.unnumbered}}\n\n{intro.strip()}\n\n{chapters}')
    return (part("Programmer’s guide", 'guide', guide, 'About this guide')
            + '\n\n' + part('Function reference', 'ref', reference, 'About this reference'))


def checked_date() -> str:
    text = (SERVER / 'FUNCTIONS.md').read_text(encoding='utf-8')
    found = re.search(r'Last checked against the code: (\d{4}-\d\d-\d\d)', text)
    day = datetime.date.fromisoformat(found[1]) if found else datetime.date.today()
    return f'{day:%B} {day.day}, {day.year}'


def build(output: Path) -> None:
    for program in ('pandoc', 'lualatex', 'makeindex'):
        if not shutil.which(program):
            sys.exit(f"{program} isn't installed. See the top of this file.")
    with tempfile.TemporaryDirectory(prefix='tada-book-') as folder:
        source, tex = Path(folder, 'book.md'), Path(folder, 'book.tex')
        source.write_text(book(), encoding='utf-8')
        subprocess.run(
            ['pandoc', str(source), '-f', 'commonmark_x-tex_math_dollars-fancy_lists+task_lists', '-t', 'latex', '--standalone',
             '--top-level-division=chapter', '--number-sections', '--toc', '--toc-depth=2',
             '-V', 'documentclass=scrbook', '-V', 'classoption=oneside,openany',
             '-V', 'geometry:letterpaper,margin=1in', '-V', 'fontsize=10pt',
             '-V', 'secnumdepth=0', '-V', 'colorlinks=true', '-V', 'linkcolor=tadablue',
             '-V', 'urlcolor=tadablue', '-V', 'toccolor=black',
             '-M', "title=TADA Programmer’s Guide", '-M', 'subtitle=With a complete function reference',
             '-M', 'author=Totally Awesome Dungeon Adventure',
             '-M', f'date=Checked against the code on {checked_date()}',
             '-H', str(SCRIPTS / 'book.tex'),
             f'--lua-filter={SCRIPTS / "book.lua"}', f'--lua-filter={SCRIPTS / "autowidth.lua"}',
             '-o', str(tex)], check=True)
        text = tex.read_text(encoding='utf-8')
        tex.write_text(text.replace('\\end{document}', '\\printindex\n\\end{document}'),
                       encoding='utf-8')
        for _ in range(3):      # page numbers settle by the third time
            run = subprocess.run(['lualatex', '-interaction=nonstopmode', '-halt-on-error',
                                  'book.tex'], cwd=folder, capture_output=True, text=True,
                                 errors='replace')
            if run.returncode:
                sys.exit('LaTeX stopped:\n' + run.stdout[-3000:])
        log = Path(folder, 'book.log').read_text(encoding='utf-8', errors='replace')
        for problem in sorted(set(re.findall(
                r'^.*(?:Missing character|undefined references|Hyper reference .* undefined).*$',
                log, re.M))):
            print(problem)
        wide = [float(w) for w in re.findall(r'Overfull \\hbox \(([\d.]+)pt', log)]
        print(f'{sum(w > 5 for w in wide)} lines are too wide for the page (worst: '
              f'{max(wide, default=0):.0f}pt).')
        shutil.copy(Path(folder, 'book.pdf'), output)
    print(f'Wrote {output}')


if __name__ == '__main__':
    build(Path(sys.argv[1]).resolve() if len(sys.argv) > 1
          else SERVER / 'TADA_Programmers_Guide.pdf')
