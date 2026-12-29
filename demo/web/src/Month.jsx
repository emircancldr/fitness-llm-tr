import { useState } from 'react'
import { RangeSlider } from '@/components/liquid-glass/controls/RangeSlider'
import { decimal, number, tl } from './format'

function Bar({ label, value, max, color }) {
  return (
    <div className="grid grid-cols-[3rem_minmax(0,1fr)_6.5rem] items-center gap-3 sm:grid-cols-[5rem_minmax(0,1fr)_7.5rem] sm:gap-4">
      <span className="text-[15px]">{label}</span>
      <span className="h-7"><span className="block h-full transition-[width] duration-300 motion-reduce:transition-none" style={{ width: `${Math.max(0.6, (value / max) * 100)}%`, background: color }} /></span>
      <span className="wide text-right text-[22px] font-semibold tracking-tight">{tl(value)}</span>
    </div>
  )
}

/** Aylık karşılaştırma: rapordaki maliyet modelinin (cost/cost_model.py) hazır tablosu. Cihaz bedeli yalnız burada görünür. */
export function Month({ cost, period }) {
  const [users, setUsers] = useState(1000)
  const m = cost.months.find((x) => x.users === users)
  const cloud = m.cloud[period], payback = m.payback[period]
  const max = Math.max(cloud, m.local)
  const { chat, program, speech } = cost.usage
  return (
    <section data-theme="dark" className="overflow-clip bg-ink px-6 py-6 text-white lg:px-10">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="text-[17px] font-semibold">{number(users)} aktif kullanıcı, bir ay</h2>
        <p className="text-[13px] text-white/65">Kişi başı {chat} mesaj, {program} program, {speech} sesli okuma</p>
      </div>
      <div className="mt-4 grid gap-2.5">
        <Bar label="Bulut" value={cloud} max={max} color="#ffffff" />
        <Bar label="Yerel" value={m.local} max={max} color="#ffc629" />
      </div>
      <p className="mt-4 text-[15px] text-white/80">
        {m.devices === 1 ? 'Mac mini' : `${m.devices} Mac mini`} {tl(m.invest)}. {payback && payback <= cost.life_months ? `${decimal(payback)} ayda kendini ödüyor.` : `Bu kullanıcı sayısında ${cost.life_months} ayda kendini ödemiyor.`}
      </p>
      <div className="mt-3 [&>*]:!max-w-none"
        ref={(el) => el?.querySelector('input')?.setAttribute('aria-label', 'Aktif kullanıcı sayısı')} /* bileşen yalnız görünen etiket kabul ediyor */>
        <RangeSlider label="" showValue={false} theme="dark" color="#ffc629" min={100} max={5000} step={100} value={users} onChange={setUsers} />
      </div>
    </section>
  )
}
