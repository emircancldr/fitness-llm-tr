// Model çıktısı bozuk da gelebilir (eğitimsiz modelde sık): ekrana giden her alan buradan geçer.
export const list = (x) => (Array.isArray(x) ? x : [])
export const text = (x) => (typeof x === 'string' ? x.trim() : '')

export const isProgram = (json) => list(json?.days).length > 0

/** Sesli okunan metin: sohbette cevabın kendisi, programda gerekçe ve değişiklikler. */
export function spoken(json) {
  if (!isProgram(json)) return text(json?.reply)
  return [json.rationale, ...list(json.changes_from_previous)].map(text).filter(Boolean).map((s) => (/[.!?]$/.test(s) ? s : `${s}.`)).join(' ')
}
