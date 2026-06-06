const $ = (id) => document.getElementById(id);
const statusEl = $('status');
const promptEl = $('prompt');
const samplesEl = $('samples');
const logEl = $('log');
const genBtn = $('generate');
const player = $('player');
const audio = $('audio');
const download = $('download');

function log(message) {
  logEl.textContent = message;
}

async function loadStatus() {
  const res = await fetch('/api/status');
  const data = await res.json();
  statusEl.className = data.mrtFound ? 'status ok' : 'status warn';
  statusEl.textContent = data.mrtFound
    ? `mrt CLI 연결됨 · ${data.model} · ${data.durationSeconds}s · ${data.magentaHome}`
    : `mrt CLI 없음 · README의 설치 단계를 먼저 실행하세요 · ${data.magentaHome}`;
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
  log('생성 중입니다. 첫 실행은 모델/리소스 로딩 때문에 오래 걸릴 수 있어요…');
  try {
    const res = await fetch('/api/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt }),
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
loadStatus().catch((error) => {
  statusEl.className = 'status warn';
  statusEl.textContent = `상태 확인 실패: ${error.message}`;
});
