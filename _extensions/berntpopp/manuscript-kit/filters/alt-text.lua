-- Figure alt text ("Alt text: ..." paragraph after each figure) set like the legend:
-- bold label, small, single-spaced, without line numbers in PDF; "Image Caption" style in
-- DOCX; smaller type in HTML.
function Para(p)
  local c = p.content
  if not (#c >= 3 and c[1].t == "Str" and c[1].text == "Alt" and c[2].t == "Space"
      and c[3].t == "Str" and c[3].text == "text:") then
    return nil
  end
  local rest = pandoc.List({ table.unpack(c, 4) })
  local inlines = pandoc.List({ pandoc.Strong({ pandoc.Str("Alt"), pandoc.Space(), pandoc.Str("text:") }) })
  inlines:extend(rest)
  local para = pandoc.Para(inlines)
  if FORMAT:match("latex") then
    return {
      pandoc.RawBlock("latex", "\\begingroup\\small\\setstretch{1.0}"
        .. "\\ifdefined\\nolinenumbers\\nolinenumbers\\fi\\noindent"),
      para,
      pandoc.RawBlock("latex", "\\par\\endgroup"),
    }
  end
  if FORMAT:match("docx") then
    return pandoc.Div({ para }, { ["custom-style"] = "Image Caption" })
  end
  if FORMAT:match("html") then
    return pandoc.Div({ para }, { style = "font-size: 0.9em;" })
  end
  return para
end
