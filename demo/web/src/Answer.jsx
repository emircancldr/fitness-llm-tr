import { useEffect, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowRight02Icon } from '@hugeicons/core-free-icons'
import { GlassButton } from '@/components/liquid-glass'
import { list, text } from './content'
import { keepFocus } from './Left'
import { MODELS } from './models'
import { Speech } from './Speech'
import { DARK, MUTED, Status, Waiting, WHITE } from './Status'

const valid = (c) => c?.type === 'swap_exercise' || (c?.type === 'replace_day_exercises' && Array.isArray(c.next_exercise_ids))

/** Öneriyi "çıkan → giren" satırlarına çevirir. */
function moves(change, day) {
  if (change.type === 'swap_exercise') return [[change.remove_exercise_id, change.add_exercise_id]]
  const old = list(day?.exercises).map((e) => e.exercise_id)
  const out = old.filter((id) => !change.next_exercise_ids.includes(id)), add = change.next_exercise_ids.filter((id) => !old.includes(id))
  return Array.from({ length: Math.max(out.length, add.length) }, (_, i) => [out[i], add[i]])
}

function Proposal({ changes, turn, names, model, latest, allowed, onApply, onDecline }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const name = (id) => names[id] ?? id
  const decision = turn.decision
  const outcome = useRef(null)
  useEffect(() => { if (decision) keepFocus(outcome.current) }, [decision])
  async function apply() {
    setBusy(true)
    setError(null)
    try {
      await onApply(changes)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="mt-9 border-y border-ink/15 py-6">
      {changes.map((c, i) => {
        const day = turn.program?.days.find((d) => d.day_id === c.day_id)
        const rows = moves(c, day)
        return (
          <div key={i} className={i ? 'mt-5' : ''}>
            <p className={MUTED}>{day ? `${day.day_label} gününde değişecek` : 'Programda değişecek'}</p>
            {rows.length === 0 && <p className="mt-2 text-[19px]">Yalnız hareketlerin sırası değişiyor.</p>}
            {rows.map(([out, add], k) => (
              <div key={k} className="wide mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[clamp(20px,1.7vw,27px)] font-semibold tracking-[-0.02em]">
                {out && <del className="text-ink/45 decoration-2">{name(out)}</del>}
                {out && add && <HugeiconsIcon icon={ArrowRight02Icon} className="size-6" />}
                {add && <ins className="no-underline">{name(add)}</ins>}
              </div>
            ))}
          </div>
        )
      })}
      <div ref={outcome} tabIndex={-1} className="mt-5 outline-none" aria-live="polite">
        {decision ? <p className={MUTED}>{decision === 'declined' ? 'Program değişmedi.' : decision === model ? 'Programa uygulandı. Sonraki mesajda koç yeni programı görecek.' : `Bu soruda uygulanan öneri: ${MODELS[decision].full}.`}</p>
          : !allowed ? <p className={MUTED}>Kurallara uymadığı için uygulanamaz.</p>
          : latest && (
            <div className="flex gap-2.5">
              <GlassButton material="tinted" className={DARK} disabled={busy} onClick={apply}>Programa uygula</GlassButton>
              <GlassButton material="tinted" className={WHITE} disabled={busy} onClick={onDecline}>Kalsın</GlassButton>
            </div>
          )}
        {error && <p role="alert" className="mt-3 text-[15px]">{error}</p>}
      </div>
    </div>
  )
}

export function Answer({ answer, model, turn, names, latest, blocked, onAsk, onApply, onDecline, onMeasured }) {
  if (!answer) {
    return (
      <div className="mt-9">
        <GlassButton material="tinted" className={DARK} disabled={!!blocked} onClick={onAsk}>Bu soruyu {MODELS[model].to} sor</GlassButton>
        {blocked && <p className={`mt-3 ${MUTED}`}>{blocked}</p>}
      </div>
    )
  }
  if (answer.status === 'pending') return <Waiting since={answer.since} />
  if (answer.status === 'error') {
    return (
      <div className="mt-9" role="alert">
        <p className="text-[19px] leading-[1.6]">{answer.error}</p>
        <GlassButton material="tinted" className={`mt-4 ${WHITE}`} disabled={!!blocked} onClick={onAsk}>Tekrar dene</GlassButton>
      </div>
    )
  }
  const { data } = answer
  const reply = text(data.json?.reply)
  const changes = list(data.json?.proposed_changes).filter(valid)
  return (
    <>
      <Status data={data} valid={!!reply} />
      {reply && <p className="mt-3 text-[19px] leading-[1.6] text-pretty">{reply}</p>}
      {reply && changes.length > 0 && <Proposal changes={changes} turn={turn} names={names} model={model} latest={latest} allowed={data.ok} onApply={onApply} onDecline={onDecline} />}
      {reply && latest && <Speech text={reply} onMeasured={onMeasured} />}
    </>
  )
}
