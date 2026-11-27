export function canonicalJson(value:unknown):string{
  function sorted(input:unknown):unknown{
    if(Array.isArray(input))return input.map(sorted)
    if(input!==null&&typeof input==='object')return Object.fromEntries(Object.entries(input).sort(([a],[b])=>a.localeCompare(b,'en')).map(([key,item])=>[key,sorted(item)]))
    return input
  }
  return JSON.stringify(sorted(value))
}
