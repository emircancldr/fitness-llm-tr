import { useEffect, useRef } from 'react'
import { GlassButton } from '@/components/liquid-glass'
import { isProgram, list, spoken, text } from './content'
import { number, upperFirst } from './format'
import { keepFocus, scrollTo } from './Left'
import { MODELS } from './models'
import { FORM_ID, ProfileForm, STEPS } from './ProfileForm'
import { Speech } from './Speech'
import { DARK, Disclosure, MUTED, Status, TITLE, Waiting, WHITE } from './Status'

const INTENSITY = { zone2: 'rahat tempo', moderate: 'orta tempo', interval: 'aralıklı', recovery_walk: 'toparlanma yürüyüşü' }

/** Profil seçimi: hazır üç profil ya da sıfırdan görüşme. */
function Picker({ people, pick, onPick }) {
  const row = (id, label) => (
    <button key={id} type="button" aria-pressed={pick === id} onClick={() => onPick(id)} className="flex w-full cursor-pointer items-center gap-4 border-t border-ink/15 py-4 text-left text-[19px] leading-[1.4]">
      <span aria-hidden className={`size-3 shrink-0 rounded-full border-2 border-ink ${pick === id ? 'bg-ink' : ''}`} />
      <span className={pick === id ? 'font-semibold' : ''}>{label}</span>
    </button>
  )
  const chosen = people.find((p) => p.id === pick)
  return (
    <>
      <h2 className={TITLE}>Program kimin için?</h2>
      <div className="mt-9 border-b border-ink/15">
        {people.map((p) => row(p.id, p.label.replaceAll(' · ', ', ')))}
        {row('new', 'Sıfırdan')}
      </div>
      {chosen ? (
        <Disclosure key={pick} className="mt-6" summary="Modelin gördüğü geçmiş">
          <p className="wrap-anywhere whitespace-pre-wrap">{chosen.history}</p>
        </Disclosure>
      ) : <p className={`mt-6 ${MUTED}`}>Beş kısa adımda profilini gir. Geçmişi olmayan yeni bir kullanıcı gibi başlarsın.</p>}
    </>
  )
}

const LINE = 'border-t border-ink/15 py-3'

function Plan({ json, names }) {
  const name = (id) => names[id] ?? String(id ?? '')
  const loaded = json.days.some((d) => list(d?.exercises).some((e) => typeof e?.weight_kg === 'number'))
  const cardio = list(json.cardio_plan), changes = list(json.changes_from_previous).map(text).filter(Boolean)
  return (
    <div className="mt-11 grid gap-11">
      {json.days.map((d, i) => (
        <section key={i}>
          <h3 className="mb-3 text-[19px] font-semibold">{text(d?.day_label) || `${i + 1}. gün`}</h3>
          <ul className="border-b border-ink/15">
            {list(d?.exercises).map((e, k) => (
              <li key={k} className={`grid ${loaded ? 'grid-cols-[1fr_4.5rem_5rem]' : 'grid-cols-[1fr_4.5rem]'} items-baseline gap-4 ${LINE}`}>
                <span className="wide text-[17px] font-semibold tracking-[-0.01em]">{name(e?.exercise_id)}</span>
                <span className="text-right text-[17px]">{String(e?.sets ?? '?')} × {String(e?.reps ?? '?')}</span>
                {loaded && <span className="text-right text-[17px] text-ink/60">{typeof e?.weight_kg === 'number' && `${number(e.weight_kg)} kg`}</span>}
              </li>
            ))}
          </ul>
        </section>
      ))}
      {cardio.length > 0 && (
        <section>
          <h3 className="mb-3 text-[19px] font-semibold">Kardiyo</h3>
          <ul className="border-b border-ink/15">
            {cardio.map((c, i) => (
              <li key={i} className={LINE}>
                <div className="flex items-baseline justify-between gap-4 text-[17px]"><span className="font-semibold">{name(c?.cardio_exercise_id)}</span><span className="text-right whitespace-nowrap">{String(c?.duration_min ?? '?')} dk</span></div>
                <p className={`mt-1 ${MUTED}`}>{[text(c?.schedule_label), INTENSITY[c?.intensity]].filter(Boolean).join(', ')}{text(c?.notes) && `. ${text(c.notes)}`}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {changes.length > 0 && (
        <section>
          <h3 className="mb-3 text-[19px] font-semibold">Önceki programa göre değişenler</h3>
          <ul className="border-b border-ink/15 text-[17px] leading-[1.5]">{changes.map((c, i) => <li key={i} className={LINE}>{c}</li>)}</ul>
        </section>
      )}
    </div>
  )
}

function Result({ run, model, setup, onMeasured }) {
  const answer = run.answers[model]
  if (answer?.status !== 'done') {
    return (
      <>
        <h2 className={TITLE}>{upperFirst(run.label)}</h2>
        {answer?.status === 'pending' && <Waiting since={answer.since} what="Program" usual={model === 'trained' && setup.cost.average.program.seconds} />}
        {answer?.status === 'error' && <p role="alert" className="mt-9 text-[19px] leading-[1.6]">{answer.error}</p>}
        {!answer && <p className={`mt-9 ${MUTED}`}>Bu profil için {MODELS[model].to} henüz program yaptırılmadı.</p>}
      </>
    )
  }
  const { data } = answer, { json } = data
  const valid = isProgram(json)
  return (
    <>
      <h2 className={TITLE}>{(valid && text(json.program_name)) || upperFirst(run.label)}</h2>
      <Status data={data} valid={valid} />
      {valid && <>
        <p className="mt-3 text-[19px] leading-[1.6] text-pretty">{text(json.rationale)}</p>
        {text(json.cycle_review) && <p className={`mt-4 leading-[1.6] text-pretty ${MUTED}`}>{text(json.cycle_review)}</p>}
        {spoken(json) && <Speech text={spoken(json)} onMeasured={onMeasured} />}
        <Plan json={json} names={setup.names} />
      </>}
    </>
  )
}

export function ProgramBody({ setup, model, picker, setPicker, setDraft, run, onNext, onMeasured }) {
  const top = useRef(null)
  const view = run ? run.id : picker.step
  const status = run?.answers[model]?.status
  useEffect(() => scrollTo(top.current, 0), [view, model])
  useEffect(() => keepFocus(top.current), [view, status])
  return (
    <div ref={top} tabIndex={-1} className="outline-none">
      {run ? <Result key={model} run={run} model={model} setup={setup} onMeasured={(engine, tl) => onMeasured(run.id, model, engine, tl)} />
        : picker.step === null ? <Picker people={setup.profiles} pick={picker.pick} onPick={(pick) => setPicker((p) => ({ ...p, pick }))} />
        : <ProfileForm draft={picker.draft} setDraft={setDraft} step={picker.step} labels={setup.labels} onNext={onNext} />}
    </div>
  )
}

export function ProgramActions({ model, picker, run, blocked, chatBusy, onBack, onStart, onCreate, onAsk, onChatCurrent, onUse, onReset }) {
  const main = (label, props) => <GlassButton size="lg" material="tinted" className={DARK} {...props}>{label}</GlassButton>
  const side = (label, props) => <GlassButton size="lg" material="tinted" className={WHITE} {...props}>{label}</GlassButton>
  if (!run && picker.step !== null) {
    const last = picker.step === STEPS.length - 1
    return <>{main(last ? 'Program oluştur' : 'İleri', { key: 'next', type: 'submit', form: FORM_ID, disabled: last && !!blocked })}{side('Geri', { key: 'back', onClick: onBack })}</>
  }
  if (!run) {
    if (picker.pick === 'new') return main('Başla', { key: 'start', onClick: onStart })
    return <>{main('Program oluştur', { key: 'create', disabled: !!blocked, onClick: onCreate })}{side('Mevcut programıyla sohbet et', { key: 'chat', disabled: chatBusy, onClick: onChatCurrent })}</>
  }
  const answer = run.answers[model]
  const pending = Object.values(run.answers).some((a) => a.status === 'pending')
  const reset = side('Başka profil', { key: 'reset', disabled: pending, onClick: onReset })
  if (answer?.status === 'pending') return reset
  if (answer?.status === 'done') {
    if (answer.data.active_program) return <>{main('Bu programla sohbete geç', { key: 'use', disabled: chatBusy, onClick: () => onUse(answer.data.active_program) })}{reset}</>
    return <>{reset}<p className={`self-center ${MUTED}`}>Kurallara uymadığı için sohbette kullanılamaz.</p></>
  }
  return <>{main(answer ? 'Tekrar dene' : `Programı ${MODELS[model].to} yaptır`, { key: 'ask', disabled: !!blocked, onClick: () => onAsk(model) })}{reset}</>
}
