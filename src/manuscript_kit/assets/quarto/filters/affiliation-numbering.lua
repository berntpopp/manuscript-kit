-- affiliation-numbering.lua
-- Normalize affiliation numbers by first appearance in the author list.

local stringify = pandoc.utils.stringify

local function meta_string(value)
  if value == nil then
    return ""
  end
  return stringify(value)
end

local function affiliation_key(affiliation)
  if affiliation == nil then
    return nil
  end

  local id = meta_string(affiliation.id)
  if id ~= "" then
    return "id:" .. id
  end

  local ref = meta_string(affiliation.ref)
  if ref ~= "" then
    return "ref:" .. ref
  end

  local name = meta_string(affiliation.name)
  if name == "" then
    return nil
  end

  return table.concat({
    "name:" .. name,
    "city:" .. meta_string(affiliation.city),
    "country:" .. meta_string(affiliation.country),
  }, "\31")
end

local function set_number(affiliation, number)
  affiliation.number = pandoc.MetaString(tostring(number))
end

local function register_affiliation(state, affiliation)
  local key = affiliation_key(affiliation)
  if key == nil then
    return
  end

  if state.number_by_key[key] == nil then
    local number = #state.ordered_keys + 1
    state.number_by_key[key] = number
    table.insert(state.ordered_keys, key)
  end
end

local function build_numbering(by_author, affiliation_lists)
  local state = {
    number_by_key = {},
    ordered_keys = {},
  }

  if by_author ~= nil then
    for _, author in ipairs(by_author) do
      if author.affiliations ~= nil then
        for _, affiliation in ipairs(author.affiliations) do
          register_affiliation(state, affiliation)
        end
      end
    end
  end

  for _, affiliation_list in ipairs(affiliation_lists) do
    if affiliation_list ~= nil then
      for _, affiliation in ipairs(affiliation_list) do
        register_affiliation(state, affiliation)
      end
    end
  end

  return state
end

local function renumber_author_affiliations(by_author, state)
  if by_author == nil then
    return
  end

  for _, author in ipairs(by_author) do
    if author.affiliations ~= nil then
      for _, affiliation in ipairs(author.affiliations) do
        local key = affiliation_key(affiliation)
        local number = key and state.number_by_key[key]
        if number ~= nil then
          set_number(affiliation, number)
        end
      end
      -- an author's superscripts read in ascending order (3,4,6, not 3,6,4)
      local sorted = pandoc.List()
      for _, affiliation in ipairs(author.affiliations) do
        sorted:insert(affiliation)
      end
      table.sort(sorted, function(a, b)
        return (tonumber(meta_string(a.number)) or math.huge) < (tonumber(meta_string(b.number)) or math.huge)
      end)
      author.affiliations = sorted
    end
  end
end

local function reorder_affiliation_list(affiliation_list, state)
  if affiliation_list == nil then
    return nil
  end

  local affiliation_by_key = {}
  for _, affiliation in ipairs(affiliation_list) do
    local key = affiliation_key(affiliation)
    if key ~= nil and affiliation_by_key[key] == nil then
      affiliation_by_key[key] = affiliation
    end
  end

  local ordered = pandoc.List()
  local inserted = {}
  for _, key in ipairs(state.ordered_keys) do
    local affiliation = affiliation_by_key[key]
    if affiliation ~= nil then
      set_number(affiliation, state.number_by_key[key])
      ordered:insert(affiliation)
      inserted[key] = true
    end
  end

  for _, affiliation in ipairs(affiliation_list) do
    local key = affiliation_key(affiliation)
    if key == nil or not inserted[key] then
      local number = key and state.number_by_key[key]
      if number ~= nil then
        set_number(affiliation, number)
      end
      ordered:insert(affiliation)
    end
  end

  return ordered
end

function Meta(meta)
  local by_author = meta["by-author"]
  local by_affiliation = meta["by-affiliation"]
  local affiliations = meta.affiliations

  if by_author == nil then
    return meta
  end

  local state = build_numbering(by_author, { by_affiliation, affiliations })
  renumber_author_affiliations(by_author, state)

  meta["by-author"] = by_author
  meta["by-affiliation"] = reorder_affiliation_list(by_affiliation, state)
  meta.affiliations = reorder_affiliation_list(affiliations, state)

  return meta
end

return {
  { Meta = Meta },
}
