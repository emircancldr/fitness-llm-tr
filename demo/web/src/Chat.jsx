import { useEffect, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowUp02Icon } from '@hugeicons/core-free-icons'
import { GlassButton } from '@/components/liquid-glass'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { Answer } from './Answer'
import { upperFirst } from './format'
import { keepFocus, scrollTo } from './Left'
import { MODELS } from './models'
import { MUTED, TITLE } from './Status'

/** "Push-Up" satır sonunda bölünmesin: tirenin iki yanına görünmez birleştirici koyar. */
const keepHyphens = (s) => s.replace(/(?<=\p{L})-(?=\p{L})/gu, '\u2060-\u2060')

/** Boş sohbetteki sorular: kişinin programından, geçmişinden, sakatlığından ve hedefinden. */
function examples({ base, profile }, program, { names, labels }) {
  const injury = profile.injuries[0]
  const day = program?.days[0], swap = day?.exercises[1]
  return [
    swap && `${day.day_label.split(' · ')[0]} gününden ${names[swap.exercise_id]} hareketini çıkarıp yerine uygun bir hareket koyar mısın?`,
    base ? 'Son haftalarda gelişimim nasıl gidiyor?' : 'Bu programa ilk hafta nasıl başlamalıyım?',
    injury ? `${upperFirst(labels.injury[injury])} hassasiyetim var, programımda dikkat etmem gereken bir hareket var mı?`
      : base && profile.goal === 'lose_weight' ? 'Kilo hedefime yaklaşıyor muyum?' : 'Kardiyoyu antrenman günlerime nasıl yerleştireyim?',
  ].filter(Boolean)
}

export function ChatBody({ setup, person, program, model, turns, blockedBy, onSend, onAsk, onApply, onDecline, onMeasured }) {
  const top = useRef(null)
  const last = useRef(null)
  useEffect(() => scrollTo(top.current, last.current ? last.current.offsetTop - 32 : 0), [turns.length])
  const status = turns.at(-1)?.answers[model]?.status
  useEffect(() => keepFocus(last.current), [turns.length, status])
  return (
    <div ref={top}>
      {turns.length === 0 && <>
        <p className={TITLE}>Koçuna ne sormak istersin?</p>
        <div className="mt-9 border-b border-ink/15">
          {examples(person, program, setup).map((q) => (
            <button key={q} type="button" disabled={!!blockedBy(model)} className="block w-full cursor-pointer border-t border-ink/15 py-4 text-left text-[19px] leading-[1.4] hover:text-ink/60 disabled:cursor-default disabled:text-ink/45" onClick={() => onSend(q)}>{q}</button>
          ))}
        </div>
      </>}
      {turns.map((turn, i) => {
        const latest = i === turns.length - 1
        // Eski sorular yeniden sorulmaz: seçili model cevaplamadıysa cevaplayan modelinki durur.
        const shown = latest || turn.answers[model] ? model : Object.keys(turn.answers)[0]
        return (
          <article key={turn.id} ref={latest ? last : null} tabIndex={-1} className={`outline-none ${latest ? 'lg:min-h-[100cqh]' : 'mb-16'}`}>
            <p className={latest ? TITLE : 'text-[22px] leading-[1.25] font-semibold tracking-[-0.02em] text-balance'}>{keepHyphens(turn.message)}</p>
            {!latest && shown !== model && <p className={`mt-3 ${MUTED}`}>Cevaplayan: {MODELS[shown].full}</p>}
            <Answer key={shown} answer={turn.answers[shown]} model={shown} turn={turn} names={setup.names} latest={latest} blocked={blockedBy(shown)}
              onAsk={() => onAsk(turn.id, shown)} onApply={(changes) => onApply(turn.id, shown, changes)} onDecline={() => onDecline(turn.id)} onMeasured={(engine, tl) => onMeasured(turn.id, shown, engine, tl)} />
          </article>
        )
      })}
    </div>
  )
}

export function ChatForm({ disabled, onSend }) {
  const [text, setText] = useState('')
  function submit(e) {
    e.preventDefault()
    const message = text.trim()
    if (!message || disabled) return
    setText('')
    onSend(message)
  }
  return (
    <form className="flex w-full gap-2.5" onSubmit={submit}>
      <GlassInput size="lg" aria-label="Mesaj" placeholder="Koçuna bir şey sor" clearLabel="Temizle" autoComplete="off" className="w-full flex-1" value={text} onValueChange={(v) => setText(v)} />
      <GlassButton size="lg" material="tinted" type="submit" aria-label="Gönder" disabled={disabled} className="w-12 bg-ink !px-0 text-white"><HugeiconsIcon icon={ArrowUp02Icon} /></GlassButton>
    </form>
  )
}
