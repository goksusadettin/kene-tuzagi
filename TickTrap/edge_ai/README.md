# TickTrap – Edge AI Kene Sınıflandırma & Yerel Test Simülatörü

Bu klasör, **ESP32-S3 N16R8** kartına yazılım yüklemeden önce **gerçek kene ve böcek fotoğrafları** üzerinde yapay zekâ modelini eğitmek, doğrulamak ve sistemin kapı/servo tepkisini yerel bilgisayarda canlı test etmek için hazırlanmıştır.

## 1. Dosya Yapısı

| Dosya / Klasör | Açıklama |
|---|---|
| `download_dataset.py` | iNaturalist açık bilim API'sinden 190 adet gerçek kene (`tick`) ve 190 adet kene olmayan (`not_tick`: örümcek, karınca, böcek, boş tuzak zemini) fotoğrafı indirir ve `%80 train / %20 test` olarak ayırır. |
| `dataset/` | Dosya adları `tick.0001.jpg`, `not_tick.0001.jpg` biçimindedir; **Edge Impulse** *"Infer from filename"* özelliğiyle de doğrudan uyumludur. |
| `train_model.py` | ESP32-S3 uyumlu **MobileNetV2 (160×160 RGB)** modelini iki aşamalı Transfer Öğrenme ile eğitir ve eğitimde **hiç görülmemiş** gerçek `dataset/test` görselleri üzerinde doğrular. |
| `local_test_server.py` | `http://localhost:8090` adresinde çalışan Türkçe interaktif test ve kapı tepki simülatörü (Grad-CAM ısı haritası + SG90 servo / çift kapı durum makinesi + opsiyonel canlı MQTT yayını). |

## 2. Çalıştırma

```powershell
# 1. Yerel Test ve Kapı Simülatörünü Başlatın:
python -u TickTrap\edge_ai\local_test_server.py
```

Ardından tarayıcıdan **`http://localhost:8090`** adresini açın:
- Sol taraftan **eğitimde hiç kullanılmamış gerçek kene / böcek fotoğraflarına** tıklayın veya internetten / bilgisayarınızdan istediğiniz fotoğrafı **sürükleyip bırakın (`Ctrl+V` ile de yapıştırabilirsiniz)**.
- Orta panelde **KENE / KENE DEĞİL** kararını, güven yüzdesini ve yapay zekânın fotoğrafın neresine odaklandığını gösteren **Grad-CAM ısı haritasını** inceleyin.
- Sağ panelde **TickTrap kapı ve servo motor tepkisini** (`0°` Tuzak vs. `0° → 180°` Tahliye/Bypass) adım adım izleyin.
