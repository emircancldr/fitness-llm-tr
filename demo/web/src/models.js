// Renkler halter plakalarından gelir ve modeli anlatır.
const LOCAL = { local: true, field: 'bg-p15', fg: 'text-ink', line: '#141412', where: 'Bu Mac mini üzerinde, internetsiz' }

export const MODELS = {
  trained: { ...LOCAL, name: 'Eğitilmiş', full: 'Eğitilmiş model', to: 'eğitilmiş modele', highlight: 'bg-p15' },
  base: { ...LOCAL, name: 'Eğitimsiz', full: 'Eğitimsiz model', to: 'eğitimsiz modele', field: 'bg-p5', highlight: 'bg-p5' },
  gpt41mini: { local: false, name: 'GPT-4.1 mini', full: 'GPT-4.1 mini', to: "GPT-4.1 mini'ye", field: 'bg-p25', fg: 'text-white', line: '#ffffff', highlight: 'bg-p25' },
}
export const PERIODS = [{ value: 'bugun', label: 'Aralık 2026' }, { value: 'ocak_2027', label: 'Ocak 2027' }]
