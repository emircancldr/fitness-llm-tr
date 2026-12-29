import { GlassTabs } from '@/components/liquid-glass'
import { MODELS } from './models'

/** Sol sütunun iskeleti: üstte bölüm sekmesi, ortada içerik, altta model seçimi ve o bölümün eylemleri. */
export function Left({ tab, setTab, about, model, setModel, blocked, footer, children }) {
  const m = MODELS[model]
  return (
    <section aria-label={tab === 'chat' ? 'Sohbet' : 'Program'} className="relative isolate flex min-h-0 flex-col bg-chalk">
      <header className="flex h-20 shrink-0 items-center justify-between gap-4 px-6 lg:px-12">
        <div className="flex min-w-0 items-baseline gap-3">
          <h1 className="wide text-[17px] font-bold tracking-tight whitespace-nowrap lg:text-[19px]">Antrenman koçu</h1>
          <p className="hidden truncate text-[14px] text-ink/60 sm:block">{about}</p>
        </div>
        <GlassTabs aria-label="Bölüm" value={tab} onValueChange={setTab} options={[{ value: 'chat', label: 'Sohbet' }, { value: 'program', label: 'Program' }]} />
      </header>

      <div data-scroll className="relative min-h-0 flex-1 overflow-auto px-6 pt-8 pb-44 lg:px-12 lg:[container-type:size]">
        <div className="max-w-[46rem]">{children}</div>
      </div>

      <div className="absolute inset-x-0 bottom-0 bg-linear-to-t from-chalk from-80% to-transparent px-6 pt-10 pb-6 lg:px-12 lg:pb-8">
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          <GlassTabs aria-label="Model" className={m.local ? '' : '[&_[aria-checked=true]]:!text-white'} value={model} onValueChange={setModel} highlightClassName={m.highlight}
            options={Object.entries(MODELS).map(([value, x]) => ({ value, label: x.name }))} />
          <span className="text-[14px] text-ink/60">{blocked ?? (m.local ? m.where : tab === 'chat' ? "Mesaj OpenAI'ye gidiyor" : "Profil OpenAI'ye gidiyor")}</span>
        </div>
        <div className="flex h-12 gap-2.5">{footer}</div>
      </div>
    </section>
  )
}

/** Basılan düğme ekrandan kalkınca klavye odağı sayfanın başına düşer; onu yeni içeriğe taşır. */
export function keepFocus(el) {
  if (document.activeElement === document.body) el?.focus({ preventScroll: true })
}

/** İçinde bulunduğu sol sütunu kaydırır. (scrollIntoView sayfayı da kaydırıyor.) */
export function scrollTo(el, top) {
  el?.closest('[data-scroll]').scrollTo({ top }) // değeri döndürme: yeni Chrome'da Promise, useEffect onu temizlik fonksiyonu sanıyor
}
