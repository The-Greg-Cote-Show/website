// Episode search
const q = document.getElementById("q"), year = document.getElementById("year");
if (q) {
  const rows = [...document.querySelectorAll("#episodes li")], count = document.getElementById("count");
  const plain = s => s.toLowerCase().replace(/[\u2018\u2019]/g, "'");
  rows.forEach(r => { r.find = plain(r.dataset.find); });
  const run = () => {
    const words = plain(q.value).split(/\s+/).filter(Boolean);
    let n = 0;
    for (const r of rows) {
      const show = (!year.value || r.dataset.year === year.value) && words.every(w => r.find.includes(w));
      r.hidden = !show;
      if (show) n++;
    }
    count.textContent = n ? `${n} episode${n === 1 ? "" : "s"}` : "No episodes match. Try fewer words.";
  };
  q.addEventListener("input", run);
  year.addEventListener("change", run);
  q.form.addEventListener("submit", ev => ev.preventDefault());
  run();
}

async function send(form, endpoint, body, status, done) {
  const btn = form.querySelector("button");
  btn.disabled = true;
  status.textContent = "Sending...";
  try {
    const r = await fetch(endpoint, { method: "POST", body });
    if (!r.ok) throw new Error(r.status);
    status.textContent = done;
    form.reset();
  } catch {
    status.textContent = "That didn't send. Check your connection and try again.";
    btn.disabled = false;
  }
}

const contact = document.getElementById("contact");
if (contact) contact.addEventListener("submit", ev => {
  ev.preventDefault();
  if (!contact.dataset.endpoint) return;
  send(contact, contact.dataset.endpoint, new FormData(contact), contact.querySelector(".status"), "Sent. Thanks for writing in!");
});

// Voicemail recorder
const vm = document.getElementById("vm");
if (vm) {
  const rec = document.getElementById("rec"), clock = vm.querySelector(".clock"), status = vm.querySelector(".status");
  const review = document.getElementById("review"), playback = document.getElementById("playback"), form = vm.querySelector("form");
  const max = Number(vm.dataset.max);
  let recorder, blob, timer;
  const show = s => { clock.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  rec.addEventListener("click", async () => {
    if (recorder && recorder.state === "recording") return recorder.stop();
    if (!navigator.mediaDevices || !window.MediaRecorder) {
      status.textContent = "This browser can't record audio. Try the latest Chrome, Safari or Firefox.";
      return;
    }
    let mic;
    rec.disabled = true;
    try {
      mic = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      status.textContent = "We need your microphone to record. Allow it in your browser settings, then try again.";
      return;
    } finally { rec.disabled = false; }
    const chunks = [], start = Date.now();
    recorder = new MediaRecorder(mic);
    recorder.ondataavailable = ev => chunks.push(ev.data);
    recorder.onstop = () => {
      clearInterval(timer);
      mic.getTracks().forEach(t => t.stop());
      blob = new Blob(chunks, { type: recorder.mimeType });
      if (playback.src) URL.revokeObjectURL(playback.src);
      playback.src = URL.createObjectURL(blob);
      review.hidden = false;
      vm.classList.remove("recording");
      rec.textContent = "Record again";
      status.textContent = "Recorded. Give it a listen.";
    };
    recorder.start();
    review.hidden = true;
    playback.pause();
    vm.classList.add("recording");
    rec.textContent = "Stop recording";
    status.textContent = "Recording...";
    show(0);
    timer = setInterval(() => {
      const s = Math.min(max, Math.floor((Date.now() - start) / 1000));
      show(s);
      if (s >= max && recorder.state === "recording") recorder.stop();
    }, 250);
  });
  form.addEventListener("submit", ev => {
    ev.preventDefault();
    if (!vm.dataset.endpoint || !blob) return;
    const body = new FormData(form);
    body.append("audio", blob, "voicemail");
    send(form, vm.dataset.endpoint, body, status, "Sent. Thanks for calling in!");
  });
}

// Look picker (preview only)
const looks = document.querySelectorAll(".looks button");
const mark = () => looks.forEach(b => b.setAttribute("aria-pressed", b.dataset.set === document.documentElement.dataset.look));
looks.forEach(b => b.addEventListener("click", () => {
  document.documentElement.dataset.look = b.dataset.set;
  try { localStorage.look = b.dataset.set; } catch {}
  const u = new URL(location); u.searchParams.set("look", b.dataset.set); history.replaceState(null, "", u);
  mark();
}));
mark();
