-- supplement-refs.lua (manuscript-kit canonical)
-- Resolves @suptbl-... and @supfig-... in main text to "Table S1", "Figure S1",
-- numbered in order of appearance in supplementary.qmd (and its {{< include >}} files).
-- Configure custom path via metadata `supplement-file: supplementary.qmd` (resolved relative to input dir).

local stringify = pandoc.utils.stringify
local prefixes = { suptbl = "Table S", supfig = "Figure S" }
local supplement_file = "supplementary.qmd"
local numbers

local function read_lines(path)
  local fh = io.open(path, "r")
  if not fh then
    error("supplement-refs: cannot read " .. path)
  end
  local text = fh:read("a")
  fh:close()
  return text
end

local function locate_supplement()
  local candidates = {
    supplement_file,
    pandoc.path.join({ "manuscript", supplement_file }),
    pandoc.path.join({ pandoc.path.directory(PANDOC_SCRIPT_FILE), "..", "..", "..", "..", "manuscript", supplement_file }),
  }
  for _, c in ipairs(candidates) do
    local fh = io.open(c, "r")
    if fh then
      fh:close()
      return c
    end
  end
  error("supplement-refs: could not locate " .. supplement_file)
end

local function supplement_numbers()
  local supp_path = locate_supplement()
  local base_dir = pandoc.path.directory(supp_path)
  local found, counts = {}, { suptbl = 0, supfig = 0 }
  local function scan(text)
    for line in text:gmatch("[^\n]*") do
      local include = line:match("{{<%s*include%s+(%S+)%s*>}}")
      if include then
        scan(read_lines(pandoc.path.join({ base_dir, include })))
      end
      for id, kind in line:gmatch("{#((sup%a+)%-[%w%-]+)") do
        if prefixes[kind] and not found[id] then
          counts[kind] = counts[kind] + 1
          found[id] = prefixes[kind] .. counts[kind]
        end
      end
    end
  end
  scan(read_lines(supp_path))
  return found
end

function Meta(meta)
  if meta["supplement-file"] then
    supplement_file = stringify(meta["supplement-file"])
  end
  return meta
end

function Cite(cite)
  local labels = {}
  for _, citation in ipairs(cite.citations) do
    local kind = citation.id:match("^(sup%a+)%-")
    if not kind or not prefixes[kind] then
      return nil
    end
    numbers = numbers or supplement_numbers()
    local label = numbers[citation.id]
    if not label then
      error("supplement-refs: @" .. citation.id .. " is not defined in " .. supplement_file)
    end
    labels[#labels + 1] = label
  end
  return pandoc.Str(table.concat(labels, "; "))
end

return {
  { Meta = Meta },
  { Cite = Cite },
}
