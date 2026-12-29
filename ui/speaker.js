// Text to speech with a voice installed on this device or offered by the browser.
const state = new WeakMap()
const PLAY = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5H4ZM15.5 9a4 4 0 0 1 0 6M18 6.5a7.8 7.8 0 0 1 0 11"/></svg>'
const STOP = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="1.5"/></svg>'

function findVoice(lang) {
  const voices = speechSynthesis.getVoices()
  const same = v => v.lang.replace("_", "-").toLowerCase()
  return voices.find(v => same(v) === lang.toLowerCase()) || voices.find(v => same(v).startsWith(lang.slice(0, 2)))
}

// Some browsers load their voices a moment after the page.
function whenVoicesReady() {
  if (speechSynthesis.getVoices().length) return Promise.resolve()
  return new Promise(done => {
    speechSynthesis.addEventListener("voiceschanged", done, { once: true })
    setTimeout(done, 1500)
  })
}

export default function ({ data, parentElement }) {
  const button = parentElement.querySelector("button")
  const status = parentElement.querySelector("p")
  const mine = state.get(parentElement) || { speaking: false }
  state.set(parentElement, mine)
  const say = message => { status.textContent = message; status.hidden = !message }

  const show = () => {
    const label = mine.speaking ? data.text.stop : data.text.start
    if (button.dataset.label === label) return
    button.dataset.label = label
    button.innerHTML = (mine.speaking ? STOP : PLAY) + "<span></span>"
    button.querySelector("span").textContent = label
    button.classList.toggle("on", mine.speaking)
  }
  mine.stop = () => {
    if (!mine.speaking) return
    mine.speaking = false
    speechSynthesis.cancel()
    show()
  }
  const start = async () => {
    if (!("speechSynthesis" in window)) return say(data.text.unsupported)
    await whenVoicesReady()
    const voice = findVoice(data.lang)
    if (!voice) return say(data.text.missing)
    say("")
    window.__datapilotStop?.()  // only one answer is read at a time
    window.__datapilotStop = mine.stop
    speechSynthesis.cancel()
    mine.speaking = true
    show()
    // Long texts are cut off by some browsers, so each sentence is spoken separately.
    const parts = data.speech.split(/(?<=[.!?])\s+|\n+/).filter(p => p.trim())
    parts.forEach((part, i) => {
      const speech = new SpeechSynthesisUtterance(part)
      speech.voice = voice
      speech.lang = voice.lang
      if (i === parts.length - 1) speech.onend = () => { mine.speaking = false; show() }
      speech.onerror = () => { mine.speaking = false; show() }
      speechSynthesis.speak(speech)
    })
  }
  show()
  button.onclick = () => (mine.speaking ? mine.stop() : start())

  return () => state.get(parentElement)?.stop()
}
