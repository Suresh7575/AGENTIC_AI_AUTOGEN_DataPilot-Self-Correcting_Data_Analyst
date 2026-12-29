// Speech to text. The recognised words go to the chat box, where the person can edit them.
const active = new WeakMap()
const ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a3.5 3.5 0 0 0 3.5-3.5v-5a3.5 3.5 0 0 0-7 0v5A3.5 3.5 0 0 0 12 15Zm6-3.5a6 6 0 0 1-12 0M12 17.5V21"/></svg>'

export default function ({ data, parentElement, setTriggerValue }) {
  const button = parentElement.querySelector("button")
  const status = parentElement.querySelector("p")
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
  const say = message => { status.textContent = message; status.hidden = !message }

  const show = listening => {
    button.classList.toggle("on", listening)
    button.setAttribute("aria-pressed", String(listening))
    button.title = listening ? data.text.stop : data.text.start
    button.setAttribute("aria-label", button.title)
  }
  if (!button.innerHTML) button.innerHTML = ICON
  button.disabled = data.disabled
  show(active.has(parentElement))
  if (data.disabled) active.get(parentElement)?.abort()

  button.onclick = () => {
    if (!Recognition) return say(data.text.unsupported)
    if (active.has(parentElement)) return active.get(parentElement).stop()
    const recognition = new Recognition()
    recognition.lang = data.lang
    recognition.interimResults = true
    let heard = "", failed = false
    recognition.onresult = event => {
      heard = Array.from(event.results, r => r[0].transcript).join(" ").trim()
      say(heard)
    }
    recognition.onerror = event => {
      failed = true
      const reasons = { "not-allowed": "blocked", "service-not-allowed": "blocked", "audio-capture": "blocked",
                        "no-speech": "silent", "network": "offline", "language-not-supported": "unsupported" }
      say(event.error === "aborted" ? "" : data.text[reasons[event.error] || "failed"])
    }
    recognition.onend = () => {
      active.delete(parentElement)
      show(false)
      if (failed) return
      if (heard) { say(""); setTriggerValue("heard", heard) } else say(data.text.silent)
    }
    try { recognition.start() } catch { return say(data.text.failed) }
    active.set(parentElement, recognition)
    show(true)
    say(data.text.listening)
  }
  return () => active.get(parentElement)?.abort()
}
