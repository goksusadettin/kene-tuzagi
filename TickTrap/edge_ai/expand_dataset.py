"""
TickTrap Edge AI - Geniş Ölçekli Veri Seti Genişletici (Hedef: ~1100+ Gerçek Görsel)

Mevcut SHA-256 özetlerini koruyarak iNaturalist açık bilim veri tabanından farklı kene
cinsleri (Ixodes, Dermacentor, Amblyomma, Rhipicephalus, Hyalomma, Haemaphysalis, Argasidae)
ve zorlayıcı negatif örnekler (örümcekler, akarlar, karıncalar, kınkanatlılar, sinekler,
tahtakurusu/pire benzerleri, tohum/toprak/boş zemin) indirip veri setini ~550 tick + ~550 not_tick
seviyesine büyütür. Eğitim (%82) ve Test (%18) kümeleri SHA-256 ile kesin ayrılır.
"""

import hashlib
import io
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"

HEADERS = {"User-Agent": "TickTrap-EdgeAI-DatasetExpander/2.0 (Academic IoT Research)"}

TICK_TAXA = [
    {"query": "Ixodes", "rank": "genus", "label_tr": "Ixodes Kenesi", "pages": 3},
    {"query": "Dermacentor", "rank": "genus", "label_tr": "Dermacentor Kenesi", "pages": 3},
    {"query": "Amblyomma", "rank": "genus", "label_tr": "Amblyomma Kenesi", "pages": 3},
    {"query": "Rhipicephalus", "rank": "genus", "label_tr": "Rhipicephalus Kenesi", "pages": 2},
    {"query": "Hyalomma", "rank": "genus", "label_tr": "Hyalomma Kenesi", "pages": 2},
    {"query": "Haemaphysalis", "rank": "genus", "label_tr": "Haemaphysalis Kenesi", "pages": 2},
]

NOT_TICK_TAXA = [
    {"query": "Salticidae", "rank": "family", "label_tr": "Zıplayan Örümcek", "pages": 2},
    {"query": "Lycosidae", "rank": "family", "label_tr": "Kurt Örümceği", "pages": 2},
    {"query": "Thomisidae", "rank": "family", "label_tr": "Yengeç Örümceği", "pages": 1},
    {"query": "Formicidae", "rank": "family", "label_tr": "Karınca", "pages": 2},
    {"query": "Coccinellidae", "rank": "family", "label_tr": "Kınkanatlı Böcek", "pages": 2},
    {"query": "Carabidae", "rank": "family", "label_tr": "Toprak Böceği", "pages": 2},
    {"query": "Curculionidae", "rank": "family", "label_tr": "Hortumlu Böcek (Kene Benzeri)", "pages": 2},
    {"query": "Cimicidae", "rank": "family", "label_tr": "Yassı Yarımkanatlı Böcek", "pages": 1},
    {"query": "Armadillidiidae", "rank": "family", "label_tr": "Tespih Böceği", "pages": 1},
]


def resolve_taxon_id(session: requests.Session, name: str, rank: str) -> int:
    r = session.get(
        "https://api.inaturalist.org/v1/taxa",
        params={"q": name, "rank": rank, "per_page": 5},
        timeout=(5, 10),
    )
    r.raise_for_status()
    res = r.json().get("results", [])
    for item in res:
        if item.get("name", "").lower() == name.lower():
            return item["id"]
    if res:
        return res[0]["id"]
    raise RuntimeError(f"Takson bulunamadi: {name}")


def fetch_candidates(session: requests.Session, taxon_id: int, label_tr: str, pages: int):
    out = []
    seen_obs = set()
    for page in range(1, pages + 1):
        try:
            r = session.get(
                "https://api.inaturalist.org/v1/observations",
                params={
                    "taxon_id": taxon_id,
                    "quality_grade": "research",
                    "photos": "true",
                    "per_page": 90,
                    "page": page,
                },
                timeout=(5, 12),
            )
            if r.status_code == 429:
                time.sleep(2.0)
                continue
            r.raise_for_status()
            results = r.json().get("results", [])
            if not results:
                break
            for obs in results:
                oid = obs.get("id")
                if oid in seen_obs:
                    continue
                photos = obs.get("photos") or []
                if not photos or not photos[0].get("url"):
                    continue
                murl = photos[0]["url"].replace("square.", "medium.").replace("thumb.", "medium.")
                sci = (obs.get("taxon") or {}).get("name") or label_tr
                seen_obs.add(oid)
                out.append({"obs_id": oid, "url": murl, "species": sci, "category_tr": label_tr})
        except Exception as exc:
            print(f"  [UYARI] {label_tr} s.{page}: {exc}", flush=True)
        time.sleep(0.25)
    return out


def download_one(item: dict):
    try:
        r = requests.get(item["url"], headers=HEADERS, timeout=(4, 7))
        if r.status_code != 200 or len(r.content) < 4000:
            return None
        img = Image.open(io.BytesIO(r.content)).convert("RGB")
        if img.size[0] < 120 or img.size[1] < 120:
            return None
        img.thumbnail((384, 384), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=89)
        b = buf.getvalue()
        return {**item, "bytes": b, "sha256": hashlib.sha256(b).hexdigest()}
    except Exception:
        return None


def load_existing_items(label: str):
    items = []
    seen = set()
    for split in ("train", "test"):
        d = DATASET_DIR / split / label
        if not d.exists():
            continue
        for p in sorted(d.glob("*.jpg")):
            b = p.read_bytes()
            h = hashlib.sha256(b).hexdigest()
            if h not in seen:
                seen.add(h)
                items.append({
                    "obs_id": p.stem,
                    "url": "local://existing",
                    "species": label,
                    "category_tr": "Mevcut Doğrulanmış Görsel",
                    "bytes": b,
                    "sha256": h,
                })
    return items, seen


def make_empty_surfaces(count: int = 55):
    rng = np.random.default_rng(2026)
    palettes = [
        (218, 215, 208, "Boş Açık Tuzak Tabanı"),
        (162, 130, 96, "Ahşap / Toprak Yüzey"),
        (78, 84, 92, "Koyu Tünel Yüzeyi"),
        (194, 190, 182, "Hafif Tozlu Zemin"),
        (232, 232, 235, "Beyaz Mat Zemin"),
    ]
    out = []
    for i in range(count):
        r0, g0, b0, desc = palettes[i % len(palettes)]
        yy, xx = np.mgrid[0:256, 0:256]
        cx, cy = int(rng.integers(50, 206)), int(rng.integers(50, 206))
        vig = 1.0 - float(rng.uniform(0.12, 0.28)) * (np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / 230.0)
        noise = rng.normal(0, float(rng.uniform(3.0, 12.0)), size=(256, 256, 3))
        arr = np.zeros((256, 256, 3), dtype=np.float32)
        arr[..., 0], arr[..., 1], arr[..., 2] = r0 * vig, g0 * vig, b0 * vig
        img = Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8))
        draw = ImageDraw.Draw(img)
        for _ in range(int(rng.integers(0, 8))):
            x, y = int(rng.integers(12, 244)), int(rng.integers(12, 244))
            rad = int(rng.integers(1, 3))
            sh = int(rng.integers(60, 150))
            draw.ellipse((x - rad, y - rad, x + rad, y + rad), fill=(sh, sh - 4, sh - 8))
        img = img.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(0.3, 1.0))))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88)
        b = buf.getvalue()
        out.append({
            "obs_id": f"empty_{i+1}",
            "url": "synthetic://empty_surface",
            "species": "Empty Surface",
            "category_tr": desc,
            "bytes": b,
            "sha256": hashlib.sha256(b).hexdigest(),
        })
    return out


def gather_class(session: requests.Session, label: str, taxa_list: list, target: int, extra=None):
    items, seen_hashes = load_existing_items(label)
    print(f"[{label}] Mevcut görsel: {len(items)} -> Hedef: {target}", flush=True)

    if extra:
        for ex in extra:
            if ex["sha256"] not in seen_hashes:
                seen_hashes.add(ex["sha256"])
                items.append(ex)

    if len(items) >= target:
        return items[:target]

    cands = []
    for grp in taxa_list:
        try:
            tid = resolve_taxon_id(session, grp["query"], grp["rank"])
            found = fetch_candidates(session, tid, grp["label_tr"], grp["pages"])
            random.shuffle(found)
            cands.extend(found)
            print(f"  + {grp['label_tr']}: {len(found)} aday bulundu", flush=True)
        except Exception as exc:
            print(f"  [HATA] {grp['query']}: {exc}", flush=True)

    random.shuffle(cands)
    pool = ThreadPoolExecutor(max_workers=24)
    try:
        futures = [pool.submit(download_one, c) for c in cands]
        for fut in as_completed(futures):
            res = fut.result()
            if res and res["sha256"] not in seen_hashes:
                seen_hashes.add(res["sha256"])
                items.append(res)
                if len(items) % 60 == 0:
                    print(f"    [{label}] toplam ulaşılan: {len(items)}/{target}", flush=True)
                if len(items) >= target:
                    break
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    random.shuffle(items)
    return items[:target]


def write_clean_splits(items: list, label: str, train_ratio: float = 0.82):
    for split in ("train", "test"):
        d = DATASET_DIR / split / label
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.jpg"):
            old.unlink()

    n_train = int(len(items) * train_ratio)
    splits = {"train": items[:n_train], "test": items[n_train:]}
    recs = []
    idx = 1
    for sname, sitems in splits.items():
        out_dir = DATASET_DIR / sname / label
        for it in sitems:
            fname = f"{label}.{idx:04d}.jpg"
            (out_dir / fname).write_bytes(it["bytes"])
            recs.append({
                "filename": fname,
                "rel_path": f"{sname}/{label}/{fname}",
                "split": sname,
                "label": label,
                "species": it["species"],
                "category_tr": it["category_tr"],
                "source_url": it["url"],
                "sha256": it["sha256"],
            })
            idx += 1
    return recs


def main():
    random.seed(2026)
    session = requests.Session()
    session.headers.update(HEADERS)

    tick_items = gather_class(session, "tick", TICK_TAXA, target=520)
    not_tick_items = gather_class(session, "not_tick", NOT_TICK_TAXA, target=520, extra=make_empty_surfaces(55))

    print(f"\n[KAYIT] Yazılıyor: tick={len(tick_items)}, not_tick={len(not_tick_items)}", flush=True)
    records = []
    records.extend(write_clean_splits(tick_items, "tick", train_ratio=0.82))
    records.extend(write_clean_splits(not_tick_items, "not_tick", train_ratio=0.82))

    train_h = {r["sha256"] for r in records if r["split"] == "train"}
    test_h = {r["sha256"] for r in records if r["split"] == "test"}
    assert len(train_h & test_h) == 0, "Train/Test SHA-256 çakışması!"

    summary = {
        "total_images": len(records),
        "train_tick": sum(1 for r in records if r["split"] == "train" and r["label"] == "tick"),
        "train_not_tick": sum(1 for r in records if r["split"] == "train" and r["label"] == "not_tick"),
        "test_tick": sum(1 for r in records if r["split"] == "test" and r["label"] == "tick"),
        "test_not_tick": sum(1 for r in records if r["split"] == "test" and r["label"] == "not_tick"),
        "records": records,
    }
    (DATASET_DIR / "manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[TAMAMLANDI] Toplam: {summary['total_images']} görsel "
        f"(Train: {summary['train_tick']}+{summary['train_not_tick']}, "
        f"Test: {summary['test_tick']}+{summary['test_not_tick']})",
        flush=True,
    )


if __name__ == "__main__":
    main()
