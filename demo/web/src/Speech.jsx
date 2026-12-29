import { useEffect, useRef, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { PauseIcon, PlayIcon } from '@hugeicons/core-free-icons'
import { GlassButtonGroup, GlassButtonGroupItem, GlassButtonGroupSeparator } from '@/components/liquid-glass'
import { getSpeech } from './api'
import { day, decimal } from './format'

const ENGINES = { yazgi: 'Yazgı', openai: 'GPT sesi' }
const BARS = 42
const SILENT = Array(BARS).fill(0)

/** Dalga formu sesin kendisinden: her çubuk, o aralığın en yüksek genliği (en gür çubuk 1). */
async function peaks(blob) {
  const ctx = new OfflineAudioContext(1, 1, 44100)
  const wave = (await ctx.decodeAudioData(await blob.arrayBuffer())).getChannelData(0)
  const size = Math.max(1, Math.floor(wave.length / BARS))
  const p = SILENT.map((_, i) => wave.subarray(i * size, (i + 1) * size).reduce((a, v) => Math.max(a, Math.abs(v)), 0))
  const top = Math.max(...p) || 1
  return p.map((v) => v / top)
}

/** Cevabı seslendirir. Üretilen ses saklanır, aynı düğme yeniden üretmez. */
export function Speech({ text, onMeasured }) {
  const [engine, setEngine] = useState(null)
  const [clips, setClips] = useState({})
  const [status, setStatus] = useState('idle') // idle | loading | playing
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState(null)
  const audio = useRef(null)
  const urls = useRef([])

  useEffect(() => {
    const player = (audio.current = new Audio())
    player.ontimeupdate = () => setProgress(player.duration ? player.currentTime / player.duration : 0)
    player.onplay = () => setStatus('playing')
    player.onpause = () => setStatus('idle')
    const made = urls.current
    return () => {
      player.onplay = player.onpause = player.ontimeupdate = null
      player.pause()
      made.forEach(URL.revokeObjectURL)
      audio.current = null
    }
  }, [])

  async function listen(next) {
    const player = audio.current
    player.pause()
    setEngine(next)
    setError(null)
    setProgress(0)
    try {
      let clip = clips[next]
      if (!clip) {
        setStatus('loading')
        const made = await getSpeech(next, text)
        clip = { url: URL.createObjectURL(made.blob), peaks: await peaks(made.blob), seconds: made.seconds, recordedAt: made.recordedAt }
        urls.current.push(clip.url)
        onMeasured(next, made.tl)
        setClips((c) => ({ ...c, [next]: clip }))
      }
      if (!audio.current) return // cevap gelene kadar ekran değişmiş
      setStatus('idle')
      player.src = clip.url
      await player.play()
    } catch (e) {
      setStatus('idle')
      setError(e.name === 'NotAllowedError' ? 'Tarayıcı sesi başlatmadı. Oynat düğmesine bas.' : e.message)
    }
  }

  function toggle() {
    if (status === 'playing') audio.current.pause()
    else if (engine && clips[engine]) audio.current.play()
    else listen(engine ?? 'yazgi')
  }

  const clip = clips[engine]
  const loading = status === 'loading'
  const note = error ?? (loading ? `${ENGINES[engine]} hazırlanıyor` : clip ? `${clip.recordedAt ? `Kayıttan, ${day(clip.recordedAt)}. ` : ''}${decimal(clip.seconds)} saniyede hazırlandı` : null)
  return (
    <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-3">
      <GlassButtonGroup aria-label="Sesli dinle" className="bg-white">
        <GlassButtonGroupItem aria-label={status === 'playing' ? 'Duraklat' : 'Oynat'} disabled={loading} onClick={toggle}><HugeiconsIcon icon={status === 'playing' ? PauseIcon : PlayIcon} /></GlassButtonGroupItem>
        <GlassButtonGroupSeparator />
        {Object.entries(ENGINES).map(([id, name]) => (
          <GlassButtonGroupItem key={id} aria-pressed={engine === id} disabled={loading} onClick={() => listen(id)}>
            <span className={engine === id ? 'underline decoration-2 underline-offset-[5px]' : ''}>{name}</span>
          </GlassButtonGroupItem>
        ))}
      </GlassButtonGroup>
      <div aria-hidden className="flex h-8 items-center gap-[3px]">
        {(clip?.peaks ?? SILENT).map((v, i) => <span key={i} className="w-[3px] rounded-full" style={{ height: 4 + v * 24, background: clip && i < progress * BARS ? '#141412' : '#b9c0c4' }} />)}
      </div>
      {note && <p role="status" className={`text-[14px] ${error ? 'text-ink' : 'text-ink/60'}`}>{note}</p>}
    </div>
  )
}
