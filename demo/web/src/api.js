// Sunucuyla konuşan tek yer. Hata olursa ekranda gösterilecek Türkçe cümleyle fırlatır.
const OFFLINE = 'Demo sunucusuna ulaşılamıyor. demo/app.py çalışıyor mu, bak ve tekrar dene.'

async function request(path, body) {
  let res
  try {
    res = await fetch(path, body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  } catch {
    throw new Error(OFFLINE)
  }
  if (res.ok) return res
  const detail = (await res.json().catch(() => ({}))).detail
  throw new Error(typeof detail === 'string' ? detail : `Sunucu hatası (${res.status})`)
}

/** OpenAI kitaplığının hata adını ekranda anlaşılacak cümleye çevirir. */
function explain(e, cloud, localOff) {
  if (/APIConnectionError|APITimeoutError/.test(e.message)) return new Error(cloud ? "OpenAI'ye ulaşılamıyor. İnternet bağlantısına bak ve tekrar dene." : localOff)
  if (cloud && /NotFoundError/.test(e.message)) return new Error('OpenAI bu modeli bulamadı, kapatılmış olabilir. Kaydı da yok.')
  return e
}

export const getSetup = async () => (await request('/api/setup')).json()

/** `path`: chat | program */
export async function askModel(path, body) {
  try {
    return await (await request(`/api/${path}`, body)).json()
  } catch (e) {
    throw explain(e, body.model === 'gpt41mini', 'LM Studio kapalı görünüyor. Sunucuyu açıp tekrar dene.')
  }
}

/** Önerilen değişiklikleri sırayla işler. Biri bile olmazsa hata verir, program değişmez. */
export async function applyChanges(program, changes) {
  let next = program
  for (const change of changes) next = await (await request('/api/apply', { active_program: next, change })).json()
  return next
}

const clips = new Map()

/** Aynı metin aynı motorla bir kez üretilir. */
export async function getSpeech(engine, text) {
  const key = `${engine} ${text}`
  if (clips.has(key)) return clips.get(key)
  try {
    const res = await request('/api/speech', { engine, text })
    const tl = { bugun: +res.headers.get('X-Cost-bugun'), ocak_2027: +res.headers.get('X-Cost-ocak_2027') }
    const clip = { blob: await res.blob(), seconds: +res.headers.get('X-Seconds'), recordedAt: res.headers.get('X-Recorded-At'), tl }
    clips.set(key, clip)
    return clip
  } catch (e) {
    throw explain(e, engine === 'openai', 'Ses servisi kapalı görünüyor. Servisi açıp tekrar dene.')
  }
}
