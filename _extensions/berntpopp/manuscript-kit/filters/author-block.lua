-- author-block.lua (manuscript-kit canonical)
-- Unified DOCX title-page author block merging:
--   - academic degrees (KI Reports: "Bernt Popp, MD")
--   - co-first (†), co-senior (#), and corresponding (*) markers with address/phone/fax
--   - optional ORCID display (`show-orcid: true`)
--   - double-anonymised review stripping (`anonymous: true`, for FSI:G / double-blind venues)
--   - `wordcount: false` honouring across both PDF and DOCX

local stringify = pandoc.utils.stringify

local function xml_escape(s)
  return (s:gsub("&", "&amp;"):gsub("<", "&lt;"):gsub(">", "&gt;"):gsub('"', "&quot;"))
end

local function has_class(header, class_name)
  if not header.classes then
    return false
  end
  for _, class in ipairs(header.classes) do
    if class == class_name then
      return true
    end
  end
  return false
end

local function heading_number(counters, level)
  counters[level] = counters[level] + 1
  for i = level + 1, 3 do
    counters[i] = 0
  end
  local parts = pandoc.List()
  for i = 1, level do
    if counters[i] > 0 then
      parts:insert(tostring(counters[i]))
    end
  end
  return table.concat(parts, ".")
end

local function static_toc_blocks(blocks)
  local toc_blocks = pandoc.List()
  local counters = { 0, 0, 0 }
  toc_blocks:insert(pandoc.Para({ pandoc.Strong({ pandoc.Str("Table of contents") }) }))
  for _, block in ipairs(blocks) do
    if block.t == "Header" and block.level <= 3 then
      local text = stringify(block)
      if text ~= "References" then
        local number = has_class(block, "unnumbered") and "" or heading_number(counters, block.level)
        local label = number ~= "" and (number .. " " .. text) or text
        toc_blocks:insert(pandoc.Para({ pandoc.Str(label) }))
      end
    end
  end
  return toc_blocks
end

function Pandoc(doc)
  local meta = doc.meta
  local is_anonymous = meta.anonymous == true

  if is_anonymous then
    meta["by-author"] = nil
    meta["by-affiliation"] = nil
    meta.author = nil
    meta.authors = nil
    meta.affiliations = nil
  end

  if FORMAT ~= "docx" then
    if meta.wordcount == false then
      meta.wordcount_total = nil
    end
    return doc
  end

  local show_wordcount = meta.wordcount ~= false and meta.wordcount_total ~= nil
  local has_abstract = meta.abstract ~= nil and stringify(meta.abstract) ~= ""
  local show_title_page_toc = meta["docx-title-page-toc"] == true
  local show_orcid = meta["show-orcid"] == true

  local by_author = meta["by-author"]
  local by_affiliation = meta["by-affiliation"]

  if not by_author and not is_anonymous then
    return doc
  end

  local affiliations_ordered = {}
  if by_affiliation and not is_anonymous then
    for i, aff in ipairs(by_affiliation) do
      table.insert(affiliations_ordered, {
        number = tostring(aff.number or i),
        name = stringify(aff.name or ""),
        city = stringify(aff.city or ""),
        country = stringify(aff.country or ""),
      })
    end
  end

  local author_inlines = pandoc.List()
  local corresponding_emails = {}
  local has_equal_contributors = false
  local has_cofirst_contributors = false

  if by_author and not is_anonymous then
    for i, author in ipairs(by_author) do
      if i > 1 then
        author_inlines:insert(pandoc.Str(","))
        author_inlines:insert(pandoc.Space())
      end

      local name = ""
      if author.name then
        if author.name.literal then
          name = stringify(author.name.literal)
        else
          local given = author.name.given and stringify(author.name.given) or ""
          local family = author.name.family and stringify(author.name.family) or ""
          name = (given .. " " .. family):gsub("^%s+", ""):gsub("%s+$", "")
        end
      end
      local degrees = author.degrees or (author.metadata and author.metadata.degrees)
      if degrees then
        name = name .. ", " .. stringify(degrees)
      end
      author_inlines:insert(pandoc.Str(name))

      if author.affiliations then
        local aff_nums = {}
        for _, aff in ipairs(author.affiliations) do
          if aff.number then
            table.insert(aff_nums, tostring(aff.number))
          end
        end
        if #aff_nums > 0 then
          author_inlines:insert(pandoc.Superscript(pandoc.List({ pandoc.Str(table.concat(aff_nums, ",")) })))
        end
      end

      if author.attributes and author.attributes["cofirst"] then
        has_cofirst_contributors = true
        author_inlines:insert(pandoc.Superscript(pandoc.List({ pandoc.Str(",†") })))
      end

      if author.attributes and author.attributes["equal-contributor"] then
        has_equal_contributors = true
        author_inlines:insert(pandoc.Superscript(pandoc.List({ pandoc.Str(",#") })))
      end

      if author.attributes and author.attributes.corresponding then
        author_inlines:insert(pandoc.Superscript(pandoc.List({ pandoc.Str(",*") })))
        if author.email then
          local line = stringify(author.email)
          local addr = author["corresponding-address"]
            or (author.metadata and author.metadata["corresponding-address"])
          if addr then
            line = line .. "; " .. stringify(addr)
          end
          local phone = author.phone or (author.metadata and author.metadata.phone)
          if phone then
            line = line .. "; phone " .. stringify(phone)
          end
          local fax = author.fax or (author.metadata and author.metadata.fax)
          if fax then
            line = line .. "; fax " .. stringify(fax)
          end
          table.insert(corresponding_emails, line)
        end
      end

      if show_orcid and author.orcid then
        author_inlines:insert(pandoc.Space())
        author_inlines:insert(pandoc.Str("[ORCID: " .. stringify(author.orcid) .. "]"))
      end
    end
  end

  local new_blocks = pandoc.List()

  if meta.title then
    local title_xml = string.format(
      '<w:p><w:pPr><w:spacing w:after="120" w:line="240" w:lineRule="auto"/></w:pPr>'
        .. '<w:r><w:rPr><w:b/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr>'
        .. '<w:t xml:space="preserve">%s</w:t></w:r></w:p>',
      xml_escape(stringify(meta.title))
    )
    new_blocks:insert(pandoc.RawBlock("openxml", title_xml))
  end

  if meta.subtitle then
    new_blocks:insert(pandoc.Para(meta.subtitle))
  end

  if is_anonymous then
    new_blocks:insert(pandoc.Para({ pandoc.Emph({ pandoc.Str("Author information blinded for double-anonymised review.") }) }))
  else
    new_blocks:insert(pandoc.Para(author_inlines))
    for _, aff in ipairs(affiliations_ordered) do
      local parts = {}
      if aff.name ~= "" then table.insert(parts, aff.name) end
      if aff.city ~= "" then table.insert(parts, aff.city) end
      if aff.country ~= "" then table.insert(parts, aff.country) end
      local aff_xml = string.format(
        '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
          .. '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/><w:vertAlign w:val="superscript"/></w:rPr><w:t>%s</w:t></w:r>'
          .. '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr><w:t xml:space="preserve"> %s</w:t></w:r></w:p>',
        xml_escape(aff.number),
        xml_escape(table.concat(parts, ", "))
      )
      new_blocks:insert(pandoc.RawBlock("openxml", aff_xml))
    end

    new_blocks:insert(pandoc.RawBlock("openxml", '<w:p><w:pPr><w:spacing w:before="60" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr></w:p>'))

    if has_cofirst_contributors then
      new_blocks:insert(pandoc.RawBlock("openxml",
        '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
          .. '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/><w:vertAlign w:val="superscript"/></w:rPr><w:t>†</w:t></w:r>'
          .. '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr><w:t xml:space="preserve">These authors contributed equally to this work</w:t></w:r></w:p>'
      ))
    end

    if has_equal_contributors then
      new_blocks:insert(pandoc.RawBlock("openxml",
        '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
          .. '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/><w:vertAlign w:val="superscript"/></w:rPr><w:t>#</w:t></w:r>'
          .. '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr><w:t xml:space="preserve">These authors share senior authorship</w:t></w:r></w:p>'
      ))
    end

    for _, corr in ipairs(corresponding_emails) do
      local corr_xml = string.format(
        '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
          .. '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/><w:vertAlign w:val="superscript"/></w:rPr><w:t>*</w:t></w:r>'
          .. '<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr><w:t xml:space="preserve">Corresponding author: %s</w:t></w:r></w:p>',
        xml_escape(corr)
      )
      new_blocks:insert(pandoc.RawBlock("openxml", corr_xml))
    end
  end

  local running_title = meta["running-title"] or meta.shorttitle
  if running_title then
    new_blocks:insert(pandoc.Para(pandoc.List({
      pandoc.Strong(pandoc.Str("Running title:")),
      pandoc.Space(),
      pandoc.Str(stringify(running_title)),
    })))
  end

  if show_wordcount then
    new_blocks:insert(pandoc.RawBlock("openxml",
      '<w:p><w:pPr><w:spacing w:before="240" w:after="60" w:line="240" w:lineRule="auto"/>'
        .. '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="auto"/></w:pBdr></w:pPr></w:p>'
    ))
    local wc_inlines = pandoc.List({
      pandoc.Strong(pandoc.Str("Word Count: ")),
      pandoc.Str(string.format(
        "Abstract: %s | Introduction: %s | Methods: %s | Results: %s | Discussion: %s | ",
        meta.wordcount_abstract and stringify(meta.wordcount_abstract) or "0",
        meta.wordcount_introduction and stringify(meta.wordcount_introduction) or "0",
        meta.wordcount_methods and stringify(meta.wordcount_methods) or "0",
        meta.wordcount_results and stringify(meta.wordcount_results) or "0",
        meta.wordcount_discussion and stringify(meta.wordcount_discussion) or "0"
      )),
      pandoc.Strong(pandoc.Str("Total main text: " .. stringify(meta.wordcount_total) .. " words")),
    })
    new_blocks:insert(pandoc.Para(wc_inlines))
  end

  if has_abstract then
    new_blocks:insert(pandoc.RawBlock("openxml", '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'))
    new_blocks:insert(pandoc.Header(1, pandoc.Str("Abstract")))
    if meta.abstract.t == "MetaBlocks" then
      for _, block in ipairs(meta.abstract) do
        new_blocks:insert(block)
      end
    elseif meta.abstract.t == "MetaInlines" then
      new_blocks:insert(pandoc.Para(meta.abstract))
    else
      for _, item in ipairs(meta.abstract) do
        if item.t then
          new_blocks:insert(item)
        end
      end
    end
  end

  if show_title_page_toc then
    new_blocks:insert(pandoc.RawBlock("openxml", '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'))
    for _, block in ipairs(static_toc_blocks(doc.blocks)) do
      new_blocks:insert(block)
    end
    new_blocks:insert(pandoc.RawBlock("openxml", '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'))
  end

  for _, block in ipairs(doc.blocks) do
    new_blocks:insert(block)
  end

  meta.title = nil
  meta.subtitle = nil
  meta.author = nil
  meta.abstract = nil
  meta.date = nil

  return pandoc.Pandoc(new_blocks, meta)
end

return { { Pandoc = Pandoc } }
