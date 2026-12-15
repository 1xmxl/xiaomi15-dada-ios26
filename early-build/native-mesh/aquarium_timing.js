// Collect a timing window after the fish models have loaded and warmed up.
let dadaFirstFrame = 0;
let dadaWindowStart = 0;
let dadaLastFrame = 0;
let dadaIntervals = [];
let dadaReported = false;

function dadaAquariumFrame() {
  if (dadaReported || document.hidden) return;
  if (!g_fishTable.every(({name}) => g_scenes[name]?.loaded && !g_scenes[name].bad)) return;

  const now = performance.now();
  if (!dadaFirstFrame) dadaFirstFrame = now;
  if (now - dadaFirstFrame < 5000) return;
  if (!dadaWindowStart) dadaWindowStart = now;
  if (dadaLastFrame) dadaIntervals.push(now - dadaLastFrame);
  dadaLastFrame = now;
  const elapsed = now - dadaWindowStart;
  if (elapsed < 15000 || !dadaIntervals.length) return;

  dadaReported = true;
  dadaIntervals.sort((a, b) => a - b);
  const fish = g_numFish[g.globals.fishSetting];
  const p95 = dadaIntervals[Math.ceil(dadaIntervals.length * 0.95) - 1];
  const rendererInfo = gl.getExtension('WEBGL_debug_renderer_info');
  const renderer = rendererInfo ? gl.getParameter(rendererInfo.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
  const row = [fish, dadaIntervals.length, Math.round(elapsed), Math.round(p95 * 1000),
    gl.drawingBufferWidth, gl.drawingBufferHeight, encodeURIComponent(renderer)].join('_');
  fetch('/_dada_aquarium_' + row, {cache: 'no-store'}).catch(() => {});
}
