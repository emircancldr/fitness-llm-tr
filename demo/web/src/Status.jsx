import { useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowDown01Icon } from '@hugeicons/core-free-icons'
import { day, decimal, upperFirst } from './format'

export const MUTED = 'text-[15px] text-ink/60'
export const TITLE = 'text-[clamp(24px,2.35vw,36px)] leading-[1.18] font-semibold tracking-[-0.02em] text-balance'
export const DARK = 'bg-ink text-white', WHITE = 'border border-ink/15 bg-white text-ink'

const TOOLS = {
  get_active_program: 'programına baktı',
  get_training_history: 'antrenman geçmişine baktı',
  analyze_progress: 'gelişimini hesapladı',
  get_body_state: 'kilo ve ölçülerine baktı',
  get_nutrition_summary: 'beslenme özetine baktı',
  get_data_quality: 'kayıtlarının eksiğine baktı',
}

export function Waiting({ since, what = 'Cevap', usual }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(t)
  }, [])
  return (
    <div className={`mt-9 flex items-center gap-3 ${MUTED}`}>
      <span aria-hidden className="size-2.5 animate-pulse rounded-full bg-ink motion-reduce:animate-none" />
      <p>{what} yazılıyor, {Math.floor(Math.max(0, now - since) / 1000)} saniye oldu.{usual && ` Genelde ${Math.round(usual)} saniye sürüyor.`}</p>
    </div>
  )
}

export function Disclosure({ summary, children, className = '' }) {
  return (
    <details className={`group ${className}`}>
      <summary className={`inline-flex cursor-pointer list-none items-center gap-1.5 [&::-webkit-details-marker]:hidden ${MUTED}`}>
        <span>{summary}</span>
        <HugeiconsIcon icon={ArrowDown01Icon} className="size-4 shrink-0 group-open:rotate-180" />
      </summary>
      <div className="mt-3 grid gap-4 border-l-2 border-ink/15 pl-4 text-[14px] leading-[1.5]">{children}</div>
    </details>
  )
}

const Block = ({ title, children }) => <div><p className="font-semibold">{title}</p><div className="mt-1 wrap-anywhere whitespace-pre-wrap">{children}</div></div>

/** Ne yaptı, ne kadar sürdü, kurallara uydu mu. Açılınca gerçek araç çağrıları (sohbette) ve modelin yazdığı ham metin. */
export function Status({ data, valid }) {
  const { tools } = data
  const did = tools && [...new Set(tools.map((t) => TOOLS[t.name] ?? `${t.name} aracını çağırdı`))]
  const time = `${decimal(data.seconds)} saniyede`
  const work = !tools ? `${upperFirst(time)} yazdı.` : did.length ? `${upperFirst(did.join(', '))}, ${time} cevapladı.` : `Hiçbir kayda bakmadan ${time} cevapladı.`
  const verdict = !valid ? `Geçerli bir ${tools ? 'cevap' : 'program'} üretemedi.` : data.ok ? 'Bütün kurallara uyuyor.' : `${data.errors.length} kurala uymuyor.`
  return (
    <Disclosure className="mt-9" summary={<>
      {data.recorded_at && <strong className="text-ink">Kayıttan, {day(data.recorded_at)}. </strong>}
      {work} <span className={data.ok && valid ? '' : 'font-semibold text-ink'}>{verdict}</span>
    </>}>
      {data.errors.length > 0 && <Block title="Uymadığı kurallar">{data.errors.join('\n')}</Block>}
      {tools && <Block title="Araç çağrıları">{tools.length ? tools.map((t) => `${t.name} ${t.arguments}`).join('\n') : 'Yok'}</Block>}
      <Block title="Ham cevap">{data.raw || 'Boş'}</Block>
    </Disclosure>
  )
}
