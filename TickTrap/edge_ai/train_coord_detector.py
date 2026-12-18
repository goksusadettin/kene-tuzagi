"""
TickTrap Edge AI - Çoklu Canlı (Multi-Creature 3-5 Hedef) Koordinat Olasılık Ağı Eğitici (CoordinateFomoFPN v2)

Özellikler:
  1. Sahne içinde AYNI ANDA 3 ila 5 farklı canlı (örn. 1 kene + karınca + örümcek + böcek/tespihböceği)
     bulunduğunda bile, daha büyük veya daha koyu renkli diğer canlılara kanmadan doğrudan
     KENENİN (X, Y) koordinatında yüksek olasılık üretmeyi öğrenir.
  2. Keskin dikdörtgen yapıştırma izi bırakmayan saf silüet alfa maskesi (arka plan sızıntısı = 0.0) kullanır.
  3. Sahnedeki tüm canlılar "farklı canlı" olduğunda (örn. 3-4 böcek/örümcek, 0 kene) kene kanalını (hm[0])
     0.0 seviyesinde tutarak yanlış alarmı önler.
"""

import random
import shutil
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms

from coord_fpn_model import COORD_GRID, COORD_INPUT_SIZE, CoordinateFomoFPN

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"
MODELS_DIR = BASE_DIR / "models"
CLS_CKPT = MODELS_DIR / "ticktrap_mobilenetv2.pth"
OUT_CKPT = MODELS_DIR / "ticktrap_coord_fpn.pth"
BACKUP_CKPT = MODELS_DIR / "KORUNAN_MODEL_YEDEGI" / "ticktrap_coord_fpn.pth"

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def set_bn_eval(m: nn.Module):
    if isinstance(m, nn.BatchNorm2d):
        m.eval()


def extract_clean_silhouette_patch(rgb_np: np.ndarray):
    """
    Gerçek fotoğraftaki canlıyı arka plan dikdörtgeni sızdırmadan (dış alfa = 0.0)
    yumuşak silüet maskesiyle çıkarır.
    """
    h, w = rgb_np.shape[:2]
    lab = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2LAB).astype(np.float32)
    border = np.concatenate([lab[0, :, :], lab[-1, :, :], lab[:, 0, :], lab[:, -1, :]], axis=0)
    bg_med = np.median(border, axis=0)
    dist = np.sqrt(
        1.0 * (lab[..., 0] - bg_med[0]) ** 2
        + 1.5 * (lab[..., 1] - bg_med[1]) ** 2
        + 1.5 * (lab[..., 2] - bg_med[2]) ** 2
    )
    yy, xx = np.mgrid[0:h, 0:w]
    center_g = np.exp(-0.5 * (((xx - 0.5 * w) / (0.33 * w)) ** 2 + ((yy - 0.5 * h) / (0.33 * h)) ** 2))
    sal = dist * center_g

    if sal.max() < 9.0:
        x1, y1, x2, y2 = int(w * 0.24), int(h * 0.24), int(w * 0.76), int(h * 0.76)
        patch = rgb_np[y1:y2, x1:x2]
        ph, pw = patch.shape[:2]
        py, px = np.mgrid[0:ph, 0:pw]
        r = np.sqrt(((px - 0.5 * pw) / (0.46 * pw + 1)) ** 2 + ((py - 0.5 * ph) / (0.46 * ph + 1)) ** 2)
        alpha = np.clip(1.35 * (1.0 - r), 0.0, 1.0).astype(np.float32) ** 1.4
        return patch, alpha

    sal_n = sal / (sal.max() + 1e-5)
    thr = max(0.24, float(np.percentile(sal_n, 78.0)))
    m = (sal_n >= thr).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    ys, xs = np.where(m > 0)
    if len(xs) < 25:
        x1, y1, x2, y2 = int(w * 0.25), int(h * 0.25), int(w * 0.75), int(h * 0.75)
    else:
        x1 = max(0, int(np.percentile(xs, 2)) - 8)
        x2 = min(w, int(np.percentile(xs, 98)) + 8)
        y1 = max(0, int(np.percentile(ys, 2)) - 8)
        y2 = min(h, int(np.percentile(ys, 98)) + 8)
        if (x2 - x1) < 24 or (y2 - y1) < 24:
            x1, y1, x2, y2 = int(w * 0.25), int(h * 0.25), int(w * 0.75), int(h * 0.75)

    patch = rgb_np[y1:y2, x1:x2]
    ph, pw = patch.shape[:2]
    py, px = np.mgrid[0:ph, 0:pw]
    ell = np.clip(1.0 - np.sqrt(((px - 0.5 * pw) / (0.50 * pw + 1)) ** 2 + ((py - 0.5 * ph) / (0.50 * ph + 1)) ** 2), 0.0, 1.0)

    # Dış arka plan tamamen 0.0 alfa olur (dikdörtgen izi sızmaz!)
    sub_sal = np.clip((sal_n[y1:y2, x1:x2] - thr * 0.65) / (1.0 - thr * 0.65 + 1e-5), 0.0, 1.0)
    alpha = np.clip(sub_sal * 1.45, 0.0, 1.0) * np.clip(ell * 1.6, 0.0, 1.0)
    alpha = cv2.GaussianBlur(alpha.astype(np.float32), (7, 7), 0)
    if alpha.max() > 1e-5:
        alpha = np.clip(alpha / alpha.max(), 0.0, 1.0)
    return patch, alpha


def generate_distractor_background(rng: np.random.Generator, bg_crops: list, size: int = COORD_INPUT_SIZE) -> np.ndarray:
    mode = int(rng.integers(0, 5))
    if mode in (0, 1) and bg_crops:
        base = cv2.resize(bg_crops[int(rng.integers(0, len(bg_crops)))], (size, size), interpolation=cv2.INTER_LINEAR).copy()
        base = cv2.GaussianBlur(base, (9, 9), 0)
    else:
        # Beyaz kağıt/masa, taş/toprak, yaprak yeşili ve insan derisi tonları (USB kamera ve saha sahneleri)
        palettes = [(228, 226, 220), (196, 152, 122), (162, 158, 150), (92, 106, 76), (208, 198, 182)]
        c = palettes[int(rng.integers(0, len(palettes)))]
        noise = rng.normal(0, float(rng.uniform(3.5, 11.0)), size=(size, size, 3))
        base = np.clip(np.array(c, dtype=np.float32) + noise, 0, 255).astype(np.uint8)
        base = cv2.GaussianBlur(base, (5, 5), 0)

    if mode == 0 or rng.random() < 0.38:
        skin_cols = [(202, 154, 124), (184, 134, 102), (218, 174, 146)]
        sc = skin_cols[int(rng.integers(0, len(skin_cols)))]
        limb_mask = np.zeros((size, size), dtype=np.float32)
        ax1, ay1 = int(rng.integers(45, 140)), int(rng.integers(0, 45))
        ax2, ay2 = int(rng.integers(85, 220)), int(rng.integers(230, 315))
        cv2.line(limb_mask, (ax1, ay1), (ax2, ay2), 1.0, thickness=int(rng.integers(60, 100)), lineType=cv2.LINE_AA)
        limb_mask = cv2.GaussianBlur(limb_mask, (15, 15), 0)
        skin_layer = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            skin_layer[..., ch] = sc[ch] + rng.normal(0, 5.5, size=(size, size))
        for _ in range(int(rng.integers(25, 75))):
            hx, hy = int(rng.integers(16, size - 16)), int(rng.integers(16, size - 16))
            cv2.line(skin_layer, (hx, hy), (hx + int(rng.integers(-6, 7)), hy + int(rng.integers(4, 11))), (75, 52, 38), 1, cv2.LINE_AA)
        base = np.clip(base * (1.0 - limb_mask[..., None]) + skin_layer * limb_mask[..., None], 0, 255).astype(np.uint8)

        if rng.random() < 0.55:
            gx, gy = int(rng.integers(35, size - 45)), int(rng.integers(int(size * 0.58), size - 28))
            gr = int(rng.integers(10, 22))
            cv2.circle(base, (gx, gy), gr + 7, (60, 38, 26), -1, cv2.LINE_AA)
            cv2.circle(base, (gx + 2, gy + 2), gr, (248, 248, 245), -1, cv2.LINE_AA)
            base = cv2.GaussianBlur(base, (3, 3), 0)

    return base


def draw_gaussian_heatmap(hm: np.ndarray, cx_g: int, cy_g: int, radius: int):
    diameter = 2 * radius + 1
    y, x = np.ogrid[-radius : radius + 1, -radius : radius + 1]
    sigma = max(0.85, diameter / 6.0)
    g = np.exp(-(x * x + y * y) / (2.0 * sigma * sigma))

    left, right = min(cx_g, radius), min(COORD_GRID - cx_g, radius + 1)
    top, bottom = min(cy_g, radius), min(COORD_GRID - cy_g, radius + 1)
    if left + right > 0 and top + bottom > 0:
        masked_hm = hm[cy_g - top : cy_g + bottom, cx_g - left : cx_g + right]
        masked_g = g[radius - top : radius + bottom, radius - left : radius + right]
        np.maximum(masked_hm, masked_g, out=masked_hm)


def boxes_overlap(a, b, pad: int = 8) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


class MultiCreatureCoordinateDataset(Dataset):
    def __init__(self, split_dir: Path, num_samples: int = 1260, seed: int = 2026):
        self.num_samples = num_samples
        self.seed = seed
        self.tf = transforms.Compose([
            transforms.ToTensor(),
            transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
        ])

        self.tick_patches = []
        self.other_patches = []
        self.bg_strips = []

        for cls_name, dst_list in [("tick", self.tick_patches), ("not_tick", self.other_patches)]:
            for p in sorted((split_dir / cls_name).glob("*.jpg")):
                arr = np.array(Image.open(p).convert("RGB"))
                if arr.shape[0] >= 160 and arr.shape[1] >= 160 and len(self.bg_strips) < 160:
                    self.bg_strips.append(arr[:72, :72].copy())
                if cls_name == "not_tick" and float(arr.std()) < 16.0:
                    self.bg_strips.append(arr.copy())
                    continue
                patch, alpha = extract_clean_silhouette_patch(arr)
                dst_list.append((patch, alpha))

    def __len__(self):
        return self.num_samples

    def _place_one(self, rng, canvas, hm, wh_tgt, off_tgt, pos_mask, placed_boxes, cls_id: int, scale_range):
        S = COORD_INPUT_SIZE
        G = COORD_GRID
        pool = self.tick_patches if cls_id == 0 else self.other_patches
        patch, alpha = pool[int(rng.integers(0, len(pool)))]

        scale_f = float(rng.uniform(scale_range[0], scale_range[1]))
        tw = max(16, int(S * scale_f))
        th = max(16, int(tw * (patch.shape[0] / float(max(1, patch.shape[1])))))
        tw, th = min(int(S * 0.48), tw), min(int(S * 0.48), th)

        p_res = cv2.resize(patch, (tw, th), interpolation=cv2.INTER_AREA)
        a_res = cv2.resize(alpha, (tw, th), interpolation=cv2.INTER_LINEAR)
        if rng.random() < 0.5:
            p_res, a_res = cv2.flip(p_res, 1), cv2.flip(a_res, 1)
        if rng.random() < 0.5:
            p_res, a_res = cv2.flip(p_res, 0), cv2.flip(a_res, 0)
        if rng.random() < 0.5:
            p_res, a_res = cv2.rotate(p_res, cv2.ROTATE_90_CLOCKWISE), cv2.rotate(a_res, cv2.ROTATE_90_CLOCKWISE)
            tw, th = p_res.shape[1], p_res.shape[0]

        for _ in range(30):
            x1 = int(rng.integers(6, max(7, S - tw - 6)))
            y1 = int(rng.integers(6, max(7, S - th - 6)))
            cand_box = (x1, y1, x1 + tw, y1 + th)
            if all(not boxes_overlap(cand_box, prev, pad=6) for prev in placed_boxes):
                placed_boxes.append(cand_box)
                x2, y2 = x1 + tw, y1 + th
                roi = canvas[y1:y2, x1:x2].astype(np.float32)
                blended = roi * (1.0 - a_res[..., None]) + p_res.astype(np.float32) * a_res[..., None]
                canvas[y1:y2, x1:x2] = np.clip(blended, 0, 255).astype(np.uint8)

                cx_px, cy_px = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
                gx_f, gy_f = cx_px / (S / float(G)), cy_px / (S / float(G))
                gx_i, gy_i = min(G - 1, max(0, int(gx_f))), min(G - 1, max(0, int(gy_f)))

                box_g = max(tw, th) / (S / float(G))
                rad = max(1, min(4, int(round(box_g * 0.40))))
                draw_gaussian_heatmap(hm[cls_id], gx_i, gy_i, rad)

                wh_tgt[0, gy_i, gx_i] = tw / float(S)
                wh_tgt[1, gy_i, gx_i] = th / float(S)
                off_tgt[0, gy_i, gx_i] = gx_f - gx_i
                off_tgt[1, gy_i, gx_i] = gy_f - gy_i
                pos_mask[gy_i, gx_i] = 1.0
                return True
        return False

    def __getitem__(self, idx):
        rng = np.random.default_rng(self.seed * 10000 + idx)
        S = COORD_INPUT_SIZE
        G = COORD_GRID

        hm = np.zeros((2, G, G), dtype=np.float32)
        wh_tgt = np.zeros((2, G, G), dtype=np.float32)
        off_tgt = np.zeros((2, G, G), dtype=np.float32)
        pos_mask = np.zeros((G, G), dtype=np.float32)
        canvas = generate_distractor_background(rng, self.bg_strips, S)
        placed = []

        roll = rng.random()
        if roll < 0.10:
            # %10 Tamamen boş / yanıltıcı sahne
            pass
        elif roll < 0.30:
            # %20 Tekli canlı (küçükten makroya)
            cls_id = 0 if rng.random() < 0.55 else 1
            sc_r = (0.045, 0.16) if rng.random() < 0.45 else (0.16, 0.42)
            self._place_one(rng, canvas, hm, wh_tgt, off_tgt, pos_mask, placed, cls_id, sc_r)
        elif roll < 0.76:
            # %46 KRİTİK ÇOKLU CANLI SAHNESİ: 1 (veya 2) KENE + 2 ila 4 FARKLI CANLI AYNI KAREDE!
            # Özellikle diğer canlılar keneden daha büyük/belirgin olsa bile kene koordinatı tam yakalanmalı!
            n_ticks = 1 if rng.random() < 0.80 else 2
            n_others = int(rng.integers(2, 5))  # 2, 3 veya 4 farklı canlı!
            for _ in range(n_ticks):
                t_sc = (0.055, 0.18) if rng.random() < 0.55 else (0.16, 0.30)
                self._place_one(rng, canvas, hm, wh_tgt, off_tgt, pos_mask, placed, 0, t_sc)
            for _ in range(n_others):
                # Diğer canlılar hem küçük hem keneden büyük (%12-%34) olabilir
                o_sc = (0.08, 0.32)
                self._place_one(rng, canvas, hm, wh_tgt, off_tgt, pos_mask, placed, 1, o_sc)
        else:
            # %24 SADECE 2-4 FARKLI CANLI (0 KENE) -> Modelin kalabalıkta yanlışlıkla kene uydurmaması için!
            n_others = int(rng.integers(2, 5))
            for _ in range(n_others):
                self._place_one(rng, canvas, hm, wh_tgt, off_tgt, pos_mask, placed, 1, (0.07, 0.32))

        img_t = self.tf(Image.fromarray(canvas))
        return img_t, torch.from_numpy(hm), torch.from_numpy(wh_tgt), torch.from_numpy(off_tgt), torch.from_numpy(pos_mask)


def focal_heatmap_loss(pred: torch.Tensor, gt: torch.Tensor) -> torch.Tensor:
    pred = torch.clamp(pred, 1e-4, 1.0 - 1e-4)
    pos_inds = gt.eq(1.0).float()
    neg_inds = gt.lt(1.0).float()
    neg_weights = torch.pow(1.0 - gt, 4.0)

    # Kene kanalına (kanal 0) ekstra hassasiyet ağırlığı (1.35x)
    ch_weight = torch.tensor([1.35, 1.0], device=pred.device).view(1, 2, 1, 1)
    pos_loss = torch.log(pred) * torch.pow(1.0 - pred, 2.0) * pos_inds * ch_weight
    neg_loss = torch.log(1.0 - pred) * torch.pow(pred, 2.0) * neg_weights * neg_inds * ch_weight

    num_pos = pos_inds.sum().clamp(min=1.0)
    return -(pos_loss.sum() + neg_loss.sum()) / num_pos


def main():
    torch.manual_seed(2027)
    np.random.seed(2027)
    random.seed(2027)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = CoordinateFomoFPN(pretrained_backbone=False).to(device)

    if OUT_CKPT.exists():
        c_ckpt = torch.load(OUT_CKPT, map_location="cpu", weights_only=False)
        model.load_state_dict(c_ckpt["state_dict"])
        print("[BAŞLANGIÇ] Mevcut CoordinateFomoFPN ağırlıkları yüklendi -> Çoklu canlı (3-5 hedef) eğitimine geçiliyor.", flush=True)
    elif CLS_CKPT.exists():
        ckpt = torch.load(CLS_CKPT, map_location="cpu", weights_only=False)
        sd = ckpt["state_dict"]
        own = model.state_dict()
        for k, v in sd.items():
            if k.startswith("features."):
                idx = int(k.split(".")[1])
                rest = ".".join(k.split(".")[2:])
                nk = f"stage_p3.{idx}.{rest}" if idx < 7 else (f"stage_p4.{idx-7}.{rest}" if idx < 14 else f"stage_p5.{idx-14}.{rest}")
                if nk in own and own[nk].shape == v.shape:
                    own[nk].copy_(v)
        model.load_state_dict(own)

    print("[VERİ] 3-5 canlılı karma koordinat sahneleri hazırlanıyor...", flush=True)
    train_ds = MultiCreatureCoordinateDataset(DATASET_DIR / "train", num_samples=1120, seed=2027)
    val_ds = MultiCreatureCoordinateDataset(DATASET_DIR / "test", num_samples=224, seed=8888)

    train_loader = DataLoader(train_ds, batch_size=28, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=28, shuffle=False, num_workers=0)

    for p in model.stage_p3[:4].parameters():
        p.requires_grad = False

    optimizer = torch.optim.AdamW(
        [
            {"params": [p for n, p in model.named_parameters() if p.requires_grad and "stage_" in n], "lr": 1.8e-4},
            {"params": [p for n, p in model.named_parameters() if p.requires_grad and "stage_" not in n], "lr": 1.1e-3},
        ],
        weight_decay=2e-4,
    )
    epochs = 6
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=2.5e-5)

    best_score = -1.0
    t0 = time.time()

    print(f"\n=== ÇOKLU CANLI (3-5 HEDEF) KOORDİNAT AĞI EĞİTİMİ ({epochs} Epoch · 40x40 Izgara) ===", flush=True)
    for epoch in range(1, epochs + 1):
        model.train()
        model.stage_p3.apply(set_bn_eval)
        model.stage_p4.apply(set_bn_eval)
        model.stage_p5.apply(set_bn_eval)

        loss_sum = 0.0
        for imgs, hm_gt, wh_gt, off_gt, pmask in train_loader:
            imgs = imgs.to(device)
            hm_gt, wh_gt, off_gt, pmask = hm_gt.to(device), wh_gt.to(device), off_gt.to(device), pmask.to(device)

            optimizer.zero_grad()
            hm_p, wh_p, off_p = model(imgs)

            l_hm = focal_heatmap_loss(hm_p, hm_gt)
            denom = pmask.sum().clamp(min=1.0)
            l_wh = (torch.abs(wh_p - wh_gt) * pmask.unsqueeze(1)).sum() / denom
            l_off = (torch.abs(off_p - off_gt) * pmask.unsqueeze(1)).sum() / denom

            loss = l_hm + 3.5 * l_wh + 1.0 * l_off
            loss.backward()
            optimizer.step()
            loss_sum += loss.item()

        scheduler.step()

        # Çoklu canlıda doğrudan KENEYİ bulma isabetini ölç!
        model.eval()
        tick_dists = []
        tick_hits = 0
        tick_scenes = 0
        no_tick_clean = 0
        no_tick_scenes = 0

        with torch.no_grad():
            for imgs, hm_gt, _, _, _ in val_loader:
                hm_p, _, _ = model(imgs.to(device))
                hm_p = hm_p.cpu().numpy()
                hm_gt = hm_gt.numpy()
                for b in range(hm_p.shape[0]):
                    if hm_gt[b, 0].max() >= 0.99:
                        tick_scenes += 1
                        gy_p, gx_p = np.unravel_index(int(np.argmax(hm_p[b, 0])), (COORD_GRID, COORD_GRID))
                        # Sahnede 1 veya 2 kene olabilir; en yakın gerçek kene merkezine uzaklığı ölç
                        ys_t, xs_t = np.where(hm_gt[b, 0] >= 0.99)
                        min_d = min(
                            100.0 * np.sqrt((gx_p - xt) ** 2 + (gy_p - yt) ** 2) / float(COORD_GRID)
                            for yt, xt in zip(ys_t, xs_t)
                        )
                        tick_dists.append(min_d)
                        if min_d <= 8.5:
                            tick_hits += 1
                    else:
                        no_tick_scenes += 1
                        if hm_p[b, 0].max() < 0.42:
                            no_tick_clean += 1

        mean_err = float(np.mean(tick_dists)) if tick_dists else 99.0
        hit_rate = 100.0 * tick_hits / max(1, tick_scenes)
        clean_rate = 100.0 * no_tick_clean / max(1, no_tick_scenes)
        comp_score = 0.70 * hit_rate + 0.30 * clean_rate - mean_err

        print(
            f"  Epoch {epoch}/{epochs} | Kayıp: {loss_sum/len(train_loader):.4f} | "
            f"Kalabalıkta Kene İsabeti: %{hit_rate:.1f} (Sapma: %{mean_err:.2f}) | "
            f"Kenesiz Sahne Temizliği: %{clean_rate:.1f}",
            flush=True,
        )

        if comp_score >= best_score:
            best_score = comp_score
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
            torch.save(
                {
                    "arch": "CoordinateFomoFPN_320_grid40_multicreature_v2",
                    "input_size": COORD_INPUT_SIZE,
                    "grid_size": COORD_GRID,
                    "multi_creature_tick_hit_pct": round(hit_rate, 2),
                    "mean_coord_error_pct": round(mean_err, 2),
                    "no_tick_clean_pct": round(clean_rate, 2),
                    "train_seconds": round(time.time() - t0, 1),
                    "state_dict": best_state,
                },
                OUT_CKPT,
            )
            BACKUP_CKPT.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(OUT_CKPT, BACKUP_CKPT)

    print(f"\n[KAYDEDİLDİ] Çoklu Canlı Koordinat Modeli: {OUT_CKPT}", flush=True)


if __name__ == "__main__":
    main()
