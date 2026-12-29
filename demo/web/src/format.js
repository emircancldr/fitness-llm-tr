const nf = (v, d) => v.toLocaleString('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d })

export const number = (v) => v.toLocaleString('tr-TR')
export const decimal = (v) => nf(v, 1)
/** 0,0012 ₺ · 0,14 ₺ · 142 ₺ */
export const tl = (v) => `${v >= 10 ? nf(v, 0) : nf(v, v < 0.01 ? 4 : 2)} ₺`
/** 29 Aralık 2026 */
export const day = (iso) => new Date(iso).toLocaleDateString('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' })
export const upperFirst = (s) => s.charAt(0).toLocaleUpperCase('tr') + s.slice(1)

/** "gpt-6-luna + tts-1" → "GPT-6 Luna". Yazı modelinin adı cost/inputs.json dosyasından gelir. */
export function cloudModel(names) {
  const [, version, ...rest] = names.split(' + ')[0].split('-')
  return [`GPT-${version}`, ...rest.map((w) => (w === 'mini' ? w : upperFirst(w)))].join(' ')
}

/** Bulunma eki: GPT-4.1 mini'de, GPT-6 Luna'da. */
export function locative(name) {
  const vowel = name.toLocaleLowerCase('tr').match(/[aıoueiöü]/g)?.at(-1)
  return `${name}'${/[fstkçşhp]$/i.test(name) ? 't' : 'd'}${'aıou'.includes(vowel) ? 'a' : 'e'}`
}
