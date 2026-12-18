"""
TickTrap Edge AI - Gerçek Kene (tick) ve Kene Olmayan (not_tick) Veri Seti İndirici

Kaynak: iNaturalist Açık Bilim API (quality_grade=research, uzman/topluluk onaylı gözlemler).
Her görsel SHA-256 özeti ile tekilleştirilir; eğitim (train) ve test (test) kümeleri
kesin olarak ayrılır (veri sızıntısı / kopya görsel yoktur).

Dosya adlandırması Edge Impulse "Infer from filename" formatıyla da birebir uyumludur:
  tick.0001.jpg ... tick.0190.jpg
  not_tick.0001.jpg ... not_tick.0190.jpg
"""

import hashlib
import io
import json
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"

HEADERS = {
    "User-Agent": "TickTrap-EdgeAI-DatasetBuilder/1.0 (Academic IoT Prototype)"
}

# Takson arama sorguları ve hedeflenen görsel adetleri
TICK_GROUPS = [
    {"query": "Ixodes", "rank": "genus", "label_tr": "Ixodes (Orman Kenesi)", "count": 55},
    {"query": "Dermacentor", "rank": "genus", "label_tr": "Dermacentor (Çayır Kenesi)", "count": 45},
    {"query": "Amblyomma", "rank": "genus", "label_tr": "Amblyomma Kenesi", "count": 40},
    {"query": "Rhipicephalus", "rank": "genus", "label_tr": "Rhipicephalus (Kahverengi Kene)", "count": 30},
    {"query": "Hyalomma", "rank": "genus", "label_tr": "Hyalomma (KKKA Vektörü Kene)", "count": 25},
]

NOT_TICK_GROUPS = [
    {"query": "Salticidae", "rank": "family", "label_tr": "Küçük Örümcek (8 Bacaklı Benzer)", "count": 35},
    {"query": "Lycosidae", "rank": "family", "label_tr": "Kurt Örümceği (8 Bacaklı Benzer)", "count": 25},
    {"query": "Formicidae", "rank": "family", "label_tr": "Karınca", "count": 40},
    {"query": "Coccinellidae", "rank": "family", "label_tr": "Küçük Kınkanatlı / Böcek", "count": 30},
    {"query": "Carabidae", "rank": "family", "label_tr": "Toprak Böceği", "count": 25},
    {"query": "Armadillidiidae", "rank": "family", "label_tr": "Tespih Böceği", "count": 20},
]


def resolve_taxon_id(session: requests.Session, name: str, rank: str) -> int:
    resp = session.get(
        "https://api.inaturalist.org/v1/taxa",
        params={"q": name, "rank": rank, "per_page": 5},
        timeout=15,
    )
    resp.raise_for_status()
    results = resp.json().get("results", [])
    for item in results:
        if item.get("name", "").lower() == name.lower():
            return item["id"]
    if results:
        return results[0]["id"]
    raise RuntimeError(f"Takson bulunamadi: {name}")


def fetch_photo_candidates(session: requests.Session, taxon_id: int, label_tr: str, needed: int):
    candidates = []
    seen_obs = set()
    per_page = min(90, max(45, int(needed * 1.6)))
    max_pages = 1

    for page in range(1, max_pages + 1):
        if len(candidates) >= int(needed * 1.5):
            break
        try:
            resp = session.get(
                "https://api.inaturalist.org/v1/observations",
                params={
                    "taxon_id": taxon_id,
                    "quality_grade": "research",
                    "photos": "true",
                    "per_page": per_page,
                    "page": page,
                },
                timeout=(5, 10),
            )
            if resp.status_code == 429:
                time.sleep(2.0)
                continue
            resp.raise_for_status()
            results = resp.json().get("results", [])
            if not results:
                break
            for obs in results:
                obs_id = obs.get("id")
                if obs_id in seen_obs:
                    continue
                photos = obs.get("photos") or []
                if not photos:
                    continue
                url = photos[0].get("url")
                if not url:
                    continue
                # square.jpg -> medium.jpg (500px, net ve hızlı)
                medium_url = url.replace("square.", "medium.").replace("thumb.", "medium.")
                taxon_info = obs.get("taxon") or {}
                sci_name = taxon_info.get("name") or label_tr
                seen_obs.add(obs_id)
                candidates.append({
                    "obs_id": obs_id,
                    "url": medium_url,
                    "species": sci_name,
                    "category_tr": label_tr,
                })
        except Exception as exc:
            print(f"[UYARI] {label_tr} sayfa {page} alinamadi: {exc}")
            time.sleep(1.0)
        time.sleep(0.35)
    return candidates


def download_and_validate_image(item: dict):
    try:
        r = requests.get(item["url"], headers=HEADERS, timeout=(4, 7))
        if r.status_code != 200 or len(r.content) < 4000:
            return None
        img = Image.open(io.BytesIO(r.content)).convert("RGB")
        w, h = img.size
        if w < 120 or h < 120:
            return None
        # Standart temiz JPEG'e dönüştür (maks 384px kenar)
        img.thumbnail((384, 384), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        jpeg_bytes = buf.getvalue()
        digest = hashlib.sha256(jpeg_bytes).hexdigest()
        return {
            **item,
            "bytes": jpeg_bytes,
            "sha256": digest,
            "width": img.size[0],
            "height": img.size[1],
        }
    except Exception:
        return None


def generate_empty_trap_backgrounds(count: int = 22):
    """Tuzak tüneli boşken yanlış alarm (False Positive) olmaması için boş zemin/toz örnekleri."""
    rng = np.random.default_rng(42)
    items = []
    palettes = [
        (215, 212, 205, "Boş Beyaz/Gri Tuzak Zemini"),
        (165, 132, 95, "Ahşap / Toprak Zemin"),
        (75, 80, 88, "Koyu Plastik Tünel Zemini"),
        (190, 185, 172, "Tozlu / Kırıntılı Boş Zemin"),
    ]
    for i in range(count):
        r0, g0, b0, desc = palettes[i % len(palettes)]
        arr = np.zeros((256, 256, 3), dtype=np.float32)
        # Hafif aydınlatma gradyanı (LED yansıması)
        yy, xx = np.mgrid[0:256, 0:256]
        cx, cy = rng.integers(60, 196), rng.integers(60, 196)
        vignette = 1.0 - 0.25 * (np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / 220.0)
        noise = rng.normal(0, rng.uniform(4.0, 14.0), size=(256, 256, 3))
        arr[..., 0] = r0 * vignette
        arr[..., 1] = g0 * vignette
        arr[..., 2] = b0 * vignette
        arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr)
        draw = ImageDraw.Draw(img)
        # Rastgele küçük toz zerrecikleri veya gölge çizgileri
        for _ in range(int(rng.integers(0, 10))):
            x, y = int(rng.integers(10, 245)), int(rng.integers(10, 245))
            rad = int(rng.integers(1, 3))
            shade = int(rng.integers(50, 140))
            draw.ellipse((x - rad, y - rad, x + rad, y + rad), fill=(shade, shade - 5, shade - 10))
        img = img.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(0.3, 1.1))))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        jpeg_bytes = buf.getvalue()
        items.append({
            "obs_id": f"bg_{i+1}",
            "url": "synthetic://empty_trap_surface",
            "species": "Empty Surface",
            "category_tr": desc,
            "bytes": jpeg_bytes,
            "sha256": hashlib.sha256(jpeg_bytes).hexdigest(),
            "width": 256,
            "height": 256,
        })
    return items


def collect_class_images(session: requests.Session, groups: list, target_total: int, extra_items=None):
    raw_candidates = []
    for grp in groups:
        try:
            tid = resolve_taxon_id(session, grp["query"], grp["rank"])
            print(f"  -> {grp['label_tr']} ({grp['query']} -> taxon_id={tid}) aranıyor...")
            found = fetch_photo_candidates(session, tid, grp["label_tr"], grp["count"])
            random.shuffle(found)
            raw_candidates.extend(found[: int(grp["count"] * 1.35)])
        except Exception as exc:
            print(f"  [HATA] {grp['query']}: {exc}")

    print(f"  -> {len(raw_candidates)} aday görsel paralel indiriliyor...")
    downloaded = []
    seen_hashes = set()

    if extra_items:
        for it in extra_items:
            seen_hashes.add(it["sha256"])
            downloaded.append(it)

    pool = ThreadPoolExecutor(max_workers=12)
    try:
        futures = [pool.submit(download_and_validate_image, item) for item in raw_candidates]
        for fut in as_completed(futures):
            res = fut.result()
            if res and res["sha256"] not in seen_hashes:
                seen_hashes.add(res["sha256"])
                downloaded.append(res)
                if len(downloaded) % 30 == 0:
                    print(f"     indirildi: {len(downloaded)}/{target_total}", flush=True)
                if len(downloaded) >= target_total:
                    break
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    random.shuffle(downloaded)
    return downloaded[:target_total]


def save_split(items: list, label: str, train_ratio: float = 0.80):
    n_train = int(len(items) * train_ratio)
    splits = {
        "train": items[:n_train],
        "test": items[n_train:],
    }
    manifest_records = []
    idx = 1
    for split_name, split_items in splits.items():
        out_dir = DATASET_DIR / split_name / label
        out_dir.mkdir(parents=True, exist_ok=True)
        for it in split_items:
            fname = f"{label}.{idx:04d}.jpg"
            fpath = out_dir / fname
            fpath.write_bytes(it["bytes"])
            manifest_records.append({
                "filename": fname,
                "rel_path": f"{split_name}/{label}/{fname}",
                "split": split_name,
                "label": label,
                "species": it["species"],
                "category_tr": it["category_tr"],
                "source_url": it["url"],
                "sha256": it["sha256"],
            })
            idx += 1
    return manifest_records


def main():
    random.seed(2026)
    if DATASET_DIR.exists():
        # Eski dosyaları temizle
        for old_jpg in DATASET_DIR.rglob("*.jpg"):
            old_jpg.unlink()

    session = requests.Session()
    session.headers.update(HEADERS)

    print("=== [1/2] KENE (tick) görselleri indiriliyor (Hedef: 190 görsel) ===")
    tick_items = collect_class_images(session, TICK_GROUPS, target_total=190)
    print(f"[TAMAM] Indirilen benzersiz KENE gorseli: {len(tick_items)}")

    print("\n=== [2/2] KENE DEGIL (not_tick) görselleri indiriliyor (Hedef: 190 görsel) ===")
    bg_items = generate_empty_trap_backgrounds(count=22)
    not_tick_items = collect_class_images(session, NOT_TICK_GROUPS, target_total=190, extra_items=bg_items)
    print(f"[TAMAM] Indirilen benzersiz KENE DEGIL gorseli: {len(not_tick_items)}")

    if len(tick_items) < 120 or len(not_tick_items) < 120:
        raise RuntimeError(f"Yetersiz gorsel sayisi: tick={len(tick_items)}, not_tick={len(not_tick_items)}")

    records = []
    records.extend(save_split(tick_items, "tick", train_ratio=0.80))
    records.extend(save_split(not_tick_items, "not_tick", train_ratio=0.80))

    # Kesişim (Data leakage) kontrolü
    train_hashes = {r["sha256"] for r in records if r["split"] == "train"}
    test_hashes = {r["sha256"] for r in records if r["split"] == "test"}
    assert len(train_hashes & test_hashes) == 0, "HATA: Train ve Test kumelerinde ayni gorsel var!"

    summary = {
        "total_images": len(records),
        "train_tick": sum(1 for r in records if r["split"] == "train" and r["label"] == "tick"),
        "train_not_tick": sum(1 for r in records if r["split"] == "train" and r["label"] == "not_tick"),
        "test_tick": sum(1 for r in records if r["split"] == "test" and r["label"] == "tick"),
        "test_not_tick": sum(1 for r in records if r["split"] == "test" and r["label"] == "not_tick"),
        "records": records,
    }
    manifest_path = DATASET_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== VERİ SETİ ÖZETİ ===")
    print(f"Toplam Görsel : {summary['total_images']}")
    print(f"Eğitim (Train): {summary['train_tick']} tick + {summary['train_not_tick']} not_tick")
    print(f"Test (Unseen) : {summary['test_tick']} tick + {summary['test_not_tick']} not_tick")
    print(f"Manifest      : {manifest_path}")


if __name__ == "__main__":
    main()
