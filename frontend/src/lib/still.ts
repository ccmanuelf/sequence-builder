// One still per cycle (SPEC S4): the video's frame at the cycle's start mark, drawn on a canvas in the browser and kept
// as a small JPEG, at most STILL_WIDTH pixels wide, so the backend keeps no video once the study is approved.
export const STILL_WIDTH = 320

export function captureStill(video: HTMLVideoElement): Promise<Blob> {
  const scale = Math.min(1, STILL_WIDTH / Math.max(1, video.videoWidth))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(video.videoWidth * scale))
  canvas.height = Math.max(1, Math.round(video.videoHeight * scale))
  const context = canvas.getContext('2d')
  if (!context)
    return Promise.reject(new Error('no canvas'))
  context.drawImage(video, 0, 0, canvas.width, canvas.height)
  return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('no still')), 'image/jpeg', 0.7))
}
