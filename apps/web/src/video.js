export function frameTime(value, duration) {
  return Math.min(Math.max(0, duration - 0.04), Math.max(0, value));
}

export function frameSize(width, height) {
  const scale = Math.min(1, 1600 / Math.max(width, height));
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
}

export function formatFrameTime(seconds) {
  const whole = Math.floor(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')},${Math.floor((seconds - whole) * 10 + 0.00001)}`;
}

function waitForVideo(video, event, signal, start) {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const cleanup = () => {
      clearTimeout(timer);
      video.removeEventListener(event, complete);
      video.removeEventListener('error', fail);
      signal.removeEventListener('abort', abort);
    };
    const complete = () => { cleanup(); resolve(); };
    const fail = () => { cleanup(); reject(new Error('Не удалось прочитать выбранный кадр.')); };
    const abort = () => { cleanup(); reject(signal.reason); };
    const timer = setTimeout(fail, 7000);
    video.addEventListener(event, complete, { once: true });
    video.addEventListener('error', fail, { once: true });
    signal.addEventListener('abort', abort, { once: true });
    try {
      start?.();
    } catch (error) {
      cleanup();
      reject(error);
    }
  });
}

export async function captureFrame(video, seconds, signal) {
  const time = frameTime(seconds, video.duration);
  if (video.seeking || Math.abs(video.currentTime - time) > 0.001) {
    await waitForVideo(video, 'seeked', signal, () => { video.currentTime = time; });
  }
  if (video.readyState < 2) await waitForVideo(video, 'loadeddata', signal);
  signal.throwIfAborted();

  const [width, height] = frameSize(video.videoWidth, video.videoHeight);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  canvas.getContext('2d').drawImage(video, 0, 0, width, height);
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.88));
  signal.throwIfAborted();
  if (!blob) throw new Error('Не удалось подготовить изображение кадра.');
  return { blob, time };
}
