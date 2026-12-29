import { useEffect, useState } from 'react'
import { GlassCard, GlassTabs } from '@/components/liquid-glass'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import { spoken } from './content'
import { cloudModel, locative, number, tl } from './format'
import { MODELS, PERIODS } from './models'

const KIND = {
  chat: { title: 'Bu mesajın maliyeti', one: 'mesaj', text: 'Cevap metni', many: 'Bu mesajı 1.000 kişi atsa' },
  program: { title: 'Bu programın maliyeti', one: 'program', text: 'Program metni', many: 'Bu programı 1.000 kişi istese' },
}
const PER_ROW = 120, MAX_ROWS = 8

/** Bitmiş cevap ya da null. */
const done = (item, model) => (item?.answers[model]?.status === 'done' ? item.answers[model] : null)
const length = (answer) => spoken(answer?.data.json).length

/** İki tarafın bu mesajdaki (ya da programdaki) maliyeti: iş o modele yaptırıldıysa ölçülen, yaptırılmadıysa rapordaki ortalama. */
function sides(cost, average, item, model, period) {
  const localModel = MODELS[model].local ? model : done(item, 'trained') || !done(item, 'base') ? 'trained' : 'base'
  const l = done(item, localModel), c = done(item, 'gpt41mini')
  const lChars = length(l) || length(c), cChars = length(c) || length(l)
  const heard = l?.speech?.yazgi
  return {
    chars: lChars,
    local: { measured: !!l, text: l ? l.data.cost.tl[period] : average.local, voice: heard ? heard[period] : lChars * cost.speech_per_char.local, heard: !!heard },
    cloud: { measured: !!c, text: c ? c.data.cost.tl[period] : average.cloud[period], voice: cChars * cost.speech_per_char.cloud[period] },
  }
}

/** Cevap yazılırken artan maliyet: geçen süre x cihazın en yüksek gücü x tarife (saniye başı TL sunucudan gelir). */
function Live({ since, rate, times = 1 }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(t)
  }, [])
  return tl((Math.max(0, now - since) / 1000) * rate * times)
}

// Her çizgi, yerel modelin bu mesajı için ödenen para. Bulut tarafı aynı ölçekte dizilir.
function Plates({ count, rows, color }) {
  return (
    <div className="flex h-full flex-col gap-1.5" role="img" aria-label={`Bulutta ${count} katı`}>
      {Array.from({ length: rows }, (_, r) => (
        <div key={r} className="grid min-h-0 flex-1" style={{ gridTemplateColumns: `repeat(${PER_ROW}, 1fr)` }}>
          {Array.from({ length: Math.min(PER_ROW, count - r * PER_ROW) }, (_, i) => <span key={i} className="h-full w-[62%] rounded-[1px]" style={{ background: color }} />)}
        </div>
      ))}
    </div>
  )
}

function sentence({ one, m, model, period, pending, s, local, cloud, ratio, cloudName }) {
  const average = !s.local.measured || !s.cloud.measured
  if (!m.local) {
    const lead = pending ? '' : s.cloud.measured ? (period === 'bugun' ? '' : `Aynı token sayısı, ${cloudName} fiyatıyla. `) : period === 'bugun' ? `Ortalama bir ${one}. ` : `Ortalama bir ${one}, ${cloudName} fiyatıyla. `
    return `${lead}Yerel modelde ${s.local.measured ? '' : 'ortalama '}${tl(local)}.`
  }
  const lead = pending ? 'Şu ana kadarki elektrik.'
    : s.local.measured ? `${m.name} modelin ${average ? 'elektriği' : 'harcadığı elektrik'}.`
    : model === 'trained' ? `Ortalama bir ${one}.` : 'Eğitilmiş model ortalaması.'
  return `${lead} ${locative(cloudName)} ${s.cloud.measured ? '' : 'ortalama '}${tl(cloud)}, yani ${average ? 'yaklaşık ' : ''}${number(ratio)} katı.`
}

const ROW = 'grid grid-cols-[1fr_auto_4.5rem] gap-x-3 sm:grid-cols-[1fr_auto_7.5rem] sm:gap-x-8'
const LINE = `${ROW} border-t border-current/25 py-2.5 text-[15px]`
const MID = 'w-20 text-right sm:w-24'

/** `item`: son soru ya da son program; `kind`: chat | program. */
export function Cost({ cost, kind, item, model, period, setPeriod }) {
  const [withVoice, setWithVoice] = useState(false)
  const m = MODELS[model], k = KIND[kind], average = cost.average[kind]
  const s = sides(cost, average, item, model, period)
  const voice = withVoice && s.chars > 0
  const total = (x) => x.text + (voice ? x.voice : 0)
  const local = total(s.local), cloud = total(s.cloud)
  const ratio = Math.max(1, Math.round(cloud / local))
  const rows = Math.min(MAX_ROWS, Math.ceil(ratio / PER_ROW))
  const pending = item?.answers[model]?.status === 'pending' ? item.answers[model] : null
  const live = pending && m.local ? { since: pending.since, rate: average.local / average.seconds } : null
  const waiting = pending && !m.local
  const head = (label, measured) => `${label}${measured ? '' : ', ortalama'}`
  return (
    <section aria-label="Maliyet" data-theme={m.local ? 'light' : 'dark'} className={`${m.field} ${m.fg} relative isolate flex min-h-0 flex-col px-6 pt-5 pb-7 lg:px-10`}>
      <div className="flex h-10 items-center justify-between gap-4">
        <h2 className="text-[17px] font-semibold">{k.title}</h2>
        <GlassTabs aria-label="Fiyat dönemi" value={period} onValueChange={setPeriod} options={PERIODS} />
      </div>

      <p className="wide mt-5 flex h-[1em] items-center text-[clamp(56px,8.1vw,136px)] leading-none font-semibold tracking-[-0.03em] whitespace-nowrap">
        {live ? <Live {...live} /> : waiting ? <span className="text-[0.5em]">Hesaplanıyor</span> : tl(m.local ? local : cloud)}
      </p>
      <p className="mt-3 text-[17px] lg:text-[clamp(14px,1.03vw,17px)]">{sentence({ one: k.one, m, model, period, pending, s, local, cloud, ratio, cloudName: cloudModel(cost.cloud_names[period]) })}</p>

      <div className="relative isolate mt-7 flex min-h-[140px] [@media(max-height:890px)]:min-h-[90px] flex-1 gap-8 lg:gap-12">
        <div className="flex w-10 shrink-0 flex-col">
          <div className="min-h-0 flex-1"><span className="block w-[3.5px] rounded-[1px]" style={{ background: m.line, height: `calc((100% - ${(rows - 1) * 6}px) / ${rows})` }} /></div>
          <p className="mt-2 text-[15px]">Yerel</p>
        </div>
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="min-h-0 flex-1"><Plates count={ratio} rows={rows} color={m.line} /></div>
          <p className="mt-2 text-[15px]">Bulut</p>
        </div>
        {/* Cam, arkasının fotoğrafını çeker: arkası değişince yeniden kurulmalı. */}
        <GlassCard key={`${kind} ${model} ${period} ${voice} ${ratio}`} data-theme="light" surface="liquid" tint={0.68} blur={0.6} className="wide absolute top-[calc(50%-14px)] left-[58%] -translate-1/2 rounded-full px-6 py-3 text-ink sm:px-9 sm:py-4">
          <span className="text-[30px] leading-none font-bold tracking-[-0.04em] whitespace-nowrap sm:text-[44px]">{number(ratio)} kat</span>
        </GlassCard>
      </div>

      <div className="mt-6 flex items-center justify-between">
        <h3 className="text-[15px] font-semibold">Döküm</h3>
        <Switch label="Sesli okumayı da say" labelSide="left" size="sm" color="#141412" theme={m.local ? 'light' : 'dark'} checked={withVoice} onChange={setWithVoice} />
      </div>
      <div className="num mt-3">
        <div className={`${ROW} pb-2 text-[13px]`}><span /><span className={`${MID} whitespace-nowrap [direction:rtl]`}><bdi>{head('Yerel', s.local.measured || live)}</bdi></span><span className="text-right whitespace-nowrap">{head('Bulut', s.cloud.measured || waiting)}</span></div>
        <div className={LINE}><span>{k.text}</span><span className={MID}>{live ? <Live {...live} /> : tl(s.local.text)}</span><span className="text-right">{waiting ? '…' : tl(s.cloud.text)}</span></div>
        <div className={LINE}><span>Sesli okuma{s.chars > 0 && !s.local.heard && <span className="text-[13px] opacity-75">, yerelde ortalama hızla</span>}</span><span className={MID}>{s.chars ? tl(s.local.voice) : '–'}</span><span className="text-right">{s.chars ? tl(s.cloud.voice) : '–'}</span></div>
        <div className={`${LINE} font-semibold`}><span>{k.many}</span><span className={MID}>{live ? <Live {...live} times={1000} /> : tl(local * 1000)}</span><span className="text-right">{waiting ? '…' : tl(cloud * 1000)}</span></div>
      </div>
    </section>
  )
}
