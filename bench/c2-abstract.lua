-- Keep the abstract: pandoc stores it as metadata, which a body-only
-- (non-standalone) Markdown or Typst output would drop.
function Pandoc(doc)
  local a = doc.meta.abstract
  if a == nil then return nil end
  local t = pandoc.utils.type(a)
  local blocks
  if t == 'Blocks' then
    blocks = a
  elseif t == 'Inlines' then
    blocks = pandoc.Blocks { pandoc.Para(a) }
  else
    blocks = pandoc.Blocks { pandoc.Para(pandoc.utils.stringify(a)) }
  end
  local out = pandoc.Blocks { pandoc.Header(1, 'Abstract') }
  out:extend(blocks)
  out:extend(doc.blocks)
  doc.blocks = out
  doc.meta.abstract = nil
  return doc
end
