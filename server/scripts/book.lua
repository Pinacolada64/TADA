-- pandoc filter for build_book.py.
--
-- A reference table ("Name | What it does", as in FUNCTIONS.md) becomes a
-- list: the name on its own line, what it does indented below it. That suits
-- long names with many arguments much better than columns do. Every name
-- goes in the index, and so does every command.

local LATEX_SPECIAL = {
  ['\\'] = '\\textbackslash{}', ['{'] = '\\{', ['}'] = '\\}', ['_'] = '\\_',
  ['$'] = '\\$', ['&'] = '\\&', ['#'] = '\\#', ['%'] = '\\%',
  ['^'] = '\\textasciicircum{}', ['~'] = '\\textasciitilde{}',
  ['-'] = '-{}', ["'"] = '\\textquotesingle{}', ['"'] = '\\textquotedbl{}',
}

local function escape(text)
  return (text:gsub('[\\{}_$&#%%^~\'"-]', LATEX_SPECIAL))
end

-- makeindex gives " ! @ | a meaning of its own
local function index(name, kind)
  local sort = name:gsub('["!@|\\{}%%#]', ''):gsub('^_', '')
  local shown = escape(name):gsub('[!@|]', '"%0')
  if sort == '' then sort = '0' end
  return '\\index{' .. sort .. '@\\texttt{' .. shown .. '}' .. (kind or '') .. '}'
end

local function heading(tbl, n)
  local row = tbl.head.rows[1]
  return row and row.cells[n] and pandoc.utils.stringify(row.cells[n].contents)
end

local function inlines_of(cell)
  return pandoc.utils.blocks_to_inlines(cell.contents)
end

local function reference_list(tbl)
  local out = {}
  for _, body in ipairs(tbl.bodies) do
    for _, row in ipairs(body.body) do
      local shown = pandoc.utils.stringify(row.cells[1].contents)
      local name = shown:gsub('^await ', ''):gsub('^class ', ''):gsub('%(.*', '')
      -- a long list of arguments may break after a comma
      local text = escape(shown):gsub('\\_', '\\_\\allowbreak{}')
      text = text:gsub('%.', '.\\allowbreak{}'):gsub(', ', ', \\allowbreak{}')
      out[#out + 1] = pandoc.RawBlock('latex', '\\refentry{' .. text .. '}' .. index(name))
      local note = inlines_of(row.cells[2])
      note = note:walk{Code = function(code)     -- long names may break too
        return pandoc.RawInline('latex', '\\texttt{' ..
          escape(code.text):gsub('\\_', '\\_\\allowbreak{}'):gsub('[%.(/]', '%0\\allowbreak{}') .. '}')
      end}
      note:insert(1, pandoc.RawInline('latex', '\\begin{refnote}'))
      note:insert(pandoc.RawInline('latex', '\\end{refnote}'))
      if #note > 2 then out[#out + 1] = pandoc.Plain(note) end
    end
  end
  return out
end

function Table(tbl)
  if heading(tbl, 1) == 'Name' and heading(tbl, 2) == 'What it does' then
    return reference_list(tbl)
  end
  if heading(tbl, 1) == 'Command' and heading(tbl, 2) == 'Also' then
    for _, body in ipairs(tbl.bodies) do
      for _, row in ipairs(body.body) do
        local name = pandoc.utils.stringify(row.cells[1].contents)
        row.cells[1].contents:insert(
          pandoc.Plain{pandoc.RawInline('latex', index(name, ' (command)'))})
        row.cells[1].contents = {pandoc.Plain(pandoc.utils.blocks_to_inlines(
          row.cells[1].contents, {}))}
      end
    end
    return tbl
  end
end
