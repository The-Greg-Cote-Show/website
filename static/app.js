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

// Close the More menu on a click elsewhere or Escape
const more = document.querySelector(".more");
document.addEventListener("click", ev => { if (!more.contains(ev.target)) more.open = false; });
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && more.open) { more.open = false; more.querySelector("summary").focus(); } });

// Videos page: step through the episodes
const reel = document.querySelector(".screen");
if (reel) {
  const shows = JSON.parse(reel.querySelector(".shows").textContent);
  const next = reel.querySelector(".next"), back = reel.querySelector(".back"), title = reel.querySelector("h2 a");
  let at = 0;
  const go = n => {
    if (!shows[n]) return;
    at = n;
    const [id, name, when, link] = shows[n], old = reel.querySelector("iframe"), frame = old.cloneNode();
    // A new frame, not a new address in the old one, so the browser's Back button still leaves the page
    frame.src = `https://www.youtube-nocookie.com/embed/${id}?autoplay=1`;
    frame.title = "Video: " + name;
    frame.allow = "autoplay; " + old.allow;
    old.replaceWith(frame);
    title.textContent = name;
    title.href = link;
    reel.querySelector(".which").textContent = n ? "Now playing" : "Latest episode";
    reel.querySelector(".when").textContent = when;
    const older = shows[n + 1], newer = shows[n - 1], focused = document.activeElement;
    next.hidden = !older;
    if (older) { next.href = older[3]; next.querySelector("strong").textContent = older[1]; }
    back.hidden = !newer;
    if (newer) { back.title = "Back to " + newer[1]; back.setAttribute("aria-label", back.title); }
    if (focused === back && !newer) next.focus();
    if (focused === next && !older) back.focus();
  };
  if (next) next.addEventListener("click", ev => {
    if (ev.ctrlKey || ev.metaKey || ev.shiftKey) return;
    ev.preventDefault();
    go(at + 1);
  });
  back.addEventListener("click", () => go(at - 1));
}

// Podcast player. Without JavaScript, the browser's own controls show instead.
document.querySelectorAll(".player").forEach(box => {
  const audio = box.querySelector("audio"), clock = s => {
    s = Math.max(0, Math.floor(s || 0));
    const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = String(s % 60).padStart(2, "0");
    return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`;
  };
  const listed = box.dataset.length.split(":").reduce((a, b) => a * 60 + Number(b), 0) || 0;
  const length = () => Number.isFinite(audio.duration) ? audio.duration : listed;
  audio.controls = false;
  const ui = document.createElement("div");
  ui.className = "ctl";
  ui.innerHTML = `<button type="button" class="skip15" data-by="-15" aria-label="Back 15 seconds">-15</button>
<button type="button" class="play" aria-label="Play"><svg viewBox="0 0 24 24" aria-hidden="true"><path class="p" d="M7 4v16l13-8z"/><path class="s" d="M6 4h4v16H6zM14 4h4v16h-4z"/></svg></button>
<button type="button" class="skip15" data-by="15" aria-label="Forward 15 seconds">+15</button>
<span class="t0">0:00</span><input type="range" min="0" max="1000" value="0" aria-label="Position"><span class="t1">${clock(listed)}</span>
<button type="button" class="speed" aria-label="Speed 1x">1x</button>`;
  audio.after(ui);
  const play = ui.querySelector(".play"), bar = ui.querySelector("input"), t0 = ui.querySelector(".t0"), t1 = ui.querySelector(".t1"), speed = ui.querySelector(".speed");
  let dragging = false, wanted = null;
  const seek = s => {
    s = Math.min(Math.max(0, s), length());
    if (audio.readyState) audio.currentTime = s; else { wanted = s; audio.preload = "metadata"; audio.load(); }
    draw(s);
  };
  const draw = s => {
    const part = length() ? s / length() : 0;
    if (!dragging) bar.value = part * 1000;
    bar.style.setProperty("--done", part * 100 + "%");
    bar.setAttribute("aria-valuetext", `${clock(s)} of ${clock(length())}`);
    t0.textContent = clock(s);
    t1.textContent = clock(length());
  };
  play.addEventListener("click", () => audio.paused ? audio.play().catch(() => {}) : audio.pause());
  audio.addEventListener("play", () => { box.classList.add("on"); play.setAttribute("aria-label", "Pause"); });
  audio.addEventListener("pause", () => { box.classList.remove("on"); play.setAttribute("aria-label", "Play"); });
  audio.addEventListener("loadedmetadata", () => { if (wanted !== null) { audio.currentTime = wanted; wanted = null; } draw(audio.currentTime); });
  audio.addEventListener("timeupdate", () => { if (!dragging) draw(audio.currentTime); });
  audio.addEventListener("error", () => { t1.textContent = "Couldn't load"; });
  bar.addEventListener("input", () => { dragging = true; draw(bar.value / 1000 * length()); });
  bar.addEventListener("change", () => { dragging = false; seek(bar.value / 1000 * length()); });
  ui.querySelectorAll(".skip15").forEach(b => b.addEventListener("click", () => seek((wanted ?? audio.currentTime) + Number(b.dataset.by))));
  speed.addEventListener("click", () => {
    const all = [1, 1.25, 1.5, 2], r = all[(all.indexOf(audio.playbackRate) + 1) % all.length];
    audio.defaultPlaybackRate = audio.playbackRate = r;
    speed.textContent = r + "x";
    speed.setAttribute("aria-label", `Speed ${r}x`);
  });
  // In layouts with a Listen panel, a started episode stays in reach after you scroll past it
  const panel = box.closest(".listen");
  if (panel && getComputedStyle(panel).display === "block") {
    let past = false;
    const dock = () => {
      const on = past && (!audio.paused || audio.currentTime > 0);
      if (on === box.classList.contains("docked")) return;
      panel.style.minHeight = on ? panel.offsetHeight + "px" : "";
      box.classList.toggle("docked", on);
    };
    new IntersectionObserver(([x]) => { past = !x.isIntersecting && x.boundingClientRect.top < 0; dock(); }).observe(panel);
    audio.addEventListener("play", dock);
  }
});
