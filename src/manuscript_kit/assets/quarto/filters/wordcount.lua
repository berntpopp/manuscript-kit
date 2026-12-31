-- wordcount.lua (manuscript-kit canonical, YAML-configurable)
-- Counts words per top-level section and stores totals in document metadata for title.tex & author-block.lua.
-- Configure counted main-text sections via YAML:
--   wordcount: false                          # disable for clean submission / preprint renders
--   wordcount-sections:                       # override which H1 sections sum into wordcount_total
--     - introduction
--     - results
--     - discussion
-- Defaults to: introduction, methods, materials and methods, patients and methods, results, discussion, conclusions.

local stringify = pandoc.utils.stringify

local word_counts = {}
local abstract_words = 0
local total_main_text = 0
local skip_wordcount = false
local abstract_from_meta = false
local counted_sections = {
  introduction = true,
  background = true,
  methods = true,
  ["materials and methods"] = true,
  ["patients and methods"] = true,
  ["subjects and methods"] = true,
  implementation = true,
  results = true,
  discussion = true,
  conclusions = true,
  conclusion = true,
}

local function count_words(text)
  local count = 0
  for _ in text:gmatch("%S+") do
    count = count + 1
  end
  return count
end

local function section_key(text)
  return string.lower(text:gsub("%s*%([^)]*words?%)%s*$", "")):gsub("^%s+", ""):gsub("%s+$", "")
end

local function add_section_count(header, words)
  if not header then
    return
  end
  word_counts[header] = words
  local key = section_key(header)
  if counted_sections[key] then
    total_main_text = total_main_text + words
  end
end

local function count_block_words(elem)
  if elem.t == "RawBlock" then
    return 0
  end
  return count_words(stringify(elem))
end

local function configure(meta)
  if meta.wordcount ~= nil and meta.wordcount == false then
    skip_wordcount = true
    return meta
  end
  if meta["wordcount-sections"] ~= nil then
    counted_sections = {}
    for _, item in ipairs(meta["wordcount-sections"]) do
      counted_sections[string.lower(stringify(item))] = true
    end
  end
  if meta.abstract then
    abstract_words = count_words(stringify(meta.abstract))
    abstract_from_meta = true
  end
  return meta
end

local function collect_words(doc)
  local current_header = nil
  local current_words = 0
  local in_body_abstract = false

  for _, elem in ipairs(doc.blocks) do
    local key = elem.t == "Header" and section_key(stringify(elem)) or ""
    if not abstract_from_meta and elem.t == "Header" and elem.level <= 2 and
       (key == "abstract" or key == "summary") then
      in_body_abstract = true
    elseif in_body_abstract and elem.t == "RawBlock" and
           elem.text:find("wordcount-abstract-end", 1, true) then
      in_body_abstract = false
      current_header = "Introduction"
      current_words = 0
    elseif in_body_abstract and elem.t == "Header" and elem.level <= 2 then
      in_body_abstract = false
      if elem.level == 1 then
        add_section_count(current_header, current_words)
        current_header = stringify(elem)
        current_words = 0
      end
    elseif in_body_abstract then
      abstract_words = abstract_words + count_block_words(elem)
    elseif elem.t == "Header" and elem.level == 1 then
      add_section_count(current_header, current_words)
      current_header = stringify(elem)
      current_words = 0
    elseif current_header then
      current_words = current_words + count_block_words(elem)
    end
  end

  add_section_count(current_header, current_words)
  return doc
end

local function lookup_section(names)
  for k, v in pairs(word_counts) do
    local sk = section_key(k)
    for _, target in ipairs(names) do
      if sk == target then
        return v
      end
    end
  end
  return 0
end

local function store_wordcount_meta(meta)
  if skip_wordcount then
    meta.wordcount_total = nil
    return meta
  end

  local intro_w = lookup_section({ "introduction", "background" })
  local meth_w = lookup_section({ "methods", "materials and methods", "patients and methods", "subjects and methods", "implementation" })
  local res_w = lookup_section({ "results" })
  local disc_w = lookup_section({ "discussion" })

  meta.wordcount_abstract = pandoc.MetaInlines({ pandoc.Str(tostring(abstract_words)) })
  meta.wordcount_introduction = pandoc.MetaInlines({ pandoc.Str(tostring(intro_w)) })
  meta.wordcount_methods = pandoc.MetaInlines({ pandoc.Str(tostring(meth_w)) })
  meta.wordcount_results = pandoc.MetaInlines({ pandoc.Str(tostring(res_w)) })
  meta.wordcount_discussion = pandoc.MetaInlines({ pandoc.Str(tostring(disc_w)) })
  meta.wordcount_total = pandoc.MetaInlines({ pandoc.Str(tostring(total_main_text)) })

  local stats_text = string.format(
    "Word Count: Abstract: %d | Introduction: %d | Methods: %d | Results: %d | Discussion: %d | Total main text: %d words",
    abstract_words, intro_w, meth_w, res_w, disc_w, total_main_text
  )
  meta.wordcount_stats = pandoc.MetaInlines({ pandoc.Str(stats_text) })
  return meta
end

local function add_header_counts(doc)
  if skip_wordcount then
    return doc
  end

  local new_blocks = {}
  for _, elem in ipairs(doc.blocks) do
    if elem.t == "Header" and elem.level == 1 then
      local header_text = stringify(elem)
      local count = word_counts[header_text]
      local key = section_key(header_text)
      if counted_sections[key] and count and count > 0 then
        table.insert(elem.content, pandoc.Space())
        table.insert(elem.content, pandoc.Str("(" .. tostring(count) .. " words)"))
      end
    end
    table.insert(new_blocks, elem)
  end

  doc.blocks = new_blocks
  return doc
end

return {
  { Meta = configure },
  { Pandoc = collect_words },
  { Meta = store_wordcount_meta },
  { Pandoc = add_header_counts },
}
