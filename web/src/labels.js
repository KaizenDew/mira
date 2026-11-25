// Araç adlarını insanca Türkçe etiketlere çevirir.
export const TOOL_LABELS = {
  get_system_status: "Sistem durumuna baktı",
  get_network_info: "Ağ bilgisini okudu",
  open_app: "Uygulama açtı",
  close_app: "Uygulama kapattı",
  set_volume: "Ses seviyesini ayarladı",
  list_audio_apps: "Ses çıkan uygulamaları listeledi",
  set_app_volume: "Uygulama sesini ayarladı",
  set_brightness: "Parlaklığı ayarladı",
  power_action: "Güç işlemi",
  run_powershell: "PowerShell komutu",
  save_profile: "Profil kaydetti",
  list_profiles: "Profilleri listeledi",
  launch_profile: "Profil başlattı",
  delete_profile: "Profil sildi",
  analyze_screen: "Ekrana baktı",
  web_search: "Web'de aradı",
  fetch_webpage: "Sayfayı okudu",
  open_url: "Tarayıcıda açtı",
  add_note: "Not aldı",
  list_notes: "Notlara baktı",
  delete_note: "Not sildi",
  add_reminder: "Hatırlatıcı kurdu",
  list_reminders: "Hatırlatıcılara baktı",
  save_memory: "Hafızaya kaydetti",
  morning_briefing: "Günlük özet hazırladı",
  save_routine: "Rutin kaydetti",
  list_routines: "Rutinlere baktı",
  search_files: "Dosya aradı",
  inspect_file: "Dosyayı inceledi",
  read_file_excerpt: "Dosyayı okudu",
  write_file: "Dosya yazdı",
  copy_file: "Dosya kopyaladı",
  move_file: "Dosya taşıdı",
  hash_file: "Dosya özeti çıkardı",
  preview_downloads: "İndirilenlere baktı",
  cleanup_downloads: "İndirilenleri düzenledi",
  create_local_backup: "Yedek aldı",
  get_clipboard: "Panoyu okudu",
  set_clipboard: "Panoya kopyaladı",
  clipboard_helper: "Pano yardımcısı",
  play_music: "Müzik açtı",
  spotify_play: "Spotify'da çaldı",
  spotify_now_playing: "Çalan şarkıya baktı",
  spotify_control: "Spotify'ı kontrol etti",
  spotify_queue: "Sıraya ekledi",
  spotify_status: "Spotify durumuna baktı",
  media_control: "Medya kontrolü",
  send_hotkey: "Kısayol gönderdi",
  list_windows: "Pencereleri listeledi",
  focus_window: "Pencereye geçti",
  manage_window: "Pencereyi düzenledi",
  close_window: "Pencere kapattı",
  split_screen: "Ekranı böldü",
  minimize_all_windows: "Pencereleri küçülttü",
  ghost_type_r: "Klavyeyle yazdı",
  diagnose_system: "Sistemi taradı",
  system_repair: "Sistem onarımı",
};

export const toolLabel = (name) => TOOL_LABELS[name] || name;

export const PHASE_LABEL = {
  idle: "Hazır",
  listening: "Dinliyor",
  thinking: "Düşünüyor",
  writing: "Yazıyor",
  working: "Çalışıyor",
  speaking: "Konuşuyor",
};

export function prettyArgs(raw) {
  if (!raw) return "";
  try {
    const obj = typeof raw === "string" ? JSON.parse(raw) : raw;
    return Object.entries(obj)
      .map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`)
      .join("\n");
  } catch {
    return String(raw);
  }
}
