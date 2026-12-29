import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowDown01Icon } from '@hugeicons/core-free-icons'
import { number, upperFirst } from './format'

export const FORM_ID = 'profil'
export const EMPTY = { priority_areas: [], equipment_items: [], injuries: [] }
const INTS = ['age', 'height_cm', 'days_per_week', 'session_minutes']
const FLOATS = ['weight_kg', 'target_weight_kg', 'sleep_hours']
const OPTIONAL = ['target_weight_kg', 'cardio_preference', 'sleep_hours', 'stress_level', 'motivation', 'training_history']
const atHome = (d) => ['home', 'minimal'].includes(d.equipment_access)

/** Formdaki yazıları sunucunun beklediği türlere çevirir; boş bırakılan alan null olur. */
export function toProfile(draft) {
  const p = Object.fromEntries(OPTIONAL.map((k) => [k, null]))
  for (const [k, v] of Object.entries(draft)) p[k] = v === '' ? null : INTS.includes(k) ? parseInt(v, 10) : FLOATS.includes(k) ? parseFloat(v) : v
  if (!atHome(draft)) p.equipment_items = [] // salonda sunucu bütün ekipmanı ekler
  return p
}

const BOX = 'h-12 w-full rounded-xl border border-ink/20 bg-white px-4 text-[17px]'

function Field({ label, children }) {
  return <label className="block"><span className="mb-2 block text-[15px] font-semibold">{label}</span>{children}</label>
}

function Text({ d, set, name, label, ...rest }) {
  return <Field label={label}><input name={name} autoComplete="off" className={BOX} value={d[name] ?? ''} onChange={(e) => set(name, e.target.value)} {...rest} /></Field>
}

function Select({ d, set, name, label, options, required }) {
  return (
    <Field label={label}>
      <span className="relative block">
        <select name={name} required={required} className={`${BOX} cursor-pointer appearance-none pr-11`} value={d[name] ?? ''} onChange={(e) => set(name, e.target.value)}>
          <option value="">{required ? 'Seçin' : 'Belirtmek istemiyorum'}</option>
          {options.map(([v, t]) => <option key={v} value={v}>{upperFirst(t)}</option>)}
        </select>
        <HugeiconsIcon icon={ArrowDown01Icon} className="pointer-events-none absolute top-1/2 right-4 size-4 -translate-y-1/2" />
      </span>
    </Field>
  )
}

/** Tek seçim (radio) ya da `max` ile çoklu seçim. */
function Choices({ d, set, name, label, options, max }) {
  const many = max !== undefined
  const chosen = many ? d[name] : [d[name]]
  return (
    <fieldset>
      <legend className="mb-2 text-[15px] font-semibold">{label}{many && max < options.length && <span className="font-normal text-ink/60">, en çok {max}</span>}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map(([v, t]) => {
          const on = chosen.includes(v)
          return (
            <label key={v} className="relative">
              <input type={many ? 'checkbox' : 'radio'} name={name} value={v} required={!many} checked={on} disabled={many && !on && chosen.length >= max} className="peer absolute inset-0 cursor-pointer appearance-none rounded-full outline-none disabled:cursor-not-allowed"
                onChange={() => set(name, !many ? v : on ? chosen.filter((x) => x !== v) : [...chosen, v])} />
              <span className="pointer-events-none flex h-10 items-center rounded-full border border-ink/20 bg-white px-4 text-[15px] peer-checked:border-ink peer-checked:bg-ink peer-checked:text-white peer-focus-visible:outline-2 peer-focus-visible:outline-offset-3 peer-focus-visible:outline-ink peer-disabled:opacity-40">{upperFirst(t)}</span>
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}

function Summary({ d, labels: L }) {
  const p = toProfile(d)
  const all = (xs, names) => upperFirst(xs.map((x) => names[x]).join(', ') || 'yok')
  const rows = [
    ['Cinsiyet, yaş', `${p.gender === 'male' ? 'Erkek' : 'Kadın'}, ${p.age}`],
    ['Boy, kilo', `${p.height_cm} cm, ${number(p.weight_kg)} kg${p.target_weight_kg ? ` (hedef ${number(p.target_weight_kg)} kg)` : ''}`],
    ['Hedef', `${upperFirst(L.goal[p.goal])}, ${L.level[p.level]} seviye`],
    ['Öncelik', all(p.priority_areas, L.area)],
    ['Program', `Haftada ${p.days_per_week} gün, ${p.session_minutes} dk`],
    ['Ekipman', upperFirst(L.access[p.equipment_access]) + (atHome(d) ? `: ${all(p.equipment_items, L.items).toLocaleLowerCase('tr')}` : '')],
    ['Sakatlık', all(p.injuries, L.injury)],
  ]
  return <dl className="border-b border-ink/15 text-[17px]">{rows.map(([k, v]) => <div key={k} className="grid grid-cols-[9rem_1fr] gap-4 border-t border-ink/15 py-3"><dt className="text-ink/60">{k}</dt><dd>{v}</dd></div>)}</dl>
}

const entries = Object.entries
const TWO = 'grid gap-x-5 gap-y-6 sm:grid-cols-2'

/** Eski demodaki görüşme: aynı alanlar, aynı sınırlar (spec/profile_schema.json). */
export const STEPS = [
  { title: 'Seni tanıyalım', Fields: (f) => <>
    <Choices {...f} name="gender" label="Cinsiyet" options={[['male', 'erkek'], ['female', 'kadın']]} />
    <div className={TWO}>
      <Text {...f} name="age" label="Yaş" type="number" min="18" max="65" required />
      <Text {...f} name="height_cm" label="Boy (cm)" type="number" min="145" max="210" required />
      <Text {...f} name="weight_kg" label="Kilo (kg)" type="number" min="40" max="180" step="0.1" required />
      <Text {...f} name="target_weight_kg" label="Hedef kilo (kg, isteğe bağlı)" type="number" min="40" max="180" step="0.1" />
    </div>
  </> },
  { title: 'Hedefin', Fields: (f) => <>
    <Select {...f} name="goal" label="Ne için antrenman yapıyorsun?" options={entries(f.labels.goal)} required />
    <Choices {...f} name="level" label="Antrenman seviyen" options={entries(f.labels.level)} />
    <Choices {...f} name="priority_areas" label="Öncelik vermek istediğin bölgeler" options={entries(f.labels.area)} max={3} />
  </> },
  { title: 'Antrenman koşulların', Fields: (f) => <>
    <div className={TWO}>
      <Select {...f} name="days_per_week" label="Haftada kaç gün?" options={[1, 2, 3, 4, 5, 6, 7].map((n) => [String(n), String(n)])} required />
      <Select {...f} name="session_minutes" label="Bir antrenman ne kadar sürsün?" options={[30, 45, 60, 75, 90].map((n) => [String(n), `${n} dk`])} required />
    </div>
    <Select {...f} name="equipment_access" label="Nerede çalışıyorsun?" options={entries(f.labels.access)} required />
    {atHome(f.d) && <Choices {...f} name="equipment_items" label="Elindeki ekipman" options={entries(f.labels.items)} max={Infinity} />}
    <Choices {...f} name="injuries" label="Sakatlık veya hassasiyet" options={entries(f.labels.injury)} max={2} />
  </> },
  { title: 'Birkaç ek bilgi', Fields: (f) => <>
    <div className={TWO}>
      <Select {...f} name="cardio_preference" label="Kardiyo" options={entries(f.labels.cardio)} />
      <Select {...f} name="stress_level" label="Stres seviyen" options={entries(f.labels.stress)} />
    </div>
    <Text {...f} name="sleep_hours" label="Günde kaç saat uyuyorsun?" type="number" min="4" max="10" step="0.5" />
    <Text {...f} name="motivation" label="Seni ne motive ediyor?" maxLength={300} />
    <Text {...f} name="training_history" label="Daha önce spor yaptın mı?" maxLength={200} />
  </> },
  { title: 'Özet', Fields: Summary },
]

export function ProfileForm({ draft, setDraft, step, labels, onNext }) {
  const { title, Fields } = STEPS[step]
  return (
    <form id={FORM_ID} onSubmit={(e) => { e.preventDefault(); onNext() }}>
      <p className="mb-3 text-[15px] text-ink/60">Adım {step + 1} / {STEPS.length}{step === 3 && ', isteğe bağlı'}</p>
      <h2 className="mb-9 text-[clamp(24px,2.35vw,36px)] leading-[1.18] font-semibold tracking-[-0.02em]">{title}</h2>
      <div className="grid gap-7"><Fields d={draft} set={(k, v) => setDraft((d) => ({ ...d, [k]: v }))} labels={labels} /></div>
    </form>
  )
}
