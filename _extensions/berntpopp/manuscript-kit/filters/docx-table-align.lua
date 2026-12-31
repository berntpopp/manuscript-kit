-- docx-table-align.lua: readable tables in DOCX output.
--
-- 1. Quarto (1.8) wraps a labelled table in a one-column layout table aligned
--    center, and the Pandoc DOCX writer copies that alignment onto every
--    paragraph of the nested table, so text and number columns all render
--    centered. Reset the wrapper's alignment.
-- 2. Pandoc styles cell text "Compact", which inherits the double-spaced body
--    text and is shared with tight lists, and gives every table, figure wrappers
--    included, the same "Table" style. Give data tables the "Data Table" style
--    (top, header and bottom rules) and their cells the "Table Text" style, both
--    defined in the reference DOCX.
--
-- Runs at `post-render`, after Quarto has built the wrapper.

local function has_nested_table(tbl)
  local nested = false
  tbl:walk({ Table = function() nested = true end })
  return nested
end

local function style_cells(rows)
  for _, row in ipairs(rows) do
    for _, cell in ipairs(row.cells) do
      local blocks = cell.contents:map(function(b)
        return b.t == "Plain" and pandoc.Para(b.content) or b
      end)
      cell.contents = { pandoc.Div(blocks, { ["custom-style"] = "Table Text" }) }
    end
  end
end

function Table(tbl)
  if not FORMAT:match("docx") then
    return nil
  end
  if has_nested_table(tbl) then
    if #tbl.colspecs == 1 then
      tbl.colspecs[1] = { pandoc.AlignDefault, tbl.colspecs[1][2] }
      return tbl
    end
    return nil
  end
  if #tbl.colspecs == 1 and #tbl.head.rows == 0 then
    return nil -- Quarto's single-cell figure wrapper, not a data table
  end
  tbl.attr.attributes["custom-style"] = "DataTable" -- style ID: Word matches tables by ID
  style_cells(tbl.head.rows)
  for _, body in ipairs(tbl.bodies) do
    style_cells(body.body)
  end
  return tbl
end
