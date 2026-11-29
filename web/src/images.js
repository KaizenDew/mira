// Sohbete eklenen görselleri hazırlar: büyükleri küçültür (yazılar okunur kalır), JPEG'e çevirir.
// Sunucu bir mesajda en fazla 4 görsel ve görsel başına ~5 MB kabul eder.

export const MAX_IMAGES = 4;
export const MAX_SIDE = 1600;
const ACCEPT = /^image\/(png|jpeg|webp|gif|bmp)$/;

export function isImageFile(file) {
  return Boolean(file && ACCEPT.test(file.type));
}

/** Görseli MAX_SIDE sınırına küçültüp "data:image/jpeg;base64,..." döner. */
export function prepareImage(file, maxSide = MAX_SIDE, quality = 0.85) {
  return new Promise((resolve, reject) => {
    if (!isImageFile(file)) return reject(new Error("Yalnızca PNG, JPEG, WEBP, GIF ya da BMP görsel eklenebilir."));
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
      const w = Math.max(1, Math.round(img.width * scale));
      const h = Math.max(1, Math.round(img.height * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff"; // saydam PNG'ler siyah görünmesin
      ctx.fillRect(0, 0, w, h);
      ctx.drawImage(img, 0, 0, w, h);
      URL.revokeObjectURL(url);
      resolve(canvas.toDataURL("image/jpeg", quality));
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("Görsel açılamadı."));
    };
    img.src = url;
  });
}

/** Panodan ya da sürükle-bırakdan gelen dosyalardan görselleri ayıklar. */
export function imageFilesFrom(list) {
  return Array.from(list || []).filter(isImageFile);
}
