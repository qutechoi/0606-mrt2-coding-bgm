const $ = (id) => document.getElementById(id);
const statusEl = $('status');
const promptEl = $('prompt');
const samplesEl = $('samples');
const durationsEl = $('durations');
const logEl = $('log');
const genBtn = $('generate');
const player = $('player');
const audio = $('audio');
const download = $('download');

const DURATION_CHOICES = [10, 20, 30, 60];
let selectedDuration = 10;

function log(message) {
  logEl.textContent = message;
}

function updateGenerateLabel() {
  genBtn.textContent = `Generate ${selectedDuration}s BGM`;
}

function selectDuration(seconds) {
  selectedDuration = seconds;
  durationsEl.querySelectorAll('.duration').forEach((btn) => {
    const active = Number(btn.dataset.seconds) === seconds;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-pressed', String(active));
  });
  updateGenerateLabel();
}

function renderDurations(defaultSeconds, minSeconds, maxSeconds) {
  const choices = [...new Set([defaultSeconds, ...DURATION_CHOICES])]
    .filter((s) => s >= minSeconds && s <= maxSeconds)
    .sort((a, b) => a - b);
  selectedDuration = choices.includes(defaultSeconds) ? defaultSeconds : choices[0];
  durationsEl.innerHTML = '';
  choices.forEach((seconds) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'duration';
    button.dataset.seconds = String(seconds);
    button.textContent = `${seconds}초`;
    button.onclick = () => { selectDuration(seconds); };
    durationsEl.appendChild(button);
  });
  selectDuration(selectedDuration);
}

async function loadStatus() {
  const res = await fetch('/api/status');
  const data = await res.json();
  statusEl.className = data.mrtFound ? 'status ok' : 'status warn';
  statusEl.textContent = data.mrtFound
    ? `mrt CLI 연결됨 · ${data.model} · 기본 ${data.durationSeconds}s · ${data.magentaHome}`
    : `mrt CLI 없음 · README의 설치 단계를 먼저 실행하세요 · ${data.magentaHome}`;
  renderDurations(
    data.durationSeconds,
    data.minDurationSeconds ?? 5,
    data.maxDurationSeconds ?? 120,
  );
  samplesEl.innerHTML = '';
  data.samples.forEach((sample) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'sample';
    button.textContent = sample;
    button.onclick = () => { promptEl.value = sample; };
    samplesEl.appendChild(button);
  });
}

async function generate() {
  const prompt = promptEl.value.trim();
  if (!prompt) return;
  genBtn.disabled = true;
  player.classList.add('hidden');
  log(`${selectedDuration}초 BGM 생성 중입니다. 길이에 비례해 시간이 걸리고, 첫 실행은 모델 로딩 때문에 더 오래 걸릴 수 있어요…`);
  try {
    const res = await fetch('/api/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, duration: selectedDuration }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(`${data.error}\n\n${data.output || data.hint || ''}`);
    audio.src = data.audioUrl;
    download.href = data.audioUrl;
    download.download = data.fileName;
    player.classList.remove('hidden');
    log(`완료!\n${data.command}\n\n${data.output || ''}`);
  } catch (error) {
    log(`실패:\n${error.message}`);
  } finally {
    genBtn.disabled = false;
  }
}

genBtn.addEventListener('click', generate);
renderDurations(10, 5, 120); // 상태 응답 전/실패 시에도 길이 선택은 동작하게 기본값으로 렌더
loadStatus().catch((error) => {
  statusEl.className = 'status warn';
  statusEl.textContent = `상태 확인 실패: ${error.message}`;
});
