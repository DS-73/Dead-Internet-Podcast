"use strict";
const $ = id => document.getElementById(id);
const form = document.querySelector("form");
const audio = new Audio();
const two = n => String(n).padStart(2, "0");
let session = null;

for (const eq of document.querySelectorAll(".eq")) {
  for (const height of [30, 60, 42, 100, 65, 87, 45, 68, 30]) {
    const bar = eq.appendChild(document.createElement("i"));
    bar.style.setProperty("--height", height + "%");
    bar.style.setProperty("--delay", -height / 70 + "s");
  }
}
function clearTopicHint() {
  if (!$("topic").value.trim()) return;
  $("topic").removeAttribute("aria-invalid");
  $("topicHint").textContent = "";
}
$("topic").addEventListener("input", clearTopicHint);
$("topics").onclick = event => {
  const chip = event.target.closest("button");
  if (!chip || session) return;
  $("topic").value = chip.textContent;
  clearTopicHint();
  $("topic").focus();
};

for (let i = 0; i < 10; i++) $("meter").appendChild(document.createElement("i"));

function status(label, state = "") {
  $("status").textContent = label;
  $("status").dataset.state = state;
}
function showChoices(open) {
  $("choices").hidden = !open;
  $("preset").setAttribute("aria-expanded", String(open));
}
function updatePair() {
  const original = $("presetA").value === "Witty historian" && $("presetB").value === "Curious skeptic";
  $("preset").querySelector("span").textContent = original ? "Late-Night Studio" : "Custom studio";
  $("showName").textContent = $("preset").querySelector("span").textContent;
  for (const id of ["A", "B"]) {
    $("role" + id).textContent = $("preset" + id).selectedOptions[0].textContent;
  }
}
$("preset").onclick = () => showChoices($("choices").hidden);
$("presetA").onchange = $("presetB").onchange = updatePair;
$("resetPair").onclick = () => {
  $("presetA").value = "Witty historian";
  $("presetB").value = "Curious skeptic";
  updatePair();
  showChoices(false);
  $("preset").focus();
};
document.addEventListener("click", event => {
  if (!event.target.closest(".picker")) showChoices(false);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !$("choices").hidden) {
    showChoices(false);
    $("preset").focus();
  }
});
updatePair();

function controls() {
  showChoices(false);
  $("preset").disabled = !!session;
  $("topic").readOnly = !!session;
  $("topics").hidden = !!session;
  $("presetA").disabled = $("presetB").disabled = !!session;
  $("start").disabled = !!session;
  $("pause").disabled = $("stop").disabled = !session;
  $("pause").title = session?.paused ? "Resume" : "Pause";
  $("pause").setAttribute("aria-label", $("pause").title);
  $("pause").querySelector("path").setAttribute("d", session?.paused
    ? "M4 2L18 10L4 18Z" : "M4 3h4v14H4zm8 0h4v14h-4z");
}
function progress(n) {
  $("count").textContent = "Turn " + n + " / 10";
  if (!n) {
    $("meter").setAttribute("aria-valuenow", "0");
    for (const bar of $("meter").children) bar.style.removeProperty("--fill");
  }
}
function fillTurn(n, fraction) {
  const fill = Math.min(1, Math.max(0, fraction));
  $("meter").children[n - 1].style.setProperty("--fill", fill);
  $("meter").setAttribute("aria-valuenow", Math.floor((n - 1 + fill) * 10));
}
function recordTurn({host, text}) {
  const log = $("log");
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 20;
  const row = document.createElement("p");
  const name = document.createElement("strong");
  name.textContent = host === "A" ? "Ava" : "Andrew";
  row.dataset.host = host;
  row.append(name, text);
  log.append(row);
  $("total").textContent = log.childElementCount;
  if (follow) log.scrollTop = log.scrollHeight;
}
function halo(host) {
  for (const id of ["A", "B"]) $(id).classList.toggle("talking", id === host);
}
function finish(label, message, error = false) {
  const old = session;
  session = null;
  old?.controller.abort();
  clearInterval(old?.timer);
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  halo();
  controls();
  status(label, error ? "error" : "");
  if (message) {
    document.documentElement.style.removeProperty("--active");
    $("speaker").textContent = error ? "Studio message" : "Live captions";
    $("caption").className = "";
    $("caption").textContent = message;
  }
}
function waiting(s) {
  if (s.paused || s.current) return;
  if (s.speaking) {
    if ($("status").textContent !== "Synthesizing") {
      status("Synthesizing", "busy");
      document.documentElement.style.removeProperty("--active");
      $("speaker").textContent = s.index % 2 ? "Andrew" : "Ava";
      $("caption").className = "";
      $("caption").textContent = "Preparing audio…";
    }
    return;
  }
  const seconds = Math.ceil((s.retryAt - performance.now()) / 1000);
  const pace = Math.ceil((s.nextStart - performance.now()) / 1000);
  const label = seconds > 0 ? "Retry in " + seconds + "s" : s.index ? "Waiting" : "Loading";
  if (s.waitLabel === label && s.waitPace === pace && $("status").textContent === label) return;
  s.waitLabel = label;
  s.waitPace = pace;
  status(label, "busy");
  $("speaker").textContent = s.index ? "Next up · " + (s.index % 2 ? "Andrew" : "Ava") : "Studio";
  document.documentElement.style.removeProperty("--active");
  $("caption").className = "";
  $("caption").textContent = seconds > 0 ? "The hosts are busy. Retrying automatically."
    : s.index && pace > 0 && !s.fetching ? "Next turn in " + pace + "s…"
    : s.index ? "Preparing the next reply…" : "Getting the hosts ready…";
}
function delay(s, ms) {
  return new Promise(resolve => {
    const signal = s.controller.signal;
    function done() {
      clearTimeout(timer);
      signal.removeEventListener("abort", done);
      resolve();
    }
    const timer = setTimeout(done, ms);
    signal.addEventListener("abort", done, {once:true});
  });
}
function context(s, history) {
  return {topic:s.topic, history, episode_id:s.episode, ...s.presets};
}

// At most one pending script and one upcoming audio clip. Snapshot the
// prefix before awaiting pacing, since playback can advance in the meantime.
async function prepare(s, history = []) {
  const body = JSON.stringify(context(s, history));
  if (s.nextStart > performance.now()) await delay(s, s.nextStart - performance.now());
  let budget = 180, retries = 0, rewrite = false;
  try {
    while (session === s) {
      s.nextStart = performance.now() + 7000;
      s.fetching = true;
      const response = await fetch("/api/turn", {
        method:"POST", headers:{"Content-Type":"application/json", "X-Turn-Mode":"draft"}, body,
        signal:s.controller.signal
      });
      const data = await response.json().catch(() => null);
      if (session !== s) return;
      s.fetching = false;
      if (response.status === 429 && !response.headers.has("X-Episode-Limit") && retries < 5) {
        const seconds = Math.max(Number(response.headers.get("Retry-After") || 15), 2 ** retries);
        if (seconds <= budget) {
          budget -= seconds;
          retries++;
          s.retryAt = performance.now() + seconds * 1000;
          await delay(s, seconds * 1000);
          continue;
        }
      }
      if (response.status === 502 && !rewrite) {
        rewrite = true;
        continue;
      }
      if (!response.ok || !data?.signature || !data.episode_id || !data.text ||
          data.host !== "AB"[history.length % 2] || (s.episode && data.episode_id !== s.episode)) {
        s.limit = response.headers.has("X-Episode-Limit");
        s.error = typeof data?.detail === "string" ? data.detail : "Couldn’t prepare the conversation. Please try again.";
      } else {
        s.episode = data.episode_id;
        s.draft = {host:data.host, text:data.text, signature:data.signature};
        queueSpeech(s);
      }
      advance(s);
      return;
    }
  } catch {
    if (session === s) {
      s.error = "Connection lost. Check your network and try again.";
      advance(s);
    }
  }
}
// Finalize speech in order: the previous audio result carries the signed
// Gemini fallback decision. The next writer can work from the draft already.
async function queueSpeech(s) {
  if (session !== s || s.paused || !s.draft || s.speaking || s.next || s.speechError) return;
  const turn = s.draft;
  s.draft = null;
  s.speaking = true;
  const body = JSON.stringify({...context(s, s.history), turn});
  if (s.history.length + 1 < 10) prepare(s, [...s.history, turn]);
  try {
    const response = await fetch("/api/speech", {
      method:"POST", headers:{"Content-Type":"application/json"}, body,
      signal:s.controller.signal
    });
    const data = await response.json();
    if (session !== s) return;
    if (!response.ok || !data?.signature || data.episode_id !== s.episode ||
        data.host !== turn.host || data.text !== turn.text) {
      s.speechError = typeof data?.detail === "string" ? data.detail : "Couldn’t prepare audio. Please restart.";
    } else {
      s.next = data;
    }
  } catch {
    if (session !== s) return;
    s.speechError = "Connection lost while preparing audio. Please restart.";
  }
  s.speaking = false;
  advance(s);
}
function advance(s) {
  if (s.current || s.paused || s !== session) return;
  if (s.speechError) return finish("Error", s.speechError, true);
  if (!s.next && !s.speaking && s.error) return finish(s.limit ? "Daily limit" : "Error", s.error, true);
  if (s.index === 10) return finish("Complete");
  if (!s.next) return waiting(s);
  const turn = s.current = s.next;
  s.next = null;
  const {host, text, signature} = turn;
  s.history.push({host, text, signature});
  progress(++s.index);
  document.documentElement.style.setProperty("--active", host === "A" ? "var(--ava)" : "var(--andrew)");
  $("speaker").textContent = host === "A" ? "Ava" : "Andrew";
  $("caption").className = "spoken";
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    $("caption").animate([{opacity:0}, {opacity:1}], 220);
  }
  $("caption").textContent = "";
  s.shown = 0;
  s.readMs = 0;
  s.last = performance.now();
  if (turn.audio_base64) {
    const mime = turn.audio_mime === "audio/wav" ? "audio/wav" : "audio/mpeg";
    audio.src = "data:" + mime + ";base64," + turn.audio_base64;
    play(s);
  } else textOnly(s);
  queueSpeech(s);
}
function textOnly(s) {
  halo();
  s.readMs = s.readTotal = Math.max(3500, s.current.text.split(/\s+/).length * 340);
  $("caption").textContent = s.current.text;
  if (!s.paused) status("Text only");
}
function play(s) {
  const turn = s.current;
  status("Buffering", "busy");
  audio.play().catch(error => {
    if (s !== session || turn !== s.current || s.paused || error.name === "AbortError") return;
    if (error.name === "NotAllowedError") {
      s.paused = true;
      controls();
      status("Tap Resume", "busy");
    } else if (!s.readMs) textOnly(s);
  });
}
function ended(s) {
  if (session !== s || !s.current) return;
  halo();
  fillTurn(s.index, 1);
  recordTurn(s.current);
  s.current = null;
  advance(s);
}
audio.onplaying = () => {
  if (!session?.current || session.paused || session.readMs || audio.paused || audio.ended) return;
  halo(session.current.host);
  status("On air", "playing");
};
audio.onwaiting = () => {
  halo();
  if (session?.current && !session.paused && !session.readMs) status("Buffering", "busy");
};
audio.onpause = () => {
  if (!audio.paused) return;
  halo();
  if (session?.current && !audio.ended && !session.paused && !session.readMs &&
      $("status").dataset.state === "playing") {
    session.paused = true;
    controls();
    status("Paused");
  }
};
audio.onended = () => {
  if (session?.current && audio.ended && !session.readMs) ended(session);
};
audio.onerror = () => {
  if (session?.current && audio.error && !session.readMs) textOnly(session);
};
function tick(s) {
  if (s !== session) return;
  const now = performance.now(), delta = now - s.last;
  s.last = now;
  if (s.paused) return;
  if (!s.current) return waiting(s);
  if (!s.readMs && audio.paused) return;
  s.elapsed += delta;
  $("time").textContent = two(Math.floor(s.elapsed / 60000)) + ":" + two(Math.floor(s.elapsed / 1000) % 60);
  if (s.readMs) {
    s.readMs -= delta;
    fillTurn(s.index, 1 - s.readMs / s.readTotal);
    if (s.readMs <= 0) ended(s);
    return;
  }
  if (audio.duration > 0) fillTurn(s.index, audio.currentTime / audio.duration);
  const words = s.current.word_timings || [];
  const ms = audio.currentTime * 1000;
  let n = s.shown;
  while (n < words.length && words[n].start_ms <= ms) n++;
  if (!words.length) {
    if (!s.shown) $("caption").textContent = s.current.text;
    s.shown = 1;
    return;
  }
  if (n === s.shown) return;
  s.shown = n;
  const tokens = s.current.text.split(/\s+/);
  // Keep original punctuation when the speech service uses the same word boundaries.
  const pageSize = window.innerWidth <= 520 ? 10 : 16;
  let first = Math.floor((n - 1) / pageSize) * pageSize;
  if (words.length - first < 4) first = Math.max(0, first - 4);
  const visible = tokens.length === words.length
    ? tokens.slice(first, n)
    : words.slice(first, n).map(w => w.word);
  const word = document.createElement("span");
  word.className = "word";
  word.textContent = visible.pop();
  $("caption").replaceChildren(visible.length ? visible.join(" ") + " " : "", word);
}
form.onsubmit = event => {
  event.preventDefault();
  if (session) return;
  if (!$("topic").value.trim()) {
    $("topic").value = "";
    showChoices(false);
    $("topicHint").textContent = "Give Ava and Andrew a topic, or pick one below.";
    $("topic").setAttribute("aria-invalid", "true");
    $("topic").focus();
    return;
  }
  clearTopicHint();
  session = {controller:new AbortController(), topic:$("topic").value.trim(), history:[],
    presets:{preset_a:$("presetA").value || null, preset_b:$("presetB").value || null},
    index:0, elapsed:0, last:performance.now(), retryAt:0};
  const s = session;
  progress(0);
  $("log").replaceChildren();
  $("total").textContent = "0";
  $("time").textContent = "00:00";
  document.documentElement.style.removeProperty("--active");
  controls();
  waiting(s);
  s.timer = setInterval(() => tick(s), 32);
  prepare(s);
};
$("pause").onclick = () => {
  const s = session;
  if (!s) return;
  s.paused = !s.paused;
  controls();
  if (s.paused) {
    audio.pause();
    halo();
    status("Paused");
  } else {
    queueSpeech(s);
    if (!s.current) advance(s);
    else if (s.readMs) status("Text only");
    else play(s);
  }
};
$("stop").onclick = () => finish("Stopped", "Press Start to begin a new conversation.");
window.addEventListener("pagehide", () => { if (session) $("stop").click(); });
