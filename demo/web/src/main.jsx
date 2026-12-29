import { createRoot } from 'react-dom/client'
import { useEffect, useState } from 'react'
import { GlassButton } from '@/components/liquid-glass'
import { applyChanges, askModel, getSetup } from './api'
import { ChatBody, ChatForm } from './Chat'
import { text } from './content'
import { Cost } from './Cost'
import { Left } from './Left'
import { MODELS } from './models'
import { Month } from './Month'
import { EMPTY, STEPS, toProfile } from './ProfileForm'
import { ProgramActions, ProgramBody } from './Program'
import './styles.css'

const replyOf = (a) => (a?.status === 'done' ? text(a.data.json?.reply) : '')
const isPending = (a) => a?.status === 'pending'

/** Modele giden konuşma: her sorunun seçili modeldeki cevabı, yoksa cevaplayan başka modelinki. */
function historyOf(turns, model) {
  return turns.flatMap((t) => {
    const reply = replyOf(t.answers[model]) || Object.values(t.answers).map(replyOf).find(Boolean)
    return reply ? [{ role: 'user', content: t.message }, { role: 'assistant', content: reply }] : []
  })
}

function Demo({ setup }) {
  const about = (p) => `${p.age} yaş, ${setup.labels.goal[p.goal]}, haftada ${p.days_per_week} gün`
  const first = setup.profiles[0]
  const [tab, setTab] = useState('chat')
  const [model, setModel] = useState('trained')
  const [period, setPeriod] = useState('bugun')
  // Sohbet: kiminle, hangi programla, hangi sorular. `base` hazır profilin kimliği, sıfırdan profilde null.
  const [person, setPerson] = useState({ base: first.id, profile: first.profile })
  const [activeProgram, setActiveProgram] = useState(first.active_program)
  const [turns, setTurns] = useState([])
  // Program: profil seçimi (`step` null değilse sıfırdan görüşmenin adımı) ve son üretim.
  const [picker, setPicker] = useState({ pick: first.id, step: null, draft: EMPTY })
  const [run, setRun] = useState(null)

  // Bir soru ya da program, modellerden gelen cevaplarıyla: { id, answers: { model: { status, data | error, speech } } }
  const patch = (id, change) => {
    const on = (item) => (item?.id === id ? { ...item, ...change(item) } : item)
    setTurns((ts) => ts.map(on))
    setRun(on)
  }
  const patchAnswer = (id, m, change) => patch(id, (t) => ({ answers: { ...t.answers, [m]: { ...t.answers[m], ...change } } }))
  const measured = (id, m, engine, tl) => patch(id, (t) => ({ answers: { ...t.answers, [m]: { ...t.answers[m], speech: { ...t.answers[m].speech, [engine]: tl } } } }))

  async function ask(path, item, m) {
    patchAnswer(item.id, m, { status: 'pending', since: Date.now(), error: null })
    try {
      patchAnswer(item.id, m, { status: 'done', data: await askModel(path, { model: m, ...item.request }) })
    } catch (e) {
      patchAnswer(item.id, m, { status: 'error', error: e.message })
    }
  }

  function send(message) {
    // Program ve geçmiş soruyla birlikte saklanır: aynı soru başka modele sorulunca ikisi de aynı girdiyi görür.
    const request = { ...person, message, history: historyOf(turns, model), active_program: activeProgram }
    const turn = { id: crypto.randomUUID(), message, program: activeProgram, request, answers: {}, decision: null }
    setTurns([...turns, turn])
    ask('chat', turn, model)
  }

  async function apply(id, m, changes) {
    setActiveProgram(await applyChanges(activeProgram, changes))
    patch(id, () => ({ decision: m }))
  }

  function create(request) {
    const item = { id: crypto.randomUUID(), label: about(request.profile), request, answers: {} }
    setRun(item)
    ask('program', item, model)
  }

  function startChat(who, program) {
    setPerson({ base: who.base, profile: who.profile })
    setActiveProgram(program)
    setTurns([])
    setTab('chat')
  }

  const picked = setup.profiles.find((p) => p.id === picker.pick)
  const toStep = (step) => setPicker((p) => ({ ...p, step }))
  const nextStep = () => (picker.step < STEPS.length - 1 ? toStep(picker.step + 1) : create({ base: null, profile: toProfile(picker.draft) }))

  // İki yerel model belleğe birlikte sığmaz, iki iş de birbirinin süresini uzatır: yerelde aynı anda tek iş.
  const chatBusy = Object.values(turns.at(-1)?.answers ?? {}).some(isPending)
  const localWork = [turns.at(-1), run].flatMap((item) => Object.entries(item?.answers ?? {})).find(([m, a]) => MODELS[m].local && isPending(a))
  const blockedBy = (m) => (MODELS[m].local && localWork ? `Önce ${MODELS[localWork[0]].name.toLocaleLowerCase('tr')} modelin işi bitsin` : null)
  const item = tab === 'chat' ? turns.at(-1) : run
  const blocked = isPending(item?.answers[model]) ? null : blockedBy(model)

  return (
    <main className="grid min-h-dvh lg:h-dvh lg:grid-cols-[minmax(0,1.18fr)_minmax(0,1fr)] lg:overflow-clip">
      <Left tab={tab} setTab={setTab} about={tab === 'chat' ? about(person.profile) : run?.label} model={model} setModel={setModel} blocked={blocked}
        footer={tab === 'chat' ? <ChatForm disabled={chatBusy || !!blocked} onSend={send} />
          : <ProgramActions model={model} picker={picker} run={run} blocked={blocked} chatBusy={chatBusy}
              onStart={() => toStep(0)} onBack={() => toStep(picker.step === 0 ? null : picker.step - 1)}
              onCreate={() => create({ base: picked.id, profile: picked.profile })} onAsk={(m) => ask('program', run, m)}
              onChatCurrent={() => startChat({ base: picked.id, profile: picked.profile }, picked.active_program)}
              onUse={(program) => startChat(run.request, program)} onReset={() => { setRun(null); toStep(null) }} />}>
        {tab === 'chat'
          ? <ChatBody setup={setup} person={person} program={activeProgram} model={model} turns={turns} blockedBy={blockedBy} onSend={send}
              onAsk={(id, m) => ask('chat', turns.find((t) => t.id === id), m)} onApply={apply} onDecline={(id) => patch(id, () => ({ decision: 'declined' }))} onMeasured={measured} />
          : <ProgramBody setup={setup} model={model} picker={picker} setPicker={setPicker} setDraft={(f) => setPicker((p) => ({ ...p, draft: f(p.draft) }))} run={run} onNext={nextStep} onMeasured={measured} />}
      </Left>
      <div className="grid min-h-0 grid-rows-[minmax(min-content,1fr)_auto] overflow-auto">
        <Cost cost={setup.cost} kind={tab} item={item} model={model} period={period} setPeriod={setPeriod} />
        <Month cost={setup.cost} period={period} />
      </div>
    </main>
  )
}

function App() {
  const [setup, setSetup] = useState(null)
  const [error, setError] = useState(null)
  const load = () => { setError(null); getSetup().then(setSetup, (e) => setError(e.message)) }
  useEffect(load, [])
  if (setup) return <Demo setup={setup} />
  return <main className="p-12 text-[19px]">{error ? <><p role="alert">{error}</p><GlassButton material="tinted" className="mt-4 bg-ink text-white" onClick={load}>Tekrar dene</GlassButton></> : <p className="text-ink/60">Açılıyor.</p>}</main>
}

createRoot(document.getElementById('root')).render(<App />)
