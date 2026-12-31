--[==[
placeholder-highlight.lua: mark unfinished text in yellow in PDF, DOCX and HTML.

Highlighted:
  [ALL CAPS NOTE ...]          e.g. [CLARIFICATION NEEDED HERE] (two or more words;
                               one-word abbreviations like [CAKUT] are left alone)
  [CHECK REFERENCES @a; @b]    citation whose prefix is an all-caps note
  [[free text]]
  TODO, FIXME, XXX
  [any text]{.mark}            explicit highlight

`make validate` still fails on these; this filter only makes them visible in drafts.
PDF uses lua-ul (\highLight, lualatex; loaded in _quarto.yml); DOCX uses the
"Placeholder" character style (yellow shading) in assets/templates/reference.docx.
]==]

local MARKERS = { TODO = true, FIXME = true, XXX = true }

local function is_caps_note_start(s)
  -- "[CLARIFICATION", "[AI-USE" or "[[": bracket, two capitals, then a capital or hyphen
  return s:match("^%[%[") or s:match("^%[%u%u[%u%-]")
end

local function highlight(inlines)
  if FORMAT:match("latex") then
    local out = pandoc.Inlines({ pandoc.RawInline("latex", "\\highLight[yellow]{") })
    out:extend(inlines)
    out:insert(pandoc.RawInline("latex", "}"))
    return out
  elseif FORMAT:match("docx") then
    return pandoc.Inlines({ pandoc.Span(inlines, { ["custom-style"] = "Placeholder" }) })
  elseif FORMAT:match("html") then
    return pandoc.Inlines({ pandoc.Span(inlines, { style = "background-color: #ffff00" }) })
  end
  return pandoc.Inlines(inlines)
end

local function caps_prefix(cite)
  local first = cite.citations[1]
  return first and pandoc.utils.stringify(first.prefix):match("^%u%u%u+")
end

local function highlight_inlines(inlines)
  local out = pandoc.Inlines({})
  local i = 1
  while i <= #inlines do
    local el = inlines[i]
    if el.t == "Str" and is_caps_note_start(el.text) then
      -- collect up to the Str that closes the bracket; keep trailing punctuation outside
      local closer = el.text:match("^%[%[") and "%]%]" or "%]"
      local j = i
      while j <= #inlines and not (inlines[j].t == "Str" and inlines[j].text:find(closer)) do
        j = j + 1
      end
      if j > #inlines or (j == i and closer == "%]") then
        -- unclosed bracket, or a one-word bracket such as an abbreviation "[CAKUT]": leave as is
        out:insert(el)
        i = i + 1
      else
        local span = pandoc.Inlines({})
        for k = i, j - 1 do span:insert(inlines[k]) end
        local last = inlines[j].text
        local _, e = last:find(closer)
        span:insert(pandoc.Str(last:sub(1, e)))
        out:extend(highlight(span))
        if e < #last then out:insert(pandoc.Str(last:sub(e + 1))) end
        i = j + 1
      end
    elseif el.t == "Cite" and caps_prefix(el) then
      out:extend(highlight({ el }))
      i = i + 1
    elseif el.t == "Str" and MARKERS[el.text:gsub("%p+$", "")] then
      out:extend(highlight({ el }))
      i = i + 1
    elseif el.t == "Span" and el.classes:includes("mark") then
      out:extend(highlight(el.content))
      i = i + 1
    else
      out:insert(el)
      i = i + 1
    end
  end
  return out
end

return {
  { Inlines = highlight_inlines },
}
