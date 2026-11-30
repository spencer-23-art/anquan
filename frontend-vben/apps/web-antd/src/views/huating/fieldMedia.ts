export async function compressPhoto(file: File, targetBytes = 200 * 1024): Promise<File> {
  if (file.size <= targetBytes && /image\/(jpeg|png|webp)/.test(file.type)) return file;
  const source = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = source;
    await image.decode();
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('无法处理照片');
    for (const limit of [1280, 960, 640, 480, 360, 240]) {
      const scale = Math.min(1, limit / Math.max(image.naturalWidth, image.naturalHeight));
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      for (const quality of [0.82, 0.62, 0.42, 0.22]) {
        const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality));
        if (blob && blob.size <= targetBytes) return new File([blob], 'photo.jpg', { type: 'image/jpeg' });
      }
    }
    throw new Error('照片过大，请重拍');
  } finally {
    URL.revokeObjectURL(source);
  }
}

export function captureFrame(video: HTMLVideoElement) {
  return new Promise<File>((resolve, reject) => {
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx || !canvas.width || !canvas.height) {
      reject(new Error('相机画面尚未准备好'));
      return;
    }
    ctx.drawImage(video, 0, 0);
    canvas.toBlob((blob) => blob ? resolve(new File([blob], 'photo.jpg', { type: 'image/jpeg' }))
      : reject(new Error('拍照失败')), 'image/jpeg', 0.9);
  });
}

export function photoTime(url: string) {
  const match = url.split('?')[0]?.match(/_(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\d{0,6}\.[a-z\d]+$/i);
  return match ? match[1] + '-' + match[2] + '-' + match[3] + ' ' + match[4] + ':' + match[5] + ':' + match[6] : '';
}
